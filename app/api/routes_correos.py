"""Correos de cobranza: cargas de Teleprom, correos y lista negra; base de envío por cartera (14/12/2026).

Seguridad: sesión con clave definitiva y perfil de visión global (administración y jefes), como Segmentos.
La base generada se guarda unos minutos en una carpeta temporal del servidor y se baja con su token.
"""
import json
import logging
import re
import secrets
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool

from app.core import autorizacion_carteras as autorizacion
from app.core.auth_dependencies import requiere_clave_definitiva
from app.core.db_siscob import engine_siscob
from app.services import correos_export
from app.services import correos_service as correos

router = APIRouter()
logger = logging.getLogger(__name__)
Usuario = Depends(requiere_clave_definitiva)
MAX_BYTES = 200 * 1024 * 1024   # la descarga histórica de Teleprom (.zip) pesa unos 80 MB por mes
EXTENSIONES = (".xlsx", ".xlsm", ".xls", ".csv", ".zip")
CARPETA = Path(tempfile.gettempdir()) / "crm_correos"
VIGENCIA_SEGUNDOS = 2 * 3600
MENSAJE_ERROR = "No se pudo completar la operación de correos. Intenta nuevamente."


def _exigir_perfil(usuario: Dict) -> None:
    if not autorizacion.tiene_vision_global(usuario):
        raise autorizacion.prohibido("Solo administración y jefes de cartera arman las bases de correos.")


def _error(contexto: str, usuario: Dict) -> HTTPException:
    logger.exception("Error en correos (%s) usuario=%s", contexto, usuario.get("dni"))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=MENSAJE_ERROR)


async def _leer(archivo: UploadFile) -> tuple:
    nombre = Path(archivo.filename or "").name
    if not nombre.lower().endswith(EXTENSIONES):
        raise HTTPException(status_code=400, detail="Sube un archivo .xlsx, .csv o el .zip de Teleprom.")
    contenido = await archivo.read()
    if not contenido:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")
    if len(contenido) > MAX_BYTES:
        raise HTTPException(status_code=400, detail="El archivo pasa de 200 MB.")
    return nombre, contenido


@router.get("")
def vista_correos():
    raiz = Path(__file__).resolve().parents[2]
    return FileResponse(raiz / "frontend" / "views" / "correos.html")


@router.get("/inicio")
async def inicio(usuario: Dict = Usuario):
    """Bancos para las cargas, carteras con base de correos y las últimas cargas."""
    _exigir_perfil(usuario)

    def tarea():
        with engine_siscob.connect() as conn:
            return {"entidades": correos.listar_entidades(conn), "cargas": correos.listar_cargas(conn),
                    "carteras": [{"IdCartera": c.idcartera, "Nombre": c.nombre} for c in correos.CARTERAS.values()]}
    try:
        return await run_in_threadpool(tarea)
    except Exception:
        raise _error("inicio", usuario)


@router.post("/cargas/previa")
async def previa_carga(archivo: UploadFile = File(...), tipo: str = Form(...), hoja: Optional[str] = Form(None),
                       usuario: Dict = Usuario):
    """Lee el archivo sin guardar: hojas que usa, filas y (en devoluciones) cuántos correos por categoría."""
    _exigir_perfil(usuario)
    nombre, contenido = await _leer(archivo)

    def tarea():
        hojas = correos.leer_hojas(contenido, nombre)
        p = correos.preparar(tipo.strip().upper(), hojas, hoja or None)
        salida = dict(p["resumen"], hojas=list(hojas.keys()))
        if salida.get("por_remitente"):
            # Banco de cada buzón de salida (correo.Remitente): desuscrito y spam valen solo para ese banco
            with engine_siscob.connect() as conn:
                mapa = correos.remitentes(conn)
                codigos = {int(e["id"]): e["codigo"] for e in correos.listar_entidades(conn)}
            salida["remitentes"] = [{"remitente": r, "filas": n, "banco": codigos.get(mapa.get(r))}
                                    for r, n in salida.pop("por_remitente").items()]
        return salida
    try:
        return await run_in_threadpool(tarea)
    except correos.CorreosInvalido as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        raise _error("previa", usuario)


@router.post("/cargas")
async def guardar_carga(archivo: UploadFile = File(...), tipo: str = Form(...), id_entidad: Optional[str] = Form(None),
                        hoja: Optional[str] = Form(None), fuente: Optional[str] = Form(None), usuario: Dict = Usuario):
    _exigir_perfil(usuario)
    nombre, contenido = await _leer(archivo)
    entidad = int(id_entidad) if (id_entidad or "").strip().isdigit() else None

    def tarea():
        with engine_siscob.begin() as conn:
            return correos.guardar(conn, tipo.strip().upper(), entidad, nombre, contenido, usuario["dni"],
                                   hoja or None, fuente)
    try:
        return await run_in_threadpool(tarea)
    except correos.CorreosInvalido as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        raise _error("guardar carga", usuario)


@router.post("/cargas/{id_carga}/anular")
async def anular_carga(id_carga: int, usuario: Dict = Usuario):
    _exigir_perfil(usuario)

    def tarea():
        with engine_siscob.begin() as conn:
            return correos.anular_carga(conn, id_carga)
    try:
        if not await run_in_threadpool(tarea):
            raise HTTPException(status_code=404, detail="La carga no existe o ya estaba anulada.")
        return {"ok": True}
    except HTTPException:
        raise
    except Exception:
        raise _error("anular carga", usuario)


def _limpiar_carpeta() -> None:
    CARPETA.mkdir(parents=True, exist_ok=True)
    limite = time.time() - VIGENCIA_SEGUNDOS
    for f in CARPETA.glob("*"):
        try:
            if f.stat().st_mtime < limite:
                f.unlink()
        except OSError:
            pass


@router.post("/generar")
async def generar(cuerpo: Dict[str, Any] = Body(...), usuario: Dict = Usuario):
    """cuerpo: {idcartera, opciones: {quitar_condiciones, quitar_pdp, quitar_temporales, usar_bases_internas,
    usar_archivos}}. Devuelve el resumen y un token para bajar el .zip (base + control)."""
    _exigir_perfil(usuario)
    try:
        idcartera = int(cuerpo.get("idcartera"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Elige la cartera.")
    opciones = correos.Opciones.desde_dict(cuerpo.get("opciones"))

    def tarea():
        with engine_siscob.connect() as conn:
            r = correos.generar(conn, idcartera, opciones)
        contenido = correos_export.zip_envio(r)
        _limpiar_carpeta()
        token = secrets.token_urlsafe(16)
        nombre = f"CORREOS_{r['cartera'].codigo}_{time.strftime('%Y%m%d_%H%M')}.zip"
        (CARPETA / f"{token}.zip").write_bytes(contenido)
        (CARPETA / f"{token}.json").write_text(json.dumps({"nombre": nombre, "usuario": usuario["dni"]}), "utf-8")
        logger.info("Correos cartera=%s usuario=%s resumen=%s", idcartera, usuario.get("dni"), r["resumen"])
        return {"token": token, "nombre": nombre, "resumen": r["resumen"]}
    try:
        return await run_in_threadpool(tarea)
    except correos.CorreosInvalido as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        raise _error("generar", usuario)


@router.get("/descarga/{token}")
async def descarga(token: str, usuario: Dict = Usuario):
    _exigir_perfil(usuario)
    if not re.fullmatch(r"[A-Za-z0-9_\-]{10,40}", token or ""):
        raise HTTPException(status_code=404, detail="La descarga no existe.")
    zip_, meta = CARPETA / f"{token}.zip", CARPETA / f"{token}.json"
    if not zip_.exists() or not meta.exists():
        raise HTTPException(status_code=404, detail="La descarga venció; vuelve a generar la base.")
    datos = json.loads(meta.read_text("utf-8"))
    if str(datos.get("usuario")) != str(usuario.get("dni")):
        raise HTTPException(status_code=404, detail="La descarga no existe.")
    return Response(zip_.read_bytes(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{datos["nombre"]}"'})
