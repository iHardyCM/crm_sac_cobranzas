"""Condiciones «Cliente nuevo en el mes» y «Teléfono nuevo en el mes» del generador (01/12/2026)."""
from datetime import date

from app.services import generador_bases_reglas as r


def test_condiciones_nuevas_en_el_catalogo():
    assert r.CONDICIONES["CLIENTE_NUEVO_MES"]["nivel"] == "CLIENTE"
    assert r.CONDICIONES["TELEFONO_NUEVO_MES"]["nivel"] == "TELEFONO"
    assert {"CLIENTE_NUEVO_MES", "TELEFONO_NUEVO_MES"} <= r.CONDICIONES_CACHE


def test_solo_clientes_nuevos_y_quitar_telefonos_nuevos():
    receta = {"condiciones": {"CLIENTE_NUEVO_MES": "SOLO", "TELEFONO_NUEVO_MES": "QUITAR"}}
    c = r.construir_consulta(112, receta, {}, hoy=date(2026, 12, 1))
    etiquetas = [p[0] for p in c.pasos]
    assert "Solo cliente nuevo en el mes" in etiquetas
    assert "Sin teléfono nuevo en el mes" in etiquetas
    assert r.condiciones_usadas(c) == ["CLIENTE_NUEVO_MES", "TELEFONO_NUEVO_MES"]
    telefono = [p[1] for p in c.pasos if p[0] == "Sin teléfono nuevo en el mes"][0]
    assert "x.Telefono = t.Telefono" in telefono


def test_sql_nuevos_compara_con_el_mes_anterior_y_exige_historial():
    cliente = r.sql_refrescar_condicion("CLIENTE_NUEVO_MES", 112)
    assert cliente[1].startswith("INSERT INTO #cond_dia (DNI, Telefono) SELECT x.DNI, NULL FROM (SELECT DISTINCT")
    assert "SELECT N'CLIENTE_NUEVO_MES', 112, :hoy, DNI, Telefono FROM #cond_dia" in cliente[3]
    sql = cliente[1]
    assert "u.IdCartera IN (112)" in sql and "h.IdCartera IN (112)" in sql
    # Inicio del mes y del mes anterior, calculados en SQL a partir de :hoy
    assert "DATEFROMPARTS(YEAR(:hoy), MONTH(:hoy), 1)" in sql
    assert "DATEADD(MONTH, -1, DATEFROMPARTS(YEAR(:hoy), MONTH(:hoy), 1))" in sql
    # Si la cartera no tiene historial anterior al mes, nadie es «nuevo»
    assert "EXISTS (SELECT 1 FROM score.TelefonoAtributoHist AS h0" in sql
    # El historial se busca por su índice: el DNI del universo (NVARCHAR) se convierte, no la columna del historial
    assert "h.DNI = CONVERT(VARCHAR(20), u.DNI)" in sql and "h.DNI = u.DNI" not in sql
    telefono = r.sql_refrescar_condicion("TELEFONO_NUEVO_MES", 126)
    assert "h.DNI = CONVERT(VARCHAR(20), u.DNI) AND h.Telefono = u.Telefono" in telefono[1]
    assert "x.DNI, x.Telefono FROM" in telefono[1] and "h.Telefono = u.Telefono" in telefono[1]


def test_nuevos_del_mes_valen_todo_el_dia_y_se_invalidan_al_actualizar():
    """10/12/2026: no se recalculan cada 2 minutos; «Actualizar cartera» borra su estado para esa cartera."""
    assert r.CONDICIONES_DEL_DIA == {"CLIENTE_NUEVO_MES", "TELEFONO_NUEVO_MES"}
    assert "Fecha = :hoy" in r.SQL_CONDICIONES_FRESCAS
    assert "Codigo IN ('CLIENTE_NUEVO_MES', 'TELEFONO_NUEVO_MES')" in r.SQL_CONDICIONES_FRESCAS
    assert "IdCartera = :idcartera" in r.SQL_INVALIDAR_CONDICIONES_DEL_DIA
    assert "'TELEFONO_NUEVO_MES'" in r.SQL_INVALIDAR_CONDICIONES_DEL_DIA
