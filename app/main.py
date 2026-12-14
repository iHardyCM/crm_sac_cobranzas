# main.py
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.auth_dependencies import requiere_sesion_api
from app.api.routes_auth import router as auth_router
from app.api.routes_admin_accesos import router as admin_accesos_router
from app.api.routes_admin_metas_agentes import router as admin_metas_agentes_router
from app.api.routes_admin_pautas_evaluacion import router as admin_pautas_evaluacion_router
from app.api.routes_admin_supervisores import router as admin_supervisores_router
from app.api.routes_calibracion import router as calibracion_router
from app.api.routes_canales import router as canales_router
from app.api.routes_cliente import router as cliente_router
from app.api.routes_compromisos import router as compromisos_router
from app.api.routes_corporativo import router as corporativo_router
from app.api.routes_control_horario import router as control_horario_router
from app.api.routes_documentos import router as documentos_router
from app.api.routes_metas import router as metas_router
from app.api.routes_pagos import router as pagos_router
from app.api.routes_planes_mejora import router as planes_mejora_router
from app.api.routes_importacion import router as importacion_router
from app.api.routes_score_telefonico import router as score_telefonico_router
from app.api.routes_generador_bases import router as generador_bases_router
from app.api.routes_segmentos import router as segmentos_router
from app.api.routes_zonas_restringidas import router as zonas_router
from app.api.routes_alertas import router as alertas_router
from app.api.routes_ia_feedback import router as ia_feedback_router
from app.api.routes_susurro_ia import router as susurro_ia_router
from app.api.routes_telefonos import router as telefonos_router
from app.api.routes_respuestas_mowa import router as respuestas_mowa_router
from app.api.routes_search import router as search_router
from app.api.routes_correos import router as correos_router
from app.services import respuestas_sms_programador
from app.services import rango_campania_programador

def configurar_logging():
    """Escribe el log de la aplicacion en logs/app.log.

    Sin esto, todo lo que registra el codigo con logger.info() se pierde: el
    logger de la app propaga al root, que sin handler descarta por debajo de
    WARNING. Es decir, la aplicacion no dejaba ningun rastro de lo que hacia.

    Rota a los 5 MB y conserva 5 archivos, para que no crezca sin control.
    El nivel se puede bajar con la variable de entorno CRM_LOG_LEVEL.
    """
    raiz = Path(__file__).resolve().parents[1]
    carpeta = raiz / "logs"
    carpeta.mkdir(exist_ok=True)

    nivel = getattr(logging, os.getenv("CRM_LOG_LEVEL", "INFO").upper(), logging.INFO)
    formato = logging.Formatter(
        "%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    archivo = RotatingFileHandler(
        carpeta / "app.log", maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    archivo.setFormatter(formato)

    root = logging.getLogger()
    root.setLevel(nivel)
    # Evita duplicar handlers si el modulo se recarga (uvicorn --reload).
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        root.addHandler(archivo)
    logging.getLogger("app").setLevel(nivel)


configurar_logging()

# Modulos protegidos a nivel de router: sesion valida + clave definitiva.
# La pagina HTML de cada modulo (GET sobre el prefijo) queda libre; ver
# requiere_sesion_api. Los demas routers (auth, admin-accesos, calibracion,
# cliente, compromisos, ia-feedback, telefonos) ya se protegen por endpoint.
SESION_API = [Depends(requiere_sesion_api)]

app = FastAPI(title="CRM COBRANZAS")

app.mount("/frontend", StaticFiles(directory="frontend"), name="frontend")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # Sin esto el navegador (front en :5500, API en :8000) no puede leer el
    # nombre de archivo que manda el servidor y descarga con el nombre generico.
    expose_headers=["Content-Disposition"],
)

app.include_router(auth_router, prefix="/auth", tags=["Auth"])
app.include_router(admin_accesos_router, prefix="/admin-accesos", tags=["Administracion Accesos"])
app.include_router(admin_metas_agentes_router, prefix="/admin-metas-agentes", tags=["Administracion Metas Agentes"], dependencies=SESION_API)
app.include_router(admin_pautas_evaluacion_router, prefix="/admin-pautas-evaluacion", tags=["Administracion Pautas Evaluacion"], dependencies=SESION_API)
app.include_router(admin_supervisores_router, prefix="/admin-supervisores", tags=["Administracion Supervisores"], dependencies=SESION_API)
app.include_router(calibracion_router, prefix="/calibracion", tags=["Calibracion IA"])
app.include_router(canales_router, prefix="/canales", tags=["Canales Alternos"], dependencies=SESION_API)
app.include_router(cliente_router, prefix="/cliente", tags=["Cliente"])
app.include_router(compromisos_router, prefix="/compromisos", tags=["Compromisos"])
app.include_router(corporativo_router, prefix="/corporativo", tags=["Corporativo"], dependencies=SESION_API)
app.include_router(control_horario_router, prefix="/control-horario", tags=["Control Horario"], dependencies=SESION_API)
app.include_router(documentos_router, prefix="/documentos", tags=["Documentos Automatizados"], dependencies=SESION_API)
app.include_router(importacion_router, prefix="/importacion", tags=["Importacion de Cartera"], dependencies=SESION_API)
app.include_router(ia_feedback_router, prefix="/ia-feedback", tags=["Analisis IA"])
app.include_router(susurro_ia_router, prefix="/susurro-ia", tags=["Susurro IA"], dependencies=SESION_API)
app.include_router(pagos_router, prefix="/pagos", tags=["Pagos"], dependencies=SESION_API)
app.include_router(planes_mejora_router, prefix="/planes-mejora", tags=["Planes de mejora IA"], dependencies=SESION_API)
app.include_router(metas_router, prefix="/metas", tags=["Metas"], dependencies=SESION_API)
app.include_router(score_telefonico_router, prefix="/score-telefonico", tags=["Score Telefonico"], dependencies=SESION_API)
app.include_router(telefonos_router, prefix="/telefonos", tags=["Validación de Teléfonos"])
app.include_router(respuestas_mowa_router, prefix="/respuestas-mowa", tags=["Respuestas SMS"])
app.include_router(search_router, prefix="/search", tags=["Search"])
# Correos de cobranza (14/12/2026): base de envío para Teleprom; administración y jefes
app.include_router(correos_router, prefix="/correos", tags=["Correos"])
# Generador de bases (score telefónico nuevo): cada endpoint exige sesión, perfil y cartera
app.include_router(generador_bases_router, prefix="/generador-bases", tags=["Generador de bases"])
# Segmentos del banco para el generador: sesión + visión global en cada endpoint
app.include_router(segmentos_router, prefix="/segmentos-banco", tags=["Segmentos del banco"])
# Zonas restringidas (mapa): sesión en cada endpoint; ver = jefes y supervisores, registrar = jefes
app.include_router(zonas_router, prefix="/zonas-restringidas", tags=["Zonas restringidas"])
app.include_router(alertas_router, prefix="/alertas", tags=["Alertas"])

@app.on_event("startup")
def iniciar_carga_automatica_sms():
    # Solo corre donde el .env tiene SMS_CARGA_AUTOMATICA=1 (servidor de producción).
    respuestas_sms_programador.iniciar()
    # Rango de campaña tras la actualización programada: solo con RANGO_CAMPANA_AUTOMATICO=1 (14/12/2026)
    rango_campania_programador.iniciar()


@app.on_event("shutdown")
def detener_carga_automatica_sms():
    respuestas_sms_programador.detener()
    rango_campania_programador.detener()


@app.get("/")
def healthcheck():
    return {"ok": True, "app": "CRM SAC Cobranzas"}
