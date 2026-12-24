"""Correos · fase 1c (14/12/2026): correcciones de correos, lista negra con alcance y buscador."""
import io

import pandas as pd
import pytest

from app.services import correos_gestion as g
from app.services import correos_service as cs


class _Res:
    def __init__(self, filas=(), escalar=None, rowcount=1):
        self._f, self._e, self.rowcount = list(filas), escalar, rowcount

    def fetchall(self):
        return self._f

    def scalar(self):
        return self._e

    def first(self):
        return self._f[0] if self._f else None

    def mappings(self):
        return self

    def all(self):
        return self._f


class _Conn:
    """Esquema fase 1c presente; guarda cada sentencia con sus parámetros."""
    def __init__(self):
        self.llamadas = []

    def execute(self, sql, params=None):
        q = " ".join(str(sql).split())
        self.llamadas.append((q, params))
        if "COL_LENGTH" in q or "OBJECT_ID" in q:
            return _Res(escalar=1)
        if q.startswith("INSERT INTO correo.ListaNegra"):
            return _Res(escalar=15)
        if q.startswith("SELECT COUNT(*)"):
            return _Res(escalar=40)
        if q.startswith("SELECT SUM("):
            return _Res([(40, 9000)])
        return _Res()


def _excel(filas, cabecera=None):
    salida = io.BytesIO()
    pd.DataFrame(filas, columns=cabecera).to_excel(salida, index=False, header=cabecera is not None)
    return salida.getvalue()


def test_archivo_de_correcciones_con_y_sin_cabecera():
    sin = g.leer_archivo_correcciones(_excel([["Juan@GMIAL.com", "juan@gmail.com"], ["a@hotmal.com", "a@hotmail.com"],
                                              ["", ""], ["b@x.com", "b@x"]]), "c.xlsx")
    assert sin["pares"][0] == {"original": "juan@gmial.com", "corregido": "juan@gmail.com"}
    assert sin["resumen"]["pares"] == 3 and sin["resumen"]["con_error"] == 1          # b@x no es válido
    con = g.leer_archivo_correcciones(_excel([["a@hotmal.com", "a@hotmail.com"]], ["ORIGINAL", "CORREGIDO"]), "c.xlsx")
    assert con["resumen"]["pares"] == 1
    with pytest.raises(cs.CorreosInvalido):
        g.leer_archivo_correcciones(_excel([["solo texto", "nada"]], ["A", "B"]), "c.xlsx")


def test_guardar_correcciones_valida_cada_par():
    conn = _Conn()
    r = g.guardar_correcciones(conn, [{"original": "A@gmial.com", "corregido": "a@gmail.com"},
                                      {"original": "x@y.com", "corregido": "x@y.com"},
                                      {"original": "m@x", "corregido": "m@x"},
                                      {"original": "z@x.con", "corregido": "z@x"}], "40000000")
    assert r["guardadas"] == 1 and len(r["errores"]) == 3
    merge = [p for q, p in conn.llamadas if q.startswith("MERGE correo.Correccion")]
    assert merge == [{"o": "a@gmial.com", "c": "a@gmail.com", "t": "CORREGIR", "g": "MANUAL", "u": "40000000"}]


def test_lista_negra_manual_por_alcance():
    conn = _Conn()
    assert g.agregar_lista_negra(conn, "1234567", None, "cartera", None, 112, "Lo pidió el banco", "4") == 15
    p = next(p for q, p in conn.llamadas if q.startswith("INSERT INTO correo.ListaNegra"))
    assert p["d"] == "01234567" and p["a"] == "CARTERA" and p["c"] == 112 and p["en"] is None
    g.agregar_lista_negra(conn, None, "X@Y.com", "TODOS", 2, 112, None, "4")
    p = [p for q, p in conn.llamadas if q.startswith("INSERT INTO correo.ListaNegra")][-1]
    assert p["e"] == "x@y.com" and p["en"] is None and p["c"] is None                # general: sin banco ni cartera
    for args, msg in ((("1", None, "BANCO", None, None), "banco"), (("1", None, "CARTERA", 2, None), "cartera"),
                      ((None, None, "TODOS", None, None), "documento"), (("1", None, "OTRO", None, None), "alcance")):
        with pytest.raises(cs.CorreosInvalido, match=msg):
            g.agregar_lista_negra(conn, *args, None, "4")


def test_sin_fase1c_avisa_que_falta_el_script():
    class SinEsquema(_Conn):
        def execute(self, sql, params=None):
            return _Res(escalar=None) if "COL_LENGTH" in str(sql) else super().execute(sql, params)
    with pytest.raises(cs.CorreosInvalido, match="correos_fase1c"):
        cs.leer_lista_negra(SinEsquema(), 2, 112)


def test_lista_negra_de_la_cartera_incluye_general_banco_y_cartera():
    conn = _Conn()
    cs.leer_lista_negra(conn, 2, 112)
    q, p = next((q, p) for q, p in conn.llamadas if "FROM correo.ListaNegra" in q)
    assert "l.Alcance = 'TODOS'" in q and "l.IdCartera = :c" in q and "l.Activo = 1" in q and p == {"e": 2, "c": 112}


def test_buscar_por_documento_y_correo():
    conn = _Conn()
    r = g.buscar(conn, "a@X.com")
    assert r["tipo"] == "CORREO" and r["correos"][0]["email"] == "a@x.com"
    r = g.buscar(conn, "1234567")
    assert r["tipo"] == "DOCUMENTO" and r["clave"] == cs.clave("1234567") and r["correos"] == []
    with pytest.raises(cs.CorreosInvalido):
        g.buscar(conn, "a")


def test_pagina_de_lista_negra_solo_manuales_y_filtros():
    conn = _Conn()
    r = g.pagina_lista_negra(conn, q="1234567", alcance="cartera", pagina=2)
    assert r["total"] == 40 and r["manuales"] == 40 and r["por_archivo"] == 9000 and r["por_pagina"] == 25
    q, p = next((q, p) for q, p in conn.llamadas if "OFFSET" in q)
    assert "l.IdCarga IS NULL" in q and "= :a" in q and p["o"] == 25 and p["a"] == "CARTERA" and p["k"] == cs.clave("1234567")


def test_lista_negra_por_archivo_sin_banco_vale_para_todos():
    conn = _Conn()
    df = pd.DataFrame({"DNI": ["1234567", ""], "CORREO": ["a@x.com", "b@x.com"], "MOTIVO": ["Pedido banco", None]})
    salida = io.BytesIO()
    df.to_excel(salida, index=False)
    conn_ok = type("C", (_Conn,), {"execute": lambda self, sql, params=None: (
        _Res(escalar=3) if str(sql).strip().startswith("INSERT INTO correo.Carga") else
        _Res() if "HashArchivo = :h" in str(sql) else _Conn.execute(self, sql, params))})()
    r = cs.guardar(conn_ok, "LISTA_NEGRA", None, "bl.xlsx", salida.getvalue(), "4")
    ins = next(p for q, p in conn_ok.llamadas if q.startswith("INSERT INTO correo.ListaNegra"))
    assert r["filas_guardadas"] == 2 and all(f["Alcance"] == "TODOS" and f["IdEntidad"] is None for f in ins)
    assert ins[0]["Motivo"] == "Pedido banco" and ins[1]["Motivo"] is None and ins[1]["Documento"] is None


def test_acciones_valido_y_descartar():
    conn = _Conn()
    r = g.guardar_correcciones(conn, [{"original": "azarate@prolimpsac.com", "accion": "VALIDO"},
                                      {"original": "..@hotmail.com", "accion": "descartar"},
                                      {"original": "..@hotmail.com", "accion": "VALIDO"},
                                      {"original": "a@x.com", "accion": "CORREGIR", "corregido": "a@x.com"}], "4")
    assert r["guardadas"] == 2 and len(r["errores"]) == 2
    merge = [p for q, p in conn.llamadas if q.startswith("MERGE correo.Correccion")]
    assert merge[0]["t"] == "VALIDO" and merge[0]["c"] is None and merge[1]["t"] == "DESCARTAR"


def test_supresion_respeta_correos_marcados_validos():
    conn = _Conn()
    cs.leer_supresion(conn, 2, True)
    q = next(q for q, p in conn.llamadas if "FROM correo.Devolucion" in q)
    assert "v.Tipo = 'VALIDO'" in q and "d.FechaHora" in q and "d.Categoria = 'INVALIDO'" in q


def test_acciones_masivas_respetan_lo_marcado():
    inv = [["a@gmial.com", "a@gmail.com"], ["..@x.com", ""], ["ok@x.com", ""]]
    marcados = [{"original": "OK@x.com", "accion": "VALIDO"}]
    def resumen(accion):
        return {p["original"].lower(): p["accion"] for p in g.pares_masivos(inv, accion, marcados)}
    assert resumen("DESCARTAR") == {"ok@x.com": "VALIDO", "a@gmial.com": "DESCARTAR", "..@x.com": "DESCARTAR"}
    assert resumen("SUGERENCIAS") == {"ok@x.com": "VALIDO", "a@gmial.com": "CORREGIR"}
    assert resumen("sugerencias_y_descartar") == {"ok@x.com": "VALIDO", "a@gmial.com": "CORREGIR", "..@x.com": "DESCARTAR"}
    with pytest.raises(cs.CorreosInvalido):
        g.pares_masivos(inv, "OTRA", [])


def test_guardar_muchas_va_por_lotes_y_se_deshace():
    conn = _Conn()
    pares = [{"original": f"c{i}@x.com", "accion": "DESCARTAR"} for i in range(700)] + [{"original": "C1@x.com", "accion": "DESCARTAR"}]
    assert g.guardar_correcciones(conn, pares, "4", "MASIVO")["guardadas"] == 700
    lotes = [(q, p) for q, p in conn.llamadas if q.startswith("MERGE correo.Correccion")]
    assert len(lotes) == 3 and max(len(p) for _, p in lotes) < 2000 and lotes[0][1]["g"] == "MASIVO"
    assert g.deshacer_masivo(conn, [f"c{i}@x.com" for i in range(1500)]) == 2                # 2 lotes (rowcount 1 cada uno)
    assert "Origen = 'MASIVO'" in conn.llamadas[-1][0]


def test_omitir_invalidos_deja_fuera_los_mal_escritos():
    df = pd.DataFrame({"NRO_DOC": ["1"], "COD_PRE": [1.0], "NOM_CLI": ["A"], "IMP_TOT_DEU": [100], "SAL_PRE": [90]})
    otras = pd.DataFrame([("1", "pepe@gmail.comp", "S"), ("1", "bueno@x.com", "S")], columns=["CLAVE", "EMAIL", "FUENTE"])
    def armar(**op):
        return cs.armar(cs.cuentas_mibanco(df), {}, otras, {}, (set(), set()), cs.Opciones.desde_dict(op))
    assert len(armar()["base"]) == 2
    r = armar(omitir_invalidos=True)
    assert list(r["base"].EMAIL) == ["bueno@x.com"] and r["quitados"].MOTIVO[0].startswith("MAL ESCRITO")
