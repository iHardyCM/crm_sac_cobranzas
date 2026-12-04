"""T6: permisos y carga del formato del exe con datos inventados."""

import io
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

from app.api import routes_search as rutas  # noqa: E402
from app.core import auth_dependencies, permisos_vistas, security  # noqa: E402
from app.services import datos_complementarios_import as importador  # noqa: E402
from app.services.search_complementario import COLUMNAS_COMPATIBLES  # noqa: E402


def _cliente():
    return TestClient(app, raise_server_exceptions=False)


def _excel(columnas, filas):
    salida = io.BytesIO()
    pd.DataFrame(filas, columns=columnas).to_excel(salida, index=False)
    return salida.getvalue()


@contextmanager
def _sesion(permiso=True):
    usuario = {"dni": "12345678", "tipo": "ANALISTA", "idcartera": 126}
    cabeceras = {"Authorization": f"Bearer {security.crear_access_token(usuario['dni'])}"}
    with patch.object(auth_dependencies, "cuenta_crm_activa", return_value=True), \
         patch.object(auth_dependencies, "obtener_identidad_usuario", return_value=usuario), \
         patch.object(auth_dependencies, "cuenta_requiere_cambio_clave", return_value=False), \
         patch.object(permisos_vistas, "permisos_efectivos", return_value={"search": permiso}), \
         _cliente() as cliente:
        yield cliente, cabeceras


class _Resultado:
    rowcount = 1

    def __init__(self, filas=()):
        self.filas = list(filas)

    def mappings(self):
        return self

    def all(self):
        return self.filas


class _Conexion:
    def execute(self, sql, params=None):
        if "BaseTrabajoCliente" in str(sql):
            return _Resultado([{"IdCartera": 126, "ClientesCartera": 3916, "EnLaCarga": 1}])
        return _Resultado()


class _Motor:
    @contextmanager
    def begin(self):
        yield _Conexion()


def test_sin_sesion_responde_401():
    with _cliente() as cliente:
        assert cliente.get("/search/complementarios").status_code == 401
        assert cliente.post("/search/complementarios", files={"archivos": ("a.csv", b"x")}).status_code == 401


def test_sin_permiso_responde_403_antes_de_leer_archivo():
    with _sesion(False) as (cliente, cabeceras), patch.object(importador, "importar") as importar:
        respuesta = cliente.post("/search/complementarios", headers=cabeceras,
                                 files={"archivos": ("a.csv", b"x")})
        assert respuesta.status_code == 403
        importar.assert_not_called()
        assert cliente.get("/search/complementarios", headers=cabeceras).status_code == 403


def test_archivo_fuera_del_formato_responde_400():
    archivo = _excel(["DNI_X", "TELEFONO"], [["12345678", "912345678"]])
    with _sesion() as (cliente, cabeceras):
        respuesta = cliente.post("/search/complementarios", headers=cabeceras,
                                 data={"codmes": "202612"},
                                 files={"archivos": ("fonos.xlsx", archivo)})
    assert respuesta.status_code == 400
    assert "DOCUMENTO" in respuesta.json()["detail"]


def test_excel_danado_responde_400():
    with _sesion() as (cliente, cabeceras):
        respuesta = cliente.post("/search/complementarios", headers=cabeceras,
                                 data={"codmes": "202612"},
                                 files={"archivos": ("danado.xlsx", b"no es un Excel")})
    assert respuesta.status_code == 400


def test_carga_inventada_toma_periodo_y_cruza_sin_exigir_cartera():
    fila = {col: None for col in COLUMNAS_COMPATIBLES}
    fila.update(DOCUMENTO="12345678", anio_mes_cobro="202607", ruc_estado="A",
                cantidad_empresas="2", departamento="PIURA")
    archivo = _excel(COLUMNAS_COMPATIBLES, [[fila[c] for c in COLUMNAS_COMPATIBLES]])
    original = importador.importar
    with _sesion() as (cliente, cabeceras), \
         patch.object(importador, "importar", side_effect=lambda *args: original(*args, engine=_Motor())), \
         patch.object(importador, "aplicar_al_generador", return_value="INICIADA"):
        respuesta = cliente.post("/search/complementarios", headers=cabeceras,
                                 files={"archivos": ("ibk_202612primero_exc.xlsx", archivo)})
    assert respuesta.status_code == 200, respuesta.text
    datos = respuesta.json()
    assert datos["Codmes"] == 202612 and datos["Dni"] == 1
    assert datos["Carteras"] is None
    assert datos["Archivos"] == [{"Archivo": "ibk_202612primero_exc.xlsx", "Formato": "EXE", "Filas": 1}]
    assert datos["Resultados"] is None
    assert datos["AplicacionGenerador"] == "INICIADA"
    assert datos["CrucePorCartera"] == [{"IdCartera": 126, "ClientesCartera": 3916, "EnLaCarga": 1}]


def test_listado_agrupa_y_ofrece_carteras_existentes():
    class ResultadoLista:
        def __init__(self, filas): self.filas = filas
        def mappings(self): return self
        def all(self): return self.filas
        def scalars(self): return self

    class ConexionLista:
        def execute(self, sql):
            if "BaseTrabajoEstado" in str(sql): return ResultadoLista([126, 133])
            return ResultadoLista([{"Codmes": 202612, "Carteras": None, "Archivo": "prueba.xlsx",
                                    "Dni": 1, "Usuario": "12345678", "UltimaCarga": None}])

    @contextmanager
    def conectar():
        yield ConexionLista()

    with _sesion() as (cliente, cabeceras), patch.object(rutas.engine_siscob, "connect", side_effect=conectar):
        respuesta = cliente.get("/search/complementarios", headers=cabeceras)
    assert respuesta.status_code == 200
    assert respuesta.json()["carteras"] == [126, 133]
    assert respuesta.json()["cargas"][0]["Dni"] == 1


def test_permiso_search_no_se_concede_por_perfil():
    assert not permisos_vistas.permisos_base({"tipo": "ADMINISTRADOR"})["search"]
