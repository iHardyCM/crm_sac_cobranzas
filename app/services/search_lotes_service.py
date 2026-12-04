"""Persistencia de lotes Search en el esquema search de CobAuto.

La subida solo guarda bytes y encola archivos. El procesamiento y la lectura
posterior usan las tablas instaladas por search_complementario_fase1.sql.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Sequence

import pandas as pd
from sqlalchemy import text

from app.services import search_complementario as search


RAIZ_UPLOADS = Path(__file__).resolve().parents[2] / "uploads" / "search"
FILAS_POR_INSERT = 1000

# Cada nombre corresponde a una tabla del script SQL de fase 1. Las columnas
# parten del contrato de lectura validado; solo se agregan sus campos derivados.
TABLAS = {
    "persona": ("Persona", tuple(search.HOJAS["persona"]) + ("sexo", "fallecido")),
    "telefono": ("Telefono", tuple(search.HOJAS["telefono"]) + ("telefono", "fuente", "letra", "periodo")),
    "familiar": ("Familiar", tuple(search.HOJAS["familiar"]) + ("parentesco",)),
    "direccion": ("Direccion", tuple(search.HOJAS["direccion"]) + ("anio_fuente", "es_reniec")),
    "empleo": ("Empleo", tuple(search.HOJAS["empleo"])),
    "vehiculo": ("Vehiculo", tuple(search.HOJAS["vehiculo"])),
    "propiedad": ("Propiedad", tuple(search.SUNARP_POSICIONES)),
    "correo": ("Correo", tuple(search.HOJAS["correo"])),
    "ruc": ("Ruc", tuple(search.HOJAS["ruc"])),
    "sbs": ("SbsResumen", tuple(search.HOJAS["sbs"])),
    "sbs_detalle": ("SbsDetalle", tuple(search.HOJAS["sbs_detalle"])),
}
FECHAS = {
    "persona": frozenset({"fecha_nacimiento", "fecha_fallecimiento"}),
    "telefono": frozenset({"fecha_dato"}),
    "familiar": frozenset({"fecha_nacimiento"}),
}
EXTRAS_RESUMEN = (
    "sexo_normalizado", "fallecido", "fecha_fallecimiento",
    "ubicacion_departamento", "ubicacion_provincia", "ubicacion_distrito", "ubicacion_fuente",
    "empleo_periodo", "empleo_ruc", "empleo_empresa", "empleo_sueldo", "empleo_situacion",
    "empleadores_ultimo_mes", "sueldo_total_ultimo_mes", "empleo_periodo_referencia",
    "meses_desde_ultimo_aporte", "correos", "familiares", "propiedades_sunarp",
    "telefonos_distintos", "ruc_propio", "ruc_propio_estado", "ruc_propio_condicion",
)


def _motor():
    # Importación diferida: los tests con conexión falsa no abren la BD ni leen
    # la configuración local del servidor.
    from app.core.db_siscob import engine_siscob
    return engine_siscob


def _columna(campo: str, tabla: str | None = None) -> str:
    if campo == "DOCUMENTO":
        return "Dni"
    if tabla == "telefono" and campo == "plan":
        return "PlanLinea"
    return "".join(parte.capitalize() for parte in campo.split("_"))


def _nombre_archivo(nombre: str) -> str:
    base = str(nombre or "").replace("\\", "/").split("/")[-1]
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base).strip(" .")[:200]
    if not base or not base.lower().endswith((".xlsx", ".xls")):
        raise ValueError("Cada archivo de Search debe ser un Excel con nombre válido.")
    return base


def _valor(valor: Any) -> Any:
    if valor is None or valor is pd.NA:
        return None
    try:
        if bool(pd.isna(valor)):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(valor, "item") and not isinstance(valor, (str, bytes, date, datetime)):
        return valor.item()
    return valor


def _fecha(valor: Any) -> date | None:
    valor = _valor(valor)
    if valor is None:
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto_fecha = str(valor).strip()
    # dayfirst=True interpreta mal fechas ISO (1990-01-02 como 1 de febrero).
    # Las ISO se reconocen antes de aplicar la lectura día/mes/año pedida.
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto_fecha):
        fecha = pd.to_datetime(texto_fecha, format="%Y-%m-%d", errors="coerce")
    else:
        fecha = pd.to_datetime(texto_fecha, dayfirst=True, errors="coerce")
    return None if pd.isna(fecha) else fecha.date()


def _filas(df: pd.DataFrame, campos: Sequence[str], id_lote: int,
           tabla: str | None = None):
    """Entrega bloques para executemany sin duplicar en memoria toda la hoja."""
    for inicio in range(0, len(df), FILAS_POR_INSERT):
        bloque = []
        for registro in df.iloc[inicio:inicio + FILAS_POR_INSERT].to_dict("records"):
            fila = {"IdLote": id_lote}
            if tabla is not None:
                fila["Orden"] = int(registro["orden"])
            for campo in campos:
                valor = registro.get(campo)
                fila[_columna(campo, tabla)] = (_fecha(valor) if campo in FECHAS.get(tabla, ())
                                               else _valor(valor))
            bloque.append(fila)
        if bloque:
            yield bloque


def _insertar_tabla(conn, tabla: str, campos: Sequence[str], df: pd.DataFrame,
                    id_lote: int, nombre: str | None = None) -> None:
    columnas = ["IdLote", *(["Orden"] if nombre is not None else []),
                *(_columna(c, nombre) for c in campos)]
    # Tabla y columnas proceden de las constantes anteriores, nunca del Excel.
    sql = text(f"INSERT INTO search.{tabla} ({', '.join(columnas)}) "
               f"VALUES ({', '.join(':' + c for c in columnas)})")
    for bloque in _filas(df, campos, id_lote, nombre):
        # engine_siscob ya configura el dialecto pyodbc con fast_executemany.
        conn.execute(sql, bloque)


def registrar_carga(archivos: Sequence[tuple[str, bytes]], usuario: str,
                   descripcion: str | None = None, id_cartera: int | None = None,
                   *, engine=None, raiz_upload: Path | None = None) -> dict:
    """Guarda Excel sin abrirlos y deja un lote EN_COLA por archivo.

    ``archivos`` contiene pares (nombre, bytes). La API de T3 entregará ese
    formato después de recibir el multipart.
    """
    entradas = [(_nombre_archivo(nombre), contenido) for nombre, contenido in archivos]
    if not entradas or any(not isinstance(datos, bytes) or not datos for _, datos in entradas):
        raise ValueError("Selecciona al menos un Excel de Search con contenido.")
    usuario = str(usuario or "").strip()
    if not usuario or len(usuario) > 100:
        raise ValueError("El usuario de la carga no es válido.")
    if descripcion is not None and len(descripcion) > 200:
        raise ValueError("La descripción supera los 200 caracteres.")
    raiz = Path(raiz_upload or RAIZ_UPLOADS)
    raiz.mkdir(parents=True, exist_ok=True)
    creados: list[Path] = []
    motor = engine if engine is not None else _motor()
    try:
        # La transacción impide que el worker vea EN_COLA antes de que exista
        # el archivo y se haya escrito RutaArchivo.
        with motor.begin() as conn:
            id_carga = int(conn.execute(text("""
                INSERT INTO search.Carga (Descripcion, IdCartera, Usuario)
                OUTPUT inserted.IdCarga
                VALUES (:descripcion, :id_cartera, :usuario)"""),
                {"descripcion": descripcion, "id_cartera": id_cartera, "usuario": usuario}).scalar_one())
            lotes = []
            for nombre, contenido in entradas:
                id_lote = int(conn.execute(text("""
                    INSERT INTO search.Lote (IdCarga, Archivo, IdCartera, Usuario, Estado)
                    OUTPUT inserted.IdLote
                    VALUES (:id_carga, :archivo, :id_cartera, :usuario, 'EN_COLA')"""),
                    {"id_carga": id_carga, "archivo": nombre, "id_cartera": id_cartera,
                     "usuario": usuario}).scalar_one())
                ruta = raiz / f"{id_lote}_{nombre}"
                temporal = ruta.with_name(ruta.name + ".tmp")
                creados.append(temporal)
                temporal.write_bytes(contenido)
                os.replace(temporal, ruta)
                creados.append(ruta)
                conn.execute(text("UPDATE search.Lote SET RutaArchivo = :ruta WHERE IdLote = :id_lote"),
                             {"ruta": str(ruta), "id_lote": id_lote})
                lotes.append(id_lote)
        return {"IdCarga": id_carga, "IdLotes": lotes}
    except Exception:
        for ruta in creados:
            ruta.unlink(missing_ok=True)
        raise


def _estado(conn, id_lote: int, worker: str, *, etapa: str, avance: int,
            estado: str | None = None, **campos) -> None:
    asignaciones = ["Etapa = :etapa", "Avance = :avance"]
    params: dict[str, Any] = {"id_lote": id_lote, "worker": worker,
                              "etapa": etapa, "avance": avance}
    if estado is not None:
        asignaciones.append("Estado = :estado")
        params["estado"] = estado
    for nombre, valor in campos.items():
        if nombre not in {"Error", "Avisos", "Conteos", "DniTotal"}:
            raise ValueError("Campo de estado no permitido.")
        asignaciones.append(f"{nombre} = :{nombre}")
        params[nombre] = valor
    if estado in ("LISTO", "ERROR"):
        asignaciones.append("FechaFin = SYSDATETIME()")
    conn.execute(text(f"UPDATE search.Lote SET {', '.join(asignaciones)} "
                      "WHERE IdLote = :id_lote AND Estado = 'PROCESANDO' AND TomadoPor = :worker"), params)


def procesar_lote(id_lote: int, worker: str, *, engine=None,
                  raiz_upload: Path | None = None) -> dict:
    """Persiste cada hoja y el resumen; informa avance visible entre hojas."""
    motor = engine if engine is not None else _motor()
    worker = str(worker or "").strip()
    with motor.connect() as conn:
        lote = conn.execute(text("""
            SELECT IdLote, RutaArchivo, Archivo FROM search.Lote
            WHERE IdLote = :id_lote AND Estado = 'PROCESANDO' AND TomadoPor = :worker"""),
            {"id_lote": id_lote, "worker": worker}).mappings().first()
    if not lote:
        raise ValueError("El lote no está asignado a este worker.")
    try:
        raiz = Path(raiz_upload or RAIZ_UPLOADS).resolve()
        ruta = Path(lote["RutaArchivo"] or "").resolve()
        if not ruta.is_relative_to(raiz):
            raise ValueError("La ruta del lote está fuera de uploads/search.")
        with motor.begin() as conn:
            _estado(conn, id_lote, worker, etapa="Leyendo Excel", avance=0)
        lectura = search.leer_search(ruta.read_bytes(), lote["Archivo"])
        nombres = list(lectura.tablas)
        total_etapas = len(nombres) + 1
        # Un reintento de T2 solo reemplaza filas del propio lote. Las vistas
        # vigentes excluyen el lote mientras está PROCESANDO.
        with motor.begin() as conn:
            for tabla_sql, _ in TABLAS.values():
                conn.execute(text(f"DELETE FROM search.{tabla_sql} WHERE IdLote = :id_lote"),
                             {"id_lote": id_lote})
            conn.execute(text("DELETE FROM search.Resumen WHERE IdLote = :id_lote"),
                         {"id_lote": id_lote})
        for numero, nombre in enumerate(nombres, 1):
            tabla_sql, campos = TABLAS[nombre]
            with motor.begin() as conn:
                _insertar_tabla(conn, tabla_sql, campos, lectura.tablas[nombre], id_lote, nombre)
                _estado(conn, id_lote, worker,
                        etapa=f"Cargando {tabla_sql} ({numero} de {len(nombres)})",
                        avance=round(numero * 90 / total_etapas))
        resumen = search.resumen_ampliado(lectura)
        campos_resumen = tuple(search.COLUMNAS_COMPATIBLES) + EXTRAS_RESUMEN
        with motor.begin() as conn:
            _insertar_tabla(conn, "Resumen", campos_resumen, resumen, id_lote)
            _estado(conn, id_lote, worker, etapa="Listo", avance=100, estado="LISTO",
                    Conteos=json.dumps(lectura.conteos(), ensure_ascii=False),
                    Avisos=json.dumps(lectura.avisos, ensure_ascii=False),
                    DniTotal=int(lectura.tabla("persona")["dni"].nunique()))
        return {"IdLote": id_lote, "Estado": "LISTO", "DniTotal": int(lectura.tabla("persona")["dni"].nunique())}
    except Exception as exc:
        # Una excepción SQLAlchemy puede contener parámetros del INSERT con
        # datos personales. El estado visible nunca guarda ese texto.
        mensaje = ("No se pudo leer el Excel de Search o faltan hojas requeridas."
                   if isinstance(exc, search.SearchInvalido)
                   else f"No se pudo procesar el lote ({type(exc).__name__}).")
        with motor.begin() as conn:
            _estado(conn, id_lote, worker, etapa="Error", avance=0,
                    estado="ERROR", Error=mensaje)
        return {"IdLote": id_lote, "Estado": "ERROR", "Error": mensaje}


def lectura_de_carga(id_carga: int, *, engine=None) -> search.LecturaSearch:
    """Reconstruye los Excel por lote LISTO y aplica la unión de la carga."""
    motor = engine if engine is not None else _motor()
    with motor.connect() as conn:
        lotes = [dict(r) for r in conn.execute(text("""
            SELECT IdLote, Archivo, Estado, Conteos, Avisos FROM search.Lote
            WHERE IdCarga = :id_carga AND Estado <> 'ANULADO' ORDER BY IdLote"""),
            {"id_carga": id_carga}).mappings()]
        if not lotes:
            raise search.SearchInvalido("La carga no tiene archivos.")
        if any(lote["Estado"] != "LISTO" for lote in lotes):
            raise search.SearchInvalido("La carga todavía tiene archivos sin terminar.")
        lecturas = []
        for lote in lotes:
            conteos = json.loads(lote["Conteos"] or "{}")
            tablas = {}
            for nombre in conteos:
                if nombre not in TABLAS:
                    raise search.SearchInvalido("La carga contiene una hoja desconocida.")
                tabla_sql, campos = TABLAS[nombre]
                columnas = ["Orden", *(_columna(c, nombre) for c in campos)]
                sql = text(f"SELECT {', '.join(columnas)} FROM search.{tabla_sql} "
                           "WHERE IdLote = :id_lote ORDER BY Orden")
                registros = [dict(r) for r in conn.execute(sql, {"id_lote": lote["IdLote"]}).mappings()]
                filas = []
                for registro in registros:
                    fila = {"orden": int(registro["Orden"])}
                    for campo in campos:
                        valor = registro[_columna(campo, nombre)]
                        fila[campo] = valor.isoformat() if campo in FECHAS.get(nombre, ()) and valor else valor
                    filas.append(fila)
                tablas[nombre] = pd.DataFrame(filas, columns=["orden", *campos])
            if "persona" in tablas and not tablas["persona"].empty:
                # Las columnas DATE sirven para consultar y filtrar. Resumen
                # conserva el texto original que usa la salida compatible.
                fechas = {r["Dni"]: r for r in conn.execute(text("""
                    SELECT Dni, FechaNac, FechaFallecimiento FROM search.Resumen
                    WHERE IdLote = :id_lote"""), {"id_lote": lote["IdLote"]}).mappings()}
                persona = tablas["persona"]
                for campo, columna in (("fecha_nacimiento", "FechaNac"),
                                       ("fecha_fallecimiento", "FechaFallecimiento")):
                    persona[campo] = [fechas.get(dni, {}).get(columna) for dni in persona["dni"]]
            lecturas.append(search.LecturaSearch(archivo=lote["Archivo"], tablas=tablas,
                                                avisos=json.loads(lote["Avisos"] or "[]")))
    return search.unir_lecturas(lecturas)
