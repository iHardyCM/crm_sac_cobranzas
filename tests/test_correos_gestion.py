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
    assert merge == [{"o": "a@gmial.com", "c": "a@gmail.com", "g": "MANUAL", "u": "40000000"}]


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
