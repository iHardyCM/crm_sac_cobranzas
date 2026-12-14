"""Rango de campaña del generador de bases para todas las carteras con campaña (14/12/2026).

Decisiones de Hardy (14/12/2026):
  - Carteras: 112, 117, 132, 137 y 148, además de 124 y 144 (que lo tenían desde el 10/12 por SQL).
    Las vigentes 126, 128 y 133 no: su campaña es el capital y el rango repetiría «Rango de capital».
  - Una sola escala para todas: la del dashboard de Analytics con un tramo más de 20 mil a más.
  - MiBanco (112): campaña SISCOB = CEILING(SAL_PRE × (1.20 − descuento)), la que se comunica.
  - La campaña de cada cartera es la MISMA regla que usan las descargas del generador
    (generador_descargas.CAMPANIA_MARCADOR): una sola fuente. Por eso el cálculo de 124/144 pasa de SQL
    (score.sp_SegmentoRangoCampanaCastigo) a este módulo y ese procedimiento se retira
    (tools/sql/rango_campania_todas_20261214.sql).

Cómo queda
  - Universo: los clientes del último score de la cartera (los mismos que lee score.vw_DatoCliente).
  - Campaña del cliente: la suma de sus cuentas según la regla de la cartera. Cliente fuera de la asignación,
    sin monto positivo, o con una cuenta repetida con montos distintos: «0. SIN INFORMACION». Nunca se inventa.
  - Se guarda como segmento propio de la cartera (score.SegmentoCarga / score.SegmentoCliente), código
    RANGO_CAMPANA. La carga nueva reemplaza la vigente de esa cartera; de las reemplazadas queda la cabecera.
  - Se recalcula al pulsar «Actualizar» en el generador y, en el servidor, después de la actualización
    programada (rango_campania_programador).
  - Si ningún cliente del score tiene campaña, NO se reemplaza el rango vigente: protege de una tabla de
    Desarrollo vacía o a medio cargar.
"""
from __future__ import annotations

import logging
from collections import OrderedDict
from datetime import date
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import text

from app.services import generador_descargas as descargas
from app.services.generador_descargas import clave_documento

logger = logging.getLogger(__name__)

CAMPO = "RANGO_CAMPANA"
ABREVIATURA = "RCAMP"
ETIQUETA = "Rango de campaña"
SEGMENTO = "Rango campaña"
SIN_INFORMACION = "0. SIN INFORMACION"
PREFIJO_ARCHIVO = "CRM · rango_campania"

# Escala del dashboard de Analytics + tramo de 20 mil (Hardy, 14/12/2026). (etiqueta, tope exclusivo)
TRAMOS: List[tuple] = [
    ("1. [0 - 199.99]", Decimal("200")),
    ("2. [200 - 499.99]", Decimal("500")),
    ("3. [500 - 999.99]", Decimal("1000")),
    ("4. [1000 - 1499.99]", Decimal("1500")),
    ("5. [1500 - 2499.99]", Decimal("2500")),
    ("6. [2500 - 3499.99]", Decimal("3500")),
    ("7. [3500 - 4999.99]", Decimal("5000")),
    ("8. [5000 - 9999.99]", Decimal("10000")),
    ("9. [10000 - 19999.99]", Decimal("20000")),
    ("10. [20000 - +[", None),
]
# Orden de los valores en el filtro: de mayor a menor campaña, sin información al final (como en 124/144)
ORDEN_VALORES = "|".join([t[0] for t in reversed(TRAMOS)] + [SIN_INFORMACION])

CARTERAS = (112, 117, 124, 132, 137, 144, 148)

DESCRIPCION = ("Campaña del cliente según la regla de su cartera (la misma de las descargas del generador), "
               "sumada por cliente. Sin campaña en la asignación: 0. SIN INFORMACION.")
FUENTE = "score.SegmentoCliente ← CRM rango_campania_service (asignación de la cartera en Desarrollo)"


class RangoNoDisponible(RuntimeError):
    """No se puede (o no se debe) reemplazar el rango vigente de la cartera."""


# ---------------------------------------------------------------- reglas (sin base de datos)
def etiqueta(monto: Any) -> Optional[str]:
    """Tramo de la escala para una campaña. Vacío, cero o negativo → None (no hay campaña)."""
    if monto is None:
        return None
    valor = monto if isinstance(monto, Decimal) else Decimal(str(monto))
    if valor <= 0:
        return None
    for nombre, tope in TRAMOS:
        if tope is None or valor < tope:
            return nombre
    return None


def regla_cartera(idcartera: int) -> Dict[str, Any]:
    regla = descargas.CAMPANIA_MARCADOR.get(int(idcartera))
    if int(idcartera) not in CARTERAS or not regla:
        raise RangoNoDisponible(f"La cartera {idcartera} no lleva rango de campaña.")
    return regla


def armar_filas(dnis: Iterable[str], montos: Dict[str, Optional[Decimal]]) -> Dict[str, Any]:
    """Una fila por cliente del score con su tramo. montos: {clave_documento: campaña o None}."""
    filas: List[Dict[str, str]] = []
    conteo: Dict[str, int] = {}
    total = Decimal("0")
    con_campania = 0
    vistos = set()
    for dni in dnis:
        dni = str(dni or "").strip()
        if not dni or dni in vistos:
            continue
        vistos.add(dni)
        monto = montos.get(clave_documento(dni))
        valor = etiqueta(monto)
        if valor is not None:
            con_campania += 1
            total += monto
        valor = valor or SIN_INFORMACION
        filas.append({"DNI": dni, "Valor": valor})
        conteo[valor] = conteo.get(valor, 0) + 1
    por_rango = OrderedDict((v, conteo[v]) for v in ORDEN_VALORES.split("|") if v in conteo)
    return {"clientes": len(filas), "con_campania": con_campania,
            "sin_informacion": conteo.get(SIN_INFORMACION, 0),
            "campania_total": float(total.quantize(Decimal("0.01"))), "por_rango": por_rango, "filas": filas}


# ---------------------------------------------------------------- lectura
SQL_UNIVERSO = """
    WITH u AS (SELECT MAX(FechaCorte) AS FechaCorte FROM score.TelefonoScore WHERE IdCartera = :c)
    SELECT DISTINCT LTRIM(RTRIM(CONVERT(VARCHAR(20), t.DNI))) AS DNI
    FROM score.TelefonoScore AS t
    INNER JOIN u ON u.FechaCorte = t.FechaCorte
    WHERE t.IdCartera = :c
"""

# Carteras con factor sobre el capital (148): el capital del cliente en el universo del score, el mismo que usa
# el Excel de marcador (generador_descargas.SQL_FILAS_MARCADOR).
SQL_CAPITAL_SCORE = """
    SELECT LTRIM(RTRIM(CONVERT(VARCHAR(20), t.DNI))) AS DNI, MAX(t.Capital) AS Capital
    FROM score.vw_BaseTrabajo AS t
    WHERE t.IdCartera = :c
    GROUP BY t.DNI
"""


def universo(conn, idcartera: int) -> List[str]:
    return [str(f[0]) for f in conn.execute(text(SQL_UNIVERSO), {"c": int(idcartera)}).fetchall() if f[0]]


def montos_cartera(conn, idcartera: int) -> Dict[str, Optional[Decimal]]:
    """{clave_documento: campaña del cliente} con la regla de la cartera (CAMPANIA_MARCADOR)."""
    regla = regla_cartera(idcartera)
    if "fuente" in regla:
        return {clave: (m or {}).get("campania") for clave, m in regla["fuente"](conn).items()}
    factor = regla["factor_capital"]
    salida: Dict[str, Optional[Decimal]] = {}
    for dni, capital in conn.execute(text(SQL_CAPITAL_SCORE), {"c": int(idcartera)}).fetchall():
        capital = descargas._positivo(capital)
        salida[clave_documento(dni)] = capital * factor if capital is not None else None
    return salida


def calcular(conn, idcartera: int) -> Dict[str, Any]:
    montos = montos_cartera(conn, idcartera)
    resultado = armar_filas(universo(conn, idcartera), montos)
    resultado.update({"idcartera": int(idcartera), "en_asignacion": len(montos)})
    return resultado


# ---------------------------------------------------------------- escritura
def _candado(conn, idcartera: int) -> bool:
    r = conn.execute(text(
        "SET NOCOUNT ON; DECLARE @r INT; EXEC @r = sp_getapplock @Resource = :recurso, "
        "@LockMode = 'Exclusive', @LockOwner = 'Transaction', @LockTimeout = 0; SELECT @r;"),
        {"recurso": f"GB_RANGO_CAMPANA_{int(idcartera)}"}).scalar()
    return r is not None and int(r) >= 0


def _validar_catalogo(conn, idcartera: int) -> None:
    fuente = conn.execute(text("SELECT Fuente FROM score.Campo WHERE Codigo = :c"), {"c": CAMPO}).first()
    if fuente and not str(fuente[0] or "").startswith("score.SegmentoCliente"):
        raise RangoNoDisponible(f"{CAMPO} ya existe en el generador con otro origen ({fuente[0]}).")
    otro = conn.execute(text("SELECT TOP 1 Codigo FROM score.Campo WHERE Abreviatura = :a AND Codigo <> :c"),
                        {"a": ABREVIATURA, "c": CAMPO}).scalar()
    if otro:
        raise RangoNoDisponible(f"La abreviatura {ABREVIATURA} ya la usa {otro}.")
    tabla = conn.execute(text("""
        SELECT TOP 1 Tabla FROM score.CampoCartera
        WHERE Campo = :c AND IdCartera = :k AND Tabla <> N'score.SegmentoCliente'"""),
        {"c": CAMPO, "k": int(idcartera)}).scalar()
    if tabla:
        raise RangoNoDisponible(f"En la cartera {idcartera}, {CAMPO} ya sale de {tabla}.")


def cargar(conn, idcartera: int, usuario: str = "SISTEMA") -> Dict[str, Any]:
    """Calcula y reemplaza el rango vigente de la cartera. Usar dentro de engine.begin().

    Devuelve el resumen (sin las filas). {"omitida": True} si otra corrida de la misma cartera está en curso.
    """
    idcartera = int(idcartera)
    regla = regla_cartera(idcartera)
    if not _candado(conn, idcartera):
        return {"idcartera": idcartera, "omitida": True, "motivo": "Otra corrida del rango está en curso."}
    r = calcular(conn, idcartera)
    if r["clientes"] == 0:
        raise RangoNoDisponible(f"La cartera {idcartera} no tiene clientes en el último score.")
    if r["con_campania"] == 0:
        raise RangoNoDisponible(f"Ningún cliente del score de la {idcartera} tiene campaña en la asignación "
                                f"({r['en_asignacion']} clientes leídos): no se reemplaza el rango vigente.")
    _validar_catalogo(conn, idcartera)
    id_entidad = conn.execute(text(
        "SELECT IdEntidad FROM ControlCobranza.bl.EntidadCartera WHERE IdCartera = :k"), {"k": idcartera}).scalar()
    if id_entidad is None:
        raise RangoNoDisponible(f"La cartera {idcartera} no está en ControlCobranza.bl.EntidadCartera.")

    conn.execute(text("""
        MERGE score.Campo AS t
        USING (SELECT :codigo AS Codigo) AS s ON t.Codigo = s.Codigo
        WHEN MATCHED THEN UPDATE SET Etiqueta = :etiqueta, Abreviatura = :abrev, Grupo = 'SEGMENTO_PROPIO',
             TipoFiltro = 'LISTA', Origen = 'DATO', ColumnaOrigen = NULL, OrdenValores = :orden,
             Descripcion = :descr, Fuente = :fuente,
             Actualizacion = N'Al actualizar la cartera en el generador y tras la actualización programada', Activo = 1
        WHEN NOT MATCHED THEN INSERT (Codigo, Etiqueta, Abreviatura, Grupo, TipoFiltro, Origen, ColumnaOrigen,
             OrdenValores, Descripcion, Fuente, Actualizacion)
             VALUES (:codigo, :etiqueta, :abrev, 'SEGMENTO_PROPIO', 'LISTA', 'DATO', NULL, :orden, :descr, :fuente,
                     N'Al actualizar la cartera en el generador y tras la actualización programada');"""),
        {"codigo": CAMPO, "etiqueta": ETIQUETA, "abrev": ABREVIATURA, "orden": ORDEN_VALORES,
         "descr": DESCRIPCION, "fuente": FUENTE})
    columna = f"{SEGMENTO} · {regla['regla']}"[:128]
    conn.execute(text("""
        MERGE score.CampoCartera AS t
        USING (SELECT :campo AS Campo, :k AS IdCartera) AS s ON t.Campo = s.Campo AND t.IdCartera = s.IdCartera
        WHEN MATCHED THEN UPDATE SET Nivel = 'CLIENTE', Tabla = N'score.SegmentoCliente', Columna = :columna
        WHEN NOT MATCHED THEN INSERT (Campo, IdCartera, Nivel, Tabla, Columna)
             VALUES (:campo, :k, 'CLIENTE', N'score.SegmentoCliente', :columna);"""),
        {"campo": CAMPO, "k": idcartera, "columna": columna})

    conn.execute(text("""
        UPDATE score.SegmentoCarga SET Estado = 'REEMPLAZADA'
        WHERE IdEntidad = :e AND IdCartera = :k AND Segmento = :s AND Estado = 'VIGENTE'"""),
        {"e": int(id_entidad), "k": idcartera, "s": SEGMENTO})
    id_carga = int(conn.execute(text("""
        INSERT INTO score.SegmentoCarga (IdEntidad, IdCartera, Fuente, Segmento, Periodo, Archivo, ColumnaClave,
               TipoClave, FilasArchivo, ClientesCargados, CodigosSinCruce, Estado, Usuario)
        OUTPUT INSERTED.IdCarga
        VALUES (:e, :k, 'BIZNESCOB', :s, :p, :a, N'DNI', 'DNI', :fa, :cl, 0, 'VIGENTE', :u)"""),
        {"e": int(id_entidad), "k": idcartera, "s": SEGMENTO, "p": date.today().strftime("%Y%m"),
         "a": f"{PREFIJO_ARCHIVO} · {regla['regla']}"[:260], "fa": r["en_asignacion"], "cl": r["clientes"],
         "u": str(usuario)[:128]}).scalar())
    conn.execute(text("""INSERT INTO score.SegmentoCliente (IdCarga, Campo, CodigoBanco, DNI, Valor)
                         VALUES (:IdCarga, :Campo, NULL, :DNI, :Valor)"""),
                 [{"IdCarga": id_carga, "Campo": CAMPO, **f} for f in r["filas"]])
    # Corre en cada actualización: de las cargas reemplazadas queda la cabecera (historial), no el detalle
    conn.execute(text("""
        DELETE s FROM score.SegmentoCliente AS s
        INNER JOIN score.SegmentoCarga AS k ON k.IdCarga = s.IdCarga
        WHERE k.IdEntidad = :e AND k.IdCartera = :k AND k.Segmento = :seg AND k.Estado = 'REEMPLAZADA'"""),
        {"e": int(id_entidad), "k": idcartera, "seg": SEGMENTO})
    resumen = {k: v for k, v in r.items() if k != "filas"}
    resumen.update({"id_carga": id_carga, "omitida": False})
    return resumen


def recalcular(idcartera: int, usuario: str = "SISTEMA", engine=None) -> Dict[str, Any]:
    """Transacción propia. Lo llaman el botón Actualizar y el programador."""
    if engine is None:
        from app.core.db_siscob import engine_siscob
        engine = engine_siscob
    with engine.begin() as conn:
        resumen = cargar(conn, idcartera, usuario)
    if not resumen.get("omitida"):
        logger.info("Rango de campaña cartera=%s: %s clientes, %s con campaña, %s sin información (carga %s)",
                    idcartera, resumen["clientes"], resumen["con_campania"], resumen["sin_informacion"],
                    resumen["id_carga"])
    return resumen


# ---------------------------------------------------------------- cuándo toca recalcular
SQL_PENDIENTES = """
    SELECT a.IdCartera
    FROM (SELECT IdCartera, MAX(Fin) AS Fin FROM score.ActualizacionCartera
          WHERE Estado = 'OK' AND Modo = 'REAL' AND IdCartera IN ({carteras}) GROUP BY IdCartera) AS a
    OUTER APPLY (SELECT TOP 1 k.FechaCarga, k.Archivo FROM score.SegmentoCarga AS k
                 WHERE k.IdCartera = a.IdCartera AND k.Segmento = :s AND k.Estado = 'VIGENTE'
                 ORDER BY k.IdCarga DESC) AS v
    WHERE v.FechaCarga IS NULL OR v.FechaCarga < a.Fin OR v.Archivo NOT LIKE :prefijo
    ORDER BY a.IdCartera
"""


def carteras_pendientes(conn) -> List[int]:
    """Carteras cuyo rango es anterior a su última actualización OK, no existe, o lo cargó otro proceso
    (el procedimiento SQL antiguo de 124/144)."""
    sql = SQL_PENDIENTES.format(carteras=", ".join(str(c) for c in CARTERAS))
    return [int(f[0]) for f in conn.execute(text(sql), {"s": SEGMENTO, "prefijo": PREFIJO_ARCHIVO + "%"}).fetchall()]
