"""Importador del formato de datos complementarios (04/12/2026)."""
import io

import pandas as pd
import pytest

from app.services import datos_complementarios_import as imp
from app.services.search_complementario import COLUMNAS_COMPATIBLES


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
    assert res and res["Telefonos"]["TODO"]["telefonos"] >= res["Telefonos"]["RECIENTES_36"]["telefonos"]
    nombre, contenido = imp.descarga(res["Token"], "HCRUZ", "telefonos", "TODO", 36)
    assert nombre == "FONOS_SEARCH_TODO_202612.xlsx"
    carga = pd.read_excel(io.BytesIO(contenido), sheet_name="Carga", dtype=str)
    assert list(carga.columns) == ["IDCLIENTE", "TELEFONO", "ORIGEN", "TIPOCONTACTO", "PRIORIDAD"]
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
    assert p["Telefonos"]["TODO"]["telefonos"] > 0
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
