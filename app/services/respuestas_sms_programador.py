"""Carga automática de respuestas SMS dentro del CRM (sin tarea programada de Windows).

Decisión de Hardy (04/12/2026): la carga corre sola en el servidor del CRM, para no depender
de una tarea de Windows que hay que recrear al cambiar de servidor.

- Se activa solo donde el .env tiene SMS_CARGA_AUTOMATICA=1 (el servidor de producción).
  La laptop o una copia de prueba no la llevan y no compiten con el servidor.
- Cada minuto revisa si toca correr: de 07:00 a 22:00 (Lima), si la última corrida registrada
  en CRM_SMS_SINCRONIZACION (automática o manual) empezó hace 10 minutos o más.
- El candado de respuestas_sms_sync (sp_getapplock) evita dos corridas a la vez aunque haya dos
  servidores o varios procesos de uvicorn con la carga activada.
- Si falla una corrida, se registra en el log y se reintenta en la siguiente vuelta.
"""
from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, time, timedelta

from sqlalchemy import text

from app.services import respuestas_sms_sync as sync

logger = logging.getLogger(__name__)

VARIABLE_ACTIVAR = "SMS_CARGA_AUTOMATICA"
INTERVALO = timedelta(minutes=10)
HORA_INICIO = time(7, 0)
HORA_FIN = time(22, 0)
REVISAR_CADA_SEGUNDOS = 60

_hilo: threading.Thread | None = None
_parar = threading.Event()
_lock = threading.Lock()


def activada() -> bool:
    return os.getenv(VARIABLE_ACTIVAR, "").strip() == "1"


def debe_correr(ahora: datetime, ultimo_inicio: datetime | None) -> bool:
    """Toca correr si estamos en horario y la última corrida empezó hace 10 minutos o más."""
    if not (HORA_INICIO <= ahora.time() <= HORA_FIN):
        return False
    return ultimo_inicio is None or ahora - ultimo_inicio >= INTERVALO


def ultimo_inicio(engine) -> datetime | None:
    with engine.connect() as conn:
        return conn.execute(text(
            "SELECT MAX(Inicio) FROM CobAuto.dbo.CRM_SMS_SINCRONIZACION WITH (NOLOCK)")).scalar()


def vuelta(engine, ahora: datetime | None = None) -> bool:
    """Una revisión: corre la carga si toca. Devuelve True si la lanzó."""
    ahora = ahora or sync.ahora_lima()
    if not debe_correr(ahora, ultimo_inicio(engine)):
        return False
    resumen = sync.ejecutar(engine, "PROGRAMADA", ahora=ahora)
    if not resumen.omitida:
        logger.info("Carga automática SMS: %s", resumen.resultado)
    return not resumen.omitida


def _bucle(engine) -> None:
    logger.info("Carga automática SMS activada (cada %s, %s a %s).", INTERVALO, HORA_INICIO, HORA_FIN)
    while not _parar.wait(REVISAR_CADA_SEGUNDOS):
        try:
            vuelta(engine)
        except Exception:
            # Sin llaves, sin red o sin SQL: queda en el log y en CRM_SMS_SINCRONIZACION; se reintenta.
            logger.exception("Carga automática SMS: falló la vuelta")


def iniciar(engine=None) -> threading.Thread | None:
    """Arranca el hilo si SMS_CARGA_AUTOMATICA=1. Llamar una vez al iniciar la app."""
    global _hilo
    if not activada():
        logger.info("Carga automática SMS desactivada (%s distinto de 1).", VARIABLE_ACTIVAR)
        return None
    with _lock:
        if _hilo is not None and _hilo.is_alive():
            return _hilo
        if engine is None:
            from app.core.db_siscob import engine_siscob
            engine = engine_siscob
        _parar.clear()
        _hilo = threading.Thread(target=_bucle, args=(engine,), name="carga-sms", daemon=True)
        _hilo.start()
        return _hilo


def detener() -> None:
    _parar.set()
