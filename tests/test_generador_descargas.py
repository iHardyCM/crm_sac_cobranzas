"""Descarga SMS (formato MOWA) del generador de bases: MiBanco Castigo (30/11/2026)."""
import io
from datetime import datetime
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
        {"Posicion": 1, "DNI": "07499163", "Telefono": "987654321", "MgContacto": "CEF",
         "FechaUltimoCef": datetime(2026, 11, 28, 10, 5)},
        {"Posicion": 2, "DNI": "07499163", "Telefono": "912345678", "MgContacto": "CEF",
         "FechaUltimoCef": datetime(2026, 11, 28, 10, 5)},
        {"Posicion": 3, "DNI": "40239426", "Telefono": "998877665", "MgContacto": "SG", "FechaUltimoCef": None},
    ]
    montos = {"7499163": {"capital": Decimal("1500"), "deuda": Decimal("1500.5"), "campania": Decimal("900"),
                          "alterna": Decimal("600")}}
    contenido = d.libro_sms(d.armar_filas_sms(filas_base, montos, True), d.columnas_sms(112))
    titulo, filas, hoja = _leer(contenido)
    assert titulo == "Hoja1"
    # Encabezados con su nombre real (01/12/2026): MOWA usa numero, mensaje y dni; el resto es ayuda para el texto
    assert filas[0] == ["numero", "mensaje", "dni", "capital", "deuda_total", "campaña_siscob", "campaña_real",
                        "contacto_mes", "fecha_ultimo_cef"]
    assert filas[1] == [987654321, None, "07499163", 1500, 1500.5, 900, 600, "CEF", datetime(2026, 11, 28)]
    assert filas[2] == [912345678, None, "07499163", 1500, 1500.5, 900, 600, "CEF", datetime(2026, 11, 28)]
    assert filas[3] == [998877665, None, "40239426", None, None, None, None, "SIN GESTION", None]  # vacío, no 0
    assert hoja["I2"].number_format == "DD/MM/YYYY"
    assert hoja["C2"].number_format == "@"              # DNI como texto


def test_exportar_base_usa_mowa_solo_en_sms_de_carteras_con_proveedor(monkeypatch):
    llamadas = []
    monkeypatch.setattr(s.descargas, "exportar_sms_xlsx", lambda i, c, o=False: llamadas.append((i, c, o)) or b"MOWA")
    monkeypatch.setattr(s, "_filas_archivo", lambda _i, _c: [["B9", 112, 1, "07499163", 5, "987654321", 1, 80, "A"]])

    monkeypatch.setattr(s, "obtener_base", lambda _i: {"Codigo": "B9", "Canal": "SMS", "IdCartera": 112})
    assert s.exportar_base(9, "xlsx") == b"MOWA"
    assert s.exportar_base(9, "csv").decode("utf-8") == "IDCLIENTE,TELEFONO\r\n5,987654321\r\n"   # CSV no cambia

    # 01/12/2026: SMS del resto de carteras e IVR van al formato alterno; OTRO conserva el Excel de revisión
    alternos = []
    monkeypatch.setattr(s.descargas, "exportar_alterno_xlsx", lambda i, c: alternos.append((i, c)) or b"ALT")
    for canal, cartera in (("IVR", 112), ("SMS", 132)):
        monkeypatch.setattr(s, "obtener_base", lambda _i, c=canal, k=cartera: {"Codigo": "B9", "Canal": c, "IdCartera": k})
        assert s.exportar_base(9, "xlsx") == b"ALT"
    assert alternos == [(9, "IVR"), (9, "SMS")]
    monkeypatch.setattr(s, "obtener_base", lambda _i: {"Codigo": "B9", "Canal": "OTRO", "IdCartera": 132})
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
                         "contacto_mes", "fecha_ultimo_cef", "nro_operacion"]
    # 2 teléfonos × 2 operaciones + 1 teléfono de un cliente fuera de la asignación
    assert len(salida) == 1 + 5
    # Dentro del cliente, de mayor a menor campaña; montos de cada operación, no del cliente
    assert salida[1] == [987654321, None, "07499163", 3000, None, 1800, 1200, None, None, "000456"]
    assert salida[2] == [987654321, None, "07499163", 1000, 1500, 600, 400, None, None, "000123"]
    assert [f[0] for f in salida[3:5]] == [912345678, 912345678]
    assert salida[5] == [998877665, None, "40239426", None, None, None, None, None, None, None]
    assert hoja["J2"].number_format == "@"              # operación como texto: conserva ceros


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


# ---------------------------------------------------------------- Excel de marcador (01/12/2026)
def test_interbank_cascada_maximo_optimo_capital():
    assert d.campania_cuenta_interbank({"IMPORTE_CANCELACION_MAXIMO": "500", "IMPORTE_CANCELACION_OPTIMO": 700,
                                        "CAPITAL": 900})["campania"] == Decimal("500")
    assert d.campania_cuenta_interbank({"IMPORTE_CANCELACION_MAXIMO": None, "IMPORTE_CANCELACION_OPTIMO": 700,
                                        "CAPITAL": 900})["fuente"] == "OPTIMO"
    assert d.campania_cuenta_interbank({"IMPORTE_CANCELACION_MAXIMO": 0, "IMPORTE_CANCELACION_OPTIMO": "",
                                        "CAPITAL": 900})["fuente"] == "CAPITAL"


def test_interbank_suma_cuentas_y_vacia_si_una_cuenta_tiene_dos_montos():
    filas = [
        {"NRO_DOCUMENTO": "08139483", "CJ": "A1", "CAPITAL": 100, "DEUDA_TOTAL": 150,
         "IMPORTE_CANCELACION_MAXIMO": 60, "IMPORTE_CANCELACION_OPTIMO": 80},
        {"NRO_DOCUMENTO": "8139483", "CJ": "A2", "CAPITAL": 200, "DEUDA_TOTAL": 250,
         "IMPORTE_CANCELACION_MAXIMO": None, "IMPORTE_CANCELACION_OPTIMO": 120},
        {"NRO_DOCUMENTO": "11111111", "CJ": "B1", "CAPITAL": 100, "DEUDA_TOTAL": 100,
         "IMPORTE_CANCELACION_MAXIMO": 50, "IMPORTE_CANCELACION_OPTIMO": None},
        {"NRO_DOCUMENTO": "11111111", "CJ": "B1", "CAPITAL": 110, "DEUDA_TOTAL": 100,
         "IMPORTE_CANCELACION_MAXIMO": 55, "IMPORTE_CANCELACION_OPTIMO": None},
    ]
    m = d.agrupar_interbank(filas)
    assert m["8139483"]["campania"] == Decimal("180")
    assert m["11111111"]["campania"] is None


def test_filas_marcador_capital_campania_por_cartera():
    base = [
        {"Posicion": 1, "IdCartera": 117, "DNI": "08139483", "IdCliente": 7, "Telefono": "950752807",
         "Score": 84, "Tramo": "A", "Capital": Decimal("300")},
        {"Posicion": 2, "IdCartera": 148, "DNI": "222", "IdCliente": 8, "Telefono": "999999999",
         "Score": 70, "Tramo": "B", "Capital": Decimal("1000")},
        {"Posicion": 3, "IdCartera": 124, "DNI": "333", "IdCliente": 9, "Telefono": "988888888",
         "Score": 60, "Tramo": "C", "Capital": Decimal("400")},
        {"Posicion": 4, "IdCartera": 117, "DNI": "444", "IdCliente": 10, "Telefono": "977777777",
         "Score": 50, "Tramo": "D", "Capital": None},
    ]
    filas = d.armar_filas_marcador(base, {117: {"8139483": {"campania": Decimal("180")}}, 124: {}})
    assert filas[0] == ["08139483", 7, "950752807", 300.0, 180.0, "1. [0 - 199.99]", 84, "A"]
    assert filas[1][3:6] == [1000.0, 500.0, "3. [500 - 999.99]"]   # 148: 50 % del capital
    assert filas[2][3:6] == [400.0, None, None]               # 124 sin fila en la asignación → vacía
    assert filas[3][3:6] == [None, None, None]                # sin capital ni asignación: vacíos, nunca 0
    libro = load_workbook(io.BytesIO(d.libro_marcador(filas)))
    hoja = libro["BASE"]
    assert [c.value for c in hoja[1]] == d.COLUMNAS_MARCADOR
    assert hoja["A2"].value == "08139483" and hoja["C2"].value == "950752807"


def test_exportar_base_usa_marcador_en_predictivo_y_preview(monkeypatch):
    llamadas = []
    for canal in ("PRED", "PREVIEW"):
        monkeypatch.setattr(s, "obtener_base", lambda i, c=canal: {"Canal": c, "IdCartera": 117, "Codigo": "B1"})
        monkeypatch.setattr(d, "exportar_marcador_xlsx", lambda i: llamadas.append(i) or b"x")
        assert s.exportar_base(5, "xlsx") == b"x"
    assert llamadas == [5, 5]
    monkeypatch.setattr(s, "obtener_base", lambda i: {"Canal": "PRED", "IdCartera": 117, "Codigo": "B1"})
    monkeypatch.setattr(s, "_filas_archivo", lambda i, c: [["B1", 117, 1, "1", 2, "999999999", 1, 80, "A"]])
    assert s.exportar_base(5, "csv").startswith(b"IDCLIENTE,TELEFONO")    # el CSV del marcador no cambia


def test_campania_castigo_sip_e_ibk_propia():
    assert d.campania_cuenta_castigo({"SdoCap": 1000, "Porcent_Camp": "0.40"})["campania"] == Decimal("600.00")
    assert d.campania_cuenta_castigo({"SdoCap": 1000, "Porcent_Camp": None})["fuente"] == "CAPITAL"
    assert d.campania_cuenta_castigo({"SdoCap": None, "Porcent_Camp": 0.4})["campania"] is None
    sip = d.campania_cuenta_sip
    assert sip({"LTD_PLUS": 300, "LTD_ESPECIAL_FERIA": 350, "LTD": 400})["fuente"] == "LTD_PLUS"
    assert sip({"LTD_PLUS": 0, "LTD_ESPECIAL_FERIA": 350, "LTD": 400})["fuente"] == "LTD_ESPECIAL_FERIA"
    assert sip({"LTD_PLUS": None, "LTD_ESPECIAL_FERIA": None, "LTD": 400})["campania"] == Decimal("400")
    assert sip({"LTD_PLUS": None, "LTD_ESPECIAL_FERIA": None, "LTD": None})["campania"] is None
    assert d.campania_cuenta_ibk_propia({"IMPORTE_CANCELACION": 250, "CAPITAL": 900})["campania"] == Decimal("250")
    assert d.campania_cuenta_ibk_propia({"IMPORTE_CANCELACION": None, "CAPITAL": 900})["fuente"] == "CAPITAL"


def test_rango_campania_usa_la_escala_del_filtro():
    # Desde el 14/12/2026 el Excel usa la misma escala que el filtro «Rango de campaña» del generador
    assert d.rango_campania(Decimal("199.99")) == "1. [0 - 199.99]"
    assert d.rango_campania(Decimal("500")) == "3. [500 - 999.99]"
    assert d.rango_campania(Decimal("15000")) == "9. [10000 - 19999.99]"
    assert d.rango_campania(Decimal("25000")) == "10. [20000 - +["
    assert d.rango_campania(None) is None


def test_fuente_que_falla_deja_la_campania_vacia(monkeypatch):
    class Conn:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, *a, **k):
            class R:
                def mappings(self_inner):
                    class M:
                        def all(self_m): return [{"Posicion": 1, "IdCartera": 132, "DNI": "1", "IdCliente": 2,
                                                  "Telefono": "999999999", "Score": 80, "Tramo": "A", "Capital": 100}]
                    return M()
            return R()
    class Motor:
        def connect(self): return Conn()
    monkeypatch.setattr(d, "engine_siscob", Motor())
    def falla(conn): raise RuntimeError("Invalid column name")
    monkeypatch.setitem(d.CAMPANIA_MARCADOR, 132, {"fuente": falla})
    hoja = load_workbook(io.BytesIO(d.exportar_marcador_xlsx(1)))["BASE"]
    assert [c.value for c in hoja[2]][3:6] == [100, None, None]


def test_alternos_sms_e_ivr_con_contacto():
    base = [
        {"Posicion": 1, "IdCartera": 133, "DNI": "44866642", "IdCliente": 2637426, "Telefono": "933957817",
         "Score": 90, "Tramo": "A", "Capital": Decimal("1200"), "MgContacto": "NOC",
         "FechaUltimoCef": datetime(2026, 10, 3, 9, 0)},
        {"Posicion": 2, "IdCartera": 133, "DNI": "76060447", "IdCliente": 2640783, "Telefono": "998286499",
         "Score": 90, "Tramo": "A", "Capital": None, "MgContacto": None, "FechaUltimoCef": None},
    ]
    sms = d.armar_filas_alternas(base, {}, "SMS")
    assert sms[0] == [933957817, None, "44866642", 1200.0, 1200.0, "4. [1000 - 1499.99]", "NOC", datetime(2026, 10, 3).date()]
    assert sms[1] == [998286499, None, "76060447", None, None, None, None, None]
    ivr = d.armar_filas_alternas(base, {}, "IVR")
    assert ivr[0][:2] == ["44866642", "933957817"] and ivr[0][2:] == sms[0][3:]
    _, filas, hoja = _leer(d.libro_alterno(sms, d.COLUMNAS_SMS_GENERAL, "Hoja1"))
    assert filas[0] == ["numero", "mensaje", "dni", "capital", "campaña", "rango_campaña", "contacto_mes",
                        "fecha_ultimo_cef"]
    assert hoja["C2"].number_format == "@" and hoja["H2"].number_format == "DD/MM/YYYY"
    _, filas, hoja = _leer(d.libro_alterno(ivr, d.COLUMNAS_IVR, "BASE"))
    assert filas[0][:2] == ["documento", "telefono"] and hoja["B2"].number_format == "@"
    assert d.admite_operaciones("SMS", 112) and not d.admite_operaciones("SMS", 133)


def test_operacion_mibanco_float_sale_como_texto_entero():
    # COD_PRE es FLOAT en ACT_MIBANCO_CASTIGO (09/12/2026): sin «.0» ni notación científica
    assert d.texto_operacion(113004414566000.0) == "113004414566000"
    assert d.texto_operacion(105661612.0) == "105661612"
    assert d.texto_operacion(Decimal("33002228824000")) == "33002228824000"
    assert d.texto_operacion("000123") == "000123"
    assert d.texto_operacion(None) == ""
    filas = [{"NRO_DOC": "07467132", "COD_PRE": 102002627545000.0, "SAL_PRE": "1000", "IMP_TOT_DEU": "900",
              "PRIORIDAD_CAST_COBEX": "1", "MAX_MOR_CLI": "200", "DIA_MOR": "200"}]
    assert d.agrupar_mibanco(filas)["7467132"]["detalle"][0]["operacion"] == "102002627545000"
