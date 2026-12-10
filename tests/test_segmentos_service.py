import pandas as pd
import pytest

from app.services.segmentos_service import (
    CargaInvalida, ColumnaSegmento, DefinicionCarga, clave_codigo_banco, clave_dni, formatear, preparar,
)


def _def(**extra):
    base = dict(entidad="MIBANCO", segmento="Prueba", columna_clave="CO_CLIENTE", tipo_clave="CODIGO_BANCO",
                columna_periodo="PERIODO", filtros={"FUNCIONARIO": ["BIZNESCOB"]},
                columnas=[ColumnaSegmento("SEG", "SEG_X", "Segmento", "SGX", "Prueba")])
    base.update(extra)
    return DefinicionCarga(**base)


def test_clave_y_formato():
    assert clave_codigo_banco("10342994.0") == "10342994" and clave_codigo_banco("abc") is None
    assert formatear("0.97", "PORCENTAJE") == "97%" and formatear("97%", "PORCENTAJE") == "97%"
    assert formatear("0.925", "PORCENTAJE") == "92.5%" and formatear("  T.A ", "TEXTO") == "T.A"


def test_preparar_filtra_y_detecta_conflictos():
    df = pd.DataFrame({"PERIODO": ["202611"] * 4, "CO_CLIENTE": ["1.0", "1", "2", "3"],
                       "FUNCIONARIO": ["BIZNESCOB", "BIZNESCOB", "IBR", "BIZNESCOB"], "SEG": ["G1", "G2", "G1", "T.A"]})
    p = preparar(df, _def())
    assert p["filas_filtradas"] == 3 and set(p["valores"]) == {"1", "3"}
    assert p["conflictos"] == [{"clave": "1", "campo": "SEG_X", "valores": ["G1", "G2"]}]


def test_mismo_valor_repetido_no_es_conflicto_y_periodo_unico():
    df = pd.DataFrame({"PERIODO": ["202611", "202611"], "CO_CLIENTE": ["5", "5"], "FUNCIONARIO": ["BIZNESCOB"] * 2,
                       "SEG": ["G1", "G1"]})
    assert preparar(df, _def())["conflictos"] == []
    df.loc[1, "PERIODO"] = "202610"
    with pytest.raises(CargaInvalida):
        preparar(df, _def())


def test_definicion_desde_dict_valida_lo_que_manda_la_pantalla():
    from app.services.segmentos_service import definicion_desde_dict
    base = {"entidad": "mibanco", "segmento": "Prueba", "columna_clave": "CO_CLIENTE", "tipo_clave": "CODIGO_BANCO",
            "periodo": "202611", "id_cartera": "112",
            "filtros": [{"columna": "FUNCIONARIO", "valores": ["BIZNESCOB"]}, {"columna": "X", "valores": []}],
            "columnas": [{"columna": "SEG", "campo": "seg_x", "abreviatura": "sgx", "formato": "texto"}]}
    d = definicion_desde_dict(base)
    assert d.entidad == "MIBANCO" and d.columnas[0].campo == "SEG_X" and d.columnas[0].abreviatura == "SGX"
    assert d.filtros == {"FUNCIONARIO": ["BIZNESCOB"]} and d.periodo == "202611" and d.id_cartera == 112
    for malo in ({"campo": "1ABC"}, {"abreviatura": "MUY_LARGA_ABREV"}):
        datos = dict(base, columnas=[dict(base["columnas"][0], **malo)])
        with pytest.raises(CargaInvalida):
            definicion_desde_dict(datos)
    with pytest.raises(CargaInvalida):
        definicion_desde_dict(dict(base, periodo="2026-11"))


def test_analizar_archivo_y_codigo_sugerido():
    import io
    from app.services.segmentos_service import analizar_archivo, codigo_sugerido
    assert codigo_sugerido("Gestion Prio") == "GESTION_PRIO" and codigo_sugerido("% META") == "META"
    buf = io.BytesIO()
    pd.DataFrame({"CO_CLIENTE": [1, 2, 3], "SEG": ["G1", "G1", "T.A"]}).to_excel(buf, index=False, sheet_name="DATA")
    r = analizar_archivo(buf.getvalue(), "x.xlsx")
    assert r["hojas"] == ["DATA"] and r["filas"] == 3
    seg = next(c for c in r["columnas"] if c["nombre"] == "SEG")
    assert seg["distintos"] == 2 and seg["valores"][0] == {"valor": "G1", "filas": 2}


def test_periodo_desde_fecha_y_vacios_nan():
    from app.services.segmentos_service import periodo_aaaamm, _texto
    assert periodo_aaaamm("2026-11-15 00:00:00") == "202611" and periodo_aaaamm("202611.0") == "202611"
    assert periodo_aaaamm("15/11/2026") == "202611" and periodo_aaaamm("2026/11") == "202611"
    assert periodo_aaaamm("noviembre") is None and _texto("nan") is None and _texto(" NaN ") is None
    df = pd.DataFrame({"PERIODO": ["2026-11-15 00:00:00", "2026-11-01"], "CO_CLIENTE": ["1", "2"],
                       "FUNCIONARIO": ["BIZNESCOB"] * 2, "SEG": ["G1", "nan"]})
    p = preparar(df, _def())
    assert p["periodo"] == "202611" and p["valores"]["2"]["SEG_X"] is None


def test_clave_dni_recupera_cero_de_excel():
    assert clave_dni(1234567) == "01234567"
    assert clave_dni("1234567.0") == "01234567"
    assert clave_dni(" 45678901 ") == "45678901"
    assert clave_dni("001234567") == "001234567"     # CE de 9 dígitos: no se recorta
    assert clave_dni("ce12345") == "CE12345"
    assert clave_dni("nan") is None


def test_segmento_por_cartera_obligatorio_desde_pantalla():
    """10/12/2026: cada segmento es de una cartera (castigo individual 124 ≠ castigo grupal 144)."""
    from app.services.segmentos_service import definicion_desde_dict
    base = {"entidad": "COMPARTAMOS", "segmento": "Cluster castigo", "columna_clave": "dni", "tipo_clave": "DNI",
            "periodo": "202612", "columnas": [{"columna": "Cluster_ML", "campo": "CLUSTER_ML", "abreviatura": "CLUML"}]}
    for sin_cartera in ({}, {"id_cartera": ""}, {"id_cartera": None}, {"id_cartera": "abc"}):
        with pytest.raises(CargaInvalida):
            definicion_desde_dict(dict(base, **sin_cartera))
    assert definicion_desde_dict(dict(base, id_cartera=144)).id_cartera == 144


class _Res:
    def __init__(self, filas):
        self.filas = filas

    def first(self):
        return self.filas[0] if self.filas else None

    def fetchall(self):
        return self.filas

    def scalar(self):
        return self.filas[0][0] if self.filas else None

    def __iter__(self):
        return iter(self.filas)


class _Conn:
    """Entidad COMPARTAMOS con sus carteras; el score de 124 y 144 tiene al mismo DNI.
    CLUSTER_ML ya existe en el catálogo, llenado por el corte de Analytics en las carteras de `analytics`."""
    def __init__(self, analytics=(132,)):
        self.sql = []
        self.analytics = set(analytics)

    def execute(self, consulta, params=None):
        q = str(consulta)
        self.sql.append((q, params or {}))
        if "FROM ControlCobranza.bl.Entidad WHERE" in q:
            return _Res([(9,)])
        if "FROM ControlCobranza.bl.EntidadCartera WHERE" in q:
            return _Res([(124,), (126,), (128,), (133,), (144,)])
        if "SELECT Origen, Fuente, TipoFiltro FROM score.Campo" in q:
            return _Res([("DATO", "score.BaseTrabajoDato ← corte de Analytics", "LISTA")] if params["c"] == "CLUSTER_ML" else [])
        if "SELECT Etiqueta, Abreviatura, Fuente FROM score.Campo" in q:
            return _Res([("Cluster ML (Biznescob)", "CML", "score.BaseTrabajoDato ← corte")] if params["c"] == "CLUSTER_ML" else [])
        if "FROM score.CampoCartera" in q:
            pedidas = {v for k, v in params.items() if k.startswith("k")}
            return _Res([(c, "Financiera_OH_Cobranzas.dbo.TBL_SIP_PRIORIDAD_HISTORICO") for c in sorted(self.analytics & pedidas)])
        if "FROM score.TelefonoScore" in q:
            pedidas = set((params or {}).values())
            return _Res([f for f in [(124, "11111111"), (144, "11111111"), (144, "22222222")] if f[0] in pedidas])
        return _Res([])


def test_previsualizar_solo_la_cartera_elegida():
    from app.services.segmentos_service import previsualizar
    d = DefinicionCarga(entidad="COMPARTAMOS", segmento="Cluster castigo", columna_clave="dni", tipo_clave="DNI",
                        columnas=[ColumnaSegmento("Cluster_ML", "CLUSTER_ML", "Cluster ML", "CLUML", "Cluster")],
                        periodo="202612", id_cartera=124)
    df = pd.DataFrame({"dni": ["11111111", "22222222"], "Cluster_ML": ["Cluster 1 - Intensivo", "Cluster 4 - Digital"]})
    conn = _Conn()
    r = previsualizar(conn, d, df)
    assert r["carteras"] == [124] and r["por_cartera"] == {124: 1} and r["en_score"] == 1
    # el chequeo de otro segmento vigente se limita a la cartera de la carga
    chequeo = [p for q, p in conn.sql if "k.IdCartera IS NULL OR :cart IS NULL" in q]
    assert chequeo and chequeo[0]["cart"] == 124
    with pytest.raises(CargaInvalida):
        previsualizar(_Conn(), DefinicionCarga(**{**d.__dict__, "id_cartera": 112}), df)


def test_mismo_codigo_en_otra_cartera_se_reutiliza():
    """CLUSTER_ML sale del corte de Analytics en la 132; en la 124 puede llenarse desde el archivo (mismo filtro)."""
    from app.services.segmentos_service import previsualizar
    d = DefinicionCarga(entidad="COMPARTAMOS", segmento="Cluster castigo", columna_clave="dni", tipo_clave="DNI",
                        columnas=[ColumnaSegmento("Cluster_ML", "CLUSTER_ML", "Cluster ML", "CLUML", "Cluster")],
                        periodo="202612", id_cartera=124)
    df = pd.DataFrame({"dni": ["11111111"], "Cluster_ML": ["Cluster 1 - Intensivo"]})
    r = previsualizar(_Conn(analytics=(132,)), d, df)
    assert r["errores_catalogo"] == []
    assert r["campos_compartidos"] == [{"campo": "CLUSTER_ML", "etiqueta": "Cluster ML (Biznescob)", "abreviatura": "CML"}]
    # si en la misma cartera ya viene del corte, el cliente tendría dos valores: se bloquea
    r = previsualizar(_Conn(analytics=(124, 132)), d, df)
    assert len(r["errores_catalogo"]) == 1 and "cartera 124" in r["errores_catalogo"][0]
