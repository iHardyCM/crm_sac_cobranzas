"""Formatos de descarga por canal del generador de bases (30/11/2026, pedido de Hardy).

Versión para probar. SMS en formato MOWA para todas las carteras (MiBanco 112 con su campaña SISCOB/real y la
opción «con operaciones»); IVR/TTS con documento, teléfono y opciones; predictivo/preview con el Excel de marcador.
Todos llevan el contacto del cliente en el mes y la fecha de su último CEF (01/12/2026).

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
import logging
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from typing import Any, Callable, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from sqlalchemy import text

from app.core.db_siscob import engine_siscob

logger = logging.getLogger(__name__)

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


def texto_operacion(valor: Any) -> str:
    """Número de operación como texto. COD_PRE de MiBanco es FLOAT (09/12/2026): 113004414566000.0 debe salir
    «113004414566000», sin «.0» ni notación científica. Un texto se deja tal cual (conserva ceros a la izquierda)."""
    if valor is None:
        return ""
    if isinstance(valor, float):
        return str(int(valor)) if valor.is_integer() else repr(valor)
    if isinstance(valor, Decimal):
        return format(valor.to_integral_value(), "f") if valor == valor.to_integral_value() else format(valor, "f")
    return str(valor).strip()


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
        cli["detalle"].append({"operacion": texto_operacion(fila.get("COD_PRE")),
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
    """Desde el 01/12/2026 todas las carteras bajan SMS en formato MOWA (montos según CAMPANIA_MARCADOR)."""
    return True


def _con_proveedor_sms(idcartera: Any) -> bool:
    try:
        return int(idcartera) in PROVEEDORES_SMS
    except (TypeError, ValueError):
        return False


def admite_operaciones(canal: Any, idcartera: Any) -> bool:
    """La descarga con operaciones existe para las bases SMS de carteras con proveedor de montos por operación
    (hoy solo MiBanco 112)."""
    return str(canal or "").upper() == "SMS" and _con_proveedor_sms(idcartera)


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


COLUMNAS_CONTACTO = ["contacto_mes", "fecha_ultimo_cef"]


def columnas_sms(idcartera: int, con_operaciones: bool = False) -> List[str]:
    proveedor = PROVEEDORES_SMS[int(idcartera)]
    columnas = COLUMNAS_SMS + [proveedor["campania"]] + ([proveedor["alterna"]] if proveedor.get("alterna") else [])
    return columnas + COLUMNAS_CONTACTO + ([COLUMNA_OPERACION] if con_operaciones else [])


# Mejor contacto del cliente en el mes (score.GestionCliente.MgContacto): CEF · CNE · NOC · SIN_TIPO · SG
NOMBRE_CONTACTO = {"SG": "SIN GESTION", "SIN_TIPO": "SIN TIPO"}


def contacto_cliente(f: Dict[str, Any]) -> List[Any]:
    """[contacto del mes, fecha del último CEF] del cliente (Hardy 01/12: «si tuvo contacto o no, cuándo fue»)."""
    mg = str(f.get("MgContacto") or "").strip().upper()
    fecha = f.get("FechaUltimoCef")
    if hasattr(fecha, "date"):
        fecha = fecha.date()
    return [NOMBRE_CONTACTO.get(mg, mg) or None, fecha]


def _fila_sms(f: Dict[str, Any], dni: str, m: Dict[str, Any], con_alterna: bool) -> List[Any]:
    fila = [_numero_telefono(f.get("Telefono")), None, dni or None,
            _numero(m.get("capital")), _numero(m.get("deuda")), _numero(m.get("campania"), 0)]
    if con_alterna:
        fila.append(_numero(m.get("alterna"), 0))
    return fila + contacto_cliente(f)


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
    textos = [columnas.index("dni")] + ([len(columnas) - 1] if con_operaciones else [])  # dni y operación: texto
    fecha = columnas.index("fecha_ultimo_cef") if "fecha_ultimo_cef" in columnas else None
    for fila in filas:
        celdas = list(fila)
        for i in textos:
            if celdas[i] is not None:
                celda = WriteOnlyCell(hoja, value=str(celdas[i]))
                celda.number_format = "@"
                celdas[i] = celda
        if fecha is not None and celdas[fecha] is not None:
            celda = WriteOnlyCell(hoja, value=celdas[fecha])
            celda.number_format = "DD/MM/YYYY"
            celdas[fecha] = celda
        hoja.append(celdas)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def exportar_sms_xlsx(id_base: int, idcartera: int, con_operaciones: bool = False) -> bytes:
    proveedor = PROVEEDORES_SMS[int(idcartera)]
    montos_de: Callable = proveedor["montos"]
    with engine_siscob.connect() as conn:
        filas_base = [dict(f) for f in conn.execute(text(SQL_FILAS_MARCADOR), {"id": id_base}).mappings().all()]
        montos = montos_de(conn)
    filas = armar_filas_sms(filas_base, montos, bool(proveedor.get("alterna")), con_operaciones)
    return libro_sms(filas, columnas_sms(idcartera, con_operaciones), con_operaciones)


# ================================================================ Excel de marcador (predictivo y preview)
# Pedido de Hardy (29/11 y 01/12/2026): «documento, idcliente, telefono, capital/campaña, score y tramo», para poder
# ordenar por monto. Capital y campaña van en dos columnas (D3 sin respuesta: dos columnas permiten ordenar por
# cualquiera de las dos). Una fila por teléfono, en el orden de la base; los montos son del cliente.
# - CAPITAL: el capital del cliente en el universo del score (score.vw_BaseTrabajo), el mismo que suma la columna
#   Capital del histórico. Se lee al descargar: en una base antigua es el capital de hoy, no el del día de generación.
# - CAMPAÑA: según la cartera (adenda 5.1). Carteras sin regla implementada: columna vacía (nunca se inventa).
CANALES_MARCADOR_XLSX = ("PRED", "PREVIEW")
COLUMNAS_MARCADOR = ["DOCUMENTO", "IDCLIENTE", "TELEFONO", "CAPITAL", "CAMPAÑA", "RANGO_CAMPAÑA", "SCORE", "TRAMO"]

SQL_FILAS_MARCADOR = """
    WITH cli AS (
        SELECT DISTINCT IdCartera, DNI FROM score.BaseDetalle WHERE IdBase = :id
    ), cap AS (
        SELECT t.IdCartera, t.DNI, MAX(t.Capital) AS Capital, MAX(t.MgContacto) AS MgContacto,
               MAX(t.FechaUltimoCef) AS FechaUltimoCef
        FROM score.vw_BaseTrabajo AS t
        INNER JOIN cli ON cli.IdCartera = t.IdCartera AND cli.DNI = t.DNI
        GROUP BY t.IdCartera, t.DNI
    )
    SELECT d.Posicion, d.IdCartera, d.DNI, COALESCE(d.IdCliente, u.IdCliente) AS IdCliente, d.Telefono,
           d.Score, d.Tramo, cap.Capital, cap.MgContacto, cap.FechaUltimoCef
    FROM score.BaseDetalle AS d
    LEFT JOIN score.TelefonoUniverso AS u
           ON u.IdCartera = d.IdCartera AND u.DNI = d.DNI AND u.Telefono = d.Telefono
    LEFT JOIN cap ON cap.IdCartera = d.IdCartera AND cap.DNI = d.DNI
    WHERE d.IdBase = :id
    ORDER BY d.Posicion
"""

# ---------------------------------------------------------------- campaña por cuenta (asignación de Desarrollo)
# Reglas de Hardy (30/11 y 01/12/2026). Cada fuente da una fila por cuenta u operación; la campaña del cliente es la
# suma de sus cuentas. Un importe vacío, 0 o negativo no cuenta y se pasa al siguiente de la cascada (como Documentos).
# Si una misma cuenta aparece con montos distintos (dos cortes cargados), la campaña de ese cliente queda vacía.
def _primero_positivo(fila: Dict[str, Any], campos) -> Dict[str, Any]:
    for campo, fuente in campos:
        monto = _positivo(fila.get(campo))
        if monto is not None:
            return {"campania": monto, "fuente": fuente}
    return {"campania": None, "fuente": None}


def _positivo(valor: Any) -> Optional[Decimal]:
    numero = _decimal(valor)
    return numero if numero is not None and numero > 0 else None


def campania_cuenta_interbank(fila: Dict[str, Any]) -> Dict[str, Any]:
    """117: máximo → óptimo → capital (el «máximo» es el descuento máximo, o sea el monto más bajo)."""
    return _primero_positivo(fila, (("IMPORTE_CANCELACION_MAXIMO", "MAXIMO"), ("IMPORTE_CANCELACION_OPTIMO", "OPTIMO"),
                                    ("CAPITAL", "CAPITAL")))


def campania_cuenta_castigo(fila: Dict[str, Any]) -> Dict[str, Any]:
    """124 y 144: (1 − Porcent_Camp) × SdoCap, la campaña mínima (misma fórmula que Documentos). Sin Porcent_Camp,
    el capital de la operación."""
    capital = _positivo(fila.get("SdoCap"))
    if capital is None:
        return {"campania": None, "fuente": None}
    pct = _decimal(fila.get("Porcent_Camp"))
    if pct is None:
        return {"campania": capital, "fuente": "CAPITAL"}
    monto = capital * (Decimal("1") - pct)
    return {"campania": monto, "fuente": "PORCENT_CAMP"} if monto > 0 else {"campania": capital, "fuente": "CAPITAL"}


def campania_cuenta_sip(fila: Dict[str, Any]) -> Dict[str, Any]:
    """132: LTD_PLUS si hay; si no, LTD_ESPECIAL_FERIA; si no, LTD (= capital × (1 − pct_dscto)). Mismo orden que
    Documentos. Sin ninguno (convenio), la cuenta queda sin campaña."""
    return _primero_positivo(fila, (("LTD_PLUS", "LTD_PLUS"), ("LTD_ESPECIAL_FERIA", "LTD_ESPECIAL_FERIA"),
                                    ("LTD", "LTD")))


def campania_cuenta_ibk_propia(fila: Dict[str, Any]) -> Dict[str, Any]:
    """137: IMPORTE_CANCELACION; sin dato, el capital de la cuenta."""
    return _primero_positivo(fila, (("IMPORTE_CANCELACION", "IMPORTE_CANCELACION"), ("CAPITAL", "CAPITAL")))


FUENTES_CAMPANIA: Dict[str, Dict[str, Any]] = {
    "INTERBANK": {"documento": "NRO_DOCUMENTO", "cuenta": "CJ", "regla": campania_cuenta_interbank, "sql": """
        SELECT DISTINCT A.NRO_DOCUMENTO, A.CJ, A.CAPITAL, A.IMPORTE_CANCELACION_MAXIMO, A.IMPORTE_CANCELACION_OPTIMO
        FROM Desarrollo.dbo.Actualizacion_Interbank AS A WITH (NOLOCK)"""},
    "CASTIGO_IND": {"documento": "NumDoc", "cuenta": "Operacion", "regla": campania_cuenta_castigo, "sql": """
        SELECT DISTINCT C.NumDoc, C.Operacion, C.SdoCap, C.Porcent_Camp
        FROM Desarrollo.dbo.COMPARTAMOS_CASTIGO AS C WITH (NOLOCK)"""},
    "CASTIGO_GRUPAL": {"documento": "NumDoc", "cuenta": "Operacion", "regla": campania_cuenta_castigo, "sql": """
        SELECT DISTINCT C.NumDoc, C.Operacion, C.SdoCap, C.Porcent_Camp
        FROM Desarrollo.dbo.COMPARTAMOS_GRUPAL_CASTIGO AS C WITH (NOLOCK)"""},
    "SIP": {"documento": "DNI", "cuenta": "NUM_CUENTA_ORI", "regla": campania_cuenta_sip, "sql": """
        SELECT DISTINCT F.DNI, F.NUM_CUENTA_ORI, F.LTD_PLUS, F.LTD_ESPECIAL_FERIA, F.LTD
        FROM Desarrollo.dbo.actualizacionfoh AS F WITH (NOLOCK)"""},
    "IBK_PROPIA": {"documento": "NRO_DOCUMENTO", "cuenta": "CJ", "regla": campania_cuenta_ibk_propia, "sql": """
        SELECT DISTINCT P.NRO_DOCUMENTO, P.CJ, P.CAPITAL, P.IMPORTE_CANCELACION
        FROM Desarrollo.dbo.CARTERA_IBK_PROPIA AS P WITH (NOLOCK)"""},
}


def agrupar_cuentas(filas: List[Dict[str, Any]], fuente: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """{clave_documento: {campania, conflicto, detalle}}: suma de las campañas de las cuentas del cliente."""
    cuentas: Dict[tuple, List[Dict[str, Any]]] = {}
    for fila in filas:
        clave = clave_documento(fila.get(fuente["documento"]))
        if not clave or clave == "0":
            continue
        cuenta = str(fila.get(fuente["cuenta"]) if fila.get(fuente["cuenta"]) is not None else "").strip()
        cuentas.setdefault((clave, cuenta), []).append(fila)
    salida: Dict[str, Dict[str, Any]] = {}
    for (clave, cuenta), repetidas in cuentas.items():
        cli = salida.setdefault(clave, {"campania": None, "conflicto": False, "detalle": []})
        if len(repetidas) > 1:
            cli["conflicto"] = True
            continue
        monto = fuente["regla"](repetidas[0])
        cli["detalle"].append({"operacion": cuenta, **monto})
        if monto["campania"] is not None:
            cli["campania"] = (cli["campania"] or Decimal("0")) + monto["campania"]
    for cli in salida.values():
        if cli["conflicto"]:
            cli["campania"] = None
    return salida


def agrupar_interbank(filas: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    return agrupar_cuentas(filas, FUENTES_CAMPANIA["INTERBANK"])


def _lector(nombre: str) -> Callable:
    def leer(conn) -> Dict[str, Dict[str, Any]]:
        fuente = FUENTES_CAMPANIA[nombre]
        filas = [dict(f) for f in conn.execute(text(fuente["sql"])).mappings().all()]
        return agrupar_cuentas(filas, fuente)
    return leer


# Campaña del marcador por cartera. "fuente": lee la asignación; "factor_capital": factor sobre el capital de la base.
# Es también la campaña del filtro «Rango de campaña» del generador (rango_campania_service, 14/12/2026): una sola
# regla por cartera. "regla" describe el cálculo en el catálogo del generador (score.CampoCartera.Columna).
CAMPANIA_MARCADOR: Dict[int, Dict[str, Any]] = {
    112: {"fuente": montos_mibanco,                  # campaña SISCOB (la principal en MiBanco)
          "regla": "CEILING(SAL_PRE × (1.20 − descuento)) · ACT_MIBANCO_CASTIGO"},
    117: {"fuente": _lector("INTERBANK"),
          "regla": "cancelación máximo → óptimo → capital · Actualizacion_Interbank"},
    124: {"fuente": _lector("CASTIGO_IND"),
          "regla": "(1 - Porcent_Camp) × SdoCap · COMPARTAMOS_CASTIGO"},
    144: {"fuente": _lector("CASTIGO_GRUPAL"),
          "regla": "(1 - Porcent_Camp) × SdoCap · COMPARTAMOS_GRUPAL_CASTIGO"},
    132: {"fuente": _lector("SIP"),
          "regla": "LTD_PLUS → LTD_ESPECIAL_FERIA → LTD · actualizacionfoh"},
    137: {"fuente": _lector("IBK_PROPIA"),
          "regla": "IMPORTE_CANCELACION → capital · CARTERA_IBK_PROPIA"},
    126: {"factor_capital": Decimal("1"), "regla": "capital del score"},     # vigentes: solo capital
    128: {"factor_capital": Decimal("1"), "regla": "capital del score"},
    133: {"factor_capital": Decimal("1"), "regla": "capital del score"},
    148: {"factor_capital": Decimal("0.5"), "regla": "50 % del capital del score"},   # propia SIP
}


def rango_campania(monto: Optional[Decimal]) -> Optional[str]:
    """Tramo de la campaña con la escala del filtro «Rango de campaña» (dashboard de Analytics + 20 mil a más,
    Hardy 14/12/2026). Antes usaba la escala de capital: el Excel y el filtro mostraban tramos distintos.
    Sin campaña (vacía o no positiva): vacío."""
    from app.services.rango_campania_service import etiqueta
    return etiqueta(monto)


def usa_formato_marcador(canal: Any) -> bool:
    return str(canal or "").upper() in CANALES_MARCADOR_XLSX


def armar_filas_marcador(filas_base: List[Dict[str, Any]], montos_por_cartera: Dict[int, Dict[str, Dict[str, Any]]]
                         ) -> List[List[Any]]:
    salida = []
    for f in filas_base:
        dni = str(f.get("DNI") if f.get("DNI") is not None else "").strip()
        idc = int(f.get("IdCartera")) if f.get("IdCartera") is not None else None
        capital = _decimal(f.get("Capital"))
        regla = CAMPANIA_MARCADOR.get(idc) or {}
        campania = None
        if "factor_capital" in regla:
            campania = capital * regla["factor_capital"] if capital is not None else None
        elif "fuente" in regla:
            campania = ((montos_por_cartera.get(idc) or {}).get(clave_documento(dni)) or {}).get("campania")
        telefono = str(f.get("Telefono") if f.get("Telefono") is not None else "").strip() or None
        salida.append([dni or None, f.get("IdCliente"), telefono, _numero(capital), _numero(campania),
                       rango_campania(campania), f.get("Score"), f.get("Tramo")])
    return salida


def libro_marcador(filas: List[List[Any]]) -> bytes:
    libro = Workbook(write_only=True)
    hoja = libro.create_sheet("BASE")
    hoja.append(COLUMNAS_MARCADOR)
    for fila in filas:
        celdas = list(fila)
        for i in (0, 2):    # documento y teléfono como texto (ceros a la izquierda)
            if celdas[i] is not None:
                celda = WriteOnlyCell(hoja, value=str(celdas[i]))
                celda.number_format = "@"
                celdas[i] = celda
        hoja.append(celdas)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def exportar_marcador_xlsx(id_base: int) -> bytes:
    with engine_siscob.connect() as conn:
        filas_base = [dict(f) for f in conn.execute(text(SQL_FILAS_MARCADOR), {"id": id_base}).mappings().all()]
        montos = _montos_carteras(conn, filas_base, id_base)
    return libro_marcador(armar_filas_marcador(filas_base, montos))



# ================================================================ SMS (resto de carteras) e IVR/TTS (01/12/2026)
# Hardy: SMS en formato MOWA para todas las carteras, y en los canales alternos «si tuvo contacto o no, cuándo fue».
# SMS: numero | mensaje (vacío) | dni | capital | campaña | rango_campaña | contacto_mes | fecha_ultimo_cef
# IVR/TTS (29/11: «documento, teléfono, opciones»): documento | telefono | las mismas opciones.
# Montos por cliente como en el Excel de marcador (CAMPANIA_MARCADOR); sin «con operaciones» (solo MiBanco).
COLUMNAS_OPCIONES = ["capital", "campaña", "rango_campaña"] + COLUMNAS_CONTACTO
COLUMNAS_SMS_GENERAL = ["numero", "mensaje", "dni"] + COLUMNAS_OPCIONES
COLUMNAS_IVR = ["documento", "telefono"] + COLUMNAS_OPCIONES
CANALES_IVR = ("IVR",)


def usa_formato_ivr(canal: Any) -> bool:
    return str(canal or "").upper() in CANALES_IVR


def armar_filas_alternas(filas_base: List[Dict[str, Any]], montos_por_cartera: Dict[int, Dict[str, Dict[str, Any]]],
                         canal: str) -> List[List[Any]]:
    salida = []
    for f, marcador in zip(filas_base, armar_filas_marcador(filas_base, montos_por_cartera)):
        dni, _, telefono, capital, campania, rango = marcador[:6]
        opciones = [capital, campania, rango] + contacto_cliente(f)
        if canal == "IVR":
            salida.append([dni, telefono] + opciones)
        else:
            salida.append([_numero_telefono(telefono), None, dni] + opciones)
    return salida


def _montos_carteras(conn, filas_base: List[Dict[str, Any]], id_base: int) -> Dict[int, Dict[str, Dict[str, Any]]]:
    montos = {}
    for idc in {int(f["IdCartera"]) for f in filas_base if f.get("IdCartera") is not None}:
        if "fuente" not in CAMPANIA_MARCADOR.get(idc, {}):
            continue
        try:
            montos[idc] = CAMPANIA_MARCADOR[idc]["fuente"](conn)
        except Exception:    # la asignación no se pudo leer: el archivo sale igual, con la campaña vacía
            logger.exception("Campaña de la cartera %s no disponible para la base %s", idc, id_base)
            montos[idc] = {}
    return montos


def libro_alterno(filas: List[List[Any]], columnas: List[str], hoja_nombre: str) -> bytes:
    libro = Workbook(write_only=True)
    hoja = libro.create_sheet(hoja_nombre)
    hoja.append(columnas)
    textos = [i for i, c in enumerate(columnas) if c in ("dni", "documento", "telefono")]
    fecha = columnas.index("fecha_ultimo_cef")
    for fila in filas:
        celdas = list(fila)
        for i in textos:
            if celdas[i] is not None:
                celda = WriteOnlyCell(hoja, value=str(celdas[i]))
                celda.number_format = "@"
                celdas[i] = celda
        if celdas[fecha] is not None:
            celda = WriteOnlyCell(hoja, value=celdas[fecha])
            celda.number_format = "DD/MM/YYYY"
            celdas[fecha] = celda
        hoja.append(celdas)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def exportar_alterno_xlsx(id_base: int, canal: str) -> bytes:
    canal = "IVR" if usa_formato_ivr(canal) else "SMS"
    with engine_siscob.connect() as conn:
        filas_base = [dict(f) for f in conn.execute(text(SQL_FILAS_MARCADOR), {"id": id_base}).mappings().all()]
        montos = _montos_carteras(conn, filas_base, id_base)
    filas = armar_filas_alternas(filas_base, montos, canal)
    if canal == "IVR":
        return libro_alterno(filas, COLUMNAS_IVR, "BASE")
    return libro_alterno(filas, COLUMNAS_SMS_GENERAL, "Hoja1")
