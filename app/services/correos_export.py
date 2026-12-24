"""Archivos de la base de correos: base para Teleprom (por cliente y por operación) y Excel de control.
Desde la fase 1c (14/12/2026) cada archivo se baja directo con su botón; ya no se arma un .zip."""
from __future__ import annotations

import io
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from app.services.correos_service import monto_texto

FUENTE = Font(name="Arial", size=10)
NEGRITA = Font(name="Arial", size=10, bold=True)
CABECERA = Font(name="Arial", size=10, bold=True, color="FFFFFF")
RELLENO = PatternFill("solid", fgColor="1F4E78")


def _valor(v: Any) -> Any:
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v


def hoja(wb: Workbook, nombre: str, df: pd.DataFrame, columnas: Sequence[str], texto: Sequence[str] = (),
         numeros: Sequence[str] = ()) -> None:
    ws = wb.create_sheet(nombre)
    ws.append(list(columnas))
    for c in ws[1]:
        c.font, c.fill = CABECERA, RELLENO
    for fila in df.reindex(columns=list(columnas)).itertuples(index=False):
        ws.append([_valor(v) for v in fila])
    for j, col in enumerate(columnas, 1):
        letra = get_column_letter(j)
        for celda in ws[letra][1:]:
            celda.font = FUENTE
            if col in texto and celda.value is not None:
                celda.value, celda.number_format = str(celda.value), "@"
            elif col in numeros:
                celda.number_format = "#,##0.00"
        largo = max([len(str(col))] + [len(str(v)) for v in df[col].head(300)] if col in df and len(df) else [len(str(col))])
        ws.column_dimensions[letra].width = min(60, max(10, largo + 2))
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def _libro(*hojas) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for h in hojas:
        hoja(wb, *h[:3], **(h[3] if len(h) > 3 else {}))
    salida = io.BytesIO()
    wb.save(salida)
    return salida.getvalue()


def bases(r: Dict[str, Any]) -> Dict[str, bytes]:
    """Archivos de envío según el perfil de la cartera."""
    cartera, base = r["cartera"], r["base"]
    fecha = date.today().strftime("%Y%m%d")
    if cartera.perfil == "MIBANCO":
        cols = ["DOCUMENTO", "EMAIL", "NOMBRE", "DEUDA_TOTAL", "CAPITAL"]
        cols_op = ["DOCUMENTO", "EMAIL", "NOMBRE", "OPERACION", "DEUDA_TOTAL", "CAPITAL"]
        num = {"numeros": ("DEUDA_TOTAL", "CAPITAL"), "texto": ("DOCUMENTO", "OPERACION")}
        return {
            f"BASE_CORREOS_{cartera.codigo}_{fecha}_CLIENTE.xlsx": _libro(("BASE", base, cols, num)),
            f"BASE_CORREOS_{cartera.codigo}_{fecha}_OPERACION.xlsx": _libro(("BASE", r["operaciones"], cols_op, num)),
        }
    if cartera.perfil == "GENERAL":     # SIP y propias (24/12/2026)
        montos = ["DEUDA_TOTAL", "CAPITAL", "IMPORTE_CANCELACION"]
        num = {"numeros": montos, "texto": ("DOCUMENTO", "OPERACION")}
        cliente = base.rename(columns={"IMPORTE": "IMPORTE_CANCELACION", "MARCA": "ORIGEN_IMPORTE"})
        operacion = r["operaciones"].rename(columns={"IMPORTE": "IMPORTE_CANCELACION", "IMPORTE_FUENTE": "ORIGEN_IMPORTE"})
        inicio, fin = ["DOCUMENTO", "EMAIL", "NOMBRE"], montos + ["ORIGEN_IMPORTE", "FUENTE"]
        return {
            f"BASE_CORREOS_{cartera.codigo}_{fecha}_CLIENTE.xlsx": _libro(("BASE", cliente, inicio + fin, num)),
            f"BASE_CORREOS_{cartera.codigo}_{fecha}_OPERACION.xlsx":
                _libro(("BASE", operacion, inicio + ["OPERACION"] + fin, num)),
        }
    # Teleprom con importe (Interbank): Nombre, Dato1 documento, Dato2 marca del importe, Dato3 fuente del correo,
    # Dato5 deuda total y Dato6 importe de cancelación, como texto con separador de miles.
    # Por operación (24/12/2026): los montos son los de cada cuenta y Dato4 lleva el número de cuenta (CJ).
    def teleprom(df, marca, operacion):
        return pd.DataFrame({
            "Correo": df.EMAIL, "Nombre": df.NOMBRE, "Dato1": df.DOCUMENTO, "Dato2": df[marca], "Dato3": df.FUENTE,
            "Dato4": df.OPERACION if operacion else "", "Dato5": df.DEUDA_TOTAL.map(monto_texto),
            "Dato6": df.IMPORTE.map(monto_texto)})
    cols = ["Correo", "Nombre", "Dato1", "Dato2", "Dato3", "Dato4", "Dato5", "Dato6"]
    formato = {"texto": ("Dato1", "Dato4", "Dato5", "Dato6")}
    return {
        f"BASE_CORREOS_{cartera.codigo}_{fecha}_CLIENTE.xlsx": _libro(("BASE", teleprom(base, "MARCA", False), cols, formato)),
        f"BASE_CORREOS_{cartera.codigo}_{fecha}_OPERACION.xlsx":
            _libro(("BASE", teleprom(r["operaciones"], "IMPORTE_FUENTE", True), cols, formato)),
    }


ETIQUETAS = [
    ("clientes", "Clientes en la asignación"), ("cuentas", "Cuentas u operaciones en la asignación"),
    ("cuentas_excluidas_tipo", "Cuentas excluidas (tipo de cartera o fuera del SAC)"),
    ("clientes_solo_excluidas", "Clientes que solo tienen cuentas excluidas"),
    ("clientes_con_correo", "Clientes de la asignación con algún correo"),
    ("correos_candidatos", "Correos candidatos (cliente + correo)"), ("correos_quitados", "Correos quitados"),
    ("correos_base", "Correos en la base"), ("clientes_base", "Clientes en la base"),
    ("filas_por_operacion", "Filas de la base por operación"),
    ("deuda_total_base", "Deuda total de los clientes de la base"), ("capital_base", "Capital de los clientes de la base"),
    ("importe_base", "Importe de cancelación de los clientes de la base"),
    ("revisar", "Correos para revisar (hoja REVISAR)"), ("sospechosos", "Correos con dominio sospechoso"),
    ("corregidos", "Correos de la base que entraron corregidos (hoja CORREGIDOS)"),
    ("compartidos", "Correos repetidos en 3 o más clientes (hoja COMPARTIDOS; no se quitan)"),
    ("invalidos", "Correos inválidos de la cartera para corregir (hoja INVALIDOS)"),
    ("correos_otras_carteras", "Correos de clientes de otras carteras (no son de esta base; no se cuentan)"),
]


def control(r: Dict[str, Any]) -> bytes:
    res, cartera, op = r["resumen"], r["cartera"], r["opciones"]
    wb = Workbook()
    ws = wb.active
    ws.title = "RESUMEN"
    ws.append([f"Base de correos · {cartera.idcartera} {cartera.nombre} · {date.today():%d/%m/%Y}"])
    ws["A1"].font = Font(name="Arial", size=11, bold=True)
    ws.append([])
    for k, etiqueta in ETIQUETAS:
        if res.get(k) is not None:
            ws.append([etiqueta, res[k]])
            if k.endswith("_base") and isinstance(res[k], float):
                ws.cell(ws.max_row, 2).number_format = "#,##0.00"
    for titulo, datos in (("Quitados por motivo", res["quitados_por_motivo"]), ("Correos por fuente", res["por_fuente"]),
                          ("Clientes por importe", res["por_marca"])):
        if datos:
            ws.append([])
            ws.append([titulo])
            ws.cell(ws.max_row, 1).font = NEGRITA
            for k, v in datos.items():
                ws.append([k, v])
    ws.append([])
    ws.append(["Reglas aplicadas"])
    ws.cell(ws.max_row, 1).font = NEGRITA
    reglas = [
        ("Condición que sale", ", ".join(op.quitar_condiciones) or "ninguna"),
        ("PDP que sale", ", ".join(op.quitar_pdp) or "ninguna (van a REVISAR)"),
        ("Rebotes temporales", "se quitan" if op.quitar_temporales else "no se quitan (Mailbox_Full, Soft_Bounce, Transient_Bounce)"),
        ("Devoluciones", "Inválidos, rebotes y fallidos de cualquier banco; desuscrito y spam solo de este banco"),
        ("Fuentes de correo", "Asignación" + (" + archivos cargados" if op.usar_archivos else "")
         + (" + bases internas (227)" if op.usar_bases_internas else "")),
    ]
    if cartera.perfil == "TELEPROM_IMPORTE":
        reglas += [("Tipo de cartera", "No van cancelación con/sin nota de abono ni transacción"),
                   ("Dato6", "Óptimo de cada cuenta; sin óptimo, su capital (Dato2 = CAPITAL u OPTIMO+CAPITAL)")]
    reglas.append(("Correos de relleno", "Salen a@…, notiene@…, 0@…, etc. (hoja QUITADOS); «Está bien, usarlo» los devuelve"))
    if cartera.perfil == "GENERAL":
        reglas += [("Importe de cancelación", cartera.regla_importe),
                   ("Cuentas por revisar", "Si una cuenta está en otra moneda o repetida con montos distintos, el cliente "
                                           "sale (hoja REVISAR_CUENTAS)")]
    if cartera.quitar_pago:
        reglas.append(("Condición PAGO", "No van los clientes con condición «PAGO [mes]»"))
    if cartera.revisar_moneda:
        reglas.append(("Moneda", "Si una operación tiene capital mayor que su deuda total, el cliente sale hasta revisarlo"))
    for fila in reglas:
        ws.append(list(fila))
    for aviso in res.get("avisos") or []:
        ws.append(["AVISO", aviso])
        ws.cell(ws.max_row, 1).font = Font(name="Arial", size=10, bold=True, color="C00000")
    for fila in ws.iter_rows(min_row=2):
        for celda in fila:
            if celda.font != NEGRITA and celda.font.color is None:
                celda.font = FUENTE
    ws.column_dimensions["A"].width = 55
    ws.column_dimensions["B"].width = 95
    hoja(wb, "QUITADOS", r["quitados"].sort_values(["MOTIVO", "DOCUMENTO"]),
         ["DOCUMENTO", "EMAIL", "NOMBRE", "FUENTE", "MOTIVO"], texto=("DOCUMENTO",))
    hoja(wb, "REVISAR", r["revisar"], ["DOCUMENTO", "EMAIL", "NOMBRE", "MOTIVO_REVISION", "CONDICION", "ESTADO_PDP",
                                       "ESTADO_SEGUIMIENTO", "DEUDA_TOTAL", "CAPITAL", "IMPORTE"],
         texto=("DOCUMENTO",), numeros=("DEUDA_TOTAL", "CAPITAL", "IMPORTE"))
    if cartera.perfil in ("TELEPROM_IMPORTE", "GENERAL"):
        hoja(wb, "IMPORTE_CON_CAPITAL", r["con_capital"], ["DOCUMENTO", "OPERACION", "NOMBRE", "SUBTIPO", "CAPITAL"],
             texto=("DOCUMENTO", "OPERACION"), numeros=("CAPITAL",))
    if cartera.revisar_moneda:
        hoja(wb, "REVISAR_MONEDA", r["moneda"], ["DOCUMENTO", "OPERACION", "NOMBRE", "MONEDA", "DEUDA_TOTAL", "CAPITAL"],
             texto=("DOCUMENTO", "OPERACION"), numeros=("DEUDA_TOTAL", "CAPITAL"))
    if cartera.perfil == "GENERAL":
        hoja(wb, "REVISAR_CUENTAS", r["moneda"], ["DOCUMENTO", "OPERACION", "NOMBRE", "MONEDA", "DEUDA_TOTAL", "CAPITAL",
                                                  "IMPORTE", "REVISION"],
             texto=("DOCUMENTO", "OPERACION"), numeros=("DEUDA_TOTAL", "CAPITAL", "IMPORTE"))
    hoja(wb, "COMPARTIDOS", r["compartidos"], ["EMAIL", "CLIENTES", "DOCUMENTO", "NOMBRE", "FUENTE"], texto=("DOCUMENTO",))
    hoja(wb, "DOMINIOS_SOSPECHOSOS", r["sospechosos"], ["DOCUMENTO", "EMAIL", "NOMBRE", "OBSERVACION"], texto=("DOCUMENTO",))
    hoja(wb, "INVALIDOS", r["invalidos"], ["DOCUMENTO", "EMAIL", "NOMBRE", "MOTIVO", "SUGERENCIA"], texto=("DOCUMENTO",))
    hoja(wb, "CORREGIDOS", r["base"][r["base"].CORREGIDO_DE.notna()].drop_duplicates(["CLAVE", "EMAIL"]),
         ["DOCUMENTO", "CORREGIDO_DE", "EMAIL", "NOMBRE"], texto=("DOCUMENTO",))
    hoja(wb, "CONDICIONES", r["condiciones"], ["CONDICION", "ESTADO_PDP", "CLIENTES"])
    salida = io.BytesIO()
    wb.save(salida)
    return salida.getvalue()


def archivos(r: Dict[str, Any]) -> Dict[str, Tuple[str, bytes]]:
    """{tipo: (nombre, contenido)} con tipo base · operacion · control, para bajarlos uno a uno."""
    salida: Dict[str, Tuple[str, bytes]] = {}
    for nombre, contenido in bases(r).items():
        salida["operacion" if nombre.endswith("_OPERACION.xlsx") else "base"] = (nombre, contenido)
    fecha = date.today().strftime("%Y%m%d")
    salida["control"] = (f"CONTROL_CORREOS_{r['cartera'].codigo}_{fecha}.xlsx", control(r))
    return salida
