"""Teléfonos de las bases internas (BI) por cartera, en el formato de carga de SISCOB (05/12/2026).

Orden de carga de Hardy: asignación → bases internas → Search. Por eso:
  - se buscan los DNI de los clientes activos de la cartera (SISCOB.dbo.CLIENTE, estado A o N);
  - la búsqueda va a la PC de bases internas con el usuario de solo búsqueda (dbo.SP_BUSQUEDA_FONO_CRM);
  - no se repiten los DNI + teléfono que ya están en SISCOB (siscob.dbo.telefonos: lo que trajo la asignación o
    ya se cargó). La descarga de Search usa la misma exclusión, así que si las bases internas se subieron antes,
    Search tampoco las repite.
Descargas: todo (por defecto) o por antigüedad del dato (24 meses, 36 meses, más de 36), un solo archivo con
una sola hoja "Hoja1" (SISCOB no toma otra).

El resultado de una búsqueda queda en disco 24 horas (uploads/bi_resultados/<token>) para bajar las opciones
sin volver a consultar la PC de bases internas.
"""
from __future__ import annotations

import json
import logging
import re
import secrets
import shutil
import time as reloj
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
from zoneinfo import ZoneInfo

import pandas as pd
from sqlalchemy import text

from app.services import search_complementario as search

logger = logging.getLogger(__name__)

CARPETA = Path(__file__).resolve().parents[2] / "uploads" / "bi_resultados"
HORAS = 24
LOTE_DNI = 20000                    # documentos por llamada al SP (máximo del SP: 200 mil)
COLUMNAS_CARGA = ["IDCLIENTE", "TELEFONO", "ORIGEN", "TIPOCONTACTO", "PRIORIDAD"]
HOJA_SISCOB = "Hoja1"
OPCIONES = (("TODO", "TODO", 36), ("RECIENTES_24", "RECIENTES", 24), ("RECIENTES_36", "RECIENTES", 36),
            ("ANTIGUOS_36", "ANTIGUOS", 36))
SUFIJOS = {("TODO", 36): "TODO", ("RECIENTES", 24): "24M", ("RECIENTES", 36): "36M", ("ANTIGUOS", 36): "MAS_36M"}
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


class BasesInternasNoDisponibles(RuntimeError):
    """La PC de bases internas no responde o la conexión no está configurada."""


def mensaje_conexion_fallida(exc: BaseException, servidor: Optional[str] = None) -> str:
    """Explica por qué no conectó, según el error del driver (13/12/2026).

    Antes siempre decía "revisa que la PC esté prendida", aunque la causa fuera la clave o que el CRM corre en otra
    máquina (p. ej. la laptop de desarrollo, que no llega a la 227 por la vía local). El texto del driver no trae la clave.
    """
    import os
    servidor = servidor or os.getenv("BI_DB_SERVER") or "sin configurar"
    detalle = str(exc)
    base = f"No se pudo conectar con las bases internas (servidor {servidor})."
    if "28000" in detalle or "Login failed" in detalle or "Error de inicio de sesión" in detalle:
        return f"{base} El usuario o la clave de BI_DB_USER / BI_DB_PASSWORD no son válidos."
    if any(marca in detalle for marca in ("08001", "HYT00", "Named Pipes", "TCP Provider", "Shared Memory",
                                          "timeout", "Timeout", "tiempo de espera")):
        if servidor.startswith((".", "(local)", "localhost", "127.0.0.1")):
            return (f"{base} Ese servidor solo funciona en el CRM instalado en la misma 227; desde otra PC (por "
                    "ejemplo, una laptop) hay que habilitar el puerto 1433 en la 227 y usar 192.168.9.227,1433.")
        return f"{base} La 227 no responde: revisa que esté prendida, en red y con el puerto 1433 abierto para este equipo."
    return f"{base} Error del driver: {type(exc).__name__}."


def clave_dni(valor: Any) -> str:
    """DNI comparable: sin comillas ni espacios; numérico de 1 a 7 dígitos con ceros a 8 (igual que el SP)."""
    d = str(valor if valor is not None else "").replace('"', "").strip()
    if d.endswith(".0") and d[:-2].isdigit():
        d = d[:-2]
    return d.zfill(8) if d.isdigit() and 1 <= len(d) <= 7 else d


def _telefono9(valor: Any) -> Optional[str]:
    t = re.sub(r"\D", "", str(valor if valor is not None else ""))
    t = t[-9:] if len(t) > 9 else t
    return t if len(t) == 9 and t.startswith("9") else None


# ---------------------------------------------------------------- SISCOB
def dni_cartera(carteras: Sequence[int], engine=None) -> List[str]:
    """DNI de los clientes activos (A o N) de las carteras, sin repetir."""
    carteras = sorted({int(c) for c in carteras})
    if not carteras:
        raise ValueError("Elige una cartera.")
    if engine is None:
        from app.core.db_siscob import engine_siscob as engine
    marcas = ", ".join(f":c{i}" for i in range(len(carteras)))
    sql = text(f"""
        SELECT DISTINCT LTRIM(RTRIM(CONVERT(VARCHAR(20), cl.Dni))) AS DNI
        FROM SISCOB.dbo.CLIENTE AS cl WITH (NOLOCK)
        WHERE cl.IdCartera IN ({marcas})
          AND UPPER(LTRIM(RTRIM(ISNULL(cl.Estado, '')))) IN ('A', 'N')
          AND NULLIF(LTRIM(RTRIM(CONVERT(VARCHAR(20), cl.Dni))), '') IS NOT NULL""")
    with engine.connect() as conn:
        filas = conn.execute(sql, {f"c{i}": c for i, c in enumerate(carteras)}).fetchall()
    return sorted({str(f[0]) for f in filas})


def pares_en_siscob(dnis: Iterable[Any], engine=None) -> Set[Tuple[str, str]]:
    """(DNI, teléfono de 9 dígitos) que ya están en siscob.dbo.telefonos para esos DNI."""
    claves = sorted({clave_dni(d) for d in dnis if clave_dni(d)})
    if not claves:
        return set()
    if engine is None:
        from app.core.db_siscob import engine_siscob as engine
    # En SISCOB el DNI puede estar con o sin ceros a la izquierda: se buscan las dos formas
    formas = sorted({c for c in claves} | {c.lstrip("0") for c in claves if c.isdigit() and c.lstrip("0")})
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE #dni_bi (DNI VARCHAR(20) COLLATE DATABASE_DEFAULT NOT NULL PRIMARY KEY);"))
        conn.execute(text("INSERT INTO #dni_bi (DNI) VALUES (:d)"), [{"d": d[:20]} for d in formas])
        filas = conn.execute(text("""
            SELECT LTRIM(RTRIM(CONVERT(VARCHAR(20), t.DNI))) AS DNI, t.telefono
            FROM siscob.dbo.telefonos AS t WITH (NOLOCK)
            INNER JOIN #dni_bi AS d ON d.DNI = LEFT(LTRIM(RTRIM(t.DNI)), 20) COLLATE DATABASE_DEFAULT
            WHERE t.telefono BETWEEN 900000000 AND 999999999;
            """)).fetchall()
        conn.execute(text("DROP TABLE #dni_bi;"))
    return {(clave_dni(d), str(int(t))) for d, t in filas if t is not None}


# ---------------------------------------------------------------- bases internas
def buscar_telefonos_bi(dnis: Sequence[str], engine=None) -> pd.DataFrame:
    """Ejecuta dbo.SP_BUSQUEDA_FONO_CRM en lotes. Devuelve el formato de carga tal como sale del SP."""
    from app.core import db_bi
    if engine is None:
        if not db_bi.configurado():
            raise BasesInternasNoDisponibles(
                "Falta configurar la conexión a las bases internas (BI_DB_* en el .env del CRM).")
        engine = db_bi.engine_bi()
    filas: List[Tuple] = []
    documentos = [str(d)[:50] for d in dict.fromkeys(dnis) if str(d).strip()]
    try:
        crudo = engine.raw_connection()
    except Exception as exc:  # noqa: BLE001  (el driver da errores de varios tipos)
        logger.warning("Bases internas no disponibles: %s", exc)
        raise BasesInternasNoDisponibles(mensaje_conexion_fallida(exc)) from exc
    try:
        cursor = crudo.cursor()
        for i in range(0, len(documentos), LOTE_DNI):
            lote = [(d,) for d in documentos[i:i + LOTE_DNI]]
            cursor.execute("EXEC dbo.SP_BUSQUEDA_FONO_CRM @Docs = ?", [lote])
            filas.extend(tuple(f) for f in cursor.fetchall())
        cursor.close()
    finally:
        crudo.close()
    return pd.DataFrame(filas, columns=COLUMNAS_CARGA)


def exportar(encontrados: pd.DataFrame, opcion: str = "TODO", meses: int = 36,
             periodo_referencia: Optional[str] = None,
             ya_en_siscob: Optional[Set[Tuple[str, str]]] = None) -> Tuple[pd.DataFrame, Dict[str, int]]:
    """Filtra por antigüedad del dato (período de ORIGEN, p. ej. 'C 202611') y quita lo que ya está en SISCOB."""
    opcion = (opcion or "TODO").upper()
    if opcion not in ("TODO", "RECIENTES", "ANTIGUOS"):
        raise ValueError("Opción no válida: TODO, RECIENTES o ANTIGUOS.")
    if opcion != "TODO" and int(meses) not in (24, 36):
        raise ValueError("La ventana es de 24 o 36 meses.")
    ref = search._periodo_a_indice(periodo_referencia or datetime.now(ZoneInfo("America/Lima")).strftime("%Y%m"))
    desde = search._indice_a_periodo(ref - (int(meses) - 1))
    df = encontrados.copy()
    df["_dni"] = df["IDCLIENTE"].map(clave_dni)
    df["_tel"] = df["TELEFONO"].map(_telefono9)
    df = df[df["_tel"].notna()]
    df = df.drop_duplicates(["_dni", "_tel"], keep="first")          # el SP ya ordena del dato más reciente
    periodo = df["ORIGEN"].astype(str).str.extract(r"(\d{6})\s*$")[0].fillna("")
    if opcion == "RECIENTES":
        df = df[periodo >= desde]
    elif opcion == "ANTIGUOS":
        df = df[periodo < desde]
    ya = ya_en_siscob or set()
    en_siscob = pd.Series([(d, t) in ya for d, t in zip(df["_dni"], df["_tel"])], index=df.index, dtype=bool)
    salida = df[~en_siscob]
    filas = pd.DataFrame({"IDCLIENTE": salida["IDCLIENTE"].astype(str).values,
                          "TELEFONO": salida["_tel"].astype("int64").values,
                          "ORIGEN": salida["ORIGEN"].values,
                          "TIPOCONTACTO": salida["TIPOCONTACTO"].values,
                          "PRIORIDAD": salida["PRIORIDAD"].values})
    resumen = {"telefonos": int(len(filas)), "dni": int(filas["IDCLIENTE"].nunique()) if len(filas) else 0,
               "ya_en_siscob": int(en_siscob.sum())}
    return filas.reset_index(drop=True), resumen


# ---------------------------------------------------------------- búsqueda guardada 24 h
def _limpiar(ahora: Optional[float] = None) -> None:
    if not CARPETA.exists():
        return
    limite = (ahora or reloj.time()) - HORAS * 3600
    for carpeta in CARPETA.iterdir():
        try:
            if carpeta.is_dir() and carpeta.stat().st_mtime < limite:
                shutil.rmtree(carpeta, ignore_errors=True)
        except OSError:
            pass


def buscar_cartera(idcartera: int, usuario: str, carteras: Optional[Sequence[int]] = None,
                   engine_siscob=None, engine_bi=None) -> Dict[str, Any]:
    """Busca los teléfonos BI de una cartera y deja el resultado listo para descargar."""
    if carteras is None:
        from app.services import generador_bases_service as generador
        carteras = generador.carteras_reales(int(idcartera))
    dnis = dni_cartera(carteras, engine_siscob)
    if not dnis:
        raise ValueError("La cartera no tiene clientes activos en SISCOB.")
    inicio = reloj.time()
    encontrados = buscar_telefonos_bi(dnis, engine_bi)
    segundos_bi = round(reloj.time() - inicio, 1)
    ya = pares_en_siscob(dnis, engine_siscob)
    codmes = datetime.now(ZoneInfo("America/Lima")).strftime("%Y%m")
    opciones = {clave: exportar(encontrados, opcion, meses, codmes, ya)[1] for clave, opcion, meses in OPCIONES}
    _limpiar()
    token = secrets.token_urlsafe(18)
    carpeta = CARPETA / token
    carpeta.mkdir(parents=True, exist_ok=True)
    encontrados.to_pickle(carpeta / "encontrados.pkl")
    (carpeta / "ya_en_siscob.json").write_text(json.dumps(sorted(ya)), encoding="utf-8")
    meta = {"usuario": usuario, "idcartera": int(idcartera), "carteras": [int(c) for c in carteras],
            "codmes": codmes, "creado": datetime.now(ZoneInfo("America/Lima")).isoformat(timespec="seconds")}
    (carpeta / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return {"Token": token, "IdCartera": int(idcartera), "DniBuscados": len(dnis),
            "DniConTelefonoBI": int(encontrados["IDCLIENTE"].nunique()) if len(encontrados) else 0,
            "TelefonosBI": int(len(encontrados)), "SegundosBI": segundos_bi, "Opciones": opciones,
            "VenceEnHoras": HORAS}


def descarga(token: str, usuario: str, opcion: str = "TODO", meses: int = 36,
             es_admin: bool = False) -> Tuple[str, bytes]:
    if not _TOKEN.match(token or ""):
        raise FileNotFoundError("La búsqueda no existe o ya venció.")
    carpeta = (CARPETA / token).resolve()
    if carpeta.parent != CARPETA.resolve() or not (carpeta / "meta.json").exists():
        raise FileNotFoundError("La búsqueda no existe o ya venció.")
    meta = json.loads((carpeta / "meta.json").read_text(encoding="utf-8"))
    if meta.get("usuario") != usuario and not es_admin:
        raise FileNotFoundError("La búsqueda no existe o ya venció.")
    encontrados = pd.read_pickle(carpeta / "encontrados.pkl")
    ya = {tuple(p) for p in json.loads((carpeta / "ya_en_siscob.json").read_text(encoding="utf-8"))}
    opcion = (opcion or "TODO").upper()
    filas, _ = exportar(encontrados, opcion, int(meses), meta["codmes"], ya)
    sufijo = SUFIJOS.get((opcion, int(meses)), f"{opcion}_{int(meses)}M")
    fecha = datetime.now(ZoneInfo("America/Lima")).strftime("%Y%m%d")
    return f"FONOS_BI_{meta['idcartera']}_{sufijo}_{fecha}.xlsx", search.a_excel({HOJA_SISCOB: filas})
