"""Clasificación, catálogo y archivos de clientes fuera de base sin SQL real."""
import io
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
from openpyxl import load_workbook

from app.services import generador_fuera_base as fuera


def _df():
    return pd.DataFrame([
        {"DNI": f"0000000{i}", "Motivo": fuera.MOTIVOS[i][0], "IdCliente": i,
         "Nombre": f"Cliente {i}", "Accion sugerida": fuera.MOTIVOS[i][1],
         "Condicion SISCOB": "A", "Celulares": 1, "Celulares en lista negra": 0,
         "Celulares descartados": 0, "Capital": None, "Fecha corte datos": None}
        for i in range(1, 6)
    ])


def test_orden_de_motivos_y_busqueda_search():
    casos = [
        (False, 0, False, 0, True, 1),
        (True, 0, False, 0, True, 2),  # lista negra precede a sin score
        (True, 1, False, 0, True, 3),
        (True, 1, True, 0, True, 4),  # descartado precede a zona
        (True, 1, True, 1, True, 5),
        (True, 1, True, 1, False, 0),
    ]
    for universo, marcables, score, no_descartados, zona, esperado in casos:
        assert fuera.clasificar(universo, marcables, score, no_descartados, zona) == esperado
    with patch.object(fuera, "clientes_fuera", return_value=_df()):
        assert fuera.dni_para_search(112) == ["00000001", "00000002", "00000004"]
    resumen = fuera.resumen(_df(), 10)
    assert resumen.iloc[-1].to_dict() == {"Motivo": "En el generador", "Clientes": 5, "Porcentaje": 50.0}


def test_sql_conserva_prioridad_y_ultimo_corte():
    class Conexion:
        def __init__(self):
            self.sql = ""

        def execute(self, sql):
            self.sql = str(sql)

    conn = Conexion()
    fuera._preparar(conn, [112])
    expresiones = ["u.DNI IS NULL THEN 1", "u.Marcables = 0 THEN 2", "s.DNI IS NULL THEN 3",
                   "s.NoDescartados = 0 THEN 4", "z.DNI IS NOT NULL THEN 5"]
    posiciones = [conn.sql.index(e) for e in expresiones]
    assert posiciones == sorted(posiciones)
    assert "MAX(FechaCorte)" in conn.sql and "ult.FechaCorte = s.FechaCorte" in conn.sql
    assert "ROW_NUMBER() OVER (PARTITION BY c.DNI" in conn.sql


def test_catalogo_no_agrega_campos_ausentes():
    catalogo = {"DEPARTAMENTO": SimpleNamespace(disponible=True),
                "MEJOR_CONTACTO": SimpleNamespace(disponible=False),
                "RANGO_CAPITAL": SimpleNamespace(disponible=True)}
    with patch.object(fuera.generador, "_leer_catalogo", return_value=catalogo):
        assert fuera._campos_disponibles(object(), [112]) == ["RANGO_CAPITAL", "DEPARTAMENTO"]


def test_lectura_solo_columnas_disponibles_y_fuente_correcta():
    class Resultado:
        def mappings(self):
            return self

        def all(self):
            return [{"DNI": "00000001", "IdCliente": 1, "Nombre": "Cliente 1", "Estado": "A",
                     "Celulares": 0, "ListaNegra": 0, "Descartados": 0, "MotivoCodigo": 1,
                     "Capital": None, "FechaCorteFuente": None, "RANGO_CAPITAL": None,
                     "DEPARTAMENTO": "LIMA"}]

    class Conexion:
        def __init__(self):
            self.sql = []

        def execute(self, sql):
            self.sql.append(str(sql))
            return Resultado()

    conn = Conexion()
    df = fuera._leer(conn, ["RANGO_CAPITAL", "DEPARTAMENTO"])
    assert df.columns.tolist() == fuera.COLUMNAS + ["RANGO_CAPITAL", "DEPARTAMENTO"]
    assert df.iloc[0]["DEPARTAMENTO"] == "LIMA"
    assert "b.RangoCapital AS [RANGO_CAPITAL]" in conn.sql[-1]
    assert "score.vw_DatoCliente" in conn.sql[0]
    assert "MEJOR_CONTACTO" not in df.columns


def test_excel_hojas_y_dni_como_texto():
    nombre, contenido = fuera._excel_datos(_df(), 10, 112)
    libro = load_workbook(io.BytesIO(contenido))
    assert nombre.startswith("Fuera_base_112_") and nombre.endswith(".xlsx")
    assert libro.sheetnames == ["Resumen", "Clientes"]
    assert libro["Resumen"]["B7"].value == 5
    assert libro["Clientes"]["A2"].value == "00000001"
    assert libro["Clientes"]["A2"].number_format == "@"
