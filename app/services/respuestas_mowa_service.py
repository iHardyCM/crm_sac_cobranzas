"""Consulta de respuestas SMS Mowa y verificación de gestión posterior en SISCOB.

Mowa identifica la respuesta por message_id. El DNI y la cartera proceden del
mensaje enviado; no se atribuye un cliente por compartir un teléfono.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import threading
import time as reloj
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import requests
from sqlalchemy import text

from app.core.db_siscob import engine_siscob


MOWA_BASE = "https://api.contactahabilidad.com/app/sms/v1"
MOWA_SIMPLE = "https://api.contactahabilidad.com/app/sms/simple"
CUENTAS = {
    "INTERBANK_BC": (117,),
    "COMPARVIGENTE": (126, 128, 133),
    "COMPARCARTIGO": (124,),  # Nombre de variable entregado por el proveedor.
    "FINANCIERA_OH": (132,),
    "PROPIA_BIZNES": (137, 148),
    "COMPGRUPAL": (133,),
    "COMPARCAST_CSM": (144,),
    "MIBANCO_VIG": (135,),
    "MI_BANCO_CAS": (112, 143),
}
# La cuenta sigue sincronizándose y conserva su histórico; solo se excluye de
# las vistas y exportaciones operativas de Respuestas SMS.
CUENTAS_OCULTAS_REPORTES = frozenset({"MIBANCO_VIG"})
NOMBRES_CUENTAS = {
    "INTERBANK_BC": "Interbank BC",
    "COMPARVIGENTE": "Compartamos vigente",
    "COMPARCARTIGO": "Compartamos castigo",
    "FINANCIERA_OH": "Financiera OH",
    "PROPIA_BIZNES": "Propia Biznes",
    "COMPGRUPAL": "Compartamos grupal",
    "COMPARCAST_CSM": "Compartamos castigo CSM",
    "MIBANCO_VIG": "MiBanco vigente",
    "MI_BANCO_CAS": "MiBanco castigo",
}
MAX_CAMPANAS = 36
MAX_CAMPANAS_HISTORIAL = 60
PRESUPUESTO_BUSQUEDA_SEGUNDOS = 24
PRESUPUESTO_RESPUESTAS_SEGUNDOS = 24
SNAPSHOT_SEGUNDOS = 15 * 60
SNAPSHOT_MAX_ENTRADAS = 8
_snapshots: OrderedDict[str, dict] = OrderedDict()
_snapshots_lock = threading.Lock()

# Mismo criterio de "cliente activo" que usan compromisos y control horario (confirmado 20/11).
ESTADOS_CLIENTE_ACTIVO = ("A", "N")
LOTE_SISCOB = 400

# Caché compartida (todos los usuarios) de las respuestas por campaña. Solo
# guarda la lista de respuestas de Mowa, no el resultado filtrado por usuario;
# la autorización y SISCOB se evalúan en cada consulta. Campañas recientes se
# refrescan antes porque siguen recibiendo respuestas con más frecuencia.
CACHE_RESPUESTAS_RECIENTE_SEGUNDOS = 2 * 60
CACHE_RESPUESTAS_ANTIGUA_SEGUNDOS = 10 * 60
CACHE_RESPUESTAS_DIAS_RECIENTE = 1
CACHE_RESPUESTAS_MAX_ENTRADAS = 6000
_cache_respuestas: OrderedDict[tuple, tuple[float, Any]] = OrderedDict()
_cache_respuestas_lock = threading.Lock()

logger = logging.getLogger(__name__)


class MowaError(Exception):
    def __init__(self, mensaje: str, status_code: int | None = None):
        super().__init__(mensaje)
        self.status_code = status_code


class SnapshotNoDisponible(Exception):
    pass


def _criterio_snapshot(desde: date, hasta: date, cuenta: str | None,
                       carteras: set[int] | None, usuario_id: str) -> tuple:
    return (desde, hasta, cuenta or "", None if carteras is None else tuple(sorted(carteras)),
            str(usuario_id))


def _limpiar_snapshots(ahora: float) -> None:
    for token in list(_snapshots):
        if ahora - _snapshots[token]["creado"] > SNAPSHOT_SEGUNDOS:
            del _snapshots[token]
    while len(_snapshots) > SNAPSHOT_MAX_ENTRADAS:
        _snapshots.popitem(last=False)


def _guardar_snapshot(criterio: tuple, campanas: list, advertencias: list[str]) -> str:
    token = secrets.token_urlsafe(24)
    with _snapshots_lock:
        _snapshots[token] = {"creado": reloj.monotonic(), "criterio": criterio,
                             "campanas": campanas, "advertencias": advertencias}
        _limpiar_snapshots(reloj.monotonic())
    return token


def _leer_snapshot(token: str, criterio: tuple) -> dict:
    with _snapshots_lock:
        _limpiar_snapshots(reloj.monotonic())
        snapshot = _snapshots.get(token)
        if snapshot is None or snapshot["criterio"] != criterio:
            raise SnapshotNoDisponible("La consulta de campañas venció. Inicia una nueva consulta.")
        _snapshots.move_to_end(token)
        return snapshot


# Vista en vivo: el usuario espera, se corta rápido. La carga de fondo pasa su propio tiempo
# (respuestas_sms_sync.TIMEOUT_CARGA) porque la búsqueda de un día puede tardar más de 7 s.
TIMEOUT_VISTA = (3, 7)


def _get_json(method: str, url: str, key: str, timeout: tuple = TIMEOUT_VISTA, **kwargs):
    try:
        response = requests.request(
            method, url, headers={"Authorization": key, "Accept": "application/json"},
            timeout=timeout, **kwargs,
        )
        response.raise_for_status()
        return response.json()
    except requests.HTTPError as exc:
        # Solo se muestra el código HTTP; el cuerpo puede contener datos del proveedor.
        codigo = exc.response.status_code if exc.response is not None else "desconocido"
        raise MowaError(f"Mowa devolvió HTTP {codigo}.", codigo if isinstance(codigo, int) else None) from exc
    except (requests.RequestException, ValueError) as exc:
        # Nunca incluir la URL con parámetros sensibles, el cuerpo ni la llave.
        raise MowaError(f"Consulta Mowa fallida ({type(exc).__name__}).") from exc


def _cuentas_visibles(carteras_permitidas: set[int] | None):
    return [
        (nombre, candidatas, os.getenv(f"MOWA_KEY_{nombre}", "").strip())
        for nombre, candidatas in CUENTAS.items()
        if carteras_permitidas is None or set(candidatas) & carteras_permitidas
    ]


def cuenta_reportable(nombre: str) -> bool:
    return nombre in CUENTAS and nombre not in CUENTAS_OCULTAS_REPORTES


def _cuentas_reportables(carteras_permitidas: set[int] | None):
    return [cuenta for cuenta in _cuentas_visibles(carteras_permitidas)
            if cuenta_reportable(cuenta[0])]


def _campanas(nombre: str, key: str, desde: date, hasta: date, telefono: str | None = None):
    filtros = {"fromDate": desde.isoformat(), "toDate": hasta.isoformat()}
    if telefono:
        filtros["msisdn"] = telefono
    data = _get_json("POST", f"{MOWA_BASE}/campaigns/search", key, json=filtros)
    if not isinstance(data, list):
        raise MowaError("La lista de campañas Mowa tiene un formato inesperado.")
    return [(nombre, key, c) for c in data if isinstance(c, dict) and str(c.get("campaign_id", "")).isdigit()]


def _campanas_con_rescate(nombre: str, key: str, desde: date, hasta: date):
    try:
        return _campanas(nombre, key, desde, hasta)
    except MowaError as exc:
        if not isinstance(exc.__cause__, requests.Timeout) or desde >= hasta:
            raise
        mitad = desde + timedelta(days=(hasta - desde).days // 2)
        # Un rango corto reduce el tamaño de respuesta cuando Mowa agota los
        # siete segundos de lectura del bloque semanal.
        return (_campanas(nombre, key, desde, mitad)
                + _campanas(nombre, key, mitad + timedelta(days=1), hasta))


def _buscar_campanas(cuentas: list, desde: date, hasta: date):
    campanas = []
    advertencias = []
    pool = ThreadPoolExecutor(max_workers=9)
    try:
        trabajos = {pool.submit(_campanas_con_rescate, nombre, key, desde, hasta): nombre
                    for nombre, _, key in cuentas if key}
        terminados, pendientes = wait(trabajos, timeout=PRESUPUESTO_BUSQUEDA_SEGUNDOS)
        for trabajo in terminados:
            try:
                campanas.extend(trabajo.result())
            except MowaError as exc:
                advertencias.append(f"{trabajos[trabajo]}: {exc}")
        for trabajo in pendientes:
            advertencias.append(f"{trabajos[trabajo]}: búsqueda excedió el tiempo de espera.")
            trabajo.cancel()
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    for nombre, _, key in cuentas:
        if not key:
            advertencias.append(f"{nombre}: llave Mowa no configurada.")
    campanas = list({(nombre, int(c["campaign_id"])): (nombre, key, c)
                     for nombre, key, c in campanas}.values())
    campanas.sort(key=lambda x: (str(x[2].get("creation_date") or ""),
                                  x[0], int(x[2]["campaign_id"])), reverse=True)
    return campanas, advertencias


def limpiar_cache_respuestas() -> None:
    with _cache_respuestas_lock:
        _cache_respuestas.clear()


def _ttl_respuestas(creacion: Any) -> int:
    fecha = _parse_fecha(creacion)
    hoy = datetime.now(ZoneInfo("America/Lima")).date()
    if fecha is None or (hoy - fecha.date()).days <= CACHE_RESPUESTAS_DIAS_RECIENTE:
        return CACHE_RESPUESTAS_RECIENTE_SEGUNDOS
    return CACHE_RESPUESTAS_ANTIGUA_SEGUNDOS


def _respuestas_mowa_cache(nombre: str, key: str, cid: int, creacion: Any = None):
    """Respuestas crudas de una campaña; devuelve (data, vino_de_cache)."""
    clave = (nombre, cid)
    ahora = reloj.monotonic()
    with _cache_respuestas_lock:
        guardado = _cache_respuestas.get(clave)
        if guardado and guardado[0] > ahora:
            _cache_respuestas.move_to_end(clave)
            return guardado[1], True
    data = _get_json("GET", f"{MOWA_BASE}/campaign/{cid}/response", key)
    if isinstance(data, dict) and isinstance(data.get("responses"), list):
        with _cache_respuestas_lock:
            _cache_respuestas[clave] = (reloj.monotonic() + _ttl_respuestas(creacion), data)
            _cache_respuestas.move_to_end(clave)
            while len(_cache_respuestas) > CACHE_RESPUESTAS_MAX_ENTRADAS:
                _cache_respuestas.popitem(last=False)
    return data, False


def _en_cache_respuestas(nombre: str, cid: int) -> bool:
    with _cache_respuestas_lock:
        guardado = _cache_respuestas.get((nombre, cid))
        return bool(guardado and guardado[0] > reloj.monotonic())


def _respuestas_de_campana(nombre: str, key: str, campana: dict):
    cid = int(campana["campaign_id"])
    data, _ = _respuestas_mowa_cache(nombre, key, cid, campana.get("creation_date"))
    if not isinstance(data, dict) or not isinstance(data.get("responses"), list):
        raise MowaError("Las respuestas Mowa tienen un formato inesperado.")
    mensajes = {str(m.get("id")): m for m in campana.get("messages", []) if isinstance(m, dict)}
    salida = []
    for r in data["responses"]:
        if not isinstance(r, dict):
            continue
        envio = mensajes.get(str(r.get("message_id")), {})
        dni = str(envio.get("dni") or "").strip()
        if dni == "0":
            dni = ""
        try:
            cartera_mowa = int(envio.get("cartera_id") or envio.get("cartera") or 0)
        except (TypeError, ValueError):
            cartera_mowa = 0
        recibido_valor = r.get("received_date")
        recibido = _parse_fecha(recibido_valor) if _tiene_hora(recibido_valor) else None
        enviado_valor = envio.get("send_date") or campana.get("send_date")
        enviado_fecha = _parse_fecha(enviado_valor)
        if enviado_fecha is None:
            enviado_valor = envio.get("creation_date") or campana.get("creation_date")
            enviado_fecha = _parse_fecha(enviado_valor)
        if recibido is None:
            # Se muestra la respuesta, pero nunca se marca atendida sin hora.
            fecha_sin_hora = _parse_fecha(recibido_valor)
            fecha_texto = fecha_sin_hora.date().isoformat() if fecha_sin_hora else None
        else:
            fecha_texto = recibido.isoformat(timespec="seconds")
        salida.append({
            "id": str(r.get("id") or ""), "cuenta": nombre,
            "campana_id": cid, "campana": str(campana.get("description") or ""),
            "campana_creacion": str(campana.get("creation_date") or "")[:10] or None,
            "mensaje_id": str(r.get("message_id") or ""),
            "mensaje_enviado": str(envio.get("text") or "") or None,
            "mensaje_enviado_fecha": (enviado_fecha.isoformat(timespec="seconds")
                                      if _tiene_hora(enviado_valor) else enviado_fecha.date().isoformat())
                                      if enviado_fecha else None,
            "mensaje_enviado_estado": str(envio.get("label_status") or "") or None,
            "telefono": str(r.get("msisdn") or envio.get("msisdn") or ""),
            "texto": str(r.get("text") or ""), "recibido": fecha_texto,
            "estado_mowa_codigo": r.get("status"),
            "estado_mowa_etiqueta": str(r.get("label_status") or "") or None,
            "dni": dni, "cartera_mowa": cartera_mowa,
            "cliente": None, "idcliente": None, "idcartera": None,
            "gestion_posterior": None, "gestion_posterior_texto": None,
            "gestion_posterior_id": None, "gestion_posterior_tipo": None,
            "gestion_posterior_indicador": None, "gestiones_posteriores": 0, "intentos_noc": 0,
            "respuesta_crm": None, "respuesta_crm_usuario": None, "estado": "SIN_VINCULAR",
            "motivo": "El envío no trae un identificador de cliente verificable." if not dni else None,
        })
    return salida


def _parse_fecha(valor: Any) -> datetime | None:
    if isinstance(valor, datetime):
        return valor.replace(tzinfo=None)
    if isinstance(valor, date):
        return datetime.combine(valor, time.min)
    if not valor:
        return None
    try:
        fecha = datetime.fromisoformat(str(valor).strip().replace("Z", "+00:00"))
        return fecha.astimezone(ZoneInfo("America/Lima")).replace(tzinfo=None) if fecha.tzinfo else fecha
    except ValueError:
        return None


def _tiene_hora(valor: Any) -> bool:
    return isinstance(valor, datetime) or bool(re.search(r"[T ]\d{2}:\d{2}", str(valor or "")))


def _fecha_gestion(fecha: Any, hora: Any) -> datetime | None:
    base = _parse_fecha(fecha)
    if base is None:
        return None
    if isinstance(hora, datetime):
        return datetime.combine(base.date(), hora.time())
    if isinstance(hora, time):
        return datetime.combine(base.date(), hora)
    if hora is not None:
        try:
            hora_valor = time.fromisoformat(str(hora).strip())
            return datetime.combine(base.date(), hora_valor)
        except ValueError:
            pass
    return base if base.time() != time.min else None


# Condiciones de SISCOB (Condicion.Codigo del cliente) que ya no se gestionan por SMS (Hardy, 07/12/2026): el
# cliente se trata como inactivo, no sale en la vista, en el control ni en la bandeja, y se cuenta como oculto.
CONDICIONES_NO_GESTIONABLES = frozenset({"CA"})


def _condicion_excluida(cliente: dict) -> bool:
    return str(cliente.get("condicion") or "").strip().upper() in CONDICIONES_NO_GESTIONABLES


def _cliente_activo(cliente: dict) -> bool:
    return (str(cliente.get("estado_cliente") or "").strip().upper() in ESTADOS_CLIENTE_ACTIVO
            and not _condicion_excluida(cliente))


def _telefono_gestion(valor: Any) -> int | None:
    """Acepta solo el móvil peruano completo que SISCOB guarda en GESTION.telefono."""
    numero = str(valor or "").strip()
    if numero.startswith("+51") and len(numero) == 12:
        numero = numero[3:]
    elif numero.startswith("51") and len(numero) == 11:
        numero = numero[2:]
    return int(numero) if re.fullmatch(r"9\d{8}", numero) else None


# Prioridad de la gestión posterior (04/12/2026, Hardy): el contacto pesa más que el intento.
# CEF > CNE > otro tipo registrado > NOC. Un NOC solo no atiende la respuesta: queda INTENTADA.
PRIORIDAD_GESTION = {"CEF": 1, "CNE": 2, "NOC": 4}
TABLA_RESPUESTAS_CRM = "CobAuto.dbo.CRM_SMS_ENVIO"
_tabla_envio = {"existe": False, "revisado": 0.0}


def _existe_tabla_envio() -> bool:
    """Una vez creada la tabla no se vuelve a preguntar; mientras no exista, se revisa cada 5 minutos."""
    if _tabla_envio["existe"] or reloj.monotonic() - _tabla_envio["revisado"] < 300:
        return _tabla_envio["existe"]
    _tabla_envio["revisado"] = reloj.monotonic()
    try:
        with engine_siscob.connect() as conn:
            _tabla_envio["existe"] = conn.execute(
                text(f"SELECT OBJECT_ID('{TABLA_RESPUESTAS_CRM}', 'U')")).scalar() is not None
    except Exception:
        logger.warning("Respuestas SMS: no se pudo revisar si existe %s.", TABLA_RESPUESTAS_CRM)
    return _tabla_envio["existe"]


def _valores_respuestas(lote: list[dict]) -> tuple[list[str], dict]:
    """Filas (índice, cliente, cartera, teléfono, recepción) que se pueden verificar."""
    entradas = []
    params = {}
    for indice, fila in enumerate(lote):
        if not fila.get("idcliente") or not fila.get("idcartera"):
            continue
        recibido = _parse_fecha(fila.get("recibido")) if _tiene_hora(fila.get("recibido")) else None
        telefono = _telefono_gestion(fila.get("telefono"))
        if recibido is None or telefono is None:
            continue
        entradas.append(f"({indice}, :cliente{indice}, :cartera{indice}, :telefono{indice}, :recibido{indice})")
        params.update({f"cliente{indice}": fila["idcliente"], f"cartera{indice}": fila["idcartera"],
                       f"telefono{indice}": telefono, f"recibido{indice}": recibido})
    return entradas, params


def _consultar_con_tiempo(sql, params) -> list[dict]:
    with engine_siscob.connect() as conn:
        driver = getattr(getattr(conn, "connection", None), "driver_connection", None)
        timeout_anterior = getattr(driver, "timeout", None)
        try:
            if driver is not None:
                driver.timeout = 12
            return [dict(row) for row in conn.execute(sql, params).mappings()]
        finally:
            if driver is not None and timeout_anterior is not None:
                driver.timeout = timeout_anterior


def _gestiones_posteriores(lote: list[dict]) -> dict[int, dict]:
    """Mejor gestión humana posterior a cada respuesta (mismo cliente, cartera y teléfono).

    "Mejor" = CEF, luego CNE, luego otro tipo, luego NOC; dentro del mismo tipo, la más reciente.
    Trae también cuántas gestiones posteriores hay y cuántas son NOC (intentos).
    """
    entradas, params = _valores_respuestas(lote)
    if not entradas:
        return {}
    sql = text(f"""
        SELECT V.Fila, G.IdGestion AS gestion_id, G.Fecha AS gestion_fecha,
               G.Hora AS gestion_hora, G.Gestion AS gestion_texto,
               G.TipoGestion AS gestion_tipo, G.DescripcionIndicador AS gestion_indicador,
               N.Total AS gestiones_posteriores, N.Noc AS intentos_noc,
               U.IdGestion AS gestion_hora_desconocida
        FROM (VALUES {', '.join(entradas)})
             AS V(Fila, IdCliente, IdCartera, Telefono, Recibido)
        OUTER APPLY (
            SELECT TOP (1) G.IdGestion, G.Fecha, G.Hora, G.Gestion,
                   UPPER(LTRIM(RTRIM(I.TipoContacto))) AS TipoGestion,
                   I.DescripcionIndicador
            FROM SISCOB.dbo.GESTION G WITH (NOLOCK)
            LEFT JOIN SISCOB.dbo.Indicador I WITH (NOLOCK) ON I.IdIndicador = G.IdIndicador
            WHERE G.IdCliente = V.IdCliente AND G.IdCartera = V.IdCartera
              AND G.telefono = V.Telefono
              AND G.Fecha >= CONVERT(date, V.Recibido)
              AND (CONVERT(date, G.Fecha) > CONVERT(date, V.Recibido)
                   OR TRY_CONVERT(time, G.Hora) > CONVERT(time, V.Recibido))
            ORDER BY CASE UPPER(LTRIM(RTRIM(I.TipoContacto)))
                         WHEN 'CEF' THEN 1 WHEN 'CNE' THEN 2 WHEN 'NOC' THEN 4 ELSE 3 END,
                     G.Fecha DESC, TRY_CONVERT(time, G.Hora) DESC, G.IdGestion DESC
        ) G
        OUTER APPLY (
            SELECT COUNT(*) AS Total,
                   SUM(CASE WHEN UPPER(LTRIM(RTRIM(I.TipoContacto))) = 'NOC' THEN 1 ELSE 0 END) AS Noc
            FROM SISCOB.dbo.GESTION G WITH (NOLOCK)
            LEFT JOIN SISCOB.dbo.Indicador I WITH (NOLOCK) ON I.IdIndicador = G.IdIndicador
            WHERE G.IdCliente = V.IdCliente AND G.IdCartera = V.IdCartera
              AND G.telefono = V.Telefono
              AND G.Fecha >= CONVERT(date, V.Recibido)
              AND (CONVERT(date, G.Fecha) > CONVERT(date, V.Recibido)
                   OR TRY_CONVERT(time, G.Hora) > CONVERT(time, V.Recibido))
        ) N
        OUTER APPLY (
            SELECT TOP (1) G.IdGestion
            FROM SISCOB.dbo.GESTION G WITH (NOLOCK)
            WHERE G.IdCliente = V.IdCliente AND G.IdCartera = V.IdCartera
              AND G.telefono = V.Telefono AND CONVERT(date, G.Fecha) = CONVERT(date, V.Recibido)
              AND TRY_CONVERT(time, G.Hora) IS NULL
            ORDER BY G.IdGestion
        ) U
    """)
    return {int(row["Fila"]): row for row in _consultar_con_tiempo(sql, params)}


def _respuestas_crm_posteriores(lote: list[dict]) -> dict[int, dict]:
    """Último SMS enviado desde el CRM al mismo cliente y teléfono después de cada respuesta.

    Lo registra /respuestas-mowa/enviar en CRM_SMS_ENVIO. Si la tabla aún no existe, no hay datos.
    No es una gestión SISCOB: solo marca la respuesta como RESPONDIDA_SMS.
    """
    entradas, params = _valores_respuestas(lote)
    if not entradas or not _existe_tabla_envio():
        return {}
    sql = text(f"""
        SELECT V.Fila, E.FechaEnvio AS respuesta_crm, E.Usuario AS respuesta_crm_usuario
        FROM (VALUES {', '.join(entradas)})
             AS V(Fila, IdCliente, IdCartera, Telefono, Recibido)
        CROSS APPLY (
            SELECT TOP (1) E.FechaEnvio, E.Usuario
            FROM {TABLA_RESPUESTAS_CRM} E WITH (NOLOCK)
            WHERE E.IdCliente = V.IdCliente AND E.IdCartera = V.IdCartera
              AND E.Telefono = CONVERT(varchar(20), V.Telefono) AND E.FechaEnvio > V.Recibido
            ORDER BY E.FechaEnvio DESC
        ) E
    """)
    try:
        return {int(row["Fila"]): row for row in _consultar_con_tiempo(sql, params)}
    except Exception:
        logger.warning("Respuestas SMS: no se pudo leer %s; se omite RESPONDIDA_SMS.", TABLA_RESPUESTAS_CRM)
        return {}


def registrar_respuesta_crm(resultado: dict, usuario: str, cuenta: str, campana_id: int,
                            respuesta_id: int, mensaje_id: int) -> bool:
    """Guarda el SMS que un usuario envió desde el CRM. Si falla, el envío ya ocurrió: solo se registra en el log."""
    try:
        with engine_siscob.begin() as conn:
            conn.execute(text(f"""
                IF OBJECT_ID('{TABLA_RESPUESTAS_CRM}', 'U') IS NOT NULL
                INSERT INTO {TABLA_RESPUESTAS_CRM}
                    (Cuenta, CampaignIdOrigen, RespuestaId, MessageIdOrigen, IdCartera, IdCliente, Telefono,
                     Texto, MowaMensajeId, MowaCampaignId, Usuario, FechaEnvio)
                VALUES (:cuenta, :campana, :respuesta, :mensaje, :cartera, :cliente, :telefono,
                        :texto, :mowa_mensaje, :mowa_campana, :usuario, :fecha)"""), {
                "cuenta": cuenta, "campana": int(campana_id), "respuesta": int(respuesta_id),
                "mensaje": int(mensaje_id), "cartera": int(resultado["idcartera"]),
                "cliente": int(resultado["idcliente"]), "telefono": str(resultado["telefono"]),
                "texto": resultado["texto"], "mowa_mensaje": str(resultado["mensaje_id"]),
                "mowa_campana": str(resultado["campana_id"]), "usuario": str(usuario or "")[:50],
                "fecha": _parse_fecha(resultado.get("fecha")) or datetime.now(ZoneInfo("America/Lima")).replace(tzinfo=None),
            })
        return True
    except Exception:
        logger.exception("Respuestas SMS: el SMS se envió pero no se pudo registrar en %s", TABLA_RESPUESTAS_CRM)
        return False


def _enriquecer_clientes(filas: list[dict], carteras_permitidas: set[int] | None):
    # Consultas acotadas por DNI y carteras posibles de cada cuenta. 400 filas por lote
    # dejan los parámetros muy por debajo del límite de 2 100 de SQL Server.
    for inicio in range(0, len(filas), LOTE_SISCOB):
        lote = filas[inicio:inicio + LOTE_SISCOB]
        dnis = sorted({r["dni"] for r in lote if r["dni"]})
        # Consultar todas las carteras candidatas antes de decidir si el DNI
        # identifica a un único cliente. La restricción del usuario se aplica
        # antes de devolver filas, nunca para fabricar una coincidencia única.
        carteras = sorted({c for r in lote for c in CUENTAS[r["cuenta"]]})
        if not dnis or not carteras:
            continue
        params = {f"d{i}": d for i, d in enumerate(dnis)}
        params.update({f"c{i}": c for i, c in enumerate(carteras)})
        dni_sql = ", ".join(f":d{i}" for i in range(len(dnis)))
        cartera_sql = ", ".join(f":c{i}" for i in range(len(carteras)))
        # La vinculación precede a la búsqueda de gestiones: cada respuesta
        # necesita su propio teléfono y su hora de recepción.
        sql = text(f"""
            SELECT CL.Dni AS dni, CL.IdCliente AS idcliente,
                   CL.IdCartera AS idcartera, CL.NombreCliente AS cliente,
                   UPPER(LTRIM(RTRIM(ISNULL(CL.Estado, '')))) AS estado_cliente,
                   UPPER(LTRIM(RTRIM(ISNULL(CO.Codigo, '')))) AS condicion
            FROM SISCOB.dbo.CLIENTE CL WITH(NOLOCK)
            LEFT JOIN SISCOB.dbo.Condicion CO WITH(NOLOCK) ON CO.IdCondicion = CL.IdCondicion
            WHERE CL.Dni IN ({dni_sql}) AND CL.IdCartera IN ({cartera_sql})
        """)
        with engine_siscob.connect() as conn:
            # Evita que una consulta SISCOB lenta mantenga la vista esperando
            # indefinidamente después de terminar la parte de Mowa.
            driver = getattr(getattr(conn, "connection", None), "driver_connection", None)
            timeout_anterior = getattr(driver, "timeout", None)
            try:
                if driver is not None:
                    driver.timeout = 12
                clientes = [dict(row) for row in conn.execute(sql, params).mappings()]
            finally:
                if driver is not None and timeout_anterior is not None:
                    driver.timeout = timeout_anterior
        por_dni: dict[str, list[dict]] = {}
        for cliente in clientes:
            por_dni.setdefault(str(cliente["dni"]).strip(), []).append(cliente)
        for fila in lote:
            if not fila["dni"]:
                continue
            opciones = [c for c in por_dni.get(fila["dni"], [])
                        if int(c["idcartera"]) in CUENTAS[fila["cuenta"]]
                        if not fila["cartera_mowa"] or int(c["idcartera"]) == fila["cartera_mowa"]]
            activas = [c for c in opciones if _cliente_activo(c)]
            if opciones and not activas:
                # Todos los candidatos están inactivos: sea cual sea el cliente
                # real, ya no se gestiona. Se excluye de la vista.
                condicion = any(_condicion_excluida(c) for c in opciones)
                fila.update(estado="INACTIVO",
                            motivo=("Cliente con condición CA en SISCOB." if condicion
                                    else "Cliente inactivo en SISCOB."),
                            excluido_por_condicion=condicion,
                            carteras_inactivas=sorted({int(c["idcartera"]) for c in opciones}))
                continue
            # Un mismo DNI puede tener un registro inactivo anterior y uno
            # activo en la MISMA cartera; ahí el activo es el vigente. Si los
            # candidatos están en carteras distintas no se elige por estado.
            if (len(activas) == 1 and len(opciones) > 1
                    and {int(c["idcartera"]) for c in opciones} == {int(activas[0]["idcartera"])}):
                opciones = activas
            if len(opciones) != 1:
                fila["motivo"] = ("Cliente no encontrado en la cartera de esta cuenta."
                                  if not opciones else "Identificador asociado a varios clientes; requiere revisión.")
                continue
            cliente = opciones[0]
            fila.update(cliente=str(cliente["cliente"] or ""), idcliente=cliente["idcliente"],
                        idcartera=int(cliente["idcartera"]))
            fila["vinculo"] = ("Cartera Mowa y DNI" if fila["cartera_mowa"]
                               else "Cuenta Mowa y DNI únicos en SISCOB")
        gestiones = _gestiones_posteriores(lote)
        respuestas_crm = _respuestas_crm_posteriores(lote)
        for indice, fila in enumerate(lote):
            if not fila.get("idcliente"):
                continue
            crm = respuestas_crm.get(indice) or {}
            fila["respuesta_crm"] = (_parse_fecha(crm["respuesta_crm"]).isoformat(timespec="seconds")
                                     if crm.get("respuesta_crm") else None)
            fila["respuesta_crm_usuario"] = crm.get("respuesta_crm_usuario")
            if not _tiene_hora(fila.get("recibido")) or _parse_fecha(fila.get("recibido")) is None:
                fila.update(estado="SIN_VERIFICAR", motivo="Mowa no entregó una hora de recepción válida.")
            elif _telefono_gestion(fila.get("telefono")) is None:
                fila.update(estado="SIN_VERIFICAR", motivo="El teléfono del SMS no permite verificar gestiones.")
            else:
                gestion = gestiones.get(indice) or {}
                if gestion.get("gestion_hora_desconocida"):
                    fila.update(estado="SIN_VERIFICAR", motivo="Hay una gestión del mismo día sin hora verificable.")
                elif gestion.get("gestion_id"):
                    momento = _fecha_gestion(gestion["gestion_fecha"], gestion["gestion_hora"])
                    fecha = _parse_fecha(gestion["gestion_fecha"])
                    tipo = gestion.get("gestion_tipo")
                    fila.update(estado="INTENTADA" if tipo == "NOC" else "ATENDIDA",
                                gestion_posterior=(momento.isoformat(timespec="seconds") if momento
                                                   else fecha.date().isoformat()),
                                gestion_posterior_id=gestion["gestion_id"],
                                gestion_posterior_texto=gestion.get("gestion_texto"),
                                gestion_posterior_tipo=tipo if tipo in ("CEF", "CNE", "NOC") else None,
                                gestion_posterior_indicador=gestion.get("gestion_indicador"),
                                gestiones_posteriores=int(gestion.get("gestiones_posteriores") or 1),
                                intentos_noc=int(gestion.get("intentos_noc") or (1 if tipo == "NOC" else 0)),
                                motivo=None)
                elif fila["respuesta_crm"]:
                    fila.update(estado="RESPONDIDA_SMS",
                                motivo="Se respondió por SMS desde el CRM; falta registrar la gestión en SISCOB.")
                else:
                    fila.update(estado="PENDIENTE", motivo=None)


def consultar_respuestas(desde: date, hasta: date, carteras_permitidas: set[int] | None,
                        cuenta: str | None = None, offset: int = 0,
                        snapshot_token: str | None = None, usuario_id: str = ""):
    cuentas = _cuentas_reportables(carteras_permitidas)
    if cuenta:
        cuentas = [item for item in cuentas if item[0] == cuenta]
    criterio = _criterio_snapshot(desde, hasta, cuenta, carteras_permitidas, usuario_id)
    ms_busqueda = 0
    if snapshot_token:
        snapshot = _leer_snapshot(snapshot_token, criterio)
    else:
        if offset:
            raise SnapshotNoDisponible("La siguiente página requiere la consulta inicial.")
        t_busqueda = reloj.perf_counter()
        campanas, busqueda_advertencias = _buscar_campanas(cuentas, desde, hasta)
        ms_busqueda = round((reloj.perf_counter() - t_busqueda) * 1000)
        snapshot_token = _guardar_snapshot(criterio, campanas, busqueda_advertencias)
        snapshot = {"campanas": campanas, "advertencias": busqueda_advertencias}
    total_campanas = len(snapshot["campanas"])
    campanas = snapshot["campanas"][offset:offset + MAX_CAMPANAS]
    siguiente_offset = offset + len(campanas) if offset + len(campanas) < total_campanas else None
    advertencias = list(snapshot["advertencias"]) if offset == 0 else []
    filas = []
    t_inicio = reloj.perf_counter()
    en_cache = sum(1 for nombre, _, c in campanas if _en_cache_respuestas(nombre, int(c["campaign_id"])))
    pool = ThreadPoolExecutor(max_workers=12)
    try:
        trabajos = {pool.submit(_respuestas_de_campana, *item): (item[0], item[2]["campaign_id"])
                    for item in campanas}
        terminados, pendientes = wait(trabajos, timeout=PRESUPUESTO_RESPUESTAS_SEGUNDOS)
        for trabajo in terminados:
            try:
                filas.extend(trabajo.result())
            except MowaError as exc:
                cuenta_error, cid = trabajos[trabajo]
                advertencias.append(f"{cuenta_error}, campaña {cid}: {exc}")
        if pendientes:
            advertencias.append(f"{len(pendientes)} campañas no respondieron a tiempo. Consulta un rango menor o una cuenta.")
            for trabajo in pendientes:
                trabajo.cancel()
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    t_mowa = reloj.perf_counter()
    campanas_con_respuesta = len({(r["cuenta"], r["campana_id"]) for r in filas})
    # Cada respuesta es única dentro de una cuenta. No colapsar respuestas
    # diferentes del mismo teléfono o cliente.
    filas = list({(r["cuenta"], r["campana_id"], r["id"] or
                   (r["mensaje_id"], r["recibido"], r["texto"])): r for r in filas}.values())
    filas, excluidas_inactivas, total_inactivas = clasificar_respuestas(
        filas, carteras_permitidas, advertencias)
    t_siscob = reloj.perf_counter()
    diagnostico = {
        "ms_busqueda_campanas": ms_busqueda,
        "campanas_pagina": len(campanas), "campanas_en_cache": en_cache,
        "campanas_con_respuesta": campanas_con_respuesta,
        "ms_mowa": round((t_mowa - t_inicio) * 1000),
        "ms_siscob": round((t_siscob - t_mowa) * 1000),
    }
    logger.info("Respuestas SMS usuario=%s rango=%s..%s cuenta=%s offset=%s/%s %s respuestas=%s inactivas=%s",
                usuario_id, desde, hasta, cuenta or "todas", offset, total_campanas,
                diagnostico, len(filas), total_inactivas)
    return {"data": filas, "advertencias": advertencias, "excluidas_inactivas": excluidas_inactivas,
            "diagnostico": diagnostico,
            "completo": not snapshot["advertencias"] and not advertencias and siguiente_offset is None,
            "total_campanas": total_campanas, "siguiente_offset": siguiente_offset,
            "snapshot_token": snapshot_token,
            "desde": desde.isoformat(), "hasta": hasta.isoformat(),
            "alcance_carteras": None if carteras_permitidas is None else sorted(carteras_permitidas)}


def clasificar_respuestas(filas: list[dict], carteras_permitidas: set[int] | None,
                          advertencias: list[str]) -> tuple[list[dict], int, int]:
    """Cruza con SISCOB (vínculo, cliente activo, gestión posterior) y filtra por permiso.

    Devuelve (filas visibles ordenadas de la más reciente a la más antigua,
    respuestas ocultas por cliente inactivo en carteras visibles, total de inactivas).
    """
    if filas:
        try:
            _enriquecer_clientes(filas, carteras_permitidas)
        except Exception:
            logger.exception("Respuestas SMS: falló la verificación en SISCOB")
            advertencias.append("No se pudo verificar clientes y gestiones en SISCOB.")
            for fila in filas:
                if fila["dni"]:
                    fila.update(estado="SIN_VERIFICAR", motivo="Sin consulta SISCOB disponible.")
    # Clientes inactivos en SISCOB: no se muestran. Solo se cuentan los de
    # carteras visibles para el usuario.
    inactivas = [r for r in filas if r.get("estado") == "INACTIVO"]
    excluidas = sum(
        1 for r in inactivas
        if carteras_permitidas is None or set(r.get("carteras_inactivas") or ()) & carteras_permitidas)
    # La vista operativa contiene únicamente clientes activos con vínculo
    # confirmado por DNI y cartera. Las filas sin vínculo siguen guardadas.
    filas = [r for r in filas if r.get("estado") != "INACTIVO"
             and r.get("idcliente") and r.get("idcartera")]
    if carteras_permitidas is not None:
        # Una cuenta Mowa puede contener varias carteras. Sin vínculo confirmado
        # no hay forma de demostrar que la respuesta pertenece al usuario.
        filas = [r for r in filas if r["idcartera"] in carteras_permitidas]
    filas.sort(key=lambda r: r["recibido"] or "", reverse=True)
    return filas, excluidas, len(inactivas)


def _verificar_ancla(cuenta: str, campana_id: int, respuesta_id: int, mensaje_id: int,
                    fecha_campana: date,
                    carteras_permitidas: set[int] | None):
    """Valida en las fuentes la respuesta elegida, sin confiar en DNI o celular del navegador."""
    if cuenta not in CUENTAS or (carteras_permitidas is not None
                                 and not set(CUENTAS[cuenta]) & carteras_permitidas):
        raise ValueError("Cuenta SMS no autorizada.")
    key = os.getenv(f"MOWA_KEY_{cuenta}", "").strip()
    if not key:
        raise MowaError("La llave de esta cuenta no está configurada.")
    # Reutiliza la búsqueda de campañas que alimenta la pantalla. El endpoint
    # legacy getMessage no está validado para todas las cuentas del proveedor.
    try:
        candidatas = _campanas(cuenta, key, fecha_campana, fecha_campana)
    except MowaError as exc:
        raise MowaError(f"Verificación de la campaña original: {exc}") from exc
    campana = next((c for _, _, c in candidatas if int(c["campaign_id"]) == campana_id), None)
    if campana is None:
        raise MowaError("La campaña original no apareció en la fecha consultada.")
    origen = next((m for m in campana.get("messages", []) if isinstance(m, dict)
                   and str(m.get("id") or "") == str(mensaje_id)), None)
    if origen is None:
        raise MowaError("El mensaje original no apareció en su campaña.")
    filas = _respuestas_de_campana(cuenta, key, campana)
    fila = next((r for r in filas if r["id"] == str(respuesta_id)
                 and r["mensaje_id"] == str(mensaje_id)), None)
    if fila is None:
        raise ValueError("La respuesta no corresponde al mensaje seleccionado.")
    numero = str(origen.get("msisdn") or "").strip()
    if fila["telefono"] != numero or len(numero) != 9 or not numero.startswith("9") or not numero.isdigit():
        raise ValueError("No se pudo verificar un celular peruano válido para esta respuesta.")
    _enriquecer_clientes([fila], carteras_permitidas)
    if fila["estado"] == "INACTIVO":
        if fila.get("excluido_por_condicion"):
            raise ValueError("El cliente tiene condición CA en SISCOB; ya no se le responde desde aquí.")
        raise ValueError("El cliente está inactivo en SISCOB; ya no se le puede responder desde aquí.")
    if not fila["idcliente"] or (carteras_permitidas is not None
                                  and fila["idcartera"] not in carteras_permitidas):
        raise ValueError("No se pudo vincular la respuesta a un cliente de tu cartera.")
    return key, fila, numero


def enviar_respuesta(cuenta: str, campana_id: int, respuesta_id: int, mensaje_id: int,
                    fecha_campana: date, texto_sms: str,
                    carteras_permitidas: set[int] | None, autorizar_cliente=None) -> dict:
    """Revalida la respuesta y su destinatario en Mowa y SISCOB antes del envío."""
    texto_sms = texto_sms.strip()
    if not texto_sms or len(texto_sms) > 160 or any(ord(c) < 32 for c in texto_sms):
        raise ValueError("Escribe un SMS de 1 a 160 caracteres, en una sola línea.")
    key, fila, numero = _verificar_ancla(
        cuenta, campana_id, respuesta_id, mensaje_id, fecha_campana, carteras_permitidas)
    if autorizar_cliente is not None:
        autorizar_cliente(fila["idcartera"], fila["idcliente"])
    try:
        enviado = _get_json("POST", MOWA_SIMPLE, key,
                            json={"msisdn": numero, "text": texto_sms, "type": 1,
                                  "dni": fila["dni"], "cartera": fila["idcartera"]})
    except MowaError as exc:
        raise MowaError("Mowa no confirmó el envío. Verifica el historial del proveedor antes de reintentar.") from exc
    if not isinstance(enviado, dict) or not enviado.get("id") or not enviado.get("campaign_id"):
        raise MowaError("Mowa no confirmó el envío. Verifica el historial del proveedor antes de reintentar.")
    fecha_envio = _parse_fecha(enviado.get("creation_date"))
    return {"mensaje_id": str(enviado["id"]), "campana_id": str(enviado["campaign_id"]),
            "fecha": fecha_envio.isoformat(timespec="seconds") if fecha_envio else None,
            "estado_codigo": enviado.get("status"), "estado_etiqueta": enviado.get("label_status"),
            "texto": texto_sms, "telefono": numero, "idcliente": fila["idcliente"],
            "idcartera": fila["idcartera"], "cuenta": cuenta}


def _fecha_evento_mowa(valor: Any) -> str | None:
    fecha = _parse_fecha(valor)
    if not fecha:
        return None
    return fecha.isoformat(timespec="seconds") if _tiene_hora(valor) else fecha.date().isoformat()


def consultar_historial(cuenta: str, campana_id: int, respuesta_id: int, mensaje_id: int,
                       fecha_campana: date, desde: date, hasta: date,
                       carteras_permitidas: set[int] | None, autorizar_cliente=None) -> dict:
    """Historial de la cuenta y el celular verificados, limitado al rango de campañas."""
    key, fila, numero = _verificar_ancla(
        cuenta, campana_id, respuesta_id, mensaje_id, fecha_campana, carteras_permitidas)
    if autorizar_cliente is not None:
        autorizar_cliente(fila["idcartera"], fila["idcliente"])
    try:
        campanas = _campanas(cuenta, key, desde, hasta, telefono=numero)
    except MowaError as exc:
        if exc.status_code not in (400, 404, 422):
            raise MowaError(f"Búsqueda del historial por celular: {exc}", exc.status_code) from exc
        # Algunas cuentas rechazan filtros combinados. Reutilizar la búsqueda
        # por semanas que ya usa la vista, y filtrar DNI/cartera/celular aquí.
        campanas = []
        bloque_desde = desde
        try:
            while bloque_desde <= hasta:
                bloque_hasta = min(bloque_desde + timedelta(days=6), hasta)
                campanas.extend(_campanas(cuenta, key, bloque_desde, bloque_hasta))
                bloque_desde = bloque_hasta + timedelta(days=1)
        except MowaError as fallback_exc:
            raise MowaError(f"Búsqueda del historial por fechas: {fallback_exc}",
                            fallback_exc.status_code) from fallback_exc
    campanas.sort(key=lambda item: (str(item[2].get("creation_date") or ""),
                                    int(item[2]["campaign_id"])), reverse=True)
    advertencias = []
    if len(campanas) > MAX_CAMPANAS_HISTORIAL:
        advertencias.append("Hay más campañas de este celular que las mostradas. Acota el rango.")
        campanas = campanas[:MAX_CAMPANAS_HISTORIAL]
    eventos = []
    consultas = []
    for _, _, campana in campanas:
        mensajes = {}
        for m in campana.get("messages", []):
            if not isinstance(m, dict) or str(m.get("dni") or "").strip() != fila["dni"]:
                continue
            if str(m.get("msisdn") or "").strip() != numero:
                continue
            try:
                cartera_mensaje = int(m.get("cartera_id") or m.get("cartera") or 0)
            except (TypeError, ValueError):
                continue
            if cartera_mensaje != fila["idcartera"] and not (
                cartera_mensaje == 0 and len(CUENTAS[cuenta]) == 1):
                continue
            mid = str(m.get("id") or "")
            if not mid:
                continue
            mensajes[mid] = m
            eventos.append({"lado": "nosotros", "id": mid, "campana_id": campana["campaign_id"],
                            "texto": str(m.get("text") or ""), "fecha": _fecha_evento_mowa(
                                m.get("send_date") or m.get("creation_date")
                                or campana.get("send_date") or campana.get("creation_date")),
                            "estado": m.get("label_status"), "telefono": numero, "cuenta": cuenta})
        if mensajes:
            consultas.append((int(campana["campaign_id"]), campana.get("creation_date"), mensajes))
    pool = ThreadPoolExecutor(max_workers=8)
    try:
        trabajos = {pool.submit(_respuestas_mowa_cache, cuenta, key, cid, creacion):
                    (cid, mensajes) for cid, creacion, mensajes in consultas}
        terminados, pendientes = wait(trabajos, timeout=PRESUPUESTO_RESPUESTAS_SEGUNDOS)
        for trabajo in terminados:
            cid, mensajes = trabajos[trabajo]
            try:
                data, _ = trabajo.result()
                if not isinstance(data, dict) or not isinstance(data.get("responses"), list):
                    raise MowaError("Formato de respuestas inesperado.")
                for r in data["responses"]:
                    if not isinstance(r, dict) or str(r.get("message_id") or "") not in mensajes:
                        continue
                    if str(r.get("msisdn") or "").strip() != numero:
                        continue
                    eventos.append({"lado": "cliente", "id": str(r.get("id") or ""),
                                    "campana_id": cid, "texto": str(r.get("text") or ""),
                                    "fecha": _fecha_evento_mowa(r.get("received_date")),
                                    "estado": r.get("label_status"), "telefono": numero,
                                    "cuenta": cuenta})
            except MowaError:
                advertencias.append(f"No se pudo leer la campaña {cid}.")
        if pendientes:
            advertencias.append(f"{len(pendientes)} campañas excedieron el tiempo de espera.")
            for trabajo in pendientes:
                trabajo.cancel()
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    eventos = list({(e["cuenta"], e["campana_id"], e["lado"], e["id"]): e for e in eventos}.values())
    return {"eventos": eventos, "advertencias": advertencias, "completo": not advertencias,
            "idcliente": fila["idcliente"], "idcartera": fila["idcartera"]}
