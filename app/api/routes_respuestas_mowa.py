"""Vista autenticada de respuestas recibidas por Mowa."""

import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Dict
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.core import autorizacion_carteras as autorizacion
from app.core.auth_dependencies import requiere_clave_definitiva
from app.core.db_siscob import engine_siscob
from app.core.permisos_vistas import exigir_vista
from app.services.respuestas_mowa_service import (
    CUENTAS, NOMBRES_CUENTAS, MowaError, SnapshotNoDisponible,
    cuenta_reportable, _cuentas_reportables,
    consultar_respuestas, consultar_historial, enviar_respuesta, registrar_respuesta_crm,
)
from app.services.respuestas_mowa_export import generar_excel_respuestas
from app.services import respuestas_sms_tabla as tabla
from app.services import respuestas_sms_sync as sync_sms
from app.services import asignaciones_cliente_service as asignaciones
from app.services.respuestas_sms_sync import ahora_lima


router = APIRouter()
logger = logging.getLogger(__name__)
_carga_manual_local = Lock()


class EnvioSms(BaseModel):
    cuenta: str
    campana_id: int = Field(gt=0)
    respuesta_id: int = Field(gt=0)
    mensaje_id: int = Field(gt=0)
    fecha_campana: date
    texto: str = Field(min_length=1, max_length=160)


class ExportacionSms(BaseModel):
    desde: date
    hasta: date
    cuenta: str | None = None
    estado_filtro: str | None = None
    tipo_gestion_filtro: str | None = Field(default=None, max_length=20)
    agente_filtro: str | None = Field(default=None, max_length=120)
    etiqueta_rango: str | None = Field(default=None, max_length=40)
    completo: bool
    advertencias: list[str] = Field(default_factory=list, max_length=1000)
    conversaciones: list[dict] = Field(min_length=1, max_length=20000)


class ActualizacionSms(BaseModel):
    dias: int = Field(default=7, ge=1, le=60)


class AsignacionCliente(BaseModel):
    idcartera: int = Field(gt=0)
    idcliente: int = Field(gt=0)
    agente_usuario: str = Field(min_length=1, max_length=50)


class ClienteAsignable(BaseModel):
    idcartera: int = Field(gt=0)
    idcliente: int = Field(gt=0)


class AsignacionLote(BaseModel):
    clientes: list[ClienteAsignable] = Field(min_length=1, max_length=500)
    agente_usuario: str = Field(min_length=1, max_length=50)


def _es_agente(usuario: Dict) -> bool:
    return autorizacion.perfil(usuario) == "GESTOR"


def _puede_asignar(usuario: Dict) -> bool:
    return autorizacion.es_supervisor(usuario) or autorizacion.tiene_vision_global(usuario)


def _exigir_consulta_general(usuario: Dict) -> None:
    if _es_agente(usuario):
        raise autorizacion.prohibido("Tu perfil solo puede consultar su bandeja asignada.")


def _autorizar_cliente_agente(usuario: Dict):
    if not _es_agente(usuario):
        return None
    def validar(idcartera: int, idcliente: int):
        if not asignaciones.pertenece(asignaciones.TIPO_RESPUESTA_SMS,
                                      idcartera, idcliente, str(usuario.get("dni") or "")):
            raise PermissionError("Este cliente ya no está asignado a tu bandeja.")
    return validar


ESTADOS_SIN_ATENDER = {"PENDIENTE", "INTENTADA", "RESPONDIDA_SMS"}


def _mapa_asignaciones(carteras: set[int] | None) -> tuple[dict, str | None]:
    """{(idcartera, idcliente): asignación vigente} para poner el agente en los Excel. Si falla la lectura, el
    Excel sale igual, con un aviso (la asignación no debe impedir descargar)."""
    try:
        filas = asignaciones.listar(asignaciones.TIPO_RESPUESTA_SMS, carteras)
    except Exception:
        logger.exception("No se pudo leer las asignaciones SMS para el Excel")
        return {}, "No se pudo leer a quién está asignado cada cliente; la columna «Asignado a» quedó vacía."
    return {(int(a["idcartera"]), int(a["idcliente"])): a for a in filas}, None


def _exigir_actualizacion_sms(usuario: Dict) -> None:
    exigir_vista(usuario, "respuestas_mowa")
    if not autorizacion.tiene_vision_global(usuario):
        raise autorizacion.prohibido("Solo administradores y jefes pueden actualizar las respuestas SMS.")


def _ejecutar_actualizacion_sms(desde: date, dni: str) -> None:
    try:
        sync_sms.ejecutar(engine_siscob, tipo="MANUAL", desde=desde)
    except Exception:
        logger.exception("Error en actualización manual SMS usuario=%s", dni)
    finally:
        _carga_manual_local.release()


@router.get("")
def vista_respuestas_mowa():
    root = Path(__file__).resolve().parents[2]
    return FileResponse(root / "frontend" / "views" / "respuestas_mowa.html")


@router.get("/opciones")
def opciones_respuestas_mowa(usuario: Dict = Depends(requiere_clave_definitiva)):
    exigir_vista(usuario, "respuestas_mowa")
    autorizacion.exigir_no_monitor_calidad(usuario)
    carteras = autorizacion.carteras_permitidas(usuario)
    return {
        "alcance_carteras": None if carteras is None else sorted(carteras),
        "puede_actualizar": autorizacion.tiene_vision_global(usuario),
        "modo": "BANDEJA" if _es_agente(usuario) else "GENERAL",
        "puede_asignar": _puede_asignar(usuario),
        "cuentas": [
            {"id": nombre, "nombre": NOMBRES_CUENTAS[nombre],
             "carteras": sorted(candidatas if carteras is None else set(candidatas) & carteras)}
            for nombre, candidatas, _ in _cuentas_reportables(carteras)
        ],
    }


@router.get("/sincronizacion")
async def estado_actualizacion_sms(usuario: Dict = Depends(requiere_clave_definitiva)):
    _exigir_actualizacion_sms(usuario)
    try:
        return await run_in_threadpool(tabla.estado_carga)
    except Exception:
        logger.exception("Error consultando estado de actualización SMS usuario=%s", usuario.get("dni"))
        raise HTTPException(status_code=503, detail="No se pudo consultar la actualización SMS.")


@router.post("/sincronizacion", status_code=202)
async def iniciar_actualizacion_sms(
    payload: ActualizacionSms, background_tasks: BackgroundTasks,
    usuario: Dict = Depends(requiere_clave_definitiva),
):
    _exigir_actualizacion_sms(usuario)
    try:
        estado = await run_in_threadpool(tabla.estado_carga)
    except Exception:
        logger.exception("Error verificando actualización SMS usuario=%s", usuario.get("dni"))
        raise HTTPException(status_code=503, detail="No se pudo verificar la carga SMS.")
    if estado["en_curso"] or not _carga_manual_local.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Ya hay una actualización SMS en curso.")
    hoy = ahora_lima().date()
    desde = hoy - timedelta(days=payload.dias - 1)
    try:
        background_tasks.add_task(_ejecutar_actualizacion_sms, desde, str(usuario.get("dni") or ""))
    except Exception:
        _carga_manual_local.release()
        raise
    logger.info("Actualización SMS solicitada usuario=%s desde=%s", usuario.get("dni"), desde)
    return {"aceptada": True, "id_anterior": estado["id"],
            "desde": desde.isoformat(), "hasta": hoy.isoformat()}


@router.get("/consultar")
async def respuestas_mowa(
    desde: date = Query(...), hasta: date = Query(...),
    cuenta: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0, le=100000),
    snapshot_token: str | None = Query(default=None, max_length=80),
    usuario: Dict = Depends(requiere_clave_definitiva),
):
    exigir_vista(usuario, "respuestas_mowa")
    autorizacion.exigir_no_monitor_calidad(usuario)
    _exigir_consulta_general(usuario)
    if hasta < desde or hasta - desde > timedelta(days=6) or hasta > datetime.now(ZoneInfo("America/Lima")).date():
        raise HTTPException(status_code=400, detail="Selecciona un rango de hasta 7 días, sin fechas futuras.")
    carteras = autorizacion.carteras_permitidas(usuario)
    if carteras is not None and not carteras:
        raise autorizacion.prohibido()
    if cuenta and not cuenta_reportable(cuenta):
        raise HTTPException(status_code=400, detail="Cuenta SMS no válida.")
    if cuenta and carteras is not None and not set(CUENTAS[cuenta]) & carteras:
        raise autorizacion.prohibido()
    try:
        return await run_in_threadpool(consultar_respuestas, desde, hasta, carteras, cuenta,
                                       offset, snapshot_token, usuario.get("dni") or "")
    except SnapshotNoDisponible as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception:
        logger.exception("Error consultando respuestas Mowa usuario=%s", usuario.get("dni"))
        raise HTTPException(status_code=503, detail="No se pudo verificar las respuestas y gestiones. Intenta nuevamente.")


MAX_CARTERAS_EN_NOMBRE = 5


def nombre_excel_sms(base: str, carteras, parcial: bool, rango: str = "",
                     ahora: datetime | None = None) -> str:
    """Nombre único y descriptivo: base, carteras del contenido, rango y fecha-hora de generación.

    Ej.: SMS_sin_atender_C124_20261120_100512.xlsx
         Respuestas_SMS_C126-128_2026-11-19_a_2026-11-20_20261120_100512_PARCIAL.xlsx
    La hora con segundos evita que el navegador agregue (1), (2) al descargar varias veces.
    """
    ids = sorted({int(c) for c in carteras if str(c or "").strip().isdigit()})
    if not ids:
        pieza = ""
    elif len(ids) <= MAX_CARTERAS_EN_NOMBRE:
        pieza = "C" + "-".join(map(str, ids))
    else:
        pieza = "Varias_carteras"
    hora = (ahora or ahora_lima()).strftime("%Y%m%d_%H%M%S")
    nombre = "_".join(p for p in (base, pieza, rango, hora) if p)
    return f"{nombre}{'_PARCIAL' if parcial else ''}.xlsx"


def _carteras_y_cuenta(usuario: Dict, cuenta: str | None):
    exigir_vista(usuario, "respuestas_mowa")
    autorizacion.exigir_no_monitor_calidad(usuario)
    _exigir_consulta_general(usuario)
    carteras = autorizacion.carteras_permitidas(usuario)
    if carteras is not None and not carteras:
        raise autorizacion.prohibido()
    if cuenta and not cuenta_reportable(cuenta):
        raise HTTPException(status_code=400, detail="Cuenta SMS no válida.")
    if cuenta and carteras is not None and not set(CUENTAS[cuenta]) & carteras:
        raise autorizacion.prohibido()
    return carteras


@router.get("/recibidas")
async def respuestas_recibidas(
    desde: date = Query(...), hasta: date = Query(...),
    cuenta: str | None = Query(default=None),
    usuario: Dict = Depends(requiere_clave_definitiva),
):
    """Respuestas recibidas en el rango (fecha de recepción), leídas de CobAuto."""
    carteras = _carteras_y_cuenta(usuario, cuenta)
    if hasta < desde or hasta - desde > timedelta(days=30) or hasta > datetime.now(ZoneInfo("America/Lima")).date():
        raise HTTPException(status_code=400, detail="Selecciona un rango de hasta 31 días, sin fechas futuras.")
    try:
        return await run_in_threadpool(tabla.consultar_recibidas, desde, hasta, carteras, cuenta)
    except Exception:
        logger.exception("Error consultando respuestas SMS de la tabla usuario=%s", usuario.get("dni"))
        raise HTTPException(status_code=503, detail="No se pudo consultar las respuestas SMS. Intenta nuevamente.")


@router.get("/sin-atender")
async def resumen_sin_atender(cuenta: str | None = Query(default=None),
                              usuario: Dict = Depends(requiere_clave_definitiva)):
    """Clientes activos con respuestas sin gestión posterior, sin límite de fecha."""
    carteras = _carteras_y_cuenta(usuario, cuenta)
    try:
        resultado = await run_in_threadpool(tabla.sin_atender, carteras, cuenta)
    except Exception:
        logger.exception("Error calculando respuestas SMS sin atender usuario=%s", usuario.get("dni"))
        raise HTTPException(status_code=503, detail="No se pudo calcular los clientes sin atender.")
    resultado.pop("grupos", None)
    return resultado


@router.get("/sin-atender/detalle")
async def detalle_sin_atender(cartera: int = Query(..., gt=0),
                             cuenta: str | None = Query(default=None),
                             usuario: Dict = Depends(requiere_clave_definitiva)):
    """Pendientes acumulados de una cartera autorizada, para abrirlos desde el gráfico."""
    carteras = _carteras_y_cuenta(usuario, cuenta)
    if carteras is not None and cartera not in carteras:
        raise autorizacion.prohibido()
    try:
        return await run_in_threadpool(tabla.sin_atender, carteras, cuenta, cartera)
    except Exception:
        logger.exception("Error consultando pendientes SMS cartera=%s usuario=%s", cartera, usuario.get("dni"))
        raise HTTPException(status_code=503, detail="No se pudo consultar los pendientes de la cartera.")


@router.get("/bandeja")
async def bandeja_sms(usuario: Dict = Depends(requiere_clave_definitiva)):
    """Clientes asignados al agente: por atender y atendidos (mientras sigan asignados)."""
    exigir_vista(usuario, "respuestas_mowa")
    if not _es_agente(usuario):
        raise autorizacion.prohibido("La bandeja personal corresponde a los agentes.")
    carteras = autorizacion.carteras_permitidas(usuario)
    if not carteras:
        raise autorizacion.prohibido()
    try:
        return await run_in_threadpool(tabla.bandeja_asignada, carteras, str(usuario.get("dni") or ""))
    except Exception:
        logger.exception("Error cargando bandeja SMS usuario=%s", usuario.get("dni"))
        raise HTTPException(status_code=503, detail="No se pudo cargar tu bandeja SMS.")


@router.get("/asignaciones")
async def asignaciones_sms(usuario: Dict = Depends(requiere_clave_definitiva)):
    exigir_vista(usuario, "respuestas_mowa")
    if not _puede_asignar(usuario):
        raise autorizacion.prohibido("Solo supervisores y jefes pueden asignar clientes.")
    carteras = autorizacion.carteras_permitidas(usuario)
    try:
        agentes = await run_in_threadpool(asignaciones.listar_agentes, carteras)
        actuales = await run_in_threadpool(asignaciones.listar,
                                            asignaciones.TIPO_RESPUESTA_SMS, carteras)
        return {"agentes": agentes, "asignaciones": actuales}
    except Exception:
        logger.exception("Error listando asignaciones SMS usuario=%s", usuario.get("dni"))
        raise HTTPException(status_code=503, detail="No se pudo cargar la asignación de clientes.")


def _control_asignaciones(pendientes: dict, actuales: list[dict], agentes: list[dict],
                          idcartera: int | None, agente: str | None) -> dict:
    """Resume clientes únicos por atender (sin gestión, intentado NOC, respondido por SMS) y,
    si vienen en ``pendientes["atendidos"]``, los atendidos que siguen asignados. No interpreta la
    asignación como gestión."""
    grupos = [g for g in pendientes["grupos"] if idcartera is None or
              g["filas"][0]["idcartera"] == idcartera]
    atendidos = [g for g in pendientes.get("atendidos", []) if idcartera is None or
                 g["filas"][0]["idcartera"] == idcartera]
    responsables = {(a["idcartera"], a["idcliente"]): a for a in actuales}

    perfiles = {a["usuario"]: a.get("perfil") or "GESTOR" for a in agentes}

    def nueva_fila(usuario, nombre):
        return {"usuario": usuario, "nombre": nombre or usuario,
                "perfil": perfiles.get(usuario, "GESTOR"), "clientes": 0, "respuestas": 0,
                "antiguos": 0, "primera_recepcion": None, "sin_gestion": 0, "intentados": 0,
                "respondidos_sms": 0, "atendidos": 0}

    por_agente: dict[str, dict] = {}
    for a in agentes:
        if idcartera is not None and a["idcartera"] != idcartera:
            continue
        # Los supervisores solo aparecen en el control si tienen clientes asignados.
        if (a.get("perfil") or "GESTOR") != "GESTOR":
            continue
        por_agente.setdefault(a["usuario"], nueva_fila(a["usuario"], a["nombre"]))
    sin_asignar = asignados = antiguos = respuestas = 0
    por_estado = {"PENDIENTE": 0, "INTENTADA": 0, "RESPONDIDA_SMS": 0}
    columna = {"PENDIENTE": "sin_gestion", "INTENTADA": "intentados", "RESPONDIDA_SMS": "respondidos_sms"}
    limite = (ahora_lima().date() - timedelta(days=2)).isoformat()
    seleccionados = []
    for grupo in grupos:
        filas = grupo["filas"]
        primero = filas[0]
        estado = grupo.get("estado") or "PENDIENTE"
        actual = responsables.get((primero["idcartera"], primero["idcliente"]))
        responsable = actual["agente_usuario"] if actual else None
        fecha = min((f.get("recibido") or "") for f in filas)
        viejo = bool(fecha and fecha[:10] <= limite)
        respuestas += len(filas)
        antiguos += int(viejo)
        por_estado[estado] = por_estado.get(estado, 0) + 1
        if responsable:
            asignados += 1
            fila = por_agente.setdefault(responsable, nueva_fila(responsable, actual.get("agente_nombre")))
            fila["clientes"] += 1
            fila["respuestas"] += len(filas)
            fila["antiguos"] += int(viejo)
            fila[columna.get(estado, "sin_gestion")] += 1
            if fecha and (fila["primera_recepcion"] is None or fecha < fila["primera_recepcion"]):
                fila["primera_recepcion"] = fecha
        else:
            sin_asignar += 1
        if agente is not None and (agente == "TODOS" or
            (agente == "SIN_ASIGNAR" and not responsable) or responsable == agente):
            seleccionados.append(grupo)
    atendidos_asignados = 0
    for grupo in atendidos:
        primero = grupo["filas"][0]
        actual = responsables.get((primero["idcartera"], primero["idcliente"]))
        if not actual:
            continue
        atendidos_asignados += 1
        fila = por_agente.setdefault(actual["agente_usuario"],
                                     nueva_fila(actual["agente_usuario"], actual.get("agente_nombre")))
        fila["atendidos"] += 1
    resultado = {"clientes": len(grupos), "respuestas": respuestas, "por_estado": por_estado,
                 "sin_asignar": sin_asignar, "asignados": asignados,
                 "atendidos_asignados": atendidos_asignados,
                 "antiguos": antiguos, "agentes": sorted(por_agente.values(),
                    key=lambda a: (-a["clientes"], a["nombre"].casefold())),
                 "desde": pendientes["desde"], "completo": pendientes["completo"],
                 "advertencias": pendientes["advertencias"],
                 "sincronizacion": pendientes["sincronizacion"]}
    if agente is not None:
        resultado["grupos"] = seleccionados
        resultado["clientes_detalle"] = len(seleccionados)
        resultado["respuestas_detalle"] = sum(len(g["filas"]) for g in seleccionados)
        claves = {(g["filas"][0]["idcartera"], g["filas"][0]["idcliente"])
                  for g in seleccionados}
        resultado["asignaciones"] = [a for a in actuales if
                                     (a["idcartera"], a["idcliente"]) in claves]
    return resultado


@router.get("/control-asignaciones")
async def control_asignaciones_sms(
    cartera: int | None = Query(default=None, gt=0),
    agente: str | None = Query(default=None, max_length=50),
    usuario: Dict = Depends(requiere_clave_definitiva),
):
    exigir_vista(usuario, "respuestas_mowa")
    if not _puede_asignar(usuario):
        raise autorizacion.prohibido("Solo supervisores y jefes pueden ver el control de asignaciones.")
    carteras = autorizacion.carteras_permitidas(usuario)
    if cartera is not None and not autorizacion.cartera_permitida(usuario, cartera):
        raise autorizacion.prohibido()
    if agente is not None and not agente.strip():
        raise HTTPException(status_code=400, detail="Selecciona un agente válido.")
    try:
        pendientes = await run_in_threadpool(tabla.sin_atender, carteras, None, None, True)
        actuales = await run_in_threadpool(asignaciones.listar,
                                           asignaciones.TIPO_RESPUESTA_SMS, carteras)
        agentes = await run_in_threadpool(asignaciones.listar_agentes, carteras)
        return _control_asignaciones(pendientes, actuales, agentes, cartera, agente)
    except Exception:
        logger.exception("Error en control de asignaciones SMS usuario=%s", usuario.get("dni"))
        raise HTTPException(status_code=503, detail="No se pudo cargar el control de asignaciones.")


@router.get("/control-asignaciones/excel")
async def excel_control_asignaciones_sms(
    cartera: int | None = Query(default=None, gt=0),
    agente: str = Query(..., min_length=1, max_length=50),
    usuario: Dict = Depends(requiere_clave_definitiva),
):
    resultado = await control_asignaciones_sms(cartera, agente, usuario)
    hoy = ahora_lima().date().isoformat()
    mapa = {(int(a["idcartera"]), int(a["idcliente"])): a for a in resultado.get("asignaciones", [])}
    datos = {"desde": resultado["desde"], "hasta": hoy, "cuenta": None,
             "estado_filtro": "POR ATENDER", "completo": resultado["completo"],
             "agente_filtro": {"TODOS": "Todos", "SIN_ASIGNAR": "Sin asignar"}.get(agente, agente),
             "advertencias": resultado["advertencias"],
             "conversaciones": resultado["grupos"],
             "etiqueta_rango": "Pendientes acumulados del control de asignaciones",
             "origen": "Clientes activos por atender: sin gestión SISCOB posterior, solo NOC o solo SMS desde el CRM"}
    archivo = await run_in_threadpool(generar_excel_respuestas, datos,
                                      autorizacion.carteras_permitidas(usuario), mapa)
    nombre = nombre_excel_sms("Asignaciones_SMS",
        (f.get("idcartera") for g in resultado["grupos"] for f in g["filas"]),
        not resultado["completo"], hoy)
    return Response(content=archivo,
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@router.put("/asignaciones")
async def asignar_cliente_sms(payload: AsignacionCliente,
                              usuario: Dict = Depends(requiere_clave_definitiva)):
    exigir_vista(usuario, "respuestas_mowa")
    if not _puede_asignar(usuario):
        raise autorizacion.prohibido("Solo supervisores y jefes pueden asignar clientes.")
    if not autorizacion.cartera_permitida(usuario, payload.idcartera):
        raise autorizacion.prohibido()
    try:
        pendientes = await run_in_threadpool(tabla.sin_atender,
            {payload.idcartera}, None, payload.idcartera)
        encontrado = any(g["filas"][0]["idcliente"] == payload.idcliente
                        for g in pendientes["grupos"])
        if not encontrado and not pendientes["completo"]:
            raise HTTPException(status_code=503, detail="No se pudo verificar este pendiente; reintenta la consulta.")
        if not encontrado:
            raise HTTPException(status_code=409, detail="El cliente ya no tiene respuestas SMS pendientes en esta cartera.")
        resultado = await run_in_threadpool(asignaciones.asignar,
            asignaciones.TIPO_RESPUESTA_SMS, payload.idcartera, payload.idcliente,
            payload.agente_usuario, str(usuario.get("dni") or ""))
        logger.info("Asignación SMS usuario=%s cartera=%s cliente=%s agente=%s cambio=%s",
                    usuario.get("dni"), payload.idcartera, payload.idcliente,
                    payload.agente_usuario, resultado["cambio"])
        return resultado
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception:
        logger.exception("Error asignando cliente SMS usuario=%s", usuario.get("dni"))
        raise HTTPException(status_code=503, detail="No se pudo guardar la asignación.")


@router.put("/asignaciones/lote")
async def asignar_clientes_sms(payload: AsignacionLote,
                               usuario: Dict = Depends(requiere_clave_definitiva)):
    exigir_vista(usuario, "respuestas_mowa")
    if not _puede_asignar(usuario):
        raise autorizacion.prohibido("Solo supervisores y jefes pueden asignar clientes.")
    claves = [(c.idcartera, c.idcliente) for c in payload.clientes]
    if len(claves) != len(set(claves)):
        raise HTTPException(status_code=400, detail="Hay clientes repetidos en la selección.")
    carteras = {cartera for cartera, _ in claves}
    if not all(autorizacion.cartera_permitida(usuario, cartera) for cartera in carteras):
        raise autorizacion.prohibido()
    try:
        pendientes = await run_in_threadpool(tabla.sin_atender, carteras)
        disponibles = {(g["filas"][0]["idcartera"], g["filas"][0]["idcliente"])
                       for g in pendientes["grupos"]}
        faltantes = set(claves) - disponibles
        if faltantes:
            if not pendientes["completo"]:
                raise HTTPException(status_code=503, detail="No se pudo verificar todo el lote pendiente; actualiza la consulta.")
            raise HTTPException(status_code=409, detail=f"{len(faltantes)} clientes ya no tienen respuestas SMS pendientes. Actualiza la consulta.")
        guardadas = await run_in_threadpool(asignaciones.asignar_lote,
            asignaciones.TIPO_RESPUESTA_SMS, claves, payload.agente_usuario,
            str(usuario.get("dni") or ""))
        cambios = sum(1 for item in guardadas if item["cambio"])
        logger.info("Asignación SMS en lote usuario=%s total=%s cambios=%s carteras=%s",
                    usuario.get("dni"), len(guardadas), cambios, sorted(carteras))
        return {"total": len(guardadas), "cambios": cambios, "asignaciones": guardadas}
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception:
        logger.exception("Error asignando lote SMS usuario=%s", usuario.get("dni"))
        raise HTTPException(status_code=503, detail="No se pudo guardar el lote de asignaciones.")


@router.get("/sin-atender/excel")
async def excel_sin_atender(cuenta: str | None = Query(default=None),
                            cartera: int | None = Query(default=None, gt=0),
                            estado: str | None = Query(default=None, max_length=20),
                            usuario: Dict = Depends(requiere_clave_definitiva)):
    """``estado``: PENDIENTE (sin gestión), INTENTADA (solo NOC) o RESPONDIDA_SMS; sin él, los tres."""
    carteras = _carteras_y_cuenta(usuario, cuenta)
    if cartera is not None and carteras is not None and cartera not in carteras:
        raise autorizacion.prohibido()
    estado = estado if isinstance(estado, str) and estado else None   # llamado directo (pruebas): sin Query
    if estado is not None and estado not in ESTADOS_SIN_ATENDER:
        raise HTTPException(status_code=400, detail="Estado no reconocido.")
    try:
        resultado = await run_in_threadpool(tabla.sin_atender, carteras, cuenta, cartera)
    except Exception:
        logger.exception("Error generando Excel de SMS sin atender usuario=%s", usuario.get("dni"))
        raise HTTPException(status_code=503, detail="No se pudo generar el Excel de clientes sin atender.")
    hoy = ahora_lima().date().isoformat()
    grupos = [g for g in resultado["grupos"] if estado is None or (g.get("estado") or "PENDIENTE") == estado]
    mapa, aviso = await run_in_threadpool(_mapa_asignaciones, carteras)
    etiqueta = {"PENDIENTE": "SIN GESTIÓN", "INTENTADA": "INTENTADA (SOLO NOC)",
                "RESPONDIDA_SMS": "RESPONDIDA POR SMS"}.get(estado, "POR ATENDER")
    datos = {"desde": resultado["desde"], "hasta": hoy, "cuenta": cuenta,
             "estado_filtro": etiqueta, "completo": resultado["completo"],
             "advertencias": resultado["advertencias"] + ([aviso] if aviso else []), "conversaciones": grupos,
             "etiqueta_rango": "Respuestas recibidas",
             "origen": ("Clientes activos sin ninguna gestión SISCOB posterior a su respuesta (tabla CRM_SMS_RESPUESTA)"
                        if estado == "PENDIENTE" else
                        "Clientes activos por atender: sin gestión SISCOB posterior, solo NOC o solo SMS desde el CRM (tabla CRM_SMS_RESPUESTA)")}
    archivo = await run_in_threadpool(generar_excel_respuestas, datos, carteras, mapa)
    nombre = nombre_excel_sms(
        "SMS_sin_gestion" if estado == "PENDIENTE" else "SMS_sin_atender",
        (f.get("idcartera") for g in grupos for f in g["filas"]),
        not resultado["completo"])
    logger.info("Excel SMS sin atender usuario=%s estado=%s clientes=%s", usuario.get("dni"), estado, len(grupos))
    return Response(content=archivo,
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@router.post("/enviar")
async def enviar_sms_mowa(payload: EnvioSms, usuario: Dict = Depends(requiere_clave_definitiva)):
    exigir_vista(usuario, "respuestas_mowa")
    autorizacion.exigir_no_monitor_calidad(usuario)
    carteras = autorizacion.carteras_permitidas(usuario)
    if carteras is not None and not carteras:
        raise autorizacion.prohibido()
    if payload.cuenta not in CUENTAS or (carteras is not None
                                        and not set(CUENTAS[payload.cuenta]) & carteras):
        raise autorizacion.prohibido()
    if payload.fecha_campana > datetime.now(ZoneInfo("America/Lima")).date():
        raise HTTPException(status_code=400, detail="La fecha de la campaña no puede ser futura.")
    try:
        autorizar_cliente = _autorizar_cliente_agente(usuario)
        resultado = await run_in_threadpool(
            enviar_respuesta, payload.cuenta, payload.campana_id,
            payload.respuesta_id, payload.mensaje_id, payload.fecha_campana,
            payload.texto, carteras, *([autorizar_cliente] if autorizar_cliente else []),
        )
        logger.info("SMS Mowa aceptado usuario=%s cuenta=%s cartera=%s cliente=%s mensaje=%s",
                    usuario.get("dni"), payload.cuenta, resultado["idcartera"],
                    resultado["idcliente"], resultado["mensaje_id"])
        # Queda registrado para que la respuesta pase a RESPONDIDA_SMS. No es una gestión SISCOB.
        resultado["registrado"] = await run_in_threadpool(
            registrar_respuesta_crm, resultado, str(usuario.get("dni") or ""), payload.cuenta,
            payload.campana_id, payload.respuesta_id, payload.mensaje_id)
        return resultado
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise autorizacion.prohibido(str(exc)) from exc
    except MowaError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception:
        logger.exception("Error enviando SMS Mowa usuario=%s", usuario.get("dni"))
        raise HTTPException(status_code=503, detail="No se confirmó el envío. Verifica Mowa antes de reintentar.")


@router.get("/historial")
async def historial_sms_mowa(
    cuenta: str = Query(...), campana_id: int = Query(..., gt=0),
    respuesta_id: int = Query(..., gt=0), mensaje_id: int = Query(..., gt=0),
    fecha_campana: date = Query(...),
    desde: date = Query(...), hasta: date = Query(...),
    usuario: Dict = Depends(requiere_clave_definitiva),
):
    exigir_vista(usuario, "respuestas_mowa")
    autorizacion.exigir_no_monitor_calidad(usuario)
    if hasta < desde or hasta - desde > timedelta(days=30) or hasta > datetime.now(ZoneInfo("America/Lima")).date():
        raise HTTPException(status_code=400, detail="Selecciona un rango de hasta 31 días, sin fechas futuras.")
    if fecha_campana < desde or fecha_campana > hasta:
        raise HTTPException(status_code=400, detail="La campaña original debe estar dentro del rango consultado.")
    carteras = autorizacion.carteras_permitidas(usuario)
    if carteras is not None and not carteras:
        raise autorizacion.prohibido()
    if cuenta not in CUENTAS or (carteras is not None and not set(CUENTAS[cuenta]) & carteras):
        raise autorizacion.prohibido()
    try:
        autorizar_cliente = _autorizar_cliente_agente(usuario)
        return await run_in_threadpool(consultar_historial, cuenta, campana_id,
                                       respuesta_id, mensaje_id, fecha_campana,
                                       desde, hasta, carteras,
                                       *([autorizar_cliente] if autorizar_cliente else []))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise autorizacion.prohibido(str(exc)) from exc
    except MowaError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception:
        logger.exception("Error consultando historial SMS usuario=%s", usuario.get("dni"))
        raise HTTPException(status_code=503, detail="No se pudo completar el historial SMS.")


@router.post("/exportar")
async def exportar_sms_mowa(payload: ExportacionSms,
                           usuario: Dict = Depends(requiere_clave_definitiva)):
    exigir_vista(usuario, "respuestas_mowa")
    autorizacion.exigir_no_monitor_calidad(usuario)
    _exigir_consulta_general(usuario)
    carteras = autorizacion.carteras_permitidas(usuario)
    if carteras is not None and not carteras:
        raise autorizacion.prohibido()
    if (payload.hasta < payload.desde or payload.hasta - payload.desde > timedelta(days=30)
            or payload.hasta > datetime.now(ZoneInfo("America/Lima")).date()):
        raise HTTPException(status_code=400, detail="El rango exportado debe tener hasta 31 días, sin fechas futuras.")
    if payload.cuenta and (not cuenta_reportable(payload.cuenta) or
                           (carteras is not None and not set(CUENTAS[payload.cuenta]) & carteras)):
        raise autorizacion.prohibido()
    total_filas = 0
    for grupo in payload.conversaciones:
        filas = grupo.get("filas")
        if not isinstance(filas, list) or not filas:
            raise HTTPException(status_code=400, detail="El Excel requiere conversaciones con respuestas.")
        total_filas += len(filas)
        if total_filas > 20000:
            raise HTTPException(status_code=400, detail="El Excel supera 20 000 respuestas; acota los filtros.")
        for fila in filas:
            if not isinstance(fila, dict) or not cuenta_reportable(fila.get("cuenta")):
                raise HTTPException(status_code=400, detail="Hay una respuesta sin cuenta válida.")
            if payload.cuenta and fila["cuenta"] != payload.cuenta:
                raise HTTPException(status_code=400, detail="Hay respuestas fuera de la cuenta seleccionada.")
            try:
                idcartera = int(fila.get("idcartera"))
            except (TypeError, ValueError):
                idcartera = None
            if carteras is not None and (idcartera not in carteras or
                                         idcartera not in CUENTAS[fila["cuenta"]]):
                raise autorizacion.prohibido()
    datos = payload.model_dump(mode="json")
    mapa, aviso = await run_in_threadpool(_mapa_asignaciones, carteras)
    if aviso:
        datos["advertencias"] = [*datos.get("advertencias", []), aviso]
    archivo = await run_in_threadpool(generar_excel_respuestas, datos, carteras, mapa)
    nombre = nombre_excel_sms(
        "Respuestas_SMS",
        (f.get("idcartera") for g in payload.conversaciones for f in g.get("filas", [])),
        not payload.completo, f"{payload.desde}_a_{payload.hasta}")
    return Response(content=archivo,
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})
