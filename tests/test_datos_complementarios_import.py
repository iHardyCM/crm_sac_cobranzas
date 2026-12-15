"""Importador del formato de datos complementarios (04/12/2026)."""
import io

import pandas as pd
import pytest

from app.services import datos_complementarios_import as imp
from app.services.search_complementario import COLUMNAS_COMPATIBLES


@pytest.fixture(autouse=True)
def _sin_siscob(monkeypatch):
    """Las descargas de teléfonos consultan SISCOB para no repetir lo ya cargado; aquí, nada cargado."""
    monkeypatch.setattr(imp, "_pares_en_siscob", lambda dnis: set())


def _xlsx(filas, columnas=None):
    df = pd.DataFrame(filas, columns=columnas or COLUMNAS_COMPATIBLES[:len(filas[0])])
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    return buf.getvalue()


def _fila(doc, estado="A", cobro="202607", dep="PIURA"):
    base = {c: None for c in COLUMNAS_COMPATIBLES}
    base.update(DOCUMENTO=doc, anio_mes_cobro=cobro, ruc_estado=estado, cantidad_empresas="2", departamento=dep)
    return [base[c] for c in COLUMNAS_COMPATIBLES]


def test_codmes_de_nombre():
    assert imp.codmes_de_nombre("ibk_202612primero_exc.xlsx") == 202612
    assert imp.codmes_de_nombre("0412_FONOS_BI__SEARCH_IBK_DIC_26.xlsx") is None
    assert imp.codmes_de_nombre("x_202613_202611.xlsx") == 202611


def test_lee_y_normaliza():
    df, avisos = imp.leer_archivo(_xlsx([_fila(1234567, estado=" A"), _fila("44556677", cobro=202501.0)]), "a.xlsx")
    assert df["DOCUMENTO"].tolist() == ["01234567", "44556677"]
    assert df["ruc_estado"].tolist() == ["A", "A"]
    assert df["anio_mes_cobro"].tolist() == ["202607", "202501"]
    assert avisos == []


def test_alias_centro_laboral_y_columnas_faltantes():
    cols = ["DOCUMENTO", "anio_mes_cobro", "centro_laboral", "ruc_estado", "departamento"]
    df, avisos = imp.leer_archivo(_xlsx([["12345678", "202607", "EMPRESA SAC", "C", "LIMA"]], cols), "ind.xlsx")
    assert df.loc[0, "ruc_empresa"] == "EMPRESA SAC"
    assert any("sin columnas" in a for a in avisos)


def test_rechaza_otro_formato():
    with pytest.raises(ValueError):
        imp.leer_archivo(_xlsx([["1", "2"]], ["DNI_X", "TELEFONO"]), "fonos.xlsx")


def test_varios_archivos_queda_la_ultima_fila():
    tabla, avisos, detalle, _ = imp.preparar([("a_202612.xlsx", _xlsx([_fila("11111111", "C")])),
                                           ("b_202612.xlsx", _xlsx([_fila("11111111", "A"), _fila("22222222")]))])
    assert len(tabla) == 2
    assert tabla.set_index("DOCUMENTO").loc["11111111", "ruc_estado"] == "A"
    assert [d["Filas"] for d in detalle] == [1, 2]
    assert any("repetidos" in a for a in avisos)


class _Res:
    def __init__(self, n, filas=()): self.rowcount = n; self._filas = list(filas)
    def mappings(self): return self
    def all(self): return self._filas


class _Conn:
    def __init__(self, log): self.log = log

    def execute(self, sql, params=None):
        self.log.append((str(sql), params))
        if "BaseTrabajoCliente" in str(sql):
            return _Res(-1, [{"IdCartera": 126, "ClientesCartera": 3916, "EnLaCarga": 1},
                             {"IdCartera": 133, "ClientesCartera": 25192, "EnLaCarga": 1}])
        return _Res(len(params) if isinstance(params, list) else 1)


class _Engine:
    def __init__(self): self.log = []

    def begin(self):
        log = self.log

        class Ctx:
            def __enter__(self): return _Conn(log)
            def __exit__(self, *a): return False
        return Ctx()


def test_carteras_texto():
    assert imp._carteras_texto("133, 126;128") == "126,128,133"
    assert imp._carteras_texto([128, "126"]) == "126,128"
    assert imp._carteras_texto(None) is None


def test_importar_sin_cartera_reemplaza_por_dni_del_periodo_y_cruza_carteras():
    eng = _Engine()
    r = imp.importar([("cmp_202612primero_exc.xlsx", _xlsx([_fila("11111111"), _fila("22222222")]))],
                     None, "HCRUZ", "126,128,133", engine=eng)
    assert r["Codmes"] == 202612 and r["Dni"] == 2 and r["Carteras"] == "126,128,133"
    assert [f["IdCartera"] for f in r["CrucePorCartera"]] == [126, 133]
    borrar = next(s for s, _ in eng.log if s.lstrip().startswith("DELETE"))
    assert "IdCartera" not in borrar
    sqls = [s for s, _ in eng.log]
    assert sqls[0].startswith("CREATE TABLE #imp") and "COLLATE DATABASE_DEFAULT" in sqls[0]
    assert any("DELETE d FROM score.DatoComplementarioImportado" in s for s in sqls)
    filas = next(p for s, p in eng.log if s.startswith("INSERT INTO #imp"))
    assert {f["DOCUMENTO"] for f in filas} == {"11111111", "22222222"}
    assert all(f["fecha_nac"] is None for f in filas)


def test_importar_sin_codmes_usa_el_mes_en_curso():
    r = imp.importar([("sin_periodo.xlsx", _xlsx([_fila("11111111")]))], None, "HCRUZ", engine=_Engine())
    assert r["Codmes"] == imp.periodo_actual()
    assert r["Resultados"] is None          # salida del exe: no hay teléfonos que descargar


def test_importar_periodo_invalido_falla():
    with pytest.raises(ValueError):
        imp.importar([("a.xlsx", _xlsx([_fila("11111111")]))], 202613, "HCRUZ", engine=_Engine())


# ---------------------------------------------------------------- archivo crudo de Search (04/12/2026)
from test_search_complementario import _search  # noqa: E402  (Search inventado, sin datos reales)


def test_search_crudo_se_reconoce_y_se_convierte(tmp_path, monkeypatch):
    contenido = _search()
    assert imp.es_search_crudo(contenido, "Busqueda_123.xlsx")
    assert not imp.es_search_crudo(_xlsx([_fila("11111111")]), "ibk_202612primero_exc.xlsx")
    tabla, avisos, detalle, lectura = imp.preparar([("Busqueda_123.xlsx", contenido)])
    assert lectura is not None and detalle[0]["Formato"] == "SEARCH"
    assert set(tabla["DOCUMENTO"]) >= {"11111111", "02222222"}
    assert list(tabla.columns[:27]) == COLUMNAS_COMPATIBLES


def test_importar_search_crudo_deja_descargas(tmp_path, monkeypatch):
    monkeypatch.setattr(imp, "CARPETA_RESULTADOS", tmp_path)
    r = imp.importar([("Busqueda_123.xlsx", _search())], 202612, "HCRUZ", "126,133", engine=_Engine())
    res = r["Resultados"]
    t = res["Telefonos"]
    assert set(t) == {"RECIENTES_24", "RECIENTES_36", "ANTIGUOS_36"}
    assert t["RECIENTES_36"]["telefonos"] >= t["RECIENTES_24"]["telefonos"]
    nombre, contenido = imp.descarga(res["Token"], "HCRUZ", "telefonos", "RECIENTES", 36)
    assert nombre == "FONOS_SEARCH_36M_202612_Busqueda_123.xlsx"
    libro = pd.read_excel(io.BytesIO(contenido), sheet_name=None, dtype=str)
    assert list(libro) == ["Hoja1"]                               # una sola hoja "Hoja1": SISCOB no toma otra
    assert list(libro["Hoja1"].columns) == ["IDCLIENTE", "TELEFONO", "ORIGEN", "TIPOCONTACTO", "PRIORIDAD"]
    # Lo que ya está en SISCOB (asignación o bases internas) no se repite: va a descartes como YA_CARGADO
    primero = libro["Hoja1"].iloc[0]
    monkeypatch.setattr(imp, "_pares_en_siscob", lambda dnis: {(primero["IDCLIENTE"], primero["TELEFONO"])})
    _, sin_repetir = imp.descarga(res["Token"], "HCRUZ", "telefonos", "RECIENTES", 36)
    otra = pd.read_excel(io.BytesIO(sin_repetir), sheet_name="Hoja1", dtype=str)
    assert len(otra) == len(libro["Hoja1"]) - 1
    assert not ((otra["IDCLIENTE"] == primero["IDCLIENTE"]) & (otra["TELEFONO"] == primero["TELEFONO"])).any()
    monkeypatch.setattr(imp, "_pares_en_siscob", lambda dnis: set())
    nombre, _ = imp.descarga(res["Token"], "HCRUZ", "telefonos", "ANTIGUOS", 36)
    assert nombre == "FONOS_SEARCH_MAS_36M_202612_Busqueda_123.xlsx"
    nombre, contenido = imp.descarga(res["Token"], "HCRUZ", "descartes")
    assert nombre == "FONOS_SEARCH_DESCARTES_202612_Busqueda_123.xlsx"
    assert list(pd.read_excel(io.BytesIO(contenido), sheet_name=None)) == ["Descartes"]
    nombre, _ = imp.descarga(res["Token"], "HCRUZ", "resumen")
    assert nombre == "DATOS_COMPLEMENTARIOS_202612.xlsx"
    with pytest.raises(FileNotFoundError):        # otro usuario no ve la carga
        imp.descarga(res["Token"], "OTRO", "resumen")
    imp.descarga(res["Token"], "OTRO", "resumen", es_admin=True)
    with pytest.raises(FileNotFoundError):
        imp.descarga("../../etc", "HCRUZ", "resumen")


def test_aplicar_al_generador_en_segundo_plano_y_en_cola(monkeypatch):
    import threading as th
    from app.services import generador_bases_service as gen
    liberar = th.Event()
    llamadas = []

    def proc(sql, *params):
        llamadas.append(sql)
        liberar.wait(2)
        return []

    monkeypatch.setattr(gen, "_ejecutar_procedimiento", proc)
    assert imp.aplicar_al_generador() == "INICIADA"
    assert imp.aplicar_al_generador() == "EN_COLA"       # llegó otra carga mientras corría
    liberar.set()
    for _ in range(100):
        if not imp.estado_aplicacion()["en_curso"]:
            break
        th.Event().wait(0.05)
    assert llamadas == ["EXEC score.sp_DespuesDeArmar", "EXEC score.sp_DespuesDeArmar"]
    assert imp.estado_aplicacion()["error"] is None


def test_zip_dni_para_search_parte_en_20_mil():
    import zipfile
    dnis = [f"{n:08d}" for n in range(45000)]
    nombre, contenido = imp.zip_dni_para_search(dnis, [133, 126, 128])
    assert nombre.startswith("DNI_SEARCH_126-128-133_")
    z = zipfile.ZipFile(io.BytesIO(contenido))
    assert z.namelist() == [f"DNI_SEARCH_126-128-133_parte{n}de3.txt" for n in (1, 2, 3)]
    primero = z.read(z.namelist()[0]).decode()
    assert primero.startswith("00000000\r\n") and primero.count("\r\n") == 20000
    with pytest.raises(ValueError):
        imp.zip_dni_para_search([], [133])


# ---------------------------------------------------------------- previa y confirmación
class _ConnPrevia:
    def __init__(self, log): self.log = log

    def execute(self, sql, params=None):
        self.log.append(str(sql))
        texto_sql = str(sql)

        class R:
            rowcount = 1
            def __init__(s, filas=(), escalar=None): s.filas, s.escalar = list(filas), escalar
            def mappings(s): return s
            def all(s): return s.filas
            def scalar(s): return s.escalar
            def fetchall(s): return s.filas
        if "HAVING COUNT(i.DNI) > 0" in texto_sql:
            return R([{"IdCartera": 126, "ClientesCartera": 3916, "EnLaCarga": 2, "NuevosConDato": 1}])
        if "score.ZonaRestringida" in texto_sql:
            return R([("DEPARTAMENTO", "PIURA")])
        if texto_sql.strip().startswith("SELECT COUNT(*)"):
            return R(escalar=1)
        if "BaseTrabajoCliente" in texto_sql:
            return R([{"IdCartera": 126, "ClientesCartera": 3916, "EnLaCarga": 2}])
        return R()


class _EnginePrevia:
    def __init__(self): self.log = []

    def connect(self):
        log = self.log

        class Ctx:
            def __enter__(s): return _ConnPrevia(log)
            def __exit__(s, *a): return False
        return Ctx()

    begin = connect


def test_previa_no_guarda_y_confirmar_guarda_una_vez(tmp_path, monkeypatch):
    monkeypatch.setattr(imp, "CARPETA_RESULTADOS", tmp_path)
    eng = _EnginePrevia()
    p = imp.previa([("Busqueda_1.xlsx", _search())], "HCRUZ", None, engine=eng)
    assert p["Codmes"] == imp.periodo_actual()
    assert not any("INSERT INTO score.DatoComplementarioImportado" in s for s in eng.log)   # nada guardado
    assert p["CrucePorCartera"][0]["NuevosConDato"] == 1
    assert p["YaTenianDato"] == 1 and p["SeReemplazanEnElPeriodo"] == 1
    assert p["Calidad"]["Dni"] >= 2 and p["Calidad"]["EnZonaRestringida"] >= 1     # el DNI de PIURA
    assert p["Telefonos"]["RECIENTES_36"]["telefonos"] > 0
    assert imp.tokens_telefonos("HCRUZ") == {}                                    # sin guardar no va al historial
    r = imp.confirmar(p["Token"], "HCRUZ", 202612, "126,133", engine=eng)
    assert r["Codmes"] == 202612 and r["Carteras"] == "126,133"
    assert any("INSERT INTO score.DatoComplementarioImportado" in s for s in eng.log)
    with pytest.raises(ValueError):
        imp.confirmar(p["Token"], "HCRUZ", engine=eng)                               # solo una vez
    with pytest.raises(FileNotFoundError):
        imp.confirmar(p["Token"], "OTRO", engine=eng)


def test_calidad_situacion_y_vacios():
    tabla = pd.DataFrame([dict.fromkeys(COLUMNAS_COMPATIBLES) for _ in range(4)])
    tabla["DOCUMENTO"] = ["1", "2", "3", "4"]
    tabla["ruc_estado"] = ["A", "A", "C", None]
    tabla["anio_mes_cobro"] = ["202607", "202501", "202607", None]
    tabla["departamento"] = ["Piura", None, "LIMA", None]
    c = imp.calidad(tabla, [("DEPARTAMENTO", "PIURA")])
    assert c["ConDepartamento"] == 2 and c["EnZonaRestringida"] == 1
    assert c["SituacionLaboral"] == {"DEPENDIENTE": 1, "DEPENDIENTE SIN APORTE RECIENTE": 1,
                                     "CESADO": 1, "INDEPENDIENTE": 1}


def test_grupo_cartera():
    assert imp.grupo_cartera("COMPARTAMOS VIGENTE IND", "COMPARTAMOS") == "COMPARTAMOS VIGENTE"
    assert imp.grupo_cartera("COMPARTAMOS GRUPAL VIGENTE", "COMPARTAMOS") == "COMPARTAMOS VIGENTE"
    assert imp.grupo_cartera("COMPARTAMOS GRUPAL CASTIGO", "COMPARTAMOS") == "COMPARTAMOS CASTIGO"
    assert imp.grupo_cartera("SIP (FINANCIERA OH)", None) == "SIP"
    assert imp.grupo_cartera("INTERBANK", "INTERBANK") == "INTERBANK"


def test_cargas_guardadas_conservan_telefonos_para_el_historial(tmp_path, monkeypatch):
    """Hardy (05/12/2026): los teléfonos se descargan también después, desde "Datos ya cargados"."""
    import os
    monkeypatch.setattr(imp, "CARPETA_RESULTADOS", tmp_path)
    eng = _EnginePrevia()
    guardada = imp.previa([("Busqueda_1.xlsx", _search())], "HCRUZ", 202612, engine=eng)["Token"]
    imp.confirmar(guardada, "HCRUZ", 202612, "133", engine=eng)
    sin_guardar = imp.previa([("Busqueda_2.xlsx", _search())], "HCRUZ", 202612, engine=eng)["Token"]
    assert not (tmp_path / guardada / "tabla.pkl").exists()                       # ya no hace falta
    # El historial ubica la carga por período y el nombre de archivo que quedó en la tabla
    assert imp.tokens_telefonos("HCRUZ") == {(202612, "Busqueda_1.xlsx"): guardada}
    assert imp.tokens_telefonos("OTRO") == {}
    assert imp.tokens_telefonos("OTRO", es_admin=True) == {(202612, "Busqueda_1.xlsx"): guardada}
    # Pasadas 24 horas, solo se borra la previa que no se guardó
    viejo = 1_000_000_000
    for token in (guardada, sin_guardar):
        os.utime(tmp_path / token, (viejo, viejo))
    imp._limpiar_resultados(ahora=viejo + 25 * 3600)
    assert (tmp_path / guardada).exists() and not (tmp_path / sin_guardar).exists()
    imp.descarga(guardada, "HCRUZ", "telefonos", "RECIENTES", 24)


def test_carga_guardada_antes_del_cambio_se_ubica_por_sus_archivos(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(imp, "CARPETA_RESULTADOS", tmp_path)
    carpeta = tmp_path / ("a" * 24)
    carpeta.mkdir()
    (carpeta / "telefonos.pkl").write_bytes(b"x")
    (carpeta / "meta.json").write_text(json.dumps({
        "usuario": "HCRUZ", "codmes": 202612, "archivos": ["Busqueda_1.xlsx", "Busqueda_2.xlsx"],
        "confirmado": "2026-12-05T18:28:00-05:00"}), encoding="utf-8")
    assert imp.tokens_telefonos("HCRUZ") == {(202612, "Busqueda_1.xlsx + Busqueda_2.xlsx"): "a" * 24}


# ---------------------------------------------------------------- SBS DETALLE (Hardy, 09/12/2026)
class _LecturaSbs:
    def __init__(self, df): self.df = df
    def tabla(self, nombre): return self.df if nombre == "sbs_detalle" else pd.DataFrame()


class _ResSbs:
    def __init__(self, escalar=None, n=1): self._e = escalar; self.rowcount = n
    def scalar(self): return self._e


class _EngineSbs:
    def __init__(self, instalada): self.log = []; self.instalada = instalada

    def begin(self):
        motor = self

        class Conn:
            def execute(self, sql, params=None):
                motor.log.append((str(sql), params))
                if "OBJECT_ID" in str(sql):
                    return _ResSbs(1 if motor.instalada else 0)
                return _ResSbs(n=len(params) if isinstance(params, list) else 2)

        class Ctx:
            def __enter__(s): return Conn()
            def __exit__(s, *a): return False
        return Ctx()


def _df_sbs():
    return pd.DataFrame([
        {"dni": "1234567", "periodo": "202610", "entidad": "BANCO X", "tipo_credito": "CONSUMO", "condicion": "0",
         "monto": 1500.5, "dias_atraso": 0.0},
        {"dni": None, "periodo": "202610", "entidad": "SIN DNI", "tipo_credito": None, "condicion": None,
         "monto": None, "dias_atraso": None},
    ])


def test_detalle_sbs_completa_el_documento_y_descarta_sin_dni():
    d = imp.detalle_sbs(_LecturaSbs(_df_sbs()))
    assert list(d["DOCUMENTO"]) == ["01234567"]
    assert list(d.columns) == ["DOCUMENTO", *imp.COLUMNAS_SBS]
    assert imp.detalle_sbs(None).empty


def test_insertar_sbs_sin_tabla_avisa_y_no_escribe():
    eng = _EngineSbs(instalada=False)
    filas, aviso = imp._insertar_sbs(imp.detalle_sbs(_LecturaSbs(_df_sbs())), 202612, eng)
    assert filas is None and "fase25" in aviso
    assert not any("INSERT INTO score.DatoComplementarioSbsDetalle" in s for s, _ in eng.log)


def test_insertar_sbs_reemplaza_por_dni_del_periodo():
    eng = _EngineSbs(instalada=True)
    filas, aviso = imp._insertar_sbs(imp.detalle_sbs(_LecturaSbs(_df_sbs())), 202612, eng)
    assert aviso is None and filas == 2
    sqls = [s for s, _ in eng.log]
    assert any(s.startswith("DELETE s FROM score.DatoComplementarioSbsDetalle") for s in sqls)
    registros = next(p for s, p in eng.log if s.startswith("INSERT INTO #sbs"))
    assert registros[0]["DOCUMENTO"] == "01234567" and registros[0]["dias_atraso"] == "0" and registros[0]["monto"] == "1500.50"


def test_registros_sbs_todo_texto_para_fast_executemany():
    df = pd.DataFrame([
        {"DOCUMENTO": "00000947", "periodo": "202609", "entidad": "BANCO X", "tipo_credito": None, "condicion": "DEF",
         "monto": None, "dias_atraso": None},
        {"DOCUMENTO": "00004009", "periodo": "202609", "entidad": "BANCO Y", "tipo_credito": "CONSUMO", "condicion": "NOR",
         "monto": 1388.349999, "dias_atraso": 41.0},
    ])
    r = imp._registros_sbs(df)
    assert r[0]["monto"] is None and r[0]["dias_atraso"] is None and r[0]["tipo_credito"] is None
    assert r[1]["monto"] == "1388.35" and r[1]["dias_atraso"] == "41"
    assert all(isinstance(v, str) for v in r[1].values())


def test_reprocesar_sbs_guardadas_en_orden_de_confirmacion(tmp_path, monkeypatch):
    import json as _json
    monkeypatch.setattr(imp, "CARPETA_RESULTADOS", tmp_path)
    for nombre, confirmado in (("b", "2026-12-09T19:15:00-05:00"), ("a", "2026-12-09T18:56:00-05:00"), ("c", None)):
        carpeta = tmp_path / nombre
        carpeta.mkdir()
        (carpeta / "meta.json").write_text(_json.dumps({"codmes": 202612, "confirmado": confirmado, "archivos": ["x"]}))
        imp.detalle_sbs(_LecturaSbs(_df_sbs())).to_pickle(carpeta / "sbs_detalle.pkl")
    r = imp.reprocesar_sbs_guardadas(_EngineSbs(instalada=True))
    assert [x["Carga"] for x in r] == ["a", "b"]                       # la sin confirmar no entra
    assert all(x["Filas"] == 2 and x["Aviso"] is None for x in r)


def test_insertar_sbs_vacio_no_toca_la_base():
    eng = _EngineSbs(instalada=True)
    assert imp._insertar_sbs(pd.DataFrame(), 202612, eng) == (0, None) and eng.log == []


# ---------------------------------------------------------------- correos de Search (14/12/2026)
def test_confirmar_pasa_los_correos_de_search_a_la_base_de_correos(tmp_path, monkeypatch):
    """Hardy: los correos de Search deben llegar solos a la pantalla Correos, sin subirlos uno a uno."""
    monkeypatch.setattr(imp, "CARPETA_RESULTADOS", tmp_path)
    llamadas = []
    monkeypatch.setattr(imp, "guardar_correos_search",
                        lambda correos, archivos, usuario, engine: llamadas.append((correos, archivos, usuario)) or (2, None))
    eng = _EnginePrevia()
    token = imp.previa([("Busqueda_1.xlsx", _search())], "HCRUZ", 202612, engine=eng)["Token"]
    r = imp.confirmar(token, "HCRUZ", 202612, "133", engine=eng)
    assert r["Correos"] == 2
    correos, archivos, usuario = llamadas[0]
    assert sorted(correos.Email) == ["a@b.com", "c@d.com"] and archivos == ["Busqueda_1.xlsx"] and usuario == "HCRUZ"


def test_sin_esquema_de_correos_la_carga_de_search_sigue():
    correos = pd.DataFrame({"Documento": ["11111111"], "Email": ["a@b.com"]})
    n, aviso = imp.guardar_correos_search(correos, ["B.xlsx"], "HCRUZ", _EnginePrevia())
    assert n == 0 and "correos_fase1" in aviso
