"""Correos de cobranza: base de envío para Teleprom (fase 1, versión para probar, 14/12/2026).

Decisiones de Hardy (14/12/2026):
  - Arranca con MiBanco (112) e Interbank (117).
  - Correos de 3 fuentes con marca de fuente: la asignación del mes (Interbank EMAIL_1..3; MiBanco desde
    diciembre trae columnas de correo), las bases internas de la 227 (dbo.SP_BUSQUEDA_EMAIL_CRM) y los archivos
    que se suben en la pantalla (el Excel de correos del banco, Search, una base consolidada).
  - Devoluciones de Teleprom: inválidos, rebotes y fallidos se quitan para TODOS los bancos; desuscrito y spam
    solo para el banco del archivo (un buzón de salida por banco). Los rebotes temporales (Mailbox_Full,
    Soft_Bounce, Transient_Bounce) se quitan, pero quedan guardados con su categoría para poder usarlos después.
  - Se quitan por condición CANCELADO, FALLECIDO y RECLAMO. PDP vigente o pagada, NO TOCAR y cuentas judiciales
    no se quitan solas: van a la hoja REVISAR (o se marcan en la pantalla para quitarlas).
  - Interbank: no van las cuentas con TIPO_CARTERA cancelación (con o sin nota de abono) ni transacción. El importe
    de cancelación es el óptimo; sin óptimo, el capital, con marca para identificarlos (Dato2).
  - MiBanco: documento, email, nombre, deuda total y capital, por cliente y por operación. Una operación con capital
    mayor que su deuda total (posible moneda distinta) saca al cliente de la base hasta revisarlo.
  - Dominios mal escritos: los corrige Hardy; aquí solo se marcan (no se quitan ni se corrigen).
"""
from __future__ import annotations

import hashlib
import io
import logging
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import pandas as pd
from sqlalchemy import text

from app.services.generador_descargas import clave_documento, texto_operacion

logger = logging.getLogger(__name__)


class CorreosInvalido(ValueError):
    """Error que se muestra al usuario tal cual."""


# ---------------------------------------------------------------- normalización
# Usuario sin punto al inicio, al final ni dos seguidos (..@hotmail.com no es un correo)
PATRON_EMAIL = re.compile(r"^[a-z0-9_%+\-]+(\.[a-z0-9_%+\-]+)*@[a-z0-9\-]+(\.[a-z0-9\-]+)*\.[a-z]{2,}$")
DOMINIOS_TEMPORALES = {"gufum.com", "cloud-mail.top", "kobrandly.com", "plancetose.com", "privacy-mail.top",
                       "blondemorkin.com", "waterisgone.com", "yeah.net"}
DOMINIOS_MAL_ESCRITOS = {
    "gtmail.com": "gmail.com", "gmial.com": "gmail.com", "gamil.com": "gmail.com", "gmai.com": "gmail.com",
    "gmail.co": "gmail.com", "gmail.con": "gmail.com", "gmaill.com": "gmail.com", "hotmal.com": "hotmail.com",
    "hotmial.com": "hotmail.com", "hotmail.con": "hotmail.com", "hotmai.com": "hotmail.com",
    "hormail.com": "hotmail.com", "outlok.com": "outlook.com",
    "gmail.comp": "gmail.com", "gmail.cm": "gmail.com", "gmail.om": "gmail.com", "gmail.coml": "gmail.com",
    "gmal.com": "gmail.com", "gmil.com": "gmail.com", "gmali.com": "gmail.com", "hotmail.comp": "hotmail.com",
    "hotmail.cm": "hotmail.com", "hotmail.om": "hotmail.com", "hotmil.com": "hotmail.com", "outlook.con": "outlook.com",
    "outlook.cm": "outlook.com", "yahoo.con": "yahoo.com", "yahoo.cm": "yahoo.com",
}
VACIOS = {"", "NAN", "NONE", "NULL", "NAT", "<NA>"}


def email_norm(valor: Any) -> str:
    t = str(valor if valor is not None else "").strip().lower()
    return "" if t.upper() in VACIOS else t


def documento_texto(valor: Any) -> str:
    """Documento como texto: un DNI numérico corto recupera sus ceros (Excel los pierde)."""
    if valor is None:
        return ""
    t = texto_operacion(valor) if isinstance(valor, (float, Decimal)) else str(valor).strip()
    t = re.sub(r"\.0+$", "", t)
    if t.upper() in VACIOS:
        return ""
    return t.zfill(8) if t.isdigit() and len(t) < 8 else t


def clave(valor: Any) -> str:
    return clave_documento(documento_texto(valor))


def observacion_dominio(email: str) -> Optional[str]:
    dominio = email.split("@")[-1] if "@" in email else ""
    if dominio in DOMINIOS_TEMPORALES:
        return "Dominio de correo temporal"
    if dominio in DOMINIOS_MAL_ESCRITOS:
        return f"¿Mal escrito? Sugerido: {DOMINIOS_MAL_ESCRITOS[dominio]}"
    return None


def monto_texto(valor: Any) -> str:
    """12345.6 → '12,345.60' (así lo muestra Teleprom en la plantilla)."""
    return "" if valor is None or pd.isna(valor) else f"{float(valor):,.2f}"


# ---------------------------------------------------------------- categorías de Teleprom
EXITO, PENDIENTE, TEMPORAL, PERMANENTE, INVALIDO, DESUSCRITO, SPAM, OTRO = (
    "EXITO", "PENDIENTE", "TEMPORAL", "PERMANENTE", "INVALIDO", "DESUSCRITO", "SPAM", "OTRO")
CATEGORIA_CAUSA = {
    "ACEPTADO_POR_DESTINO": EXITO, "ABIERTO_POR_DESTINATARIO": EXITO, "CLICKEADO_EN_LINK": EXITO,
    "ESPERANDO_ENTREGA": PENDIENTE,
    "MAILBOX_FULL": TEMPORAL, "SOFT_BOUNCE": TEMPORAL, "TRANSIENT_BOUNCE": TEMPORAL,
    "RECHAZADO_POR_DESTINO": PERMANENTE, "MAILBOX_NOTFOUND": PERMANENTE, "DNS_FAIL": PERMANENTE,
    "RECHAZADO_POR_ORIGEN": PERMANENTE, "MAIL_BLOCK_GENERAL": PERMANENTE, "MAIL_BLOCK_KNOWN_SPAMMER": PERMANENTE,
    "MAIL_BLOCK_RELAY_DENIED": PERMANENTE, "MAIL_BLOCK_SPAM": PERMANENTE,
    "DESUSCRIPTO": DESUSCRITO, "MARCADO_COMO_SPAM": SPAM,
}
QUITAN_PARA_TODOS = {PERMANENTE, INVALIDO, OTRO, TEMPORAL}
QUITAN_PARA_SU_ENTIDAD = {DESUSCRITO, SPAM}


def _sin_tildes(t: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def categorias(estado: pd.Series, causa: pd.Series) -> pd.Series:
    """Versión por columnas de categoria() (el histórico de Teleprom trae cerca de un millón de filas)."""
    cau = causa.fillna("").astype(str).str.strip().str.upper()
    est = estado.fillna("").astype(str).map(_sin_tildes).str.strip().str.upper()
    salida = cau.map(CATEGORIA_CAUSA)
    con_causa = (cau != "") & ~cau.isin(VACIOS)
    resto = pd.Series(PENDIENTE, index=estado.index)
    resto = resto.mask(con_causa, OTRO)
    resto = resto.mask(est.str.contains("FALLID"), OTRO)
    resto = resto.mask(est.str.contains("EXITO") & ~con_causa, EXITO)
    resto = resto.mask(est.str.startswith("INVALID"), INVALIDO)
    return salida.fillna(resto)


def categoria(estado: Any, causa: Any) -> str:
    est = _sin_tildes(str(estado or "")).strip().upper()
    cau = str(causa or "").strip().upper()
    if cau and cau not in VACIOS and cau in CATEGORIA_CAUSA:
        return CATEGORIA_CAUSA[cau]
    if est.startswith("INVALID"):
        return INVALIDO
    if "EXITO" in est:
        return EXITO
    if "FALLID" in est:
        return OTRO
    return OTRO if cau and cau not in VACIOS else PENDIENTE


# ---------------------------------------------------------------- lectura de archivos
TIPOS_CARGA = ("DEVOLUCIONES", "CORREOS", "LISTA_NEGRA")
COLUMNAS_DOCUMENTO = ("DOCUMENTO", "NRO_DOCUMENTO", "NRO_DOC", "NUMDOC", "RUC_DNI", "DNI", "DOC")
# Teleprom tiene dos formatos: el Detalles de un envío (Correo, Estado, Causa, Fecha/Hora) y la descarga histórica
# (Id, Nombre_base, Fecha_Hora…, Mail_Remitente, Mail_Destino, Resultado, Detalle_Causa).
COL_CORREO_DEV = ("CORREO", "MAIL_DESTINO", "EMAIL", "MAIL", "E-MAIL")
COL_ESTADO_DEV = ("ESTADO", "RESULTADO")
COL_CAUSA_DEV = ("CAUSA", "DETALLE_CAUSA")
COL_FECHA_DEV = ("FECHA_HORA_RESULTADO", "FECHA_HORA", "FECHA", "FECHAHORA")


def _norm_col(nombre: Any) -> str:
    return re.sub(r"[\s/]+", "_", _sin_tildes(str(nombre or "")).strip().upper())


def _sin_datos(columna: Any) -> bool:
    """Las columnas Dato1..Dato40 de Teleprom no se leen: cada envío las usa para otra cosa (Hardy, 14/12/2026)."""
    return not re.match(r"^DATO_?\d+$", _norm_col(columna))


def _leer_csv(contenido: bytes) -> pd.DataFrame:
    cabecera = contenido[:4000].decode("utf-8-sig", errors="ignore").splitlines()[0] if contenido else ""
    sep = max((";", ",", "\t", "|"), key=cabecera.count)
    for cod in ("utf-8-sig", "latin-1"):
        try:
            return pd.read_csv(io.BytesIO(contenido), dtype=str, sep=sep, encoding=cod, usecols=_sin_datos,
                               keep_default_na=True)
        except UnicodeDecodeError:
            continue
    raise CorreosInvalido("No se pudo leer el CSV (codificación).")


def leer_hojas(contenido: bytes, archivo: str) -> Dict[str, pd.DataFrame]:
    """Hojas (o archivos) con sus columnas como texto, sin las columnas Dato.

    .zip: la descarga histórica de Teleprom (EMAIL_Full.csv o sus partes EMAIL_0, EMAIL_1…). Si trae el _Full, se
    usa solo ese (las partes son lo mismo partido); si no, todas las partes.
    """
    nombre = archivo.lower()
    if nombre.endswith(".zip"):
        try:
            z = zipfile.ZipFile(io.BytesIO(contenido))
        except zipfile.BadZipFile:
            raise CorreosInvalido("El .zip está dañado.")
        internos = [n for n in z.namelist() if n.lower().endswith((".csv", ".xlsx")) and not n.endswith("/")]
        completos = [n for n in internos if re.search(r"_full\.(csv|xlsx)$", n.lower())]
        hojas: Dict[str, pd.DataFrame] = {}
        for n in completos or internos:
            for h, df in leer_hojas(z.read(n), n).items():
                hojas[Path(n).name if h in ("csv", "xlsx") else f"{Path(n).name} · {h}"] = df
        if not hojas:
            raise CorreosInvalido("El .zip no trae archivos .csv ni .xlsx.")
        return hojas
    if nombre.endswith(".csv"):
        return {"csv": _leer_csv(contenido)}
    if not nombre.endswith((".xlsx", ".xlsm", ".xls")):
        raise CorreosInvalido("Sube un archivo .xlsx, .csv o el .zip de Teleprom.")
    return pd.read_excel(io.BytesIO(contenido), sheet_name=None, dtype=str, usecols=_sin_datos)


def _columna(df: pd.DataFrame, candidatos: Sequence[str], prefijo: bool = False) -> Optional[str]:
    """Primera columna que se llama como un candidato (o empieza así, con prefijo=True: FECHA_HORA(AMERICA_LIMA))."""
    reales = {_norm_col(c): c for c in df.columns}
    for c in candidatos:
        if c in reales:
            return reales[c]
        if prefijo:
            for n, real in reales.items():
                if n.startswith(c + "("):
                    return real
    return None


def columnas_email(df: pd.DataFrame) -> List[str]:
    return [c for c in df.columns if any(p in _norm_col(c) for p in ("MAIL", "CORREO"))
            and not _norm_col(c).startswith("GESTOR")]


def _fecha(valor: Any):
    if valor is None or str(valor).strip().upper() in VACIOS:
        return None
    f = pd.to_datetime(str(valor), dayfirst=True, errors="coerce")
    return None if pd.isna(f) else f.to_pydatetime().replace(microsecond=0)


def preparar(tipo: str, hojas: Dict[str, pd.DataFrame], hoja: Optional[str] = None) -> Dict[str, Any]:
    """Filas a guardar de un archivo, sin base de datos. hoja=None: todas las hojas que tengan las columnas."""
    if tipo not in TIPOS_CARGA:
        raise CorreosInvalido("Tipo de carga no válido.")
    if hoja:
        if hoja not in hojas:
            raise CorreosInvalido(f"El archivo no tiene la hoja {hoja}.")
        hojas = {hoja: hojas[hoja]}
    usadas, ignoradas, filas, otras, total = [], [], [], [], 0
    for nombre, df in hojas.items():
        df = df.dropna(how="all")
        doc = _columna(df, COLUMNAS_DOCUMENTO)
        if tipo == "DEVOLUCIONES":
            col_mail = _columna(df, COL_CORREO_DEV)
            col_estado = _columna(df, COL_ESTADO_DEV)
            if not col_mail or not col_estado:
                ignoradas.append(nombre)
                continue
            total += len(df)
            col_causa = _columna(df, COL_CAUSA_DEV)
            col_fecha = _columna(df, COL_FECHA_DEV, prefijo=True)
            col_rem = _columna(df, ("MAIL_REMITENTE", "REMITENTE"))
            col_base = _columna(df, ("NOMBRE_BASE",))
            col_id = _columna(df, ("ID",))
            vacia = pd.Series(None, index=df.index, dtype=object)
            email = df[col_mail].map(email_norm)
            causa = df[col_causa].where(df[col_causa].notna(), None) if col_causa else vacia
            causa = causa.map(lambda c: None if c is None or str(c).strip().upper() in VACIOS else str(c).strip()[:60])
            fecha = (pd.to_datetime(df[col_fecha], dayfirst=True, errors="coerce").dt.floor("s")
                     if col_fecha else pd.Series(pd.NaT, index=df.index))
            parte = pd.DataFrame({
                "Email": email.str[:320], "Estado": df[col_estado].fillna("").astype(str).str.strip().str[:60],
                "Causa": causa, "Categoria": categorias(df[col_estado], causa),
                "FechaHora": fecha.astype(object).where(fecha.notna(), None),
                "Documento": df[doc].map(documento_texto).str[:30] if doc else vacia,
                "Remitente": df[col_rem].map(email_norm).str[:320] if col_rem else vacia,
                "Base": df[col_base].fillna("").astype(str).str.strip().str[:120] if col_base else vacia,
                "IdTeleprom": pd.to_numeric(df[col_id], errors="coerce") if col_id else vacia,
            })
            filas.append(parte[parte.Email != ""])
        else:
            mails = columnas_email(df)
            if tipo == "CORREOS" and (not doc or not mails):
                ignoradas.append(nombre)
                continue
            if tipo == "LISTA_NEGRA" and not doc and not mails:
                ignoradas.append(nombre)
                continue
            col_motivo = _columna(df, ("MOTIVO", "OBSERVACION", "COMENTARIO")) if tipo == "LISTA_NEGRA" else None
            for _, r in df.iterrows():
                total += 1
                d = documento_texto(r[doc]) if doc else ""
                motivo = email_norm(r[col_motivo]) and str(r[col_motivo]).strip()[:200] if col_motivo else None
                emails = [e for e in (email_norm(r[m]) for m in mails) if "@" in e] or [""]
                for e in emails:
                    if tipo == "CORREOS" and (not d or not e):
                        continue
                    if tipo == "LISTA_NEGRA" and not d and not e:
                        continue
                    fila = {"Documento": d[:30] or None, "Clave": clave(d)[:30] if d else None, "Email": e[:320] or None}
                    if tipo == "LISTA_NEGRA":
                        fila["Motivo"] = motivo or None
                    otras.append(fila)
        usadas.append(nombre)
    if not usadas:
        faltan = ("Correo y Estado" if tipo == "DEVOLUCIONES" else
                  "un documento y una columna de correo" if tipo == "CORREOS" else "documento o correo")
        raise CorreosInvalido(f"Ninguna hoja tiene las columnas necesarias ({faltan}).")
    df = pd.concat(filas, ignore_index=True) if tipo == "DEVOLUCIONES" else pd.DataFrame(otras)
    if not df.empty:
        df = df.drop_duplicates(subset=["IdTeleprom", "Email", "Estado", "Causa", "FechaHora", "Remitente", "Base"]
                                if tipo == "DEVOLUCIONES" else None).reset_index(drop=True)
    resumen = {"hojas_usadas": usadas, "hojas_ignoradas": ignoradas, "filas_archivo": total, "filas": int(len(df))}
    if tipo == "DEVOLUCIONES" and not df.empty:
        resumen["por_categoria"] = {k: int(v) for k, v in df.groupby("Categoria").Email.nunique().items()}
        resumen["por_causa"] = {str(k): int(v) for k, v in df.fillna({"Causa": "(sin causa)"}).groupby("Causa").Email.nunique().items()}
        resumen["correos"] = int(df.Email.nunique())
        if df.Remitente.notna().any():
            resumen["por_remitente"] = {str(k): int(v) for k, v in df.Remitente.value_counts().items()}
        fechas = df.FechaHora.dropna()
        if len(fechas):
            resumen["desde"], resumen["hasta"] = str(min(fechas))[:10], str(max(fechas))[:10]
    elif not df.empty:
        resumen["documentos"] = int(df.Clave.dropna().nunique())
        resumen["correos"] = int(df.Email.dropna().nunique())
    return {"resumen": resumen, "filas": df}


# ---------------------------------------------------------------- cargas (base de datos)
def listar_entidades(conn) -> List[Dict[str, Any]]:
    from app.services import segmentos_service
    return segmentos_service.listar_entidades(conn)


def remitentes(conn) -> Dict[str, int]:
    """Buzón de salida → banco (correo.Remitente)."""
    return {str(e).strip().lower(): int(i) for e, i in conn.execute(text(
        "SELECT Email, IdEntidad FROM correo.Remitente WHERE Activo = 1")).fetchall()}


def entidades_por_remitente(filas: pd.DataFrame, mapa: Dict[str, int], id_entidad: Optional[int]) -> Tuple[pd.Series, List[str]]:
    """Banco de cada devolución: el de su remitente; sin remitente conocido, el banco elegido en la carga.
    Devuelve también los remitentes que no están registrados."""
    rem = filas.Remitente if "Remitente" in filas else pd.Series(None, index=filas.index, dtype=object)
    entidad = rem.map(lambda r: mapa.get(str(r).strip().lower()) if r else None)
    desconocidos = sorted({str(r) for r, e in zip(rem, entidad) if r and not pd.isna(r) and pd.isna(e)})
    if id_entidad is not None:
        entidad = entidad.where(entidad.notna(), id_entidad)
    return entidad, desconocidos


LOTE_INSERT = 20000


def _insertar_devoluciones(conn, id_carga: int, filas: pd.DataFrame) -> int:
    """Inserta por una temporal y salta las filas cuyo Id de Teleprom ya está en otra carga vigente
    (las descargas históricas se traslapan). Devuelve las filas nuevas."""
    conn.execute(text("""
        CREATE TABLE #dev (IdTeleprom BIGINT NULL, Email NVARCHAR(320) NOT NULL, Estado NVARCHAR(60) NULL,
            Causa NVARCHAR(60) NULL, Categoria VARCHAR(12) NOT NULL, FechaHora DATETIME2(0) NULL, Documento VARCHAR(30) NULL,
            Remitente NVARCHAR(320) NULL, Base NVARCHAR(120) NULL, IdEntidad INT NULL)"""))
    cols = ["IdTeleprom", "Email", "Estado", "Causa", "Categoria", "FechaHora", "Documento", "Remitente", "Base", "IdEntidad"]
    sql = ("INSERT INTO #dev (" + ", ".join(cols) + ") VALUES (" + ", ".join(f":{c}" for c in cols) + ")")
    for i in range(0, len(filas), LOTE_INSERT):   # por lotes: el histórico trae cerca de un millón de filas
        datos = filas.iloc[i:i + LOTE_INSERT].reindex(columns=cols).astype(object)
        datos = datos.where(pd.notna(datos), None)
        for c in ("IdTeleprom", "IdEntidad"):
            datos[c] = datos[c].map(lambda x: int(x) if x is not None else None)
        datos["FechaHora"] = datos.FechaHora.map(lambda x: x.to_pydatetime() if hasattr(x, "to_pydatetime") else x)
        conn.execute(text(sql), datos.to_dict("records"))
    nuevas = conn.execute(text("""
        INSERT INTO correo.Devolucion (IdCarga, IdTeleprom, Email, Estado, Causa, Categoria, FechaHora, Documento,
                                       Remitente, Base, IdEntidad)
        SELECT :c, t.IdTeleprom, t.Email, t.Estado, t.Causa, t.Categoria, t.FechaHora, t.Documento, t.Remitente, t.Base,
               t.IdEntidad
        FROM #dev AS t
        WHERE t.IdTeleprom IS NULL
           OR NOT EXISTS (SELECT 1 FROM correo.Devolucion AS d
                          INNER JOIN correo.Carga AS k ON k.IdCarga = d.IdCarga AND k.Estado = 'VIGENTE'
                          WHERE d.IdTeleprom = t.IdTeleprom)"""), {"c": id_carga}).rowcount
    conn.execute(text("DROP TABLE #dev"))
    return int(nuevas or 0)


def guardar(conn, tipo: str, id_entidad: Optional[int], archivo: str, contenido: bytes, usuario: str,
            hoja: Optional[str] = None, fuente: Optional[str] = None) -> Dict[str, Any]:
    """Guarda la carga dentro de la transacción de conn (engine.begin()).
    id_entidad None: solo para resultados de Teleprom con remitente (el banco sale del buzón de salida)."""
    p = preparar(tipo, leer_hojas(contenido, archivo), hoja)
    if p["filas"].empty:
        raise CorreosInvalido("El archivo no trae filas para guardar.")
    if id_entidad is not None and not conn.execute(
            text("SELECT 1 FROM ControlCobranza.bl.Entidad WHERE IdEntidad = :e"), {"e": int(id_entidad)}).first():
        raise CorreosInvalido("Elige el banco del archivo.")
    filas = p["filas"]
    desconocidos: List[str] = []
    if tipo == "DEVOLUCIONES":
        entidad, desconocidos = entidades_por_remitente(filas, remitentes(conn), id_entidad)
        if entidad.isna().any():
            raise CorreosInvalido("Hay filas sin banco: elige el banco del archivo"
                                  + (f" o registra estos remitentes: {', '.join(desconocidos)}." if desconocidos else "."))
        filas = filas.assign(IdEntidad=entidad)
    elif tipo == "LISTA_NEGRA":
        verificar_fase1c(conn)     # sin banco elegido = para todos los bancos (fase 1c)
    huella = hashlib.sha256(contenido).hexdigest()
    hojas_txt = ", ".join(p["resumen"]["hojas_usadas"])[:400]
    repetida = conn.execute(text("""
        SELECT TOP 1 IdCarga FROM correo.Carga
        WHERE HashArchivo = :h AND Tipo = :t AND ISNULL(IdEntidad, 0) = :e AND ISNULL(Hojas, '') = :hj AND Estado = 'VIGENTE'"""),
        {"h": huella, "t": tipo, "e": int(id_entidad or 0), "hj": hojas_txt}).first()
    if repetida:
        raise CorreosInvalido(f"Ese archivo ya está cargado (carga {repetida[0]}). Anúlala si quieres volver a subirlo.")
    if tipo == "CORREOS" and not (fuente or "").strip():
        raise CorreosInvalido("Indica la fuente de los correos (p. ej. ARCHIVO BANCO, SEARCH).")
    id_carga = int(conn.execute(text("""
        INSERT INTO correo.Carga (Tipo, IdEntidad, Fuente, Archivo, Hojas, HashArchivo, Filas, FilasGuardadas, Usuario)
        OUTPUT INSERTED.IdCarga
        VALUES (:t, :e, :f, :a, :hj, :h, :fa, 0, :u)"""),
        {"t": tipo, "e": int(id_entidad) if id_entidad is not None else None,
         "f": (fuente or "").strip().upper()[:60] or None, "a": archivo[:260], "hj": hojas_txt, "h": huella,
         "fa": p["resumen"]["filas_archivo"], "u": str(usuario)[:20]}).scalar())
    if tipo == "DEVOLUCIONES":
        guardadas = _insertar_devoluciones(conn, id_carga, filas)
    else:
        registros = [dict(f, IdCarga=id_carga) for f in filas.astype(object).where(pd.notna(filas), None).to_dict("records")]
        if tipo == "CORREOS":
            conn.execute(text("INSERT INTO correo.CorreoArchivo (IdCarga, Documento, Clave, Email) "
                              "VALUES (:IdCarga, :Documento, :Clave, :Email)"), registros)
        else:
            alcance = "BANCO" if id_entidad is not None else "TODOS"
            conn.execute(text("""
                INSERT INTO correo.ListaNegra (IdCarga, Documento, Clave, Email, Motivo, Alcance, IdEntidad, Usuario)
                VALUES (:IdCarga, :Documento, :Clave, :Email, :Motivo, :Alcance, :IdEntidad, :Usuario)"""),
                [dict(r, Alcance=alcance, IdEntidad=int(id_entidad) if id_entidad is not None else None,
                      Usuario=str(usuario)[:20]) for r in registros])
        guardadas = len(registros)
    conn.execute(text("UPDATE correo.Carga SET FilasGuardadas = :g WHERE IdCarga = :c"), {"g": guardadas, "c": id_carga})
    return dict(p["resumen"], id_carga=id_carga, filas_guardadas=guardadas,
                filas_ya_cargadas=int(len(filas)) - guardadas if tipo == "DEVOLUCIONES" else 0,
                remitentes_sin_banco=desconocidos)


def guardar_correos(conn, filas: pd.DataFrame, fuente: str, archivo: str, usuario: str,
                    id_entidad: Optional[int] = None) -> int:
    """Correos que llegan de otra pantalla (la carga de Search). filas: [Documento, Email].
    id_entidad None = para todos los bancos (el correo es de la persona, no del banco). Una lista idéntica a otra
    carga vigente de la misma fuente no se vuelve a guardar. Devuelve los correos guardados."""
    if filas is None or filas.empty:
        return 0
    df = pd.DataFrame({"Documento": filas["Documento"].map(documento_texto),
                       "Email": filas["Email"].map(email_norm)})
    df = df[(df.Documento != "") & df.Email.str.contains("@", regex=False)].drop_duplicates()
    if df.empty:
        return 0
    df["Clave"] = df.Documento.map(clave_documento)
    huella = hashlib.sha256("\n".join(sorted(df.Clave + "|" + df.Email)).encode("utf-8")).hexdigest()
    fuente = (fuente or "ARCHIVO").strip().upper()[:60]
    if conn.execute(text("""
            SELECT TOP 1 1 FROM correo.Carga
            WHERE Tipo = 'CORREOS' AND HashArchivo = :h AND ISNULL(Fuente, '') = :f AND Estado = 'VIGENTE'"""),
            {"h": huella, "f": fuente}).first():
        return 0
    id_carga = int(conn.execute(text("""
        INSERT INTO correo.Carga (Tipo, IdEntidad, Fuente, Archivo, Hojas, HashArchivo, Filas, FilasGuardadas, Usuario)
        OUTPUT INSERTED.IdCarga
        VALUES ('CORREOS', :e, :f, :a, 'CORREOS', :h, :n, :n, :u)"""),
        {"e": id_entidad, "f": fuente, "a": (archivo or fuente)[:260], "h": huella, "n": int(len(df)),
         "u": str(usuario)[:20]}).scalar())
    conn.execute(text("INSERT INTO correo.CorreoArchivo (IdCarga, Documento, Clave, Email) "
                      "VALUES (:IdCarga, :Documento, :Clave, :Email)"),
                 [dict(r, IdCarga=id_carga, Documento=r["Documento"][:30], Clave=r["Clave"][:30], Email=r["Email"][:320])
                  for r in df.to_dict("records")])
    return int(len(df))


def listar_cargas(conn, limite: int = 100) -> List[Dict[str, Any]]:
    filas = conn.execute(text("""
        SELECT TOP (:n) k.IdCarga, k.Tipo, k.IdEntidad,
               ISNULL(e.Codigo, CASE WHEN k.Tipo = 'DEVOLUCIONES' THEN 'SEGÚN REMITENTE' ELSE 'TODOS' END) AS Entidad, k.Fuente, k.Archivo, k.Hojas,
               k.Filas, k.FilasGuardadas, k.Usuario, k.FechaCarga, k.Estado
        FROM correo.Carga AS k
        LEFT JOIN ControlCobranza.bl.Entidad AS e ON e.IdEntidad = k.IdEntidad
        ORDER BY k.IdCarga DESC"""), {"n": max(1, min(int(limite), 500))}).mappings().all()
    return [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in f.items()} for f in filas]


def anular_carga(conn, id_carga: int) -> bool:
    r = conn.execute(text("UPDATE correo.Carga SET Estado = 'ANULADA' WHERE IdCarga = :i AND Estado = 'VIGENTE'"),
                     {"i": int(id_carga)})
    return bool(r.rowcount)


# ---------------------------------------------------------------- asignación por cartera
COLUMNAS_CUENTA = ["CLAVE", "DOCUMENTO", "OPERACION", "NOMBRE", "DEUDA_TOTAL", "CAPITAL", "IMPORTE",
                   "IMPORTE_FUENTE", "EXCLUIDA", "SUBTIPO", "MONEDA", "EMAILS"]


def _requeridas(df: pd.DataFrame, nombres: Sequence[str]) -> Dict[str, str]:
    reales = {_norm_col(c): c for c in df.columns}
    faltan = [n for n in nombres if n not in reales]
    if faltan:
        raise CorreosInvalido(f"La asignación no trae las columnas {', '.join(faltan)}.")
    return {n: reales[n] for n in nombres}


def _num(serie: pd.Series) -> pd.Series:
    return pd.to_numeric(serie.astype(str).str.replace(",", "", regex=False), errors="coerce")


def _emails_fila(df: pd.DataFrame, columnas: List[str]) -> List[List[str]]:
    if not columnas:
        return [[] for _ in range(len(df))]
    valores = df[columnas].astype(object).where(pd.notna(df[columnas]), None).values.tolist()
    # Solo valores con @: una columna como FLAG_CORREO (0/1) no es un correo
    return [[e for e in (email_norm(v) for v in fila) if "@" in e] for fila in valores]


def cuentas_mibanco(df: pd.DataFrame) -> pd.DataFrame:
    """112: ACT_MIBANCO_CASTIGO (castigados, productos propios). Deuda total y capital; sin importe de campaña."""
    c = _requeridas(df, ("NRO_DOC", "COD_PRE", "NOM_CLI", "IMP_TOT_DEU", "SAL_PRE"))
    moneda = _columna(df, ("MONEDA", "COD_MONEDA", "MON"))
    salida = pd.DataFrame({
        "DOCUMENTO": df[c["NRO_DOC"]].map(documento_texto),
        "OPERACION": df[c["COD_PRE"]].map(texto_operacion),
        "NOMBRE": df[c["NOM_CLI"]].astype(str).str.split().str.join(" "),
        "DEUDA_TOTAL": _num(df[c["IMP_TOT_DEU"]]),
        "CAPITAL": _num(df[c["SAL_PRE"]]),
        "IMPORTE": None, "IMPORTE_FUENTE": None, "EXCLUIDA": None, "SUBTIPO": None,
        "MONEDA": df[moneda].astype(str) if moneda else None,
        "EMAILS": _emails_fila(df, columnas_email(df)),
    })
    salida["CLAVE"] = salida.DOCUMENTO.map(clave_documento)
    return salida[COLUMNAS_CUENTA]


TIPOS_CARTERA_EXCLUIDOS_IBK = {"CANCELACION SIN NOTA DE ABONO", "CANCELACION CON NOTA DE ABONO", "TRANSACCION"}


def cuentas_interbank(df: pd.DataFrame) -> pd.DataFrame:
    """117: Actualizacion_Interbank del último PERIODO. Importe = óptimo; sin óptimo, capital (con marca)."""
    c = _requeridas(df, ("NRO_DOCUMENTO", "CJ", "DEUDA_TOTAL_MN", "CAPITAL_MN", "IMPORTE_CANCELACION_OPTIMO",
                         "TIPO_CARTERA", "PRIMER_NOMBRE", "APELLIDO_PATERNO"))
    nombres = [x for x in ("PRIMER_NOMBRE", "SEGUNDO_NOMBRE", "APELLIDO_PATERNO", "APELLIDO_MATERNO")
               if _columna(df, (x,))]
    nombre = df[[_columna(df, (x,)) for x in nombres]].fillna("").astype(str).agg(" ".join, axis=1).str.split().str.join(" ")
    optimo = _num(df[c["IMPORTE_CANCELACION_OPTIMO"]])
    capital = _num(df[c["CAPITAL_MN"]])
    sin_optimo = ~(optimo.fillna(0) > 0)
    tipo = df[c["TIPO_CARTERA"]].fillna("").astype(str).str.strip().str.upper()
    subtipo = _columna(df, ("SUB_TIPO_CARTERA",))
    mails = [m for m in columnas_email(df) if _norm_col(m) in ("EMAIL_1", "EMAIL_2", "EMAIL_3")] or columnas_email(df)
    salida = pd.DataFrame({
        "DOCUMENTO": df[c["NRO_DOCUMENTO"]].map(documento_texto),
        "OPERACION": df[c["CJ"]].astype(str).str.strip(),
        "NOMBRE": nombre,
        "DEUDA_TOTAL": _num(df[c["DEUDA_TOTAL_MN"]]),
        "CAPITAL": capital,
        "IMPORTE": optimo.where(~sin_optimo, capital),
        "IMPORTE_FUENTE": sin_optimo.map({True: "CAPITAL", False: "OPTIMO"}),
        "EXCLUIDA": tipo.where(tipo.isin(TIPOS_CARTERA_EXCLUIDOS_IBK), None),
        "SUBTIPO": df[subtipo].astype(str) if subtipo else None,
        "MONEDA": None,
        "EMAILS": _emails_fila(df, mails),
    })
    salida["CLAVE"] = salida.DOCUMENTO.map(clave_documento)
    return salida[COLUMNAS_CUENTA]


@dataclass
class CarteraCorreos:
    idcartera: int
    nombre: str
    codigo: str                      # para el nombre del archivo
    sql: str
    normalizar: Any
    perfil: str                      # MIBANCO o TELEPROM_IMPORTE
    revisar_moneda: bool = False


CARTERAS: Dict[int, CarteraCorreos] = {
    112: CarteraCorreos(112, "MiBanco castigo", "MIBANCO", """
        SELECT C.* FROM Desarrollo.dbo.ACT_MIBANCO_CASTIGO AS C WITH (NOLOCK)
        WHERE UPPER(LTRIM(RTRIM(C.ESTADO))) = 'CASTIGADO'
          AND UPPER(LTRIM(RTRIM(C.TIPO_PRODUCTO))) = 'PRODUCTOS PROPIOS'""", cuentas_mibanco, "MIBANCO",
        revisar_moneda=True),
    117: CarteraCorreos(117, "Interbank", "IBK", """
        SELECT A.* FROM Desarrollo.dbo.Actualizacion_Interbank AS A WITH (NOLOCK)
        WHERE A.PERIODO = (SELECT MAX(PERIODO) FROM Desarrollo.dbo.Actualizacion_Interbank WITH (NOLOCK))""",
        cuentas_interbank, "TELEPROM_IMPORTE"),
}


@dataclass
class Opciones:
    quitar_condiciones: List[str] = field(default_factory=lambda: ["CANCELADO", "FALLECIDO", "RECLAMO"])
    quitar_pdp: List[str] = field(default_factory=list)          # VIGENTE, PAGADA
    quitar_temporales: bool = True
    usar_bases_internas: bool = True
    usar_archivos: bool = True

    @classmethod
    def desde_dict(cls, d: Optional[Dict[str, Any]]) -> "Opciones":
        d = d or {}
        o = cls()
        if "quitar_condiciones" in d:
            o.quitar_condiciones = [str(x).strip().upper() for x in d.get("quitar_condiciones") or []]
        if "quitar_pdp" in d:
            o.quitar_pdp = [str(x).strip().upper() for x in d.get("quitar_pdp") or []]
        for k in ("quitar_temporales", "usar_bases_internas", "usar_archivos"):
            if k in d:
                setattr(o, k, bool(d[k]))
        return o


# ---------------------------------------------------------------- armado (sin base de datos)
def sugerencia(email: str) -> str:
    """Corrección propuesta, solo si queda un correo válido y distinto: quita tildes y espacios, cambia comas por
    puntos y arregla dominios mal escritos conocidos (gmial.com, gmail.comp → gmail.com). Vacío si no hay."""
    if "@" not in email:
        return ""
    t = unicodedata.normalize("NFKD", email)
    t = "".join(ch for ch in t if not unicodedata.combining(ch)).replace(" ", "").replace(",", ".").strip(".")
    usuario, dominio = t.rsplit("@", 1)
    usuario, dominio = re.sub(r"\.{2,}", ".", usuario).strip("."), re.sub(r"\.{2,}", ".", dominio).strip(".")
    dominio = DOMINIOS_MAL_ESCRITOS.get(dominio, dominio)
    propuesto = f"{usuario}@{dominio}"
    return propuesto if propuesto != email and usuario and PATRON_EMAIL.match(propuesto) else ""


def armar(cuentas: pd.DataFrame, estado: Dict[str, Dict[str, Any]], correos: pd.DataFrame,
          supresion: Dict[str, str], lista_negra: Tuple[set, set], opciones: Opciones,
          revisar_moneda: bool = False, correcciones: Optional[Dict[str, str]] = None,
          descartados: Optional[set] = None) -> Dict[str, Any]:
    """cuentas: COLUMNAS_CUENTA. estado: {clave: {CONDICION, ESTADO_PDP, ESTADO_SEGUIMIENTO}}.
    correos: [CLAVE, EMAIL, FUENTE] (otras fuentes; los de la asignación salen de cuentas.EMAILS).
    supresion: {email: motivo}. lista_negra: (claves, emails) que aplican a la cartera.
    correcciones: {correo original: corregido}; el corregido reemplaza al original antes de revisar devoluciones."""
    correcciones = correcciones or {}
    descartados = descartados or set()   # correos que Hardy marcó como imposibles de corregir (fase 1d)
    cuentas = cuentas.copy()
    cuentas["VALIDA"] = cuentas.EXCLUIDA.isna()
    validas = cuentas[cuentas.VALIDA]
    todos = set(cuentas.CLAVE)
    solo_excluidas = todos - set(validas.CLAVE)
    mixtos = set(cuentas[~cuentas.VALIDA].CLAVE) & set(validas.CLAVE)
    moneda_dudosa = set(validas[validas.CAPITAL > validas.DEUDA_TOTAL + 0.01].CLAVE) if revisar_moneda else set()

    def marca(serie):
        fuentes = set(serie.dropna())
        return None if not fuentes else ("OPTIMO+CAPITAL" if len(fuentes) > 1 else fuentes.pop())

    cli = validas.groupby("CLAVE").agg(
        DOCUMENTO=("DOCUMENTO", "first"), NOMBRE=("NOMBRE", "first"), DEUDA_TOTAL=("DEUDA_TOTAL", "sum"),
        CAPITAL=("CAPITAL", "sum"), IMPORTE=("IMPORTE", lambda s: s.sum(min_count=1)),
        MARCA=("IMPORTE_FUENTE", marca), OPERACIONES=("OPERACION", "nunique"),
        SUBTIPOS=("SUBTIPO", lambda s: ", ".join(sorted(set(str(x) for x in s.dropna()))))).reset_index()
    info_todos = cuentas.groupby("CLAVE").agg(DOCUMENTO=("DOCUMENTO", "first"), NOMBRE=("NOMBRE", "first"),
                                              EXCLUIDAS=("EXCLUIDA", lambda s: ", ".join(sorted(set(s.dropna())))))
    for col in ("CONDICION", "ESTADO_PDP", "ESTADO_SEGUIMIENTO"):
        cli[col] = cli.CLAVE.map(lambda k: (estado.get(k) or {}).get(col))

    # candidatos: asignación + otras fuentes
    asig = cuentas[["CLAVE", "EMAILS"]].explode("EMAILS").dropna()
    asig = asig[asig.EMAILS != ""].rename(columns={"EMAILS": "EMAIL"}).assign(FUENTE="ASIGNACION")
    cand = pd.concat([asig, correos[["CLAVE", "EMAIL", "FUENTE"]]], ignore_index=True)
    cand["EMAIL"] = cand.EMAIL.map(email_norm)
    cand = cand[cand.EMAIL != ""]
    # Correos de clientes de otras carteras (Search y las bases generales traen a todos): no son de esta base,
    # no se cuentan como quitados (Hardy, 14/12/2026: 40 mil «no está en la asignación» en la 112).
    otras_carteras = int(cand[~cand.CLAVE.isin(todos)].drop_duplicates(["CLAVE", "EMAIL"]).shape[0])
    cand = cand[cand.CLAVE.isin(todos)]
    cand["ORIGINAL"] = cand.EMAIL
    cand["EMAIL"] = cand.EMAIL.map(lambda e: correcciones.get(e, e))
    cand = cand.groupby(["CLAVE", "EMAIL"]).agg(
        FUENTE=("FUENTE", lambda s: " + ".join(sorted(set(s)))),
        CORREGIDO_DE=("ORIGINAL", lambda s: ", ".join(sorted({x for x in s if x in correcciones})))).reset_index()

    cli_idx = cli.set_index("CLAVE")
    claves_ln, emails_ln = lista_negra
    quitar_cond = set(opciones.quitar_condiciones)
    quitar_pdp = set(opciones.quitar_pdp)
    ok, quitados = [], []
    for r in cand.itertuples(index=False):
        k, e = r.CLAVE, r.EMAIL
        motivo = None
        if k in solo_excluidas:
            motivo = "TIPO DE CARTERA: " + info_todos.loc[k, "EXCLUIDAS"]
        else:
            c = cli_idx.loc[k]
            if c.CONDICION in quitar_cond:
                motivo = f"CONDICIÓN {c.CONDICION}"
            elif c.ESTADO_PDP in quitar_pdp:
                motivo = f"PDP {c.ESTADO_PDP}"
            elif k in claves_ln or e in emails_ln:
                motivo = "LISTA NEGRA"
            elif e in descartados:
                motivo = "DESCARTADO: no se puede corregir"
            elif e in supresion:
                motivo = "DEVOLUCIÓN: " + supresion[e]
            elif not PATRON_EMAIL.match(e):
                motivo = "SINTAXIS INVÁLIDA"
            elif k in moneda_dudosa:
                motivo = "REVISAR MONEDA: capital mayor que deuda total"
        if motivo:
            quitados.append({"DOCUMENTO": info_todos.loc[k, "DOCUMENTO"], "EMAIL": e, "NOMBRE": info_todos.loc[k, "NOMBRE"],
                             "FUENTE": r.FUENTE, "MOTIVO": motivo})
        else:
            ok.append({"CLAVE": k, "EMAIL": e, "FUENTE": r.FUENTE, "CORREGIDO_DE": r.CORREGIDO_DE or None})
    ok = pd.DataFrame(ok, columns=["CLAVE", "EMAIL", "FUENTE", "CORREGIDO_DE"]).merge(cli, on="CLAVE", how="left")
    ok = ok.sort_values(["DOCUMENTO", "EMAIL"]).reset_index(drop=True)
    quitados = pd.DataFrame(quitados, columns=["DOCUMENTO", "EMAIL", "NOMBRE", "FUENTE", "MOTIVO"])

    def por_revisar(r):
        m = []
        if r.CLAVE in mixtos:
            m.append("Tiene otra cuenta excluida por tipo de cartera (no suma en los montos)")
        if "JUDICIAL" in str(r.SUBTIPOS or "").upper():
            m.append("Cuenta judicial")
        if r.ESTADO_PDP in ("VIGENTE", "PAGADA"):
            m.append(f"PDP {r.ESTADO_PDP}")
        if r.CONDICION == "NO TOCAR":
            m.append("NO TOCAR")
        return "; ".join(m)
    revisar = ok.assign(MOTIVO_REVISION=ok.apply(por_revisar, axis=1) if len(ok) else [])
    revisar = revisar[revisar.MOTIVO_REVISION != ""]
    sospechosos = ok.assign(OBSERVACION=ok.EMAIL.map(observacion_dominio))
    sospechosos = sospechosos[sospechosos.OBSERVACION.notna()]
    operaciones = validas[validas.CLAVE.isin(set(ok.CLAVE))].merge(ok[["CLAVE", "EMAIL", "FUENTE"]], on="CLAVE")
    operaciones = operaciones.sort_values(["DOCUMENTO", "EMAIL", "CAPITAL"], ascending=[True, True, False])
    clientes_fin = ok.drop_duplicates("CLAVE")
    # Inválidos de esta base para corregir en pantalla: devueltos como inválidos, con sintaxis mala o con un dominio
    # mal escrito conocido. Se excluyen los de clientes que salen por otra regla (condición, tipo de cartera…).
    con_arreglo = quitados.EMAIL.map(lambda e: bool(sugerencia(e))).astype(bool)
    marca = (quitados.MOTIVO.str.contains("INVALIDO|SINTAXIS", regex=True).astype(bool) | con_arreglo) \
        & ~quitados.MOTIVO.str.startswith("DESCARTADO").astype(bool)
    malos = quitados.loc[marca].copy()
    # También los que entran a la base con un error que tiene arreglo (gmail.comp, tildes): mejor corregirlos
    en_base = ok.loc[ok.EMAIL.map(lambda e: bool(sugerencia(e))).astype(bool)].drop_duplicates(["CLAVE", "EMAIL"])
    en_base = en_base.assign(MOTIVO="EN LA BASE: parece mal escrito")[["DOCUMENTO", "EMAIL", "NOMBRE", "MOTIVO"]]
    malos = pd.concat([malos[["DOCUMENTO", "EMAIL", "NOMBRE", "MOTIVO"]], en_base], ignore_index=True)
    malos["SUGERENCIA"] = malos.EMAIL.map(sugerencia)
    invalidos = malos.drop_duplicates("EMAIL")[["DOCUMENTO", "EMAIL", "NOMBRE", "MOTIVO", "SUGERENCIA"]]
    resumen = {
        "cuentas": int(len(cuentas)), "clientes": int(len(todos)),
        "cuentas_excluidas_tipo": int((~cuentas.VALIDA).sum()), "clientes_solo_excluidas": len(solo_excluidas),
        "clientes_con_correo": int(cand.CLAVE.nunique()),
        "correos_candidatos": int(len(cand)), "correos_quitados": int(len(quitados)),
        "correos_base": int(len(ok)), "clientes_base": int(len(clientes_fin)),
        "filas_por_operacion": int(len(operaciones)),
        "deuda_total_base": round(float(clientes_fin.DEUDA_TOTAL.sum()), 2),
        "capital_base": round(float(clientes_fin.CAPITAL.sum()), 2),
        "importe_base": round(float(clientes_fin.IMPORTE.sum()), 2) if clientes_fin.IMPORTE.notna().any() else None,
        "por_marca": {str(k): int(v) for k, v in clientes_fin.MARCA.value_counts().items()},
        "por_fuente": {str(k): int(v) for k, v in ok.FUENTE.value_counts().items()},
        "quitados_por_motivo": {str(k): int(v) for k, v in quitados.MOTIVO.str.replace(
            r"^(DEVOLUCIÓN|TIPO DE CARTERA): .*$", r"\1", regex=True).value_counts().items()},
        "revisar": int(len(revisar)), "sospechosos": int(len(sospechosos)),
        "correos_otras_carteras": otras_carteras, "corregidos": int(ok.CORREGIDO_DE.notna().sum()),
        "invalidos": int(len(invalidos)),
    }
    moneda = cuentas[cuentas.CLAVE.isin(moneda_dudosa)] if moneda_dudosa else cuentas.iloc[0:0]
    condiciones = cli.fillna({"CONDICION": "(sin dato en el score)", "ESTADO_PDP": "(sin dato)"}).groupby(
        ["CONDICION", "ESTADO_PDP"]).size().reset_index(name="CLIENTES")
    return {"base": ok, "operaciones": operaciones, "quitados": quitados, "revisar": revisar, "invalidos": invalidos,
            "sospechosos": sospechosos, "moneda": moneda, "condiciones": condiciones, "resumen": resumen,
            "con_capital": validas[(validas.IMPORTE_FUENTE == "CAPITAL") & validas.CLAVE.isin(set(ok.CLAVE))]}


# ---------------------------------------------------------------- lecturas de la base de datos
def entidad_de_cartera(conn, idcartera: int) -> int:
    e = conn.execute(text("SELECT IdEntidad FROM ControlCobranza.bl.EntidadCartera WHERE IdCartera = :c"),
                     {"c": int(idcartera)}).scalar()
    if e is None:
        raise CorreosInvalido(f"La cartera {idcartera} no está en ControlCobranza.bl.EntidadCartera.")
    return int(e)


def leer_cuentas(conn, cartera: CarteraCorreos) -> pd.DataFrame:
    resultado = conn.execute(text(cartera.sql))
    df = pd.DataFrame(resultado.fetchall(), columns=list(resultado.keys()))
    if df.empty:
        raise CorreosInvalido(f"La asignación de la {cartera.idcartera} está vacía.")
    return cartera.normalizar(df)


SQL_ESTADO = """
    SELECT LTRIM(RTRIM(CONVERT(VARCHAR(20), DNI))) AS DNI, MAX(Condicion) AS CONDICION,
           MAX(EstadoPdp) AS ESTADO_PDP, MAX(EstadoSeguimiento) AS ESTADO_SEGUIMIENTO
    FROM score.vw_BaseTrabajo
    WHERE IdCartera = :c
    GROUP BY DNI
"""


def leer_estado(conn, idcartera: int) -> Dict[str, Dict[str, Any]]:
    salida = {}
    for f in conn.execute(text(SQL_ESTADO), {"c": int(idcartera)}).mappings():
        salida[clave_documento(f["DNI"])] = {k: f[k] for k in ("CONDICION", "ESTADO_PDP", "ESTADO_SEGUIMIENTO")}
    return salida


def leer_supresion(conn, id_entidad: int, quitar_temporales: bool) -> Dict[str, str]:
    categorias = set(QUITAN_PARA_TODOS) - (set() if quitar_temporales else {TEMPORAL})
    lista = ", ".join(f"'{c}'" for c in sorted(categorias))
    filas = conn.execute(text(f"""
        SELECT d.Email, ISNULL(d.Causa, d.Categoria) AS Motivo
        FROM correo.Devolucion AS d INNER JOIN correo.Carga AS k ON k.IdCarga = d.IdCarga AND k.Estado = 'VIGENTE'
        WHERE (d.Categoria IN ({lista})
               OR (d.Categoria IN ('DESUSCRITO', 'SPAM') AND ISNULL(d.IdEntidad, k.IdEntidad) = :e))
          -- «Está bien, usarlo» (fase 1d): las devoluciones «inválido» hasta la fecha de la marca no cuentan
          AND NOT EXISTS (SELECT 1 FROM correo.Correccion AS v
                          WHERE v.Activo = 1 AND v.Tipo = 'VALIDO' AND v.EmailOriginal = d.Email
                            AND d.Categoria = 'INVALIDO' AND ISNULL(d.FechaHora, '19000101') <= v.Fecha)"""),
        {"e": int(id_entidad)}).fetchall()
    motivos: Dict[str, set] = {}
    for email, motivo in filas:
        motivos.setdefault(str(email), set()).add(str(motivo))
    return {e: ", ".join(sorted(m)) for e, m in motivos.items()}


SQL_LISTA_NEGRA = """
    SELECT l.Clave, l.Email FROM correo.ListaNegra AS l
    LEFT JOIN correo.Carga AS k ON k.IdCarga = l.IdCarga
    WHERE l.Activo = 1 AND (l.IdCarga IS NULL OR k.Estado = 'VIGENTE')
      AND (l.Alcance = 'TODOS'
           OR (ISNULL(l.Alcance, 'BANCO') = 'BANCO' AND ISNULL(l.IdEntidad, k.IdEntidad) = :e)
           OR (l.Alcance = 'CARTERA' AND l.IdCartera = :c))"""


FALTA_FASE1C = "Falta ejecutar tools/sql/correos_fase1c_gestion_20261214.sql en CobAuto."
FALTA_FASE1D = "Falta ejecutar tools/sql/correos_fase1d_acciones_20261214.sql en CobAuto."


def verificar_fase1c(conn) -> None:
    if (conn.execute(text("SELECT COL_LENGTH('correo.ListaNegra', 'Alcance')")).scalar() is None
            or conn.execute(text("SELECT OBJECT_ID('correo.Correccion')")).scalar() is None):
        raise CorreosInvalido(FALTA_FASE1C)
    if conn.execute(text("SELECT COL_LENGTH('correo.Correccion', 'Tipo')")).scalar() is None:
        raise CorreosInvalido(FALTA_FASE1D)


def leer_lista_negra(conn, id_entidad: int, idcartera: int) -> Tuple[set, set]:
    """Lista negra que aplica a la cartera: general, de su banco o de la cartera (fase 1c)."""
    verificar_fase1c(conn)
    filas = conn.execute(text(SQL_LISTA_NEGRA), {"e": int(id_entidad), "c": int(idcartera)}).fetchall()
    return {c for c, _ in filas if c}, {e for _, e in filas if e}


def leer_correcciones(conn) -> Dict[str, str]:
    return {str(o): str(c) for o, c in conn.execute(text(
        "SELECT EmailOriginal, EmailCorregido FROM correo.Correccion WHERE Activo = 1 AND Tipo = 'CORREGIR'")).fetchall()}


def leer_descartados(conn) -> set:
    return {str(o) for (o,) in conn.execute(text(
        "SELECT EmailOriginal FROM correo.Correccion WHERE Activo = 1 AND Tipo = 'DESCARTAR'")).fetchall()}


def leer_correos_archivos(conn, id_entidad: int) -> pd.DataFrame:
    filas = conn.execute(text("""
        SELECT c.Clave AS CLAVE, c.Email AS EMAIL, ISNULL(k.Fuente, 'ARCHIVO') AS FUENTE
        FROM correo.CorreoArchivo AS c
        INNER JOIN correo.Carga AS k ON k.IdCarga = c.IdCarga AND k.Estado = 'VIGENTE'
        WHERE k.IdEntidad = :e OR k.IdEntidad IS NULL"""), {"e": int(id_entidad)}).fetchall()  # NULL: correos para todos los bancos (Search)
    return pd.DataFrame([tuple(f) for f in filas], columns=["CLAVE", "EMAIL", "FUENTE"])


def correos_bases_internas(documentos: Iterable[str], engine=None) -> pd.DataFrame:
    """dbo.SP_BUSQUEDA_EMAIL_CRM de la 227, en lotes. [CLAVE, EMAIL, FUENTE]."""
    from app.services import bases_internas_service as bi
    from app.core import db_bi
    if engine is None:
        if not db_bi.configurado():
            raise bi.BasesInternasNoDisponibles("Falta configurar la conexión a las bases internas (BI_DB_*).")
        engine = db_bi.engine_bi()
    docs = [str(d)[:50] for d in dict.fromkeys(documentos) if str(d).strip()]
    filas: List[Tuple[str, str]] = []
    try:
        crudo = engine.raw_connection()
    except Exception as exc:  # noqa: BLE001
        raise bi.BasesInternasNoDisponibles(bi.mensaje_conexion_fallida(exc)) from exc
    try:
        cursor = crudo.cursor()
        for i in range(0, len(docs), bi.LOTE_DNI):
            cursor.execute("EXEC dbo.SP_BUSQUEDA_EMAIL_CRM @Docs = ?", [[(d,) for d in docs[i:i + bi.LOTE_DNI]]])
            columnas = [c[0].upper() for c in cursor.description]
            i_doc, i_mail = columnas.index("RUC_DNI"), columnas.index("EMAIL")
            filas.extend((clave_documento(str(f[i_doc])), email_norm(f[i_mail])) for f in cursor.fetchall())
        cursor.close()
    finally:
        crudo.close()
    return pd.DataFrame([(k, e, "BASES INTERNAS") for k, e in filas if e], columns=["CLAVE", "EMAIL", "FUENTE"])


def generar(conn, idcartera: int, opciones: Opciones, bi_engine=None) -> Dict[str, Any]:
    cartera = CARTERAS.get(int(idcartera))
    if not cartera:
        raise CorreosInvalido("Por ahora la base de correos está disponible para MiBanco (112) e Interbank (117).")
    id_entidad = entidad_de_cartera(conn, cartera.idcartera)
    cuentas = leer_cuentas(conn, cartera)
    avisos = []
    otras = [pd.DataFrame(columns=["CLAVE", "EMAIL", "FUENTE"])]
    if opciones.usar_archivos:
        otras.append(leer_correos_archivos(conn, id_entidad))
    if opciones.usar_bases_internas:
        try:
            otras.append(correos_bases_internas(cuentas.DOCUMENTO.unique(), engine=bi_engine))
        except Exception as exc:  # noqa: BLE001  la base sale igual, sin bases internas, y se avisa
            logger.warning("Correos cartera=%s: bases internas no disponibles: %s", idcartera, exc)
            avisos.append(f"Bases internas no disponibles: {exc}. La base sale sin esos correos.")
    verificar_fase1c(conn)
    resultado = armar(cuentas, leer_estado(conn, cartera.idcartera), pd.concat(otras, ignore_index=True),
                      leer_supresion(conn, id_entidad, opciones.quitar_temporales),
                      leer_lista_negra(conn, id_entidad, cartera.idcartera), opciones,
                      revisar_moneda=cartera.revisar_moneda, correcciones=leer_correcciones(conn),
                      descartados=leer_descartados(conn))
    resultado["resumen"]["avisos"] = avisos
    resultado["resumen"]["idcartera"] = cartera.idcartera
    resultado["cartera"] = cartera
    resultado["opciones"] = opciones
    return resultado
