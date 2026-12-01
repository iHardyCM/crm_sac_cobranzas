"""Formatos de descarga por canal del generador de bases (30/11/2026, pedido de Hardy).

Versión para probar. Por ahora solo la descarga SMS de MiBanco Castigo (cartera 112). Las demás bases conservan el
Excel de revisión de generador_bases_service.exportar_base.

SMS (plantilla MOWA «Plantilla-base-mowa_5.xlsx»): hoja «Hoja1», una fila por teléfono de la base, en el orden de la
base. El supervisor sube a MOWA solo numero, mensaje y dni; las demás columnas son ayuda para armar el texto del SMS y
llevan su nombre real en vez de opcional1, 2… (Hardy, 01/12/2026):
    numero | mensaje (vacío) | dni (texto) | capital | deuda_total | campaña… (según la cartera)
«Con operaciones» (30/11/2026): una fila por teléfono × operación del cliente, con los montos de ESA operación
(no del cliente) y nro_operacion al final; dentro del cliente, de mayor a menor campaña.

Montos por cliente: suma de sus operaciones en la asignación de la cartera, leída AL DESCARGAR (no se guardan al
generar: eso es la tarea G3). Si el cliente no está en la asignación, sus montos quedan vacíos (nunca 0).
Nombre: retirado el 01/12/2026 a pedido de Hardy hasta tener la estructura (primer nombre y primer apellido) bien hecha.
"""
from __future__ import annotations

import io
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from typing import Any, Callable, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from sqlalchemy import text

from app.core.db_siscob import engine_siscob

COLUMNAS_SMS = ["numero", "mensaje", "dni", "capital", "deuda_total"]
COLUMNA_OPERACION = "nro_operacion"


# ---------------------------------------------------------------- utilidades
def clave_documento(valor: Any) -> str:
    """Documento comparable entre fuentes: sin espacios y, si es solo dígitos, sin ceros a la izquierda
    (una fuente puede guardar el DNI como número y perder el cero)."""
    texto = str(valor if valor is not None else "").strip()
    if texto.isdigit():
        return texto.lstrip("0") or "0"
    return texto.upper()


def _decimal(valor: Any) -> Optional[Decimal]:
    if valor is None or valor == "":
        return None
    try:
        return Decimal(str(valor).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None


def _numero(valor: Optional[Decimal], decimales: int = 2) -> Optional[float]:
    if valor is None:
        return None
    return float(valor.quantize(Decimal(1).scaleb(-decimales)))


# ---------------------------------------------------------------- MiBanco Castigo (112)
# Regla de campaña entregada por Hardy el 30/11/2026 (misma matriz que usa Documentos, factor_campania_mibanco):
#   campaña SISCOB = CEILING(SAL_PRE × (1.20 − descuento))   → columna campaña_siscob (D5: la principal)
#   campaña real   = CEILING(SAL_PRE × (1 − descuento))      → columna campaña_real (alterna)
# descuento según PRIORIDAD_CAST_COBEX y la mora. Qué mora (Hardy, 01/12/2026): visto como CLIENTE, la mora máxima del
# cliente (MAX_MOR_CLI); visto por OPERACIÓN, la mora de ese préstamo (DIA_MOR). Por eso el Excel por cliente suma las
# campañas calculadas con MAX_MOR_CLI y el Excel con operaciones muestra cada préstamo con su DIA_MOR (la suma de las
# operaciones puede no coincidir con la campaña del cliente). Préstamo fuera de la matriz → su capital (regla general de
# Hardy: sin campaña, capital). Los montos del cliente son la suma de sus préstamos (D4).
# Universo: el mismo filtro que Documentos (ESTADO = CASTIGADO, TIPO_PRODUCTO = PRODUCTOS PROPIOS).
SQL_MIBANCO = """
    SELECT C.NRO_DOC, C.COD_PRE, C.SAL_PRE, C.IMP_TOT_DEU, C.PRIORIDAD_CAST_COBEX, C.MAX_MOR_CLI, C.DIA_MOR
    FROM Desarrollo.dbo.ACT_MIBANCO_CASTIGO AS C WITH (NOLOCK)
    WHERE UPPER(RTRIM(LTRIM(C.ESTADO))) = 'CASTIGADO'
      AND UPPER(RTRIM(LTRIM(C.TIPO_PRODUCTO))) = 'PRODUCTOS PROPIOS'
"""


def _factor_mibanco(prioridad: Any, dias_mora: Any) -> Optional[Decimal]:
    # La matriz vive en Documentos (una sola fuente). Import diferido: documentos_service es pesado.
    from app.services.documentos_service import factor_campania_mibanco
    return factor_campania_mibanco(prioridad, dias_mora)


def campanias_prestamo_mibanco(fila: Dict[str, Any], mora: str = "MAX_MOR_CLI") -> Dict[str, Optional[Decimal]]:
    """Campañas de un préstamo. mora = MAX_MOR_CLI (vista cliente) o DIA_MOR (vista operación)."""
    capital = _decimal(fila.get("SAL_PRE"))
    if capital is None:
        return {"capital": None, "siscob": None, "real": None}
    factor = _factor_mibanco(fila.get("PRIORIDAD_CAST_COBEX"), fila.get(mora))
    if factor is None:
        return {"capital": capital, "siscob": capital, "real": capital}
    return {
        "capital": capital,
        "siscob": (capital * (Decimal("1.20") - factor)).to_integral_value(rounding=ROUND_CEILING),
        "real": (capital * (Decimal("1") - factor)).to_integral_value(rounding=ROUND_CEILING),
    }


def agrupar_mibanco(filas: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Suma por cliente (clave_documento de NRO_DOC). Un monto queda vacío si ninguna operación lo trae."""
    salida: Dict[str, Dict[str, Any]] = {}
    for fila in filas:
        clave = clave_documento(fila.get("NRO_DOC"))
        if not clave or clave == "0":
            continue
        cli = salida.setdefault(clave, {"capital": None, "deuda": None, "campania": None, "alterna": None,
                                        "operaciones": 0, "detalle": []})
        montos = campanias_prestamo_mibanco(fila, "MAX_MOR_CLI")       # vista cliente
        por_operacion = campanias_prestamo_mibanco(fila, "DIA_MOR")     # vista operación
        deuda = _decimal(fila.get("IMP_TOT_DEU"))
        cli["detalle"].append({"operacion": str(fila.get("COD_PRE") if fila.get("COD_PRE") is not None else "").strip(),
                               "capital": por_operacion["capital"], "deuda": deuda,
                               "campania": por_operacion["siscob"], "alterna": por_operacion["real"]})
        for campo, valor in (("capital", montos["capital"]), ("deuda", deuda),
                             ("campania", montos["siscob"]), ("alterna", montos["real"])):
            if valor is not None:
                cli[campo] = (cli[campo] or Decimal("0")) + valor
        cli["operaciones"] += 1
    return salida


def montos_mibanco(conn) -> Dict[str, Dict[str, Any]]:
    filas = [dict(f) for f in conn.execute(text(SQL_MIBANCO)).mappings().all()]
    return agrupar_mibanco(filas)


# Proveedor de montos por cartera: devuelve {clave_documento: {capital, deuda, campania, alterna, detalle}}.
# «campania» y «alterna» son los nombres de columna de la campaña principal y de la alterna (None = sin alterna).
PROVEEDORES_SMS: Dict[int, Dict[str, Any]] = {
    112: {"montos": montos_mibanco, "campania": "campaña_siscob", "alterna": "campaña_real"},
}


def tiene_formato_sms(idcartera: Any) -> bool:
    try:
        return int(idcartera) in PROVEEDORES_SMS
    except (TypeError, ValueError):
        return False


def admite_operaciones(canal: Any, idcartera: Any) -> bool:
    """La descarga con operaciones existe para las bases SMS de carteras con proveedor de montos."""
    return str(canal or "").upper() == "SMS" and tiene_formato_sms(idcartera)


# ---------------------------------------------------------------- archivo
SQL_FILAS_SMS = """
    SELECT d.Posicion, d.DNI, d.Telefono
    FROM score.BaseDetalle AS d
    WHERE d.IdBase = :id
    ORDER BY d.Posicion
"""


def _numero_telefono(valor: Any):
    texto = str(valor if valor is not None else "").strip()
    return int(texto) if texto.isdigit() else (texto or None)


def columnas_sms(idcartera: int, con_operaciones: bool = False) -> List[str]:
    proveedor = PROVEEDORES_SMS[int(idcartera)]
    columnas = COLUMNAS_SMS + [proveedor["campania"]] + ([proveedor["alterna"]] if proveedor.get("alterna") else [])
    return columnas + ([COLUMNA_OPERACION] if con_operaciones else [])


def _fila_sms(f: Dict[str, Any], dni: str, m: Dict[str, Any], con_alterna: bool) -> List[Any]:
    fila = [_numero_telefono(f.get("Telefono")), None, dni or None,
            _numero(m.get("capital")), _numero(m.get("deuda")), _numero(m.get("campania"), 0)]
    if con_alterna:
        fila.append(_numero(m.get("alterna"), 0))
    return fila


def armar_filas_sms(filas_base: List[Dict[str, Any]], montos: Dict[str, Dict[str, Any]],
                    con_alterna: bool, con_operaciones: bool = False) -> List[List[Any]]:
    salida = []
    for f in filas_base:
        dni = str(f.get("DNI") if f.get("DNI") is not None else "").strip()
        m = montos.get(clave_documento(dni)) or {}
        if not con_operaciones:
            salida.append(_fila_sms(f, dni, m, con_alterna))
            continue
        detalle = sorted(m.get("detalle") or [],
                         key=lambda op: (op.get("campania") is None, -(op.get("campania") or 0), op.get("operacion")))
        if not detalle:    # cliente fuera de la asignación: el teléfono sale igual, sin montos ni operación
            salida.append(_fila_sms(f, dni, {}, con_alterna) + [None])
            continue
        for op in detalle:
            salida.append(_fila_sms(f, dni, op, con_alterna) + [op.get("operacion") or None])
    return salida


def libro_sms(filas: List[List[Any]], columnas: List[str], con_operaciones: bool = False) -> bytes:
    libro = Workbook(write_only=True)
    hoja = libro.create_sheet("Hoja1")
    hoja.append(columnas)
    textos = [2] + ([len(columnas) - 1] if con_operaciones else [])    # dni y operación como texto
    for fila in filas:
        celdas = list(fila)
        for i in textos:
            if celdas[i] is not None:
                celda = WriteOnlyCell(hoja, value=str(celdas[i]))
                celda.number_format = "@"
                celdas[i] = celda
        hoja.append(celdas)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def exportar_sms_xlsx(id_base: int, idcartera: int, con_operaciones: bool = False) -> bytes:
    proveedor = PROVEEDORES_SMS[int(idcartera)]
    montos_de: Callable = proveedor["montos"]
    with engine_siscob.connect() as conn:
        filas_base = [dict(f) for f in conn.execute(text(SQL_FILAS_SMS), {"id": id_base}).mappings().all()]
        montos = montos_de(conn)
    filas = armar_filas_sms(filas_base, montos, bool(proveedor.get("alterna")), con_operaciones)
    return libro_sms(filas, columnas_sms(idcartera, con_operaciones), con_operaciones)
