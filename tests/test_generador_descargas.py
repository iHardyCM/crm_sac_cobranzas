"""Descarga SMS (formato MOWA) del generador de bases: MiBanco Castigo (30/11/2026)."""
import io
from decimal import Decimal

from openpyxl import load_workbook

from app.services import generador_bases_service as s
from app.services import generador_descargas as d


# CASE entregado por Hardy el 30/11/2026, transcrito tal cual: (prioridad, mora desde, mora hasta, descuento)
CASE_HARDY = [
    ("PRIORIDAD 3", 151, 240, "0.60"), ("PRIORIDAD 3", 241, 360, "0.60"), ("PRIORIDAD 3", 361, 540, "0.65"),
    ("PRIORIDAD 3", 541, 720, "0.65"), ("PRIORIDAD 3", 721, 1080, "0.70"), ("PRIORIDAD 3", 1081, 1440, "0.70"),
    ("PRIORIDAD 3", 1441, 1800, "0.75"), ("PRIORIDAD 3", 1801, 2160, "0.75"), ("PRIORIDAD 3", 2161, 2700, "0.80"),
    ("PRIORIDAD 3", 2701, 3240, "0.85"), ("PRIORIDAD 3", 3241, None, "0.85"),
    ("PRIORIDAD 2", 151, 240, "0.65"), ("PRIORIDAD 2", 241, 360, "0.65"), ("PRIORIDAD 2", 361, 540, "0.70"),
    ("PRIORIDAD 2", 541, 720, "0.70"), ("PRIORIDAD 2", 721, 1080, "0.75"), ("PRIORIDAD 2", 1081, 1440, "0.75"),
    ("PRIORIDAD 2", 1441, 1800, "0.80"), ("PRIORIDAD 2", 1801, 2160, "0.80"), ("PRIORIDAD 2", 2161, 2700, "0.85"),
    ("PRIORIDAD 2", 2701, 3240, "0.90"), ("PRIORIDAD 2", 3241, None, "0.90"),
    ("PRIORIDAD 1", 151, 240, "0.70"), ("PRIORIDAD 1", 241, 360, "0.70"), ("PRIORIDAD 1", 361, 540, "0.75"),
    ("PRIORIDAD 1", 541, 720, "0.75"), ("PRIORIDAD 1", 721, 1080, "0.80"), ("PRIORIDAD 1", 1081, 1440, "0.80"),
    ("PRIORIDAD 1", 1441, 1800, "0.85"), ("PRIORIDAD 1", 1801, 2160, "0.85"), ("PRIORIDAD 1", 2161, 2700, "0.90"),
    ("PRIORIDAD 1", 2701, 3240, "0.95"), ("PRIORIDAD 1", 3241, None, "0.95"),
]


def _descuento_hardy(prioridad, mora):
    for p, desde, hasta, desc in CASE_HARDY:
        if p == prioridad and mora >= desde and (hasta is None or mora <= hasta):
            return Decimal(desc)
    return None


def test_la_matriz_usada_es_el_case_de_hardy():
    for prioridad in ("PRIORIDAD 1", "PRIORIDAD 2", "PRIORIDAD 3"):
        for mora in range(0, 4001):
            assert d._factor_mibanco(prioridad, mora) == _descuento_hardy(prioridad, mora), (prioridad, mora)


def test_campania_siscob_y_real_con_ceiling():
    m = d.campanias_prestamo_mibanco({"SAL_PRE": "1234.56", "PRIORIDAD_CAST_COBEX": "PRIORIDAD 1", "MAX_MOR_CLI": 3300})
    assert m["siscob"] == Decimal("309")      # CEILING(1234.56 × 0.25) = CEILING(308.64)
    assert m["real"] == Decimal("62")         # CEILING(1234.56 × 0.05) = CEILING(61.728)
    # Aritmética exacta: 1000 × 0.40 no debe subir a 401 por error de coma flotante
    m = d.campanias_prestamo_mibanco({"SAL_PRE": 1000.0, "PRIORIDAD_CAST_COBEX": "PRIORIDAD 3", "MAX_MOR_CLI": 200, "DIA_MOR": 200})
    assert (m["siscob"], m["real"]) == (Decimal("600"), Decimal("400"))


def test_fuera_de_matriz_usa_capital():
    m = d.campanias_prestamo_mibanco({"SAL_PRE": "800", "PRIORIDAD_CAST_COBEX": "PRIORIDAD 2", "MAX_MOR_CLI": 100})
    assert m["siscob"] == m["real"] == Decimal("800")


def test_suma_por_cliente_y_ceros_a_la_izquierda():
    filas = [
        {"NRO_DOC": "07499163", "SAL_PRE": "1000", "IMP_TOT_DEU": "1500", "PRIORIDAD_CAST_COBEX": "PRIORIDAD 3",
         "MAX_MOR_CLI": 200, "DIA_MOR": 200},
        {"NRO_DOC": 7499163, "SAL_PRE": "500", "IMP_TOT_DEU": None, "PRIORIDAD_CAST_COBEX": "PRIORIDAD 3",
         "MAX_MOR_CLI": 200, "DIA_MOR": 200},
    ]
    cli = d.agrupar_mibanco(filas)["7499163"]
    assert cli["capital"] == Decimal("1500")
    assert cli["deuda"] == Decimal("1500")            # solo la operación que la trae
    assert cli["campania"] == Decimal("900")          # 600 + 300
    assert cli["alterna"] == Decimal("600")           # 400 + 200
    assert cli["operaciones"] == 2


def _leer(contenido):
    hoja = load_workbook(io.BytesIO(contenido)).active
    return hoja.title, [list(f) for f in hoja.iter_rows(values_only=True)], hoja


def test_archivo_sms_formato_mowa():
    filas_base = [
        {"Posicion": 1, "DNI": "07499163", "Telefono": "987654321"},
        {"Posicion": 2, "DNI": "07499163", "Telefono": "912345678"},
        {"Posicion": 3, "DNI": "40239426", "Telefono": "998877665"},
    ]
    montos = {"7499163": {"capital": Decimal("1500"), "deuda": Decimal("1500.5"), "campania": Decimal("900"),
                          "alterna": Decimal("600")}}
    contenido = d.libro_sms(d.armar_filas_sms(filas_base, montos, True), d.columnas_sms(112))
    titulo, filas, hoja = _leer(contenido)
    assert titulo == "Hoja1"
    # Encabezados con su nombre real (01/12/2026): MOWA usa numero, mensaje y dni; el resto es ayuda para el texto
    assert filas[0] == ["numero", "mensaje", "dni", "capital", "deuda_total", "campaña_siscob", "campaña_real"]
    assert filas[1] == [987654321, None, "07499163", 1500, 1500.5, 900, 600]
    assert filas[2] == [912345678, None, "07499163", 1500, 1500.5, 900, 600]
    assert filas[3] == [998877665, None, "40239426", None, None, None, None]   # sin montos: vacío, no 0
    assert hoja["C2"].number_format == "@"              # DNI como texto


def test_exportar_base_usa_mowa_solo_en_sms_de_carteras_con_proveedor(monkeypatch):
    llamadas = []
    monkeypatch.setattr(s.descargas, "exportar_sms_xlsx", lambda i, c, o=False: llamadas.append((i, c, o)) or b"MOWA")
    monkeypatch.setattr(s, "_filas_archivo", lambda _i, _c: [["B9", 112, 1, "07499163", 5, "987654321", 1, 80, "A"]])

    monkeypatch.setattr(s, "obtener_base", lambda _i: {"Codigo": "B9", "Canal": "SMS", "IdCartera": 112})
    assert s.exportar_base(9, "xlsx") == b"MOWA"
    assert s.exportar_base(9, "csv").decode("utf-8") == "IDCLIENTE,TELEFONO\r\n5,987654321\r\n"   # CSV no cambia

    monkeypatch.setattr(s, "obtener_base", lambda _i: {"Codigo": "B9", "Canal": "PRED", "IdCartera": 112})
    _, filas, _ = _leer(s.exportar_base(9, "xlsx"))
    assert filas[0] == s.COLUMNAS_ARCHIVO

    monkeypatch.setattr(s, "obtener_base", lambda _i: {"Codigo": "B9", "Canal": "SMS", "IdCartera": 132})
    _, filas, _ = _leer(s.exportar_base(9, "xlsx"))
    assert filas[0] == s.COLUMNAS_ARCHIVO
    assert llamadas == [(9, 112, False)]


def test_con_operaciones_una_fila_por_telefono_y_operacion():
    filas = [
        {"NRO_DOC": "07499163", "COD_PRE": "000123", "SAL_PRE": "1000", "IMP_TOT_DEU": "1500",
         "PRIORIDAD_CAST_COBEX": "PRIORIDAD 3", "MAX_MOR_CLI": 200, "DIA_MOR": 200},
        {"NRO_DOC": "07499163", "COD_PRE": "000456", "SAL_PRE": "3000", "IMP_TOT_DEU": None,
         "PRIORIDAD_CAST_COBEX": "PRIORIDAD 3", "MAX_MOR_CLI": 200, "DIA_MOR": 200},
    ]
    montos = d.agrupar_mibanco(filas)
    filas_base = [
        {"Posicion": 1, "DNI": "07499163", "Telefono": "987654321"},
        {"Posicion": 2, "DNI": "07499163", "Telefono": "912345678"},
        {"Posicion": 3, "DNI": "40239426", "Telefono": "998877665"},
    ]
    contenido = d.libro_sms(d.armar_filas_sms(filas_base, montos, True, True), d.columnas_sms(112, True), True)
    titulo, salida, hoja = _leer(contenido)
    assert salida[0] == ["numero", "mensaje", "dni", "capital", "deuda_total", "campaña_siscob", "campaña_real",
                         "nro_operacion"]
    # 2 teléfonos × 2 operaciones + 1 teléfono de un cliente fuera de la asignación
    assert len(salida) == 1 + 5
    # Dentro del cliente, de mayor a menor campaña; montos de cada operación, no del cliente
    assert salida[1] == [987654321, None, "07499163", 3000, None, 1800, 1200, "000456"]
    assert salida[2] == [987654321, None, "07499163", 1000, 1500, 600, 400, "000123"]
    assert [f[0] for f in salida[3:5]] == [912345678, 912345678]
    assert salida[5] == [998877665, None, "40239426", None, None, None, None, None]
    assert hoja["H2"].number_format == "@"              # operación como texto: conserva ceros


def test_operaciones_solo_en_excel_sms_con_proveedor(monkeypatch):
    import pytest
    from app.services.generador_bases_reglas import RecetaInvalida
    llamadas = []
    monkeypatch.setattr(s.descargas, "exportar_sms_xlsx", lambda i, c, o=False: llamadas.append((i, c, o)) or b"MOWA")
    monkeypatch.setattr(s, "obtener_base", lambda _i: {"Codigo": "B9", "Canal": "SMS", "IdCartera": 112})
    assert s.exportar_base(9, "xlsx", True) == b"MOWA"
    assert llamadas == [(9, 112, True)]
    with pytest.raises(RecetaInvalida):
        s.exportar_base(9, "csv", True)
    monkeypatch.setattr(s, "obtener_base", lambda _i: {"Codigo": "B9", "Canal": "PRED", "IdCartera": 112})
    with pytest.raises(RecetaInvalida):
        s.exportar_base(9, "xlsx", True)
    assert d.admite_operaciones("sms", 112) and not d.admite_operaciones("SMS", 132)


def test_receta_base_devuelve_los_filtros_guardados(monkeypatch):
    import json
    guardada = {"idcartera": 112, "canal": "SMS", "filtros": [{"campo": "TRAMO", "valores": ["D"], "excluir": True}],
                "condiciones": {"ENVIADO_HOY": "EXCLUIR"}, "telefonos_por_cliente": 2, "descripcion": "x", "nombre": "y"}
    monkeypatch.setattr(s, "obtener_base", lambda _i: {"IdBase": 106, "Codigo": "B106", "IdCartera": 112,
                                                       "Canal": "SMS", "NombreArchivo": "N", "Receta": json.dumps(guardada)})
    r = s.receta_base(106)
    assert r["Codigo"] == "B106" and r["IdCartera"] == 112
    assert r["receta"] == {"canal": "SMS", "filtros": guardada["filtros"], "condiciones": {"ENVIADO_HOY": "EXCLUIR"},
                           "telefonos_por_cliente": 2}
    monkeypatch.setattr(s, "obtener_base", lambda _i: None)
    assert s.receta_base(1) is None


def test_mora_cliente_para_el_cliente_y_mora_del_prestamo_por_operacion():
    # Cliente con mora máxima 800 (P3 → 0.70) y un préstamo con mora propia 200 (P3 → 0.60)
    filas = [{"NRO_DOC": "40239426", "COD_PRE": "9", "SAL_PRE": "1000", "IMP_TOT_DEU": "1200",
              "PRIORIDAD_CAST_COBEX": "PRIORIDAD 3", "MAX_MOR_CLI": 800, "DIA_MOR": 200}]
    cli = d.agrupar_mibanco(filas)["40239426"]
    assert (cli["campania"], cli["alterna"]) == (Decimal("500"), Decimal("300"))          # 1000 × (1.20−0.70), × (1−0.70)
    op = cli["detalle"][0]
    assert (op["campania"], op["alterna"]) == (Decimal("600"), Decimal("400"))            # 1000 × (1.20−0.60), × (1−0.60)
