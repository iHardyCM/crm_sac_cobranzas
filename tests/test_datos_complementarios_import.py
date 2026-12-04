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
    tabla, avisos, detalle = imp.preparar([("a_202612.xlsx", _xlsx([_fila("11111111", "C")])),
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


def test_importar_sin_codmes_falla():
    with pytest.raises(ValueError):
        imp.importar([("sin_periodo.xlsx", _xlsx([_fila("11111111")]))], None, "HCRUZ", engine=_Engine())
