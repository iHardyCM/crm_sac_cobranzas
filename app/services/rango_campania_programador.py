"""Rango de campaña después de la actualización programada del generador (14/12/2026).

El job de SQL (score.sp_ActualizarTodas + score.sp_DespuesDeArmar) rearma todas las carteras temprano, pero el
rango de campaña se calcula en el CRM (rango_campania_service: una sola regla, la de las descargas). Este hilo
revisa cada 5 minutos qué carteras tienen una actualización OK más nueva que su rango vigente y lo recalcula.
El botón «Actualizar» ya lo recalcula al momento; este hilo cubre el job y los reintentos.

- Se activa solo donde el .env tiene RANGO_CAMPANA_AUTOMATICO=1 (el servidor de producción), igual que la carga
  automática de SMS: la laptop o una copia de prueba no compiten con el servidor.
- El candado de rango_campania_service (sp_getapplock por cartera) evita dos corridas de la misma cartera.
- Si una cartera falla (asignación vacía, tabla que no responde), se reintenta en 60 minutos, no cada vuelta.
"""
from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from app.services import rango_campania_service as rango

logger = logging.getLogger(__name__)

VARIABLE_ACTIVAR = "RANGO_CAMPANA_AUTOMATICO"
REVISAR_CADA_SEGUNDOS = 300
ESPERA_TRAS_FALLA = timedelta(minutes=60)

_hilo: Optional[threading.Thread] = None
_parar = threading.Event()
_lock = threading.Lock()
_fallas: Dict[int, datetime] = {}


def activada() -> bool:
    return os.getenv(VARIABLE_ACTIVAR, "").strip() == "1"


def por_correr(pendientes: List[int], fallas: Dict[int, datetime], ahora: datetime) -> List[int]:
    """Pendientes menos las que fallaron hace menos de 60 minutos."""
    return [c for c in pendientes if c not in fallas or ahora - fallas[c] >= ESPERA_TRAS_FALLA]


def vuelta(engine, ahora: Optional[datetime] = None) -> List[int]:
    """Una revisión: recalcula las carteras pendientes. Devuelve las que quedaron cargadas."""
    ahora = ahora or datetime.now()
    with engine.connect() as conn:
        pendientes = rango.carteras_pendientes(conn)
    cargadas = []
    for idcartera in por_correr(pendientes, _fallas, ahora):
        try:
            resumen = rango.recalcular(idcartera, "PROGRAMADA", engine=engine)
        except Exception as exc:
            _fallas[idcartera] = ahora
            if isinstance(exc, rango.RangoNoDisponible):
                logger.warning("Rango de campaña automático cartera=%s: %s (reintento en 60 min)", idcartera, exc)
            else:
                logger.exception("Rango de campaña automático cartera=%s falló (reintento en 60 min)", idcartera)
            continue
        _fallas.pop(idcartera, None)
        if not resumen.get("omitida"):
            cargadas.append(idcartera)
    return cargadas


def _bucle(engine) -> None:
    logger.info("Rango de campaña automático activado (revisa cada %s s).", REVISAR_CADA_SEGUNDOS)
    while True:
        try:
            vuelta(engine)
        except Exception:
            # Sin SQL o sin red: queda en el log y se reintenta en la siguiente vuelta
            logger.exception("Rango de campaña automático: falló la vuelta")
        if _parar.wait(REVISAR_CADA_SEGUNDOS):
            break


def iniciar(engine=None) -> Optional[threading.Thread]:
    """Arranca el hilo si RANGO_CAMPANA_AUTOMATICO=1. Llamar una vez al iniciar la app."""
    global _hilo
    if not activada():
        logger.info("Rango de campaña automático desactivado (%s distinto de 1).", VARIABLE_ACTIVAR)
        return None
    with _lock:
        if _hilo is not None and _hilo.is_alive():
            return _hilo
        if engine is None:
            from app.core.db_siscob import engine_siscob
            engine = engine_siscob
        _parar.clear()
        _hilo = threading.Thread(target=_bucle, args=(engine,), name="rango-campania", daemon=True)
        _hilo.start()
        return _hilo


def detener() -> None:
    _parar.set()
