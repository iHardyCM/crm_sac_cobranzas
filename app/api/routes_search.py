"""Carga del formato de datos complementarios desde la pantalla Search."""

from pathlib import Path
from typing import Dict
from zipfile import BadZipFile

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi import Query, Response
from fastapi.responses import FileResponse
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from app.core.auth_dependencies import requiere_clave_definitiva
from app.core.db_siscob import engine_siscob
from app.core import permisos_vistas
from app.core.permisos_vistas import exigir_vista
from app.services import datos_complementarios_import as complementarios


router = APIRouter()
Usuario = Depends(requiere_clave_definitiva)
EXTENSIONES = (".xlsx", ".xls", ".csv")


@router.get("")
def vista_search():
    raiz = Path(__file__).resolve().parents[2]
    return FileResponse(raiz / "frontend" / "views" / "search.html")


@router.post("/complementarios")
async def importar_complementarios(
    archivos: list[UploadFile] = File(...),
    codmes: str | None = Form(None),
    carteras: str | None = Form(None),
    usuario: Dict = Usuario,
):
    exigir_vista(usuario, "search")
    entradas = []
    for archivo in archivos:
        nombre = Path(archivo.filename or "").name
        if not nombre.lower().endswith(EXTENSIONES):
            raise HTTPException(status_code=400, detail="Sube archivos .xlsx, .xls o .csv.")
        contenido = await archivo.read()
        if not contenido:
            raise HTTPException(status_code=400, detail=f"{nombre}: el archivo está vacío.")
        entradas.append((nombre, contenido))
    periodo = None
    if codmes and codmes.strip():
        if not codmes.strip().isdigit():
            raise HTTPException(status_code=400, detail="El período debe tener el formato AAAAMM.")
        periodo = int(codmes.strip())
    try:
        resultado = await run_in_threadpool(
            complementarios.importar, entradas, periodo, usuario["dni"], carteras or None,
        )
        # Lo cargado llega al generador cuando se recarga score.DatoComplementario: se hace ahora, de fondo.
        resultado["AplicacionGenerador"] = complementarios.aplicar_al_generador()
        return resultado
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (BadZipFile, UnicodeError) as exc:
        raise HTTPException(status_code=400, detail="No se pudo leer el archivo; revisa su formato.") from exc


@router.get("/complementarios")
async def listar_complementarios(usuario: Dict = Usuario):
    exigir_vista(usuario, "search")

    def consultar():
        with engine_siscob.connect() as conn:
            cargas = conn.execute(text("""
                WITH filas AS (
                    SELECT CODMES, Carteras, Archivo, Usuario, FechaCarga, DOCUMENTO,
                           ROW_NUMBER() OVER (
                               PARTITION BY CODMES, Carteras, Archivo
                               ORDER BY FechaCarga DESC, DOCUMENTO DESC
                           ) AS UltimaFila
                    FROM score.DatoComplementarioImportado
                )
                SELECT CODMES AS Codmes, Carteras, Archivo, COUNT(*) AS Dni,
                       MAX(CASE WHEN UltimaFila = 1 THEN Usuario END) AS Usuario,
                       MAX(FechaCarga) AS UltimaCarga
                FROM filas
                GROUP BY CODMES, Carteras, Archivo
                ORDER BY CODMES DESC, UltimaCarga DESC, Archivo
            """)).mappings().all()
            carteras = conn.execute(text("""
                SELECT IdCartera FROM score.BaseTrabajoEstado ORDER BY IdCartera
            """)).scalars().all()
        return {"cargas": [dict(f) for f in cargas],
                "carteras": [int(c) for c in carteras]}

    return await run_in_threadpool(consultar)


@router.get("/complementarios/cobertura")
async def cobertura_complementarios(usuario: Dict = Usuario):
    """Por cartera: clientes, con y sin datos complementarios, y la búsqueda más reciente."""
    exigir_vista(usuario, "search")
    return {"carteras": await run_in_threadpool(complementarios.cobertura)}


@router.get("/complementarios/dni-sin-dato.zip")
async def dni_sin_dato(carteras: str = Query(..., max_length=200), usuario: Dict = Usuario):
    """Zip con los DNI sin datos complementarios de las carteras elegidas, en .txt de 20 mil para Search."""
    exigir_vista(usuario, "search")
    try:
        ids = [int(c) for c in carteras.replace(";", ",").split(",") if c.strip()]
        dnis = await run_in_threadpool(complementarios.dni_sin_dato, ids)
        nombre, contenido = complementarios.zip_dni_para_search(dnis, ids)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc) or "Carteras no válidas.") from exc
    return Response(content=contenido, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@router.get("/complementarios/aplicacion")
async def estado_aplicacion(usuario: Dict = Usuario):
    """Si los datos cargados ya se aplicaron al generador (en_curso, inicio, fin, error)."""
    exigir_vista(usuario, "search")
    return complementarios.estado_aplicacion()


@router.get("/complementarios/{token}/telefonos.xlsx")
async def descargar_telefonos(
    token: str,
    opcion: str = Query("TODO", pattern="^(TODO|RECIENTES|ANTIGUOS)$"),
    meses: int = Query(36),
    excluir_ficticios: bool = Query(True),
    usuario: Dict = Usuario,
):
    """Teléfonos de una carga cruda de Search en formato de carga (IDCLIENTE, TELEFONO, ORIGEN, TIPOCONTACTO,
    PRIORIDAD) y hoja de descartes con su motivo."""
    exigir_vista(usuario, "search")
    if meses not in (24, 36):
        raise HTTPException(status_code=400, detail="La ventana es de 24 o 36 meses.")
    return await _descarga(token, usuario, "telefonos", opcion, meses, excluir_ficticios)


@router.get("/complementarios/{token}/resumen.xlsx")
async def descargar_resumen(token: str, usuario: Dict = Usuario):
    """Datos complementarios de la carga en el formato del exe (reemplaza al primero_exc.xlsx)."""
    exigir_vista(usuario, "search")
    return await _descarga(token, usuario, "resumen")


async def _descarga(token: str, usuario: Dict, tipo: str, opcion: str = "TODO", meses: int = 36,
                    excluir_ficticios: bool = True) -> Response:
    es_admin = permisos_vistas._tipo(usuario) in permisos_vistas.PERFILES_GLOBALES
    try:
        nombre, contenido = await run_in_threadpool(
            complementarios.descarga, token, str(usuario.get("dni") or ""), tipo, opcion, meses,
            excluir_ficticios, es_admin)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(content=contenido,
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})
