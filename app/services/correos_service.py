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
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import pandas as pd
from sqlalchemy import text

from app.services.generador_descargas import clave_documento, texto_operacion

logger = logging.getLogger(__name__)


class CorreosInvalido(ValueError):
    """Error que se muestra al usuario tal cual."""


# ---------------------------------------------------------------- normalización
PATRON_EMAIL = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9\-]+(\.[a-z0-9\-]+)*\.[a-z]{2,}$")
DOMINIOS_TEMPORALES = {"gufum.com", "cloud-mail.top", "kobrandly.com", "plancetose.com", "privacy-mail.top",
                       "blondemorkin.com", "waterisgone.com", "yeah.net"}
DOMINIOS_MAL_ESCRITOS = {
    "gtmail.com": "gmail.com", "gmial.com": "gmail.com", "gamil.com": "gmail.com", "gmai.com": "gmail.com",
    "gmail.co": "gmail.com", "gmail.con": "gmail.com", "gmaill.com": "gmail.com", "hotmal.com": "hotmail.com",
    "hotmial.com": "hotmail.com", "hotmail.con": "hotmail.com", "hotmai.com": "hotmail.com",
    "hormail.com": "hotmail.com", "outlok.com": "outlook.com",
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
    "MAIL_BLOCK_RELAY_DENIED": PERMANENTE,
    "DESUSCRIPTO": DESUSCRITO, "MARCADO_COMO_SPAM": SPAM,
}
QUITAN_PARA_TODOS = {PERMANENTE, INVALIDO, OTRO, TEMPORAL}
QUITAN_PARA_SU_ENTIDAD = {DESUSCRITO, SPAM}


def _sin_tildes(t: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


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
COLUMNAS_DOCUMENTO = ("DATO1", "DOCUMENTO", "NRO_DOCUMENTO", "NRO_DOC", "NUMDOC", "RUC_DNI", "DNI", "DOC")


def _norm_col(nombre: Any) -> str:
    return re.sub(r"[\s/]+", "_", _sin_tildes(str(nombre or "")).strip().upper())


def leer_hojas(contenido: bytes, archivo: str) -> Dict[str, pd.DataFrame]:
    nombre = archivo.lower()
    if nombre.endswith(".csv"):
        return {"csv": pd.read_csv(io.BytesIO(contenido), dtype=str, sep=None, engine="python", encoding="utf-8-sig")}
    if not nombre.endswith((".xlsx", ".xlsm", ".xls")):
        raise CorreosInvalido("Sube un archivo .xlsx o .csv.")
    return pd.read_excel(io.BytesIO(contenido), sheet_name=None, dtype=str)


def _columna(df: pd.DataFrame, candidatos: Sequence[str]) -> Optional[str]:
    reales = {_norm_col(c): c for c in df.columns}
    for c in candidatos:
        if c in reales:
            return reales[c]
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
    usadas, ignoradas, filas, total = [], [], [], 0
    for nombre, df in hojas.items():
        df = df.dropna(how="all")
        doc = _columna(df, COLUMNAS_DOCUMENTO)
        if tipo == "DEVOLUCIONES":
            col_mail = _columna(df, ("CORREO", "EMAIL", "MAIL", "E-MAIL"))
            col_estado = _columna(df, ("ESTADO",))
            if not col_mail or not col_estado:
                ignoradas.append(nombre)
                continue
            col_causa = _columna(df, ("CAUSA",))
            col_fecha = _columna(df, ("FECHA_HORA", "FECHA", "FECHAHORA"))
            for _, r in df.iterrows():
                total += 1
                e = email_norm(r[col_mail])
                if not e:
                    continue
                causa = r[col_causa] if col_causa else None
                causa = None if causa is None or str(causa).strip().upper() in VACIOS else str(causa).strip()
                filas.append({"Email": e[:320], "Estado": str(r[col_estado] or "").strip()[:60] or None,
                              "Causa": causa[:60] if causa else None, "Categoria": categoria(r[col_estado], causa),
                              "FechaHora": _fecha(r[col_fecha]) if col_fecha else None,
                              "Documento": (documento_texto(r[doc])[:30] or None) if doc else None})
        else:
            mails = columnas_email(df)
            if tipo == "CORREOS" and (not doc or not mails):
                ignoradas.append(nombre)
                continue
            if tipo == "LISTA_NEGRA" and not doc and not mails:
                ignoradas.append(nombre)
                continue
            for _, r in df.iterrows():
                total += 1
                d = documento_texto(r[doc]) if doc else ""
                emails = [e for e in (email_norm(r[m]) for m in mails) if "@" in e] or [""]
                for e in emails:
                    if tipo == "CORREOS" and (not d or not e):
                        continue
                    if tipo == "LISTA_NEGRA" and not d and not e:
                        continue
                    filas.append({"Documento": d[:30] or None, "Clave": clave(d)[:30] if d else None,
                                  "Email": e[:320] or None})
        usadas.append(nombre)
    if not usadas:
        faltan = ("Correo y Estado" if tipo == "DEVOLUCIONES" else
                  "un documento y una columna de correo" if tipo == "CORREOS" else "documento o correo")
        raise CorreosInvalido(f"Ninguna hoja tiene las columnas necesarias ({faltan}).")
    df = pd.DataFrame(filas)
    if not df.empty:
        df = df.drop_duplicates()
    resumen = {"hojas_usadas": usadas, "hojas_ignoradas": ignoradas, "filas_archivo": total, "filas": int(len(df))}
    if tipo == "DEVOLUCIONES" and not df.empty:
        resumen["por_categoria"] = {k: int(v) for k, v in df.groupby("Categoria").Email.nunique().items()}
        resumen["por_causa"] = {str(k): int(v) for k, v in df.fillna({"Causa": "(sin causa)"}).groupby("Causa").Email.nunique().items()}
        resumen["correos"] = int(df.Email.nunique())
    elif not df.empty:
        resumen["documentos"] = int(df.Clave.dropna().nunique())
        resumen["correos"] = int(df.Email.dropna().nunique())
    return {"resumen": resumen, "filas": df}


# ---------------------------------------------------------------- cargas (base de datos)
def listar_entidades(conn) -> List[Dict[str, Any]]:
    from app.services import segmentos_service
    return segmentos_service.listar_entidades(conn)


def guardar(conn, tipo: str, id_entidad: int, archivo: str, contenido: bytes, usuario: str,
            hoja: Optional[str] = None, fuente: Optional[str] = None) -> Dict[str, Any]:
    """Guarda la carga dentro de la transacción de conn (engine.begin())."""
    p = preparar(tipo, leer_hojas(contenido, archivo), hoja)
    if p["filas"].empty:
        raise CorreosInvalido("El archivo no trae filas para guardar.")
    if not conn.execute(text("SELECT 1 FROM ControlCobranza.bl.Entidad WHERE IdEntidad = :e"), {"e": int(id_entidad)}).first():
        raise CorreosInvalido("Elige el banco del archivo.")
    huella = hashlib.sha256(contenido).hexdigest()
    hojas_txt = ", ".join(p["resumen"]["hojas_usadas"])[:400]
    repetida = conn.execute(text("""
        SELECT TOP 1 IdCarga, FechaCarga FROM correo.Carga
        WHERE HashArchivo = :h AND Tipo = :t AND IdEntidad = :e AND ISNULL(Hojas, '') = :hj AND Estado = 'VIGENTE'"""),
        {"h": huella, "t": tipo, "e": int(id_entidad), "hj": hojas_txt}).first()
    if repetida:
        raise CorreosInvalido(f"Ese archivo ya está cargado (carga {repetida[0]}). Anúlala si quieres volver a subirlo.")
    if tipo == "CORREOS" and not (fuente or "").strip():
        raise CorreosInvalido("Indica la fuente de los correos (p. ej. ARCHIVO BANCO, SEARCH).")
    id_carga = int(conn.execute(text("""
        INSERT INTO correo.Carga (Tipo, IdEntidad, Fuente, Archivo, Hojas, HashArchivo, Filas, FilasGuardadas, Usuario)
        OUTPUT INSERTED.IdCarga
        VALUES (:t, :e, :f, :a, :hj, :h, :fa, :fg, :u)"""),
        {"t": tipo, "e": int(id_entidad), "f": (fuente or "").strip().upper()[:60] or None, "a": archivo[:260],
         "hj": hojas_txt, "h": huella, "fa": p["resumen"]["filas_archivo"], "fg": int(len(p["filas"])),
         "u": str(usuario)[:20]}).scalar())
    filas = [dict(f, IdCarga=id_carga) for f in p["filas"].where(pd.notna(p["filas"]), None).to_dict("records")]
    if tipo == "DEVOLUCIONES":
        sql = """INSERT INTO correo.Devolucion (IdCarga, Email, Estado, Causa, Categoria, FechaHora, Documento)
                 VALUES (:IdCarga, :Email, :Estado, :Causa, :Categoria, :FechaHora, :Documento)"""
    elif tipo == "CORREOS":
        sql = """INSERT INTO correo.CorreoArchivo (IdCarga, Documento, Clave, Email)
                 VALUES (:IdCarga, :Documento, :Clave, :Email)"""
    else:
        sql = """INSERT INTO correo.ListaNegra (IdCarga, Documento, Clave, Email)
                 VALUES (:IdCarga, :Documento, :Clave, :Email)"""
    conn.execute(text(sql), filas)
    return dict(p["resumen"], id_carga=id_carga)


def listar_cargas(conn, limite: int = 100) -> List[Dict[str, Any]]:
    filas = conn.execute(text("""
        SELECT TOP (:n) k.IdCarga, k.Tipo, k.IdEntidad, e.Codigo AS Entidad, k.Fuente, k.Archivo, k.Hojas,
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
def armar(cuentas: pd.DataFrame, estado: Dict[str, Dict[str, Any]], correos: pd.DataFrame,
          supresion: Dict[str, str], lista_negra: Tuple[set, set], opciones: Opciones,
          revisar_moneda: bool = False) -> Dict[str, Any]:
    """cuentas: COLUMNAS_CUENTA. estado: {clave: {CONDICION, ESTADO_PDP, ESTADO_SEGUIMIENTO}}.
    correos: [CLAVE, EMAIL, FUENTE] (otras fuentes; los de la asignación salen de cuentas.EMAILS).
    supresion: {email: motivo}. lista_negra: (claves, emails) de la entidad."""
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
    cand = cand.groupby(["CLAVE", "EMAIL"]).FUENTE.agg(lambda s: " + ".join(sorted(set(s)))).reset_index()

    cli_idx = cli.set_index("CLAVE")
    claves_ln, emails_ln = lista_negra
    quitar_cond = set(opciones.quitar_condiciones)
    quitar_pdp = set(opciones.quitar_pdp)
    ok, quitados = [], []
    for r in cand.itertuples(index=False):
        k, e = r.CLAVE, r.EMAIL
        motivo = None
        if k not in todos:
            motivo = "NO ESTÁ EN LA ASIGNACIÓN"
        elif k in solo_excluidas:
            motivo = "TIPO DE CARTERA: " + info_todos.loc[k, "EXCLUIDAS"]
        else:
            c = cli_idx.loc[k]
            if c.CONDICION in quitar_cond:
                motivo = f"CONDICIÓN {c.CONDICION}"
            elif c.ESTADO_PDP in quitar_pdp:
                motivo = f"PDP {c.ESTADO_PDP}"
            elif k in claves_ln or e in emails_ln:
                motivo = "LISTA NEGRA"
            elif e in supresion:
                motivo = "DEVOLUCIÓN: " + supresion[e]
            elif not PATRON_EMAIL.match(e):
                motivo = "SINTAXIS INVÁLIDA"
            elif k in moneda_dudosa:
                motivo = "REVISAR MONEDA: capital mayor que deuda total"
        if motivo:
            doc = info_todos.loc[k, "DOCUMENTO"] if k in todos else k
            nom = info_todos.loc[k, "NOMBRE"] if k in todos else None
            quitados.append({"DOCUMENTO": doc, "EMAIL": e, "NOMBRE": nom, "FUENTE": r.FUENTE, "MOTIVO": motivo})
        else:
            ok.append({"CLAVE": k, "EMAIL": e, "FUENTE": r.FUENTE})
    ok = pd.DataFrame(ok, columns=["CLAVE", "EMAIL", "FUENTE"]).merge(cli, on="CLAVE", how="left")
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
    resumen = {
        "cuentas": int(len(cuentas)), "clientes": int(len(todos)),
        "cuentas_excluidas_tipo": int((~cuentas.VALIDA).sum()), "clientes_solo_excluidas": len(solo_excluidas),
        "clientes_con_correo": int(cand[cand.CLAVE.isin(todos)].CLAVE.nunique()),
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
    }
    moneda = cuentas[cuentas.CLAVE.isin(moneda_dudosa)] if moneda_dudosa else cuentas.iloc[0:0]
    condiciones = cli.fillna({"CONDICION": "(sin dato en el score)", "ESTADO_PDP": "(sin dato)"}).groupby(
        ["CONDICION", "ESTADO_PDP"]).size().reset_index(name="CLIENTES")
    return {"base": ok, "operaciones": operaciones, "quitados": quitados, "revisar": revisar,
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
        WHERE d.Categoria IN ({lista})
           OR (d.Categoria IN ('DESUSCRITO', 'SPAM') AND k.IdEntidad = :e)"""), {"e": int(id_entidad)}).fetchall()
    motivos: Dict[str, set] = {}
    for email, motivo in filas:
        motivos.setdefault(str(email), set()).add(str(motivo))
    return {e: ", ".join(sorted(m)) for e, m in motivos.items()}


def leer_lista_negra(conn, id_entidad: int) -> Tuple[set, set]:
    filas = conn.execute(text("""
        SELECT l.Clave, l.Email FROM correo.ListaNegra AS l
        INNER JOIN correo.Carga AS k ON k.IdCarga = l.IdCarga AND k.Estado = 'VIGENTE'
        WHERE k.IdEntidad = :e"""), {"e": int(id_entidad)}).fetchall()
    return {c for c, _ in filas if c}, {e for _, e in filas if e}


def leer_correos_archivos(conn, id_entidad: int) -> pd.DataFrame:
    filas = conn.execute(text("""
        SELECT c.Clave AS CLAVE, c.Email AS EMAIL, ISNULL(k.Fuente, 'ARCHIVO') AS FUENTE
        FROM correo.CorreoArchivo AS c
        INNER JOIN correo.Carga AS k ON k.IdCarga = c.IdCarga AND k.Estado = 'VIGENTE'
        WHERE k.IdEntidad = :e"""), {"e": int(id_entidad)}).fetchall()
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
    resultado = armar(cuentas, leer_estado(conn, cartera.idcartera), pd.concat(otras, ignore_index=True),
                      leer_supresion(conn, id_entidad, opciones.quitar_temporales),
                      leer_lista_negra(conn, id_entidad), opciones, revisar_moneda=cartera.revisar_moneda)
    resultado["resumen"]["avisos"] = avisos
    resultado["resumen"]["idcartera"] = cartera.idcartera
    resultado["cartera"] = cartera
    resultado["opciones"] = opciones
    return resultado
