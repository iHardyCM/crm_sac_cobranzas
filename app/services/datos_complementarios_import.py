"""Importador del formato de datos complementarios (salida de Search_complementario.exe) a CobAuto.

Para las carteras que no tienen su tabla DATOS_COMPLEMENTARIOS en su base (112, 117, 126, 128, 137, 148...).
No pide cartera: un mismo archivo puede traer DNI de varias (126, 128 y 133 a veces se buscan juntas). El dato
es por DNI; al terminar se informa con cuántos clientes de cada cartera cruzó lo cargado.
Lo cargado va a score.DatoComplementarioImportado y de ahí, con el job diario o "Actualizar", al generador
(score.sp_CargarDatoComplementario la lee como una fuente más).

Reglas:
  - columnas por nombre (sin importar mayúsculas ni el orden); las 27 del exe. ``centro_laboral`` (variante
    Compartamos) se toma como ``ruc_empresa``. Columnas que falten quedan vacías y se avisa.
  - DOCUMENTO numérico de menos de 8 dígitos se completa con ceros (en Excel se pierden los ceros a la izquierda).
  - varios archivos en una misma carga (Search entrega de 20 mil en 20 mil): si un DNI se repite, queda la última fila.
  - reimportar el mismo CODMES reemplaza solo los DNI que vienen; los demás DNI de ese período se conservan.
"""
from __future__ import annotations

import io
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pandas as pd
from sqlalchemy import text

from app.services.search_complementario import COLUMNAS_COMPATIBLES

TABLA = "score.DatoComplementarioImportado"
ALIAS = {"centro_laboral": "ruc_empresa", "dni": "DOCUMENTO", "nro_documento": "DOCUMENTO"}
FILAS_POR_INSERT = 5000
LARGO_MAXIMO = 500


def codmes_de_nombre(nombre: str) -> Optional[int]:
    """ibk_202612primero_exc.xlsx -> 202612 (primer AAAAMM válido del nombre)."""
    for m in re.finditer(r"(20\d{2})(0[1-9]|1[0-2])", nombre or ""):
        return int(m.group(1) + m.group(2))
    return None


def _documento(valor: Any) -> Optional[str]:
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    doc = str(valor).strip()
    if doc.endswith(".0") and doc[:-2].isdigit():
        doc = doc[:-2]
    if not doc:
        return None
    if doc.isdigit() and len(doc) < 8:
        doc = doc.zfill(8)
    return doc[:20]


def _texto(valor: Any) -> Optional[str]:
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    t = str(valor).strip()
    if t.endswith(".0") and t[:-2].lstrip("-").isdigit():
        t = t[:-2]
    return t[:LARGO_MAXIMO] or None


def leer_archivo(contenido: bytes, nombre: str) -> Tuple[pd.DataFrame, List[str]]:
    """Lee un archivo del formato del exe (xlsx/xls/csv/txt con cabecera). Devuelve (tabla, avisos)."""
    nombre_l = (nombre or "").lower()
    if nombre_l.endswith((".xlsx", ".xlsm", ".xls")):
        df = pd.read_excel(io.BytesIO(contenido), dtype=str)
    else:
        texto = contenido.decode("utf-8-sig", errors="replace")
        sep = ";" if texto.split("\n", 1)[0].count(";") > texto.split("\n", 1)[0].count(",") else ","
        if "\t" in texto.split("\n", 1)[0]:
            sep = "\t"
        df = pd.read_csv(io.StringIO(texto), dtype=str, sep=sep)

    por_nombre = {}
    for col in df.columns:
        clave = str(col).strip().lower().replace(" ", "_")
        destino = ALIAS.get(clave) or next((c for c in COLUMNAS_COMPATIBLES if c.lower() == clave), None)
        if destino and destino not in por_nombre:
            por_nombre[destino] = col
    if "DOCUMENTO" not in por_nombre:
        raise ValueError(f"{nombre}: no tiene la columna DOCUMENTO; no es el formato de datos complementarios.")
    reconocidas = len(por_nombre)
    if reconocidas < 5:
        raise ValueError(f"{nombre}: solo se reconocieron {reconocidas} columnas del formato de datos complementarios.")

    avisos = []
    faltan = [c for c in COLUMNAS_COMPATIBLES if c not in por_nombre]
    if faltan:
        avisos.append(f"{nombre}: sin columnas {', '.join(faltan)} (quedan vacías).")

    salida = pd.DataFrame({c: df[por_nombre[c]] if c in por_nombre else None for c in COLUMNAS_COMPATIBLES})
    salida["DOCUMENTO"] = salida["DOCUMENTO"].map(_documento)
    for c in COLUMNAS_COMPATIBLES[1:]:
        salida[c] = salida[c].map(_texto)
    sin_doc = int(salida["DOCUMENTO"].isna().sum())
    if sin_doc:
        avisos.append(f"{nombre}: {sin_doc} filas sin DOCUMENTO se omiten.")
    salida = salida[salida["DOCUMENTO"].notna()]
    return salida.reset_index(drop=True), avisos


def preparar(archivos: Sequence[Tuple[str, bytes]]) -> Tuple[pd.DataFrame, List[str], List[Dict[str, Any]]]:
    """Lee y une los archivos de una carga. Devuelve (tabla sin DNI repetidos, avisos, detalle por archivo)."""
    if not archivos:
        raise ValueError("Selecciona al menos un archivo.")
    partes, avisos, detalle = [], [], []
    for nombre, contenido in archivos:
        df, av = leer_archivo(contenido, nombre)
        df["Archivo"] = (nombre or "")[:200]
        partes.append(df)
        avisos.extend(av)
        detalle.append({"Archivo": nombre, "Filas": len(df)})
    todo = pd.concat(partes, ignore_index=True)
    repetidos = int(todo.duplicated("DOCUMENTO", keep="last").sum())
    if repetidos:
        avisos.append(f"{repetidos} DNI repetidos entre los archivos: queda la última fila.")
    todo = todo.drop_duplicates("DOCUMENTO", keep="last").reset_index(drop=True)
    return todo, avisos, detalle


def _carteras_texto(carteras: Any) -> Optional[str]:
    """[126, 128, '133'] o "126, 128,133" -> "126,128,133" (solo informativo)."""
    if carteras is None or carteras == "":
        return None
    partes = carteras if isinstance(carteras, (list, tuple, set)) else re.split(r"[,; ]+", str(carteras))
    numeros = sorted({int(p) for p in partes if str(p).strip().isdigit()})
    return ",".join(str(n) for n in numeros)[:100] or None


def importar(archivos: Sequence[Tuple[str, bytes]], codmes: Optional[int], usuario: str,
             carteras: Any = None, *, engine=None) -> Dict[str, Any]:
    """Importa los archivos de una carga. ``codmes`` None = se toma del nombre del primer archivo.

    ``carteras`` es solo informativo. Devuelve también ``CrucePorCartera``: clientes de cada cartera del
    generador que están en lo cargado, sobre el total de clientes de la cartera.
    """
    if codmes is None:
        codmes = codmes_de_nombre(archivos[0][0]) if archivos else None
    if codmes is None or not (200001 <= int(codmes) <= 209912) or not (1 <= int(codmes) % 100 <= 12):
        raise ValueError("Indica el período (CODMES, AAAAMM) de la búsqueda; no se pudo tomar del nombre del archivo.")
    usuario = str(usuario or "").strip()[:50]
    if not usuario:
        raise ValueError("Indica el usuario de la carga.")
    tabla, avisos, detalle = preparar(archivos)
    if tabla.empty:
        raise ValueError("Los archivos no tienen filas con DOCUMENTO.")
    texto_carteras = _carteras_texto(carteras)

    if engine is None:
        from app.core.db_siscob import engine_siscob as engine

    columnas = COLUMNAS_COMPATIBLES + ["Archivo"]
    lista_tmp = ", ".join(f"[{c}] NVARCHAR({LARGO_MAXIMO}) COLLATE DATABASE_DEFAULT NULL" for c in columnas)
    marcadores = ", ".join(f":{c}" for c in columnas)
    nombres = ", ".join(f"[{c}]" for c in columnas)
    registros = tabla[columnas].astype(object).where(tabla[columnas].notna(), None).to_dict("records")

    with engine.begin() as conn:
        conn.execute(text(f"CREATE TABLE #imp ({lista_tmp});"))
        sql_tmp = text(f"INSERT INTO #imp ({nombres}) VALUES ({marcadores})")
        for i in range(0, len(registros), FILAS_POR_INSERT):
            conn.execute(sql_tmp, registros[i:i + FILAS_POR_INSERT])
        reemplazados = conn.execute(text(f"""
            DELETE d FROM {TABLA} AS d
            WHERE d.CODMES = :codmes
              AND EXISTS (SELECT 1 FROM #imp AS i WHERE i.DOCUMENTO = d.DOCUMENTO);"""),
            {"codmes": int(codmes)}).rowcount
        insertados = conn.execute(text(f"""
            INSERT INTO {TABLA} (CODMES, {nombres}, Carteras, Usuario, FechaCarga)
            SELECT :codmes, {nombres}, :carteras, :usuario, SYSDATETIME() FROM #imp;"""),
            {"codmes": int(codmes), "carteras": texto_carteras, "usuario": usuario}).rowcount
        cruce = conn.execute(text("""
            SELECT c.IdCartera, COUNT(*) AS ClientesCartera,
                   SUM(CASE WHEN i.DOCUMENTO IS NOT NULL THEN 1 ELSE 0 END) AS EnLaCarga
            FROM (SELECT DISTINCT IdCartera, DNI FROM score.BaseTrabajoCliente) AS c
            LEFT JOIN #imp AS i ON i.DOCUMENTO = c.DNI COLLATE DATABASE_DEFAULT
            GROUP BY c.IdCartera
            HAVING SUM(CASE WHEN i.DOCUMENTO IS NOT NULL THEN 1 ELSE 0 END) > 0
            ORDER BY c.IdCartera;""")).mappings().all()
        conn.execute(text("DROP TABLE #imp;"))

    cruce = [{"IdCartera": int(f["IdCartera"]), "ClientesCartera": int(f["ClientesCartera"]),
              "EnLaCarga": int(f["EnLaCarga"])} for f in cruce]
    en_alguna = sum(f["EnLaCarga"] for f in cruce)
    if en_alguna == 0:
        avisos.append("Ningún DNI de la carga es cliente de una cartera del generador.")
    return {"Codmes": int(codmes), "Carteras": texto_carteras, "Dni": len(tabla),
            "Insertados": insertados, "Reemplazados": max(reemplazados or 0, 0),
            "CrucePorCartera": cruce, "Archivos": detalle, "Avisos": avisos}
