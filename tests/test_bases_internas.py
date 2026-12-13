"""Teléfonos de bases internas por cartera (05/12/2026). Sin conexión real: motores simulados."""
import asyncio
import io
import json
import os
from unittest.mock import patch

import pandas as pd
import pytest
from fastapi import HTTPException

os.environ.setdefault("CRM_JWT_SECRET", "secreto-solo-para-tests-no-productivo-0123456789")

from app.services import bases_internas_service as bi  # noqa: E402

# Datos inventados
SALIDA_SP = [
    ("1234567", "987654321", "C 202611", "BI CONTROL", "P"),      # DNI sin cero: el SP devuelve lo enviado
    ("1234567", "912345678", "M 202301", "Prepago", "P"),         # dato de más de 36 meses
    ("44556677", "955555555", "C 202501", "BI PREPAGO", "P"),     # dentro de 24 meses (ref 202612)
    ("44556677", "944444444", "E 202402", "BI PREPAGO", "P"),     # entre 24 y 36 meses
    ("44556677", "955555555", "C 202409", "BI PREPAGO", "P"),     # repetido más antiguo: no se duplica
]


class _Cursor:
    def __init__(self, llamadas): self.llamadas = llamadas
    def execute(self, sql, params): self.llamadas.append((sql, params))
    def fetchall(self): return SALIDA_SP
    def close(self): pass


class _Crudo:
    def __init__(self, llamadas): self.llamadas = llamadas
    def cursor(self): return _Cursor(self.llamadas)
    def close(self): pass


class _MotorBI:
    def __init__(self): self.llamadas = []
    def raw_connection(self): return _Crudo(self.llamadas)


class _MotorCaido:
    def raw_connection(self): raise OSError("timeout")


class _Res:
    def __init__(self, filas): self.filas = filas
    def fetchall(self): return self.filas


class _MotorSiscob:
    """CLIENTE: dos DNI activos. telefonos: 987654321 ya está en SISCOB para 01234567 (guardado sin cero)."""
    def __init__(self): self.sql = []

    def _conn(self):
        motor = self

        class C:
            def execute(s, sql, params=None):
                texto = str(sql)
                motor.sql.append(texto)
                if "SISCOB.dbo.CLIENTE" in texto:
                    return _Res([("1234567",), ("44556677",)])
                if "siscob.dbo.telefonos" in texto:
                    return _Res([("1234567", 987654321)])
                return _Res([])
        return C()

    def connect(self):
        motor = self

        class Ctx:
            def __enter__(s): return motor._conn()
            def __exit__(s, *a): return False
        return Ctx()

    begin = connect


def test_clave_dni():
    assert bi.clave_dni("1234567") == "01234567"
    assert bi.clave_dni(' "44556677" ') == "44556677"
    assert bi.clave_dni("1234567.0") == "01234567"
    assert bi.clave_dni("20123456789") == "20123456789"


def test_exportar_por_antiguedad_y_sin_repetir_siscob():
    df = pd.DataFrame(SALIDA_SP, columns=bi.COLUMNAS_CARGA)
    ya = {("01234567", "987654321")}
    todo, r = bi.exportar(df, "TODO", 36, "202612", ya)
    assert r == {"telefonos": 3, "dni": 2, "ya_en_siscob": 1}
    assert "987654321" not in set(todo["TELEFONO"].astype(str))
    assert list(todo.columns) == bi.COLUMNAS_CARGA
    assert int(todo["TELEFONO"].astype(str).eq("955555555").sum()) == 1           # sin duplicar
    r24 = bi.exportar(df, "RECIENTES", 24, "202612", ya)[0]                        # desde 202501
    assert set(r24["TELEFONO"].astype(str)) == {"955555555"}
    r36 = bi.exportar(df, "RECIENTES", 36, "202612", ya)[0]                        # desde 202401
    assert set(r36["TELEFONO"].astype(str)) == {"955555555", "944444444"}
    viejos = bi.exportar(df, "ANTIGUOS", 36, "202612", ya)[0]
    assert set(viejos["TELEFONO"].astype(str)) == {"912345678"}


def test_buscar_cartera_y_descargar_una_hoja(tmp_path, monkeypatch):
    monkeypatch.setattr(bi, "CARPETA", tmp_path)
    motor_bi, motor_siscob = _MotorBI(), _MotorSiscob()
    r = bi.buscar_cartera(133, "HCRUZ", carteras=[133], engine_siscob=motor_siscob, engine_bi=motor_bi)
    assert r["DniBuscados"] == 2 and r["TelefonosBI"] == 5
    sql, params = motor_bi.llamadas[0]
    assert sql == "EXEC dbo.SP_BUSQUEDA_FONO_CRM @Docs = ?"
    assert params == [[("1234567",), ("44556677",)]]                               # parámetro de tabla
    assert r["Opciones"]["TODO"] == {"telefonos": 3, "dni": 2, "ya_en_siscob": 1}
    assert set(r["Opciones"]) == {"TODO", "RECIENTES_24", "RECIENTES_36", "ANTIGUOS_36"}
    nombre, contenido = bi.descarga(r["Token"], "HCRUZ", "TODO", 36)
    assert nombre.startswith("FONOS_BI_133_TODO_") and nombre.endswith(".xlsx")
    libro = pd.read_excel(io.BytesIO(contenido), sheet_name=None, dtype=str)
    assert list(libro) == ["Hoja1"]
    assert len(libro["Hoja1"]) == 3
    with pytest.raises(FileNotFoundError):
        bi.descarga(r["Token"], "OTRO", "TODO", 36)
    bi.descarga(r["Token"], "OTRO", "TODO", 36, es_admin=True)
    with pytest.raises(FileNotFoundError):
        bi.descarga("../../etc", "HCRUZ")
    meta = json.loads((tmp_path / r["Token"] / "meta.json").read_text(encoding="utf-8"))
    assert meta["carteras"] == [133]


def test_pc_apagada_da_mensaje_claro(monkeypatch):
    monkeypatch.setenv("BI_DB_SERVER", "192.168.9.227,1433")
    with pytest.raises(bi.BasesInternasNoDisponibles, match=r"192\.168\.9\.227,1433\)\. La 227 no responde"):
        bi.buscar_telefonos_bi(["44556677"], engine=_MotorCaido())


def test_mensaje_segun_la_causa():
    # 13/12: el mensaje dice el servidor configurado y la causa probable, no siempre "revisa que esté prendida".
    clave = bi.mensaje_conexion_fallida(Exception("[28000] Login failed for user 'crm_bi_lectura'"), "192.168.9.227,1433")
    assert "usuario o la clave" in clave
    local = bi.mensaje_conexion_fallida(Exception("[08001] Named Pipes Provider: Could not open a connection"), r".\SQLEXPRESS")
    assert "misma 227" in local and "192.168.9.227,1433" in local
    red = bi.mensaje_conexion_fallida(Exception("HYT00 Login timeout expired"), "192.168.9.227,1433")
    assert "no responde" in red
    otro = bi.mensaje_conexion_fallida(ValueError("x"), "192.168.9.227,1433")
    assert "ValueError" in otro


def test_sin_configuracion(monkeypatch):
    for v in ("BI_DB_SERVER", "BI_DB_USER", "BI_DB_PASSWORD"):
        monkeypatch.delenv(v, raising=False)
    with pytest.raises(bi.BasesInternasNoDisponibles, match="BI_DB_"):
        bi.buscar_telefonos_bi(["44556677"])


# ---------------------------------------------------------------- rutas
from app.api import routes_search as rutas  # noqa: E402

USUARIO = {"dni": "12345678", "tipo": "ANALISTA", "permisos_vistas": {"search": True}}


def _correr(c):
    return asyncio.new_event_loop().run_until_complete(c)


def test_rutas_bi():
    with patch.object(rutas.bi, "buscar_cartera", return_value={"Token": "x"}) as buscar:
        assert _correr(rutas.buscar_telefonos_bi(rutas.BusquedaBI(idcartera=133), USUARIO)) == {"Token": "x"}
    assert buscar.call_args.args == (133, "12345678")
    with patch.object(rutas.bi, "buscar_cartera", side_effect=bi.BasesInternasNoDisponibles("apagada")):
        with pytest.raises(HTTPException) as e:
            _correr(rutas.buscar_telefonos_bi(rutas.BusquedaBI(idcartera=133), USUARIO))
    assert e.value.status_code == 503
    with patch.object(rutas.bi, "descarga", return_value=("F.xlsx", b"x")) as descarga:
        r = _correr(rutas.descargar_telefonos_bi("t" * 24, "RECIENTES", 24, USUARIO))
    assert r.headers["content-disposition"] == 'attachment; filename="F.xlsx"'
    assert descarga.call_args.args == ("t" * 24, "12345678", "RECIENTES", 24, False)
    with pytest.raises(HTTPException) as e:
        _correr(rutas.descargar_telefonos_bi("t" * 24, "RECIENTES", 12, USUARIO))
    assert e.value.status_code == 400
