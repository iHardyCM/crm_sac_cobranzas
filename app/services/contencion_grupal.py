"""Contención de Compartamos grupal vigente: qué cuotas cubre el monto que asigna el banco.

`Mto_Sdo_paraContener_DESC%` es UN monto que puede cubrir una o varias cuotas, o ser la cancelación.
Aquí no se supone por producto: se comprueba con qué cuotas cuadra.

    capital de las k cuotas más atrasadas × (1 − % campaña) = monto del banco

Reglas de Hardy (23/12/2026):
  - Si el cliente paga solo la cuota más atrasada y esa cuota con cargos es menor a S/ 100,
    se cobra completa, sin descuento.
  - Si paga las cuotas que cubre la contención, se cobra el monto del banco.
  - Si con las cuotas que paga termina el crédito (son las últimas), se cobra la CANCELACIÓN, no la campaña
    de cuota. Si paga solo una parte, esa cuota lleva el descuento de campaña.
    Cancelación = saldo capital de hoy × (1 − % cancelación); si no hubo pagos es el monto del banco.
  - En los demás casos: capital de las cuotas × (1 − % campaña).
  - Nunca se propone más que el total de las cuotas con cargos.

Validado con toda la cartera el 23/12/2026: de los créditos que están en el SAC y tienen monto, cuadra el 99.5 %.
Los que no cuadran son clientes que pagaron después de la asignación (estado YA_PAGO si avanzaron de cuota).
"Sin Campaña": el monto del banco es el capital completo de la cuota (descuento 0).

Lo usan el Radar y los documentos. El SQL del SISCOB repite la misma regla:
tools/sql/siscob_info_adicional_grupal.sql
"""
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

CUOTA_SIN_DESCUENTO_MENOR_A = Decimal("100")
TOLERANCIA = Decimal("0.02")
CENTIMO = Decimal("0.01")
PATRON_SIN_CAMPANA = re.compile(r"sin\s*campa", re.IGNORECASE)
PATRON_CAPITAL = re.compile(r"(\d+(?:[.,]\d+)?)\s*%\s*capital", re.IGNORECASE)


def _decimal(valor):
    if valor is None or valor == "":
        return None
    try:
        numero = Decimal(str(valor).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
    return numero if numero.is_finite() else None


def _redondear(valor):
    return valor.quantize(CENTIMO, rounding=ROUND_HALF_UP)


def descuento_capital(texto):
    """'45% Capital' -> 45. Cualquier otra condición no es un descuento sobre capital: None."""
    coincidencia = PATRON_CAPITAL.search(str(texto or ""))
    if not coincidencia:
        return None
    descuento = Decimal(coincidencia.group(1).replace(",", "."))
    return descuento if 0 < descuento < 100 else None


def descuento_campana(texto):
    """Igual que descuento_capital, pero 'Sin Campaña' es descuento 0 (se cobra el capital completo)."""
    if PATRON_SIN_CAMPANA.search(str(texto or "")):
        return Decimal("0")
    return descuento_capital(texto)


def calcular_contencion(capital, total, cuota_inicial, monto, monto_cancelacion=None, pct_campana=None,
                        pct_campana_100=None, pct_cancelacion=None, cuotas_aprobadas=None,
                        cuotas_pagadas=None, seguro=None, saldo_capital=None):
    """capital y total: CT 1..3 (solo capital) y CT k + CT k1..k5 (con cargos), de la más atrasada en adelante.

    cuotas_pagadas: las de la asignación; sirve para saber si el cliente avanzó de cuota desde entonces.
    seguro: CT 11, CT 21, CT 31.
    saldo_capital: SdoCapital del SAC; hace falta cuando debe más cuotas de las tres que detalla."""
    capitales, totales = [], []
    for capital_k, total_k in zip(capital, total):
        capital_k = _decimal(capital_k)
        if capital_k is None or capital_k <= 0:
            break
        capitales.append(capital_k)
        totales.append(max(_decimal(total_k) or capital_k, capital_k))

    monto = _decimal(monto)
    inicial = _decimal(cuota_inicial)
    inicial = int(inicial) if inicial is not None else None
    campana = descuento_campana(pct_campana)
    campana_100 = descuento_campana(pct_campana_100)
    cancelacion = _decimal(monto_cancelacion)

    def con_descuento(valor, descuento):
        return valor * (100 - descuento) / 100

    aprobadas, pagadas = _decimal(cuotas_aprobadas), _decimal(cuotas_pagadas)
    pendientes = int(aprobadas) - inicial + 1 if aprobadas is not None and inicial is not None else None
    avanzo = pagadas is not None and inicial is not None and inicial > int(pagadas) + 1
    # cierre: cuántas de las cuotas detalladas terminan el crédito (None si debe más de las que trae el SAC).
    cierre = len(capitales) if capitales and pendientes is not None and pendientes <= len(capitales) else None

    pct_cancelar = descuento_capital(pct_cancelacion)
    saldo = _decimal(saldo_capital) or (sum(capitales) if cierre else None)
    monto_cancelar = None
    if pct_cancelar is not None and saldo:
        monto_cancelar = con_descuento(saldo, pct_cancelar)
        if cancelacion and abs(monto_cancelar - cancelacion) <= TOLERANCIA:
            monto_cancelar = cancelacion
    elif cancelacion and cancelacion > 0 and not avanzo:
        monto_cancelar = cancelacion

    monto_banco = monto
    estado, cantidad, descuento, motivo = "SIN_DATO", None, None, None
    if monto is not None and monto > 0 and capitales:
        estado = "NO_CUADRA"
        if cancelacion and abs(cancelacion - monto) <= TOLERANCIA:
            estado, descuento, cantidad = "CANCELACION", pct_cancelar, pendientes or len(capitales)
            if monto_cancelar is None:
                estado, cantidad = "YA_PAGO", None
            elif abs(monto_cancelar - monto) > TOLERANCIA:
                monto, motivo = monto_cancelar, "RECALCULADA"
        else:
            for k in range(1, len(capitales) + 1):
                for opcion in (campana, campana_100):
                    if opcion is not None and abs(con_descuento(sum(capitales[:k]), opcion) - monto) <= TOLERANCIA:
                        estado, cantidad, descuento = "CAMPANA", k, opcion
                        break
                if cantidad:
                    break
            if estado == "NO_CUADRA" and avanzo:
                estado = "YA_PAGO"

    # Si no paga justo lo que cubre la contención, el descuento es el que cuadró o el del cliente.
    descuento_cuota = descuento if estado == "CAMPANA" else campana
    if estado == "CAMPANA" and cantidad == cierre and monto_cancelar is not None:
        # El banco puso campaña de cuota, pero son las últimas: pagarlas termina el crédito.
        estado, descuento, monto, motivo = "CANCELACION", pct_cancelar, monto_cancelar, "ULTIMAS_CUOTAS"
    propuestas = []
    for k in range(1, len(capitales) + 1):
        total_k = sum(totales[:k])
        if k == 1 and total_k < CUOTA_SIN_DESCUENTO_MENOR_A:
            regla, propuesto = "COMPLETA", total_k
        elif k == cierre and monto_cancelar is not None:
            regla, propuesto = "CANCELACION", monto_cancelar
        elif k == cantidad and estado == "CAMPANA":
            regla, propuesto = "CAMPANA", monto
        elif descuento_cuota is not None:
            regla = "DESCUENTO" if descuento_cuota > 0 else "SIN_CAMPANA"
            propuesto = con_descuento(sum(capitales[:k]), descuento_cuota)
        else:
            regla, propuesto = "SIN_REGLA", None
        propuestas.append({
            "cuotas": k,
            "monto": float(_redondear(min(propuesto, total_k))) if propuesto is not None else None,
            "total": float(_redondear(total_k)),
            "regla": regla,
        })

    visibles = min(cantidad or 0, len(capitales))
    detalle = [{
        "numero": inicial + k if inicial is not None else None,
        "capital": float(_redondear(capitales[k])),
        "total": float(_redondear(totales[k])),
        "pago": float(_redondear(con_descuento(capitales[k], descuento))) if descuento is not None else None,
    } for k in range(visibles)]

    # Desglose por cuota: cuánto cobrar por cada una sola y cuánto aporta a la contención.
    seguros = [_decimal(valor) or Decimal("0") for valor in (seguro or [])]
    desglose = []
    for k, (capital_k, total_k) in enumerate(zip(capitales, totales)):
        if total_k < CUOTA_SIN_DESCUENTO_MENOR_A:
            regla, cobro = "COMPLETA", total_k
        elif cierre == 1 and monto_cancelar is not None:
            regla, cobro = "CANCELACION", min(monto_cancelar, total_k)
        elif descuento_cuota is not None:
            regla = "DESCUENTO" if descuento_cuota > 0 else "SIN_CAMPANA"
            cobro = min(con_descuento(capital_k, descuento_cuota), total_k)
        else:
            regla, cobro = "SIN_REGLA", None
        seguro_k = seguros[k] if k < len(seguros) else Decimal("0")
        desglose.append({
            "numero": inicial + k if inicial is not None else None,
            "capital": float(_redondear(capital_k)),
            "seguro": float(_redondear(seguro_k)),
            "otros_cargos": float(_redondear(total_k - capital_k - seguro_k)),
            "total": float(_redondear(total_k)),
            "descuento": float(descuento_cuota) if regla == "DESCUENTO" else 0.0 if cobro is not None else None,
            "cobrar_sola": float(_redondear(cobro)) if cobro is not None else None,
            "regla": regla,
            "contener": detalle[k]["pago"] if k < len(detalle) and estado == "CAMPANA" else None,
            "cancelar": float(_redondear(con_descuento(capital_k, pct_cancelar)))
            if pct_cancelar is not None and monto_cancelar is not None else None,
        })
    return {
        "estado": estado,
        "monto": float(_redondear(monto)) if monto is not None else None,
        "monto_banco": float(_redondear(monto_banco)) if monto_banco is not None else None,
        "motivo_cancelacion": motivo,
        "cancelacion": {
            "monto": float(_redondear(monto_cancelar)),
            "descuento": float(pct_cancelar) if pct_cancelar is not None else None,
            "cuotas": pendientes,
            "numeros": [inicial + k for k in range(cierre)] if cierre else [],
        } if monto_cancelar is not None and capitales else None,
        "cuotas": cantidad,
        "descuento": float(descuento) if descuento is not None else None,
        "numeros": [inicial + k for k in range(cantidad)] if cantidad and inicial is not None else [],
        "detalle": detalle,
        "propuestas": propuestas,
        "desglose": desglose,
        "cuotas_pagadas_asignacion": int(_decimal(cuotas_pagadas)) if _decimal(cuotas_pagadas) is not None else None,
    }
