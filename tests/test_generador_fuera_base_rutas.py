"""Sesión, permiso de cartera y descargas de Fuera de la base."""
import os
import sys
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pandas as pd

os.environ.setdefault("CRM_JWT_SECRET", "secreto-solo-para-tests-no-productivo-0123456789")
try:
    import pyodbc  # noqa: F401
except Exception:  # pragma: no cover
    sys.modules["pyodbc"] = MagicMock()

from fastapi.testclient import TestClient  # noqa: E402

with patch("sqlalchemy.create_engine", MagicMock()):
    from app.main import app  # noqa: E402

from app.api import routes_generador_bases as rutas  # noqa: E402
from app.core import auth_dependencies, permisos_vistas, security  # noqa: E402


@contextmanager
def sesion(tipo="SUPERVISOR", carteras=(112,)):
    usuario = {"dni": "12345678", "usuario": "12345678", "tipo": tipo,
               "idcartera": carteras[0], "idcarteras": list(carteras)}
    headers = {"Authorization": f"Bearer {security.crear_access_token(usuario['dni'])}"}
    with patch.object(auth_dependencies, "cuenta_crm_activa", return_value=True), \
         patch.object(auth_dependencies, "obtener_identidad_usuario", return_value=usuario), \
         patch.object(auth_dependencies, "cuenta_requiere_cambio_clave", return_value=False), \
         patch.object(permisos_vistas, "permisos_efectivos", return_value={}), \
         patch.object(rutas.servicio, "carteras_reales", side_effect=lambda id: [id]):
        with TestClient(app, raise_server_exceptions=False) as cliente:
            yield cliente, headers


def test_401_sin_sesion_y_403_sin_permiso():
    with sesion("AGENTE") as (cliente, headers):
        for ruta in ("fuera-base", "fuera-base.xlsx", "fuera-base-search.zip"):
            url = f"/generador-bases/112/{ruta}"
            assert cliente.get(url).status_code == 401
            assert cliente.get(url, headers=headers).status_code == 403
    with sesion("SUPERVISOR", (117,)) as (cliente, headers):
        assert cliente.get("/generador-bases/112/fuera-base", headers=headers).status_code == 403


def test_resumen_y_zip_sin_dni():
    df = pd.DataFrame({"DNI": ["00000001"], "Motivo": ["Sin score"]})
    with sesion() as (cliente, headers), \
         patch.object(rutas.fuera_base_servicio, "datos", return_value=(df, 10, [112])), \
         patch.object(rutas.fuera_base_servicio, "dni_para_search", return_value=[]):
        respuesta = cliente.get("/generador-bases/112/fuera-base", headers=headers)
        assert respuesta.status_code == 200
        assert respuesta.json()["dni_search"] == 0
        assert respuesta.json()["resumen"][-1]["Clientes"] == 9
        respuesta = cliente.get("/generador-bases/112/fuera-base-search.zip", headers=headers)
        assert respuesta.status_code == 400


def test_encabezados_excel_y_zip():
    with sesion() as (cliente, headers), \
         patch.object(rutas.fuera_base_servicio, "excel", return_value=("Fuera_base_112.xlsx", b"xlsx")), \
         patch.object(rutas.fuera_base_servicio, "dni_para_search", return_value=["00000001"]), \
         patch.object(rutas.complementarios, "zip_dni_para_search", return_value=("DNI_SEARCH_112.zip", b"zip")):
        excel = cliente.get("/generador-bases/112/fuera-base.xlsx", headers=headers)
        assert excel.status_code == 200
        assert excel.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        assert 'filename="Fuera_base_112.xlsx"' in excel.headers["content-disposition"]
        zip_ = cliente.get("/generador-bases/112/fuera-base-search.zip", headers=headers)
        assert zip_.status_code == 200
        assert zip_.headers["content-type"].startswith("application/zip")
        assert 'filename="DNI_SEARCH_112.zip"' in zip_.headers["content-disposition"]
