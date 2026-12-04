"""Descargas de teléfonos y resumen de una carga cruda de Search (04/12/2026)."""
import asyncio
import os
from unittest.mock import patch

import pytest
from fastapi import HTTPException

os.environ.setdefault("CRM_JWT_SECRET", "secreto-solo-para-tests-no-productivo-0123456789")

from app.api import routes_search as rutas  # noqa: E402

USUARIO = {"dni": "12345678", "tipo": "ANALISTA", "permisos_vistas": {"search": True}}


def _correr(corutina):
    return asyncio.new_event_loop().run_until_complete(corutina)


def test_descarga_telefonos_pasa_opciones_y_usuario():
    with patch.object(rutas, "exigir_vista"), \
         patch.object(rutas.complementarios, "descarga", return_value=("FONOS.xlsx", b"x")) as descarga:
        r = _correr(rutas.descargar_telefonos("t" * 24, "RECIENTES", 24, True, USUARIO))
    assert r.headers["content-disposition"] == 'attachment; filename="FONOS.xlsx"'
    assert descarga.call_args.args == ("t" * 24, "12345678", "telefonos", "RECIENTES", 24, True, False)


def test_descarga_vencida_es_404_y_meses_invalidos_400():
    with patch.object(rutas, "exigir_vista"), \
         patch.object(rutas.complementarios, "descarga", side_effect=FileNotFoundError("La carga no existe o ya venció.")):
        with pytest.raises(HTTPException) as e:
            _correr(rutas.descargar_resumen("t" * 24, USUARIO))
    assert e.value.status_code == 404
    with patch.object(rutas, "exigir_vista"):
        with pytest.raises(HTTPException) as e:
            _correr(rutas.descargar_telefonos("t" * 24, "TODO", 12, True, USUARIO))
    assert e.value.status_code == 400


def test_dni_sin_dato_zip_y_carteras_invalidas():
    with patch.object(rutas, "exigir_vista"), \
         patch.object(rutas.complementarios, "dni_sin_dato", return_value=["11111111"]) as leer:
        r = _correr(rutas.dni_sin_dato("126,128,133", USUARIO))
    assert leer.call_args.args == ([126, 128, 133],)
    assert r.media_type == "application/zip"
    with patch.object(rutas, "exigir_vista"):
        with pytest.raises(HTTPException) as e:
            _correr(rutas.dni_sin_dato("abc", USUARIO))
    assert e.value.status_code == 400
