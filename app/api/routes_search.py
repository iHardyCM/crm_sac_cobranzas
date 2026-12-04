"""Carga del formato de datos complementarios desde la pantalla Search."""

from pathlib import Path
from typing import Dict
from zipfile import BadZipFile

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from app.core.auth_dependencies import requiere_clave_definitiva
from app.core.db_siscob import engine_siscob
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
        return await run_in_threadpool(
            complementarios.importar, entradas, periodo, usuario["dni"], carteras or None,
        )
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
