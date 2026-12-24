"""Correos de cobranza: cargas de Teleprom, correos y lista negra; base de envío por cartera (14/12/2026).

Seguridad: sesión con clave definitiva y perfil de visión global (administración y jefes), como Segmentos.
La base generada se guarda unas horas en una carpeta temporal del servidor; cada archivo (base, base por operación,
control) se baja directo con su token (fase 1c, sin .zip).
Fase 1c: buscador de correos o documentos, correcciones de correos y lista negra sin archivo.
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
from app.services import correos_gestion as gestion
from app.services import correos_service as correos

router = APIRouter()
logger = logging.getLogger(__name__)
Usuario = Depends(requiere_clave_definitiva)
MAX_BYTES = 200 * 1024 * 1024   # la descarga histórica de Teleprom (.zip) pesa unos 80 MB por mes
EXTENSIONES = (".xlsx", ".xlsm", ".xls", ".csv", ".zip")
CARPETA = Path(tempfile.gettempdir()) / "crm_correos"
VIGENCIA_SEGUNDOS = 2 * 3600
TIPOS_ARCHIVO = ("base", "operacion", "control")
MAX_INVALIDOS_PANTALLA = 500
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


def _filas(df, columnas, limite: int):
    datos = df[columnas].head(limite).astype(object)
    return datos.where(datos.notna(), None).to_dict("records")


@router.post("/generar")
async def generar(cuerpo: Dict[str, Any] = Body(...), usuario: Dict = Usuario):
    """cuerpo: {idcartera, opciones: {quitar_condiciones, quitar_pdp, quitar_temporales, usar_bases_internas,
    usar_archivos, omitir_invalidos}}. Devuelve el resumen, los archivos para bajar (con un token) y los inválidos para corregir."""
    _exigir_perfil(usuario)
    try:
        idcartera = int(cuerpo.get("idcartera"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Elige la cartera.")
    opciones = correos.Opciones.desde_dict(cuerpo.get("opciones"))

    def tarea():
        with engine_siscob.connect() as conn:
            r = correos.generar(conn, idcartera, opciones)
        _limpiar_carpeta()
        token = secrets.token_urlsafe(16)
        nombres = {}
        for tipo, (nombre, contenido) in correos_export.archivos(r).items():
            (CARPETA / f"{token}_{tipo}.xlsx").write_bytes(contenido)
            nombres[tipo] = nombre
        inv = r["invalidos"]
        pares = [[e, s or ""] for e, s in zip(inv.EMAIL, inv.SUGERENCIA)]
        (CARPETA / f"{token}.json").write_text(json.dumps(
            {"archivos": nombres, "usuario": usuario["dni"], "invalidos": pares}), "utf-8")
        logger.info("Correos cartera=%s usuario=%s resumen=%s", idcartera, usuario.get("dni"), r["resumen"])
        return {"token": token, "archivos": [{"tipo": t, "nombre": n} for t, n in nombres.items()],
                "resumen": r["resumen"], "invalidos_con_sugerencia": sum(1 for _, s in pares if s),
                "invalidos": [] if opciones.omitir_invalidos else _filas(r["invalidos"], ["DOCUMENTO", "EMAIL", "NOMBRE", "MOTIVO", "SUGERENCIA"],
                                    MAX_INVALIDOS_PANTALLA)}
    try:
        return await run_in_threadpool(tarea)
    except correos.CorreosInvalido as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        raise _error("generar", usuario)


@router.get("/descarga/{token}/{tipo}")
async def descarga(token: str, tipo: str, usuario: Dict = Usuario):
    _exigir_perfil(usuario)
    if not re.fullmatch(r"[A-Za-z0-9_\-]{10,40}", token or "") or tipo not in TIPOS_ARCHIVO:
        raise HTTPException(status_code=404, detail="La descarga no existe.")
    archivo, meta = CARPETA / f"{token}_{tipo}.xlsx", CARPETA / f"{token}.json"
    if not archivo.exists() or not meta.exists():
        raise HTTPException(status_code=404, detail="La descarga venció; vuelve a armar la base.")
    datos = json.loads(meta.read_text("utf-8"))
    if str(datos.get("usuario")) != str(usuario.get("dni")):
        raise HTTPException(status_code=404, detail="La descarga no existe.")
    return Response(archivo.read_bytes(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{datos["archivos"][tipo]}"'})


# ---------------------------------------------------------------- gestión (fase 1c)
async def _correr(contexto: str, usuario: Dict, tarea, escribe: bool = False):
    def envoltura():
        with (engine_siscob.begin() if escribe else engine_siscob.connect()) as conn:
            return tarea(conn)
    try:
        return await run_in_threadpool(envoltura)
    except correos.CorreosInvalido as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except HTTPException:
        raise
    except Exception:
        raise _error(contexto, usuario)


@router.get("/buscar")
async def buscar(q: str = "", usuario: Dict = Usuario):
    """Un correo o un documento: devoluciones, fuentes, corrección y lista negra."""
    _exigir_perfil(usuario)
    return await _correr("buscar", usuario, lambda conn: gestion.buscar(conn, q))


@router.post("/correcciones")
async def guardar_correcciones(cuerpo: Dict[str, Any] = Body(...), usuario: Dict = Usuario):
    """cuerpo: {pares: [{original, corregido}]} — uno a uno o varios desde la lista de inválidos."""
    _exigir_perfil(usuario)
    pares = cuerpo.get("pares") or []
    if not isinstance(pares, list) or not pares:
        raise HTTPException(status_code=400, detail="No hay correcciones para guardar.")
    return await _correr("correcciones", usuario,
                         lambda conn: gestion.guardar_correcciones(conn, pares[:5000], usuario["dni"]), escribe=True)


def _meta_base(token: Any, usuario: Dict) -> tuple:
    """Datos de la última base armada por el usuario (sus inválidos completos)."""
    token = str(token or "")
    ruta = CARPETA / f"{token}.json"
    if not re.fullmatch(r"[A-Za-z0-9_\-]{10,40}", token) or not ruta.exists():
        raise HTTPException(status_code=404, detail="La base venció; vuelve a armarla.")
    datos = json.loads(ruta.read_text("utf-8"))
    if str(datos.get("usuario")) != str(usuario.get("dni")):
        raise HTTPException(status_code=404, detail="La base no existe.")
    return ruta, datos


@router.post("/correcciones/masivo")
async def correcciones_masivo(cuerpo: Dict[str, Any] = Body(...), usuario: Dict = Usuario):
    """cuerpo: {token, accion: DESCARTAR|SUGERENCIAS|SUGERENCIAS_Y_DESCARTAR, marcados: [{original, accion, corregido}]}.
    Resuelve todos los inválidos de la última base, también los que no entran en pantalla."""
    _exigir_perfil(usuario)
    ruta, datos = _meta_base(cuerpo.get("token"), usuario)
    marcados = cuerpo.get("marcados") or []
    if not isinstance(marcados, list):
        raise HTTPException(status_code=400, detail="Lista de correos no válida.")

    def tarea(conn):
        pares = gestion.pares_masivos(datos.get("invalidos") or [], cuerpo.get("accion"), marcados)
        if not pares:
            raise correos.CorreosInvalido("No hay correos para esa acción.")
        return dict(gestion.guardar_correcciones(conn, pares, usuario["dni"], "MASIVO"), originales=[p["original"] for p in pares])
    r = await _correr("correcciones masivas", usuario, tarea, escribe=True)
    datos["masivo"] = [correos.email_norm(o) for o in r.pop("originales")]
    ruta.write_text(json.dumps(datos), "utf-8")
    return r


@router.post("/correcciones/masivo/deshacer")
async def deshacer_masivo(cuerpo: Dict[str, Any] = Body(...), usuario: Dict = Usuario):
    _exigir_perfil(usuario)
    _, datos = _meta_base(cuerpo.get("token"), usuario)
    return await _correr("deshacer masivo", usuario,
                         lambda conn: {"deshechas": gestion.deshacer_masivo(conn, datos.get("masivo") or [])}, escribe=True)


@router.post("/correcciones/anular")
async def anular_correccion(cuerpo: Dict[str, Any] = Body(...), usuario: Dict = Usuario):
    _exigir_perfil(usuario)

    def tarea(conn):
        if not gestion.anular_correccion(conn, cuerpo.get("original")):
            raise HTTPException(status_code=404, detail="La corrección no existe o ya estaba anulada.")
        return {"ok": True}
    return await _correr("anular corrección", usuario, tarea, escribe=True)


@router.post("/correcciones/archivo")
async def correcciones_archivo(archivo: UploadFile = File(...), confirmar: Optional[str] = Form(None),
                               usuario: Dict = Usuario):
    """Columna A el correo original, B el corregido. Sin confirmar solo muestra cuántos pares trae."""
    _exigir_perfil(usuario)
    nombre, contenido = await _leer(archivo)

    def tarea(conn):
        leido = gestion.leer_archivo_correcciones(contenido, nombre)
        if (confirmar or "").lower() not in ("1", "true", "si", "sí"):
            return dict(leido["resumen"], guardadas=None)
        return dict(leido["resumen"], **gestion.guardar_correcciones(conn, leido["pares"], usuario["dni"], "ARCHIVO"))
    return await _correr("correcciones archivo", usuario, tarea, escribe=True)


@router.get("/lista-negra")
async def lista_negra(q: str = "", alcance: str = "", origen: str = "MANUAL", pagina: int = 1,
                      usuario: Dict = Usuario):
    """De 25 en 25; por defecto solo las altas manuales (las listas por archivo pueden ser de miles)."""
    _exigir_perfil(usuario)
    return await _correr("lista negra", usuario,
                         lambda conn: gestion.pagina_lista_negra(conn, q, alcance, origen, pagina))


@router.post("/lista-negra")
async def agregar_lista_negra(cuerpo: Dict[str, Any] = Body(...), usuario: Dict = Usuario):
    """cuerpo: {documento?, email?, alcance: TODOS|BANCO|CARTERA, id_entidad?, idcartera?, motivo?}"""
    _exigir_perfil(usuario)

    def entero(v):
        return int(v) if str(v or "").strip().isdigit() else None

    def tarea(conn):
        nuevo = gestion.agregar_lista_negra(conn, cuerpo.get("documento"), cuerpo.get("email"), cuerpo.get("alcance"),
                                            entero(cuerpo.get("id_entidad")), entero(cuerpo.get("idcartera")),
                                            cuerpo.get("motivo"), usuario["dni"])
        return {"IdListaNegra": nuevo}
    return await _correr("agregar lista negra", usuario, tarea, escribe=True)


@router.post("/lista-negra/{id_lista}/levantar")
async def levantar_lista_negra(id_lista: int, usuario: Dict = Usuario):
    _exigir_perfil(usuario)

    def tarea(conn):
        if not gestion.levantar_lista_negra(conn, id_lista, usuario["dni"]):
            raise HTTPException(status_code=404, detail="No existe o ya estaba levantada.")
        return {"ok": True}
    return await _correr("levantar lista negra", usuario, tarea, escribe=True)
