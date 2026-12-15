"""Importador de datos complementarios a CobAuto: acepta el archivo crudo de Search o la salida del exe.

Archivo crudo de Search (04/12/2026): el Excel con hojas BUSQUEDA PERSONAL, Telefonos, ESSALUD, SBS...
Se convierte con search_complementario (las mismas reglas del exe, ya validadas) y, de la misma carga,
quedan listos para descargar los teléfonos en formato de carga y el resumen compatible con el exe.
Así ya no hace falta pasar por Search_complementario.exe.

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
import json
import re
import logging
import secrets
import shutil
import threading
import time as reloj
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

import pandas as pd
from sqlalchemy import text

from app.services import search_complementario as search
from app.services.search_complementario import COLUMNAS_COMPATIBLES

TABLA = "score.DatoComplementarioImportado"
# Deudas por entidad de la hoja SBS DETALLE (Hardy, 09/12/2026): para ver en el CRM a qué bancos debe el cliente.
# Tabla de tools/sql/score_telefonico_fase25_sbs_detalle.sql. Si no está instalada, la carga sigue igual y avisa.
TABLA_SBS = "score.DatoComplementarioSbsDetalle"
COLUMNAS_SBS = ("periodo", "entidad", "tipo_credito", "condicion", "monto", "dias_atraso")
ALIAS = {"centro_laboral": "ruc_empresa", "dni": "DOCUMENTO", "nro_documento": "DOCUMENTO"}
FILAS_POR_INSERT = 5000
LARGO_MAXIMO = 500
HOJA_SEARCH = "BUSQUEDA PERSONAL"
CARPETA_RESULTADOS = Path(__file__).resolve().parents[2] / "uploads" / "search_resultados"
HORAS_RESULTADOS = 24          # previas sin guardar; las cargas guardadas conservan sus teléfonos
# Descargas de teléfonos (Hardy, 05/12/2026): 24 meses, 36 meses y más de 36 meses. Un solo archivo de carga.
OPCIONES_TELEFONOS = (("RECIENTES_24", "RECIENTES", 24), ("RECIENTES_36", "RECIENTES", 36),
                      ("ANTIGUOS_36", "ANTIGUOS", 36))
SUFIJOS_TELEFONOS = {("RECIENTES", 24): "24M", ("RECIENTES", 36): "36M", ("ANTIGUOS", 36): "MAS_36M"}
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
logger = logging.getLogger(__name__)

# Aplicar al generador: recarga score.DatoComplementario y lo agrega a todas las carteras
# (score.sp_DespuesDeArmar sin cartera, lo mismo que el paso 2 del job diario). Va en segundo plano:
# tarda minutos y la carga ya quedó guardada. Si llega otra carga mientras corre, se repite al terminar.
_aplicacion = {"en_curso": False, "pendiente": False, "inicio": None, "fin": None, "error": None}
_aplicacion_lock = threading.Lock()


def estado_aplicacion() -> Dict[str, Any]:
    with _aplicacion_lock:
        return dict(_aplicacion)


def _correr_aplicacion() -> None:
    from app.services.generador_bases_service import _ejecutar_procedimiento
    while True:
        with _aplicacion_lock:
            _aplicacion.update(pendiente=False, inicio=datetime.now(ZoneInfo("America/Lima")).isoformat(timespec="seconds"),
                               error=None)
        try:
            _ejecutar_procedimiento("EXEC score.sp_DespuesDeArmar")
            logger.info("Datos complementarios aplicados al generador (todas las carteras)")
        except Exception as exc:
            logger.exception("No se pudieron aplicar los datos complementarios al generador")
            with _aplicacion_lock:
                _aplicacion["error"] = type(exc).__name__
        with _aplicacion_lock:
            _aplicacion["fin"] = datetime.now(ZoneInfo("America/Lima")).isoformat(timespec="seconds")
            if not _aplicacion["pendiente"]:
                _aplicacion["en_curso"] = False
                return


def aplicar_al_generador() -> str:
    """Lanza la aplicación en segundo plano. Devuelve INICIADA o EN_COLA (ya había una corriendo)."""
    with _aplicacion_lock:
        if _aplicacion["en_curso"]:
            _aplicacion["pendiente"] = True
            return "EN_COLA"
        _aplicacion["en_curso"] = True
    threading.Thread(target=_correr_aplicacion, name="aplicar-complementarios", daemon=True).start()
    return "INICIADA"


def periodo_actual() -> int:
    hoy = datetime.now(ZoneInfo("America/Lima"))
    return hoy.year * 100 + hoy.month


def es_search_crudo(contenido: bytes, nombre: str) -> bool:
    """True si es el Excel que entrega Search (tiene la hoja BUSQUEDA PERSONAL)."""
    if not (nombre or "").lower().endswith((".xlsx", ".xlsm")):
        return False
    try:
        from openpyxl import load_workbook
        libro = load_workbook(io.BytesIO(contenido), read_only=True)
        hojas = {str(h).strip().upper() for h in libro.sheetnames}
        libro.close()
    except Exception:
        return False
    return HOJA_SEARCH in hojas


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


def _normalizar_compatible(df: pd.DataFrame) -> pd.DataFrame:
    salida = df[COLUMNAS_COMPATIBLES].copy()
    salida["DOCUMENTO"] = salida["DOCUMENTO"].map(_documento)
    for c in COLUMNAS_COMPATIBLES[1:]:
        salida[c] = salida[c].map(_texto)
    return salida[salida["DOCUMENTO"].notna()].reset_index(drop=True)


def preparar(archivos: Sequence[Tuple[str, bytes]]):
    """Lee y une los archivos de una carga.

    Devuelve (tabla sin DNI repetidos, avisos, detalle por archivo, lectura de Search o None).
    Los archivos crudos de Search se unen entre sí (los ficticios se detectan en toda la carga) y se
    convierten al formato del exe con search_complementario.resumen_compatible.
    """
    if not archivos:
        raise ValueError("Selecciona al menos un archivo.")
    partes, avisos, detalle, lecturas, nombres_search = [], [], [], [], []
    for nombre, contenido in archivos:
        if es_search_crudo(contenido, nombre):
            lectura = search.leer_search(contenido, nombre)
            lecturas.append(lectura)
            nombres_search.append(nombre)
            conteo = lectura.conteos().get("persona", {})
            detalle.append({"Archivo": nombre, "Formato": "SEARCH", "Filas": int(conteo.get("dni") or 0)})
            continue
        df, av = leer_archivo(contenido, nombre)
        df["Archivo"] = (nombre or "")[:200]
        partes.append(df)
        avisos.extend(av)
        detalle.append({"Archivo": nombre, "Formato": "EXE", "Filas": len(df)})
    lectura_total = None
    if lecturas:
        lectura_total = search.unir_lecturas(lecturas) if len(lecturas) > 1 else lecturas[0]
        avisos.extend(lectura_total.avisos)
        compatible = _normalizar_compatible(search.resumen_compatible(lectura_total))
        compatible["Archivo"] = " + ".join(nombres_search)[:LARGO_MAXIMO]
        partes.append(compatible)
    todo = pd.concat(partes, ignore_index=True)
    repetidos = int(todo.duplicated("DOCUMENTO", keep="last").sum())
    if repetidos:
        avisos.append(f"{repetidos} DNI repetidos entre los archivos: queda la última fila.")
    todo = todo.drop_duplicates("DOCUMENTO", keep="last").reset_index(drop=True)
    return todo, avisos, detalle, lectura_total


def _leer_meta(carpeta: Path) -> Optional[Dict[str, Any]]:
    try:
        return json.loads((carpeta / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _limpiar_resultados(ahora: float | None = None) -> None:
    """Borra las previas de más de 24 h que no se guardaron. Las cargas guardadas se conservan: desde
    "Datos ya cargados" se siguen descargando sus teléfonos."""
    if not CARPETA_RESULTADOS.exists():
        return
    limite = (ahora or reloj.time()) - HORAS_RESULTADOS * 3600
    for carpeta in CARPETA_RESULTADOS.iterdir():
        try:
            if carpeta.is_dir() and carpeta.stat().st_mtime < limite:
                meta = _leer_meta(carpeta)
                if meta and meta.get("confirmado") and (carpeta / "telefonos.pkl").exists():
                    continue
                shutil.rmtree(carpeta, ignore_errors=True)
        except OSError:
            pass


def _marcar_guardada(carpeta: Path, codmes: int, tabla: pd.DataFrame) -> Dict[str, Any]:
    """Deja la carpeta como carga guardada: con su período final y los nombres de archivo tal como quedan en la
    tabla (así se ubica desde el historial). La tabla leída ya no hace falta."""
    meta = _leer_meta(carpeta) or {}
    archivos_db = sorted({str(a) for a in tabla.get("Archivo", pd.Series(dtype=object)).dropna()})
    meta.update(confirmado=datetime.now(ZoneInfo("America/Lima")).isoformat(timespec="seconds"),
                codmes=int(codmes), archivos_db=archivos_db)
    (carpeta / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    try:
        (carpeta / "tabla.pkl").unlink()
    except OSError:
        pass
    return meta


def _archivos_de(meta: Dict[str, Any]) -> List[str]:
    if meta.get("archivos_db"):
        return list(meta["archivos_db"])
    # Cargas guardadas antes del 05/12/2026: el nombre que quedó en la tabla es la unión de los archivos de Search
    archivos = meta.get("archivos") or []
    return [" + ".join(archivos)[:LARGO_MAXIMO]] if archivos else []


def tokens_telefonos(usuario: str, es_admin: bool = False) -> Dict[Tuple[int, str], str]:
    """(período, archivo) de "Datos ya cargados" -> token de la carga guardada más reciente que tiene teléfonos.
    Un usuario solo ve sus cargas; un perfil global, todas (igual que las demás descargas)."""
    if not CARPETA_RESULTADOS.exists():
        return {}
    mejores: Dict[Tuple[int, str], Tuple[str, str]] = {}
    for carpeta in CARPETA_RESULTADOS.iterdir():
        if not carpeta.is_dir() or not _TOKEN.match(carpeta.name) or not (carpeta / "telefonos.pkl").exists():
            continue
        meta = _leer_meta(carpeta)
        if not meta or not meta.get("confirmado") or meta.get("codmes") is None:
            continue
        if meta.get("usuario") != usuario and not es_admin:
            continue
        for archivo in _archivos_de(meta):
            clave = (int(meta["codmes"]), archivo)
            if clave not in mejores or str(meta["confirmado"]) > mejores[clave][0]:
                mejores[clave] = (str(meta["confirmado"]), carpeta.name)
    return {clave: valor[1] for clave, valor in mejores.items()}


def detalle_sbs(lectura) -> pd.DataFrame:
    """Hoja SBS DETALLE con el DNI completado como DOCUMENTO (mismo criterio que el resumen)."""
    if lectura is None:
        return pd.DataFrame()
    df = lectura.tabla("sbs_detalle")
    if df is None or df.empty or "dni" not in df.columns:
        return pd.DataFrame()
    df = df.copy()
    df["DOCUMENTO"] = df["dni"].map(_documento)
    for col in COLUMNAS_SBS:
        if col not in df.columns:
            df[col] = None
    return df[df["DOCUMENTO"].notna()][["DOCUMENTO", *COLUMNAS_SBS]].reset_index(drop=True)


def _registros_sbs(detalle: pd.DataFrame) -> List[Dict[str, Optional[str]]]:
    """Todo como texto: con fast_executemany pyodbc fija el tipo de cada columna con la primera fila, y un monto
    NULL o un float mezclado terminaba en "Error converting data type varchar to numeric" (8114, 09/12/2026).
    La conversión a número la hace SQL Server con TRY_CONVERT al pasar de #sbs a la tabla."""
    largos = {"DOCUMENTO": 20, "periodo": 10, "entidad": 150, "tipo_credito": 200, "condicion": 20}
    registros = []
    for r in detalle.astype(object).where(detalle.notna(), None).to_dict("records"):
        fila = {col: (str(r[col]).strip()[:largo] if r[col] is not None else None) for col, largo in largos.items()}
        monto = r.get("monto")
        dias = r.get("dias_atraso")
        try:
            fila["monto"] = f"{float(monto):.2f}" if monto is not None else None
        except (TypeError, ValueError):
            fila["monto"] = None
        try:
            fila["dias_atraso"] = str(int(float(dias))) if dias is not None else None
        except (TypeError, ValueError):
            fila["dias_atraso"] = None
        registros.append(fila)
    return registros


def _insertar_sbs(detalle: pd.DataFrame, codmes: int, engine) -> Tuple[Optional[int], Optional[str]]:
    """Reemplaza, para el CODMES, el detalle de los DNI que vienen. Devuelve (filas, aviso). Nunca rompe la carga."""
    if detalle is None or detalle.empty:
        return 0, None
    try:
        with engine.begin() as conn:
            if not conn.execute(text(f"SELECT CASE WHEN OBJECT_ID(N'{TABLA_SBS}', N'U') IS NULL THEN 0 ELSE 1 END")).scalar():
                return None, ("El detalle de deudas por entidad (SBS DETALLE) no se guardó: falta instalar "
                              "tools/sql/score_telefonico_fase25_sbs_detalle.sql.")
            conn.execute(text("""CREATE TABLE #sbs (DOCUMENTO NVARCHAR(20) COLLATE DATABASE_DEFAULT, periodo NVARCHAR(10),
                entidad NVARCHAR(150), tipo_credito NVARCHAR(200), condicion NVARCHAR(20), monto NVARCHAR(40),
                dias_atraso NVARCHAR(20));"""))
            registros = _registros_sbs(detalle)
            sql = text("INSERT INTO #sbs (DOCUMENTO, periodo, entidad, tipo_credito, condicion, monto, dias_atraso) "
                       "VALUES (:DOCUMENTO, :periodo, :entidad, :tipo_credito, :condicion, :monto, :dias_atraso)")
            for i in range(0, len(registros), FILAS_POR_INSERT):
                conn.execute(sql, registros[i:i + FILAS_POR_INSERT])
            conn.execute(text(f"""DELETE s FROM {TABLA_SBS} AS s
                WHERE s.CODMES = :codmes AND EXISTS (SELECT 1 FROM #sbs AS i WHERE i.DOCUMENTO = s.DOCUMENTO);"""),
                {"codmes": int(codmes)})
            filas = conn.execute(text(f"""INSERT INTO {TABLA_SBS} (CODMES, DOCUMENTO, Periodo, Entidad, TipoCredito, Condicion,
                    Monto, DiasAtraso, FechaCarga)
                SELECT :codmes, DOCUMENTO, periodo, entidad, tipo_credito, condicion,
                       TRY_CONVERT(DECIMAL(16, 2), monto), TRY_CONVERT(INT, dias_atraso), SYSDATETIME()
                FROM #sbs;"""), {"codmes": int(codmes)}).rowcount
            conn.execute(text("DROP TABLE #sbs;"))
        return max(filas or 0, 0), None
    except Exception:
        logger.exception("No se pudo guardar el detalle SBS de la carga complementaria")
        return None, "El detalle de deudas por entidad (SBS DETALLE) no se pudo guardar; el resto de la carga sí se guardó."


def reprocesar_sbs_guardadas(engine=None) -> List[Dict[str, Any]]:
    """Vuelve a guardar el detalle SBS de las cargas ya confirmadas que lo traen (sbs_detalle.pkl), en el orden en
    que se confirmaron (la última manda, igual que al importar). Sirve para no volver a subir los archivos."""
    if engine is None:
        from app.core.db_siscob import engine_siscob as engine
    if not CARPETA_RESULTADOS.exists():
        return []
    cargas = []
    for carpeta in CARPETA_RESULTADOS.iterdir():
        meta = _leer_meta(carpeta) if carpeta.is_dir() else None
        archivo = carpeta / "sbs_detalle.pkl"
        if meta and meta.get("confirmado") and meta.get("codmes") and archivo.exists():
            cargas.append((str(meta["confirmado"]), carpeta, meta))
    salida = []
    for confirmado, carpeta, meta in sorted(cargas, key=lambda x: x[0]):
        filas, aviso = _insertar_sbs(pd.read_pickle(carpeta / "sbs_detalle.pkl"), int(meta["codmes"]), engine)
        salida.append({"Carga": carpeta.name, "Confirmado": confirmado, "Codmes": meta["codmes"],
                       "Archivos": len(meta.get("archivos", [])), "Filas": filas, "Aviso": aviso})
    return salida


def _guardar_resultados(lectura, tabla: pd.DataFrame, usuario: str, codmes: int,
                        archivos: Sequence[str]) -> Dict[str, Any]:
    """Deja en disco (24 h) lo necesario para descargar teléfonos y resumen sin volver a subir los archivos.
    ``lectura`` None (salida del exe): solo el resumen."""
    _limpiar_resultados()
    token = secrets.token_urlsafe(18)
    carpeta = CARPETA_RESULTADOS / token
    carpeta.mkdir(parents=True, exist_ok=True)
    tabla[COLUMNAS_COMPATIBLES].to_pickle(carpeta / "resumen.pkl")
    detalle_sbs(lectura).to_pickle(carpeta / "sbs_detalle.pkl")
    opciones = None
    descartados = 0
    if lectura is not None:
        candidatos = search.candidatos_telefono(lectura)
        candidatos.to_pickle(carpeta / "telefonos.pkl")
        correos_search(lectura).to_pickle(carpeta / "correos.pkl")
        opciones = {}
        for clave, opcion, meses in OPCIONES_TELEFONOS:
            r = search.exportar_telefonos(candidatos, opcion, meses, str(codmes)).resumen
            opciones[clave] = {"telefonos": r["exportados"], "dni": r["dni_con_telefono"]}
        descartados = int(candidatos["motivo"].notna().sum()) if len(candidatos) else 0
    meta = {"usuario": usuario, "codmes": codmes, "archivos": list(archivos),
            "creado": datetime.now(ZoneInfo("America/Lima")).isoformat(timespec="seconds")}
    (carpeta / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return {"Token": token, "Telefonos": opciones, "TelefonosDescartados": descartados,
            "DniResumen": len(tabla), "VenceEnHoras": HORAS_RESULTADOS}


def correos_search(lectura) -> pd.DataFrame:
    """Correos de la hoja CORREOS de Search: [Documento, Email]."""
    t = lectura.tabla("correo") if lectura is not None else pd.DataFrame()
    if t.empty or "dni" not in t.columns or "correo" not in t.columns:
        return pd.DataFrame(columns=["Documento", "Email"])
    return pd.DataFrame({"Documento": t["dni"], "Email": t["correo"]}).dropna()


def guardar_correos_search(correos: pd.DataFrame, archivos: Sequence[str], usuario: str, engine) -> Tuple[int, Optional[str]]:
    """Los correos de Search pasan a la base de correos (correo.CorreoArchivo, fuente SEARCH, para todos los bancos),
    para no subirlos aparte en la pantalla Correos (Hardy, 14/12/2026). Si falla, la carga de Search sigue."""
    if correos is None or correos.empty:
        return 0, None
    try:
        from app.services import correos_service
        with engine.begin() as conn:
            if conn.execute(text("SELECT OBJECT_ID('correo.CorreoArchivo')")).scalar() is None:
                return 0, "Los correos de Search no se guardaron: falta el esquema correo (correos_fase1_20261214.sql)."
            n = correos_service.guardar_correos(conn, correos, "SEARCH", " + ".join(archivos) or "Search", usuario)
        return n, None
    except Exception:  # noqa: BLE001
        logger.exception("No se pudieron guardar los correos de Search")
        return 0, "Los correos de Search no se guardaron (ver log). La carga de datos complementarios sí quedó."


def _abrir(token: str, usuario: str, es_admin: bool = False) -> Tuple[Path, Dict[str, Any]]:
    if not _TOKEN.match(token or ""):
        raise FileNotFoundError("La carga no existe o ya venció.")
    carpeta = (CARPETA_RESULTADOS / token).resolve()
    if carpeta.parent != CARPETA_RESULTADOS.resolve() or not (carpeta / "meta.json").exists():
        raise FileNotFoundError("La carga no existe o ya venció.")
    meta = json.loads((carpeta / "meta.json").read_text(encoding="utf-8"))
    if meta.get("usuario") != usuario and not es_admin:
        raise FileNotFoundError("La carga no existe o ya venció.")
    return carpeta, meta


def _nombre_base(meta: Dict[str, Any]) -> str:
    """Primer archivo de la carga, sin extensión ni caracteres raros (para distinguir descargas del mismo mes)."""
    archivos = meta.get("archivos") or []
    if not archivos:
        return ""
    base = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(str(archivos[0])).stem).strip("_")[:40]
    return f"_{base}" if base else ""


def _pares_en_siscob(dnis) -> set:
    """(DNI, teléfono) que ya están en SISCOB: lo de la asignación y lo ya cargado (p. ej. bases internas).
    Orden de carga de Hardy: asignación → bases internas → Search; Search no repite lo anterior."""
    from app.services import bases_internas_service as bi
    return bi.pares_en_siscob(dnis)


def descarga(token: str, usuario: str, tipo: str, opcion: str = "RECIENTES", meses: int = 36,
             excluir_ficticios: bool = True, es_admin: bool = False) -> Tuple[str, bytes]:
    """Teléfonos (un solo archivo en formato de carga), descartes o resumen compatible de una carga."""
    carpeta, meta = _abrir(token, usuario, es_admin)
    codmes = int(meta["codmes"])
    if tipo in ("telefonos", "descartes"):
        if not (carpeta / "telefonos.pkl").exists():
            raise ValueError("Esta carga es la salida del exe: no trae teléfonos.")
        candidatos = pd.read_pickle(carpeta / "telefonos.pkl")
        ya_en_siscob = _pares_en_siscob(candidatos["dni"].dropna().unique()) if len(candidatos) else set()
        if tipo == "descartes":
            r = search.exportar_telefonos(candidatos, "TODO", 36, str(codmes), ya_cargados=ya_en_siscob,
                                          excluir_ficticios=excluir_ficticios)
            return (f"FONOS_SEARCH_DESCARTES_{codmes}{_nombre_base(meta)}.xlsx",
                    search.a_excel({"Descartes": r.descartes}))
        opcion = (opcion or "").upper()
        r = search.exportar_telefonos(candidatos, opcion, int(meses), str(codmes), ya_cargados=ya_en_siscob,
                                      excluir_ficticios=excluir_ficticios)
        sufijo = SUFIJOS_TELEFONOS.get((opcion, int(meses)), f"{opcion}_{int(meses)}M")
        # Una sola hoja llamada "Hoja1": SISCOB no toma el archivo con otro nombre de hoja
        return (f"FONOS_SEARCH_{sufijo}_{codmes}{_nombre_base(meta)}.xlsx", search.a_excel({"Hoja1": r.filas}))
    if tipo == "resumen":
        resumen = pd.read_pickle(carpeta / "resumen.pkl")
        return f"DATOS_COMPLEMENTARIOS_{codmes}.xlsx", search.a_excel({"Datos complementarios": resumen})
    raise ValueError("Descarga no válida.")


def _carteras_texto(carteras: Any) -> Optional[str]:
    """[126, 128, '133'] o "126, 128,133" -> "126,128,133" (solo informativo)."""
    if carteras is None or carteras == "":
        return None
    partes = carteras if isinstance(carteras, (list, tuple, set)) else re.split(r"[,; ]+", str(carteras))
    numeros = sorted({int(p) for p in partes if str(p).strip().isdigit()})
    return ",".join(str(n) for n in numeros)[:100] or None


def _validar_periodo(codmes: Optional[int], archivos: Sequence[Tuple[str, Any]] = ()) -> int:
    if codmes is None:
        codmes = (codmes_de_nombre(archivos[0][0]) if archivos else None) or periodo_actual()
    if not (200001 <= int(codmes) <= 209912) or not (1 <= int(codmes) % 100 <= 12):
        raise ValueError("El período de la búsqueda debe tener el formato AAAAMM.")
    return int(codmes)


def _insertar(tabla: pd.DataFrame, codmes: int, usuario: str, texto_carteras: Optional[str], engine):
    """Guarda la tabla (formato del exe) y devuelve (insertados, reemplazados, cruce por cartera)."""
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
    return insertados, max(reemplazados or 0, 0), cruce


def importar(archivos: Sequence[Tuple[str, bytes]], codmes: Optional[int], usuario: str,
             carteras: Any = None, *, engine=None) -> Dict[str, Any]:
    """Importa en un solo paso (consola). La pantalla usa ``previa`` + ``confirmar``.

    ``codmes`` None = se toma del nombre del primer archivo y, si no lo trae, el mes en curso.
    ``carteras`` es solo informativo.
    """
    codmes = _validar_periodo(codmes, archivos)
    usuario = str(usuario or "").strip()[:50]
    if not usuario:
        raise ValueError("Indica el usuario de la carga.")
    tabla, avisos, detalle, lectura = preparar(archivos)
    if tabla.empty:
        raise ValueError("Los archivos no tienen filas con DOCUMENTO.")
    texto_carteras = _carteras_texto(carteras)
    if engine is None:
        from app.core.db_siscob import engine_siscob as engine
    insertados, reemplazados, cruce = _insertar(tabla, codmes, usuario, texto_carteras, engine)
    if not any(f["EnLaCarga"] for f in cruce):
        avisos.append("Ningún DNI de la carga es cliente de una cartera del generador.")
    sbs_filas, aviso_sbs = _insertar_sbs(detalle_sbs(lectura), codmes, engine)
    if aviso_sbs:
        avisos.append(aviso_sbs)
    correos_filas, aviso_correos = guardar_correos_search(
        correos_search(lectura), [d["Archivo"] for d in detalle if d["Formato"] == "SEARCH"], usuario, engine)
    if aviso_correos:
        avisos.append(aviso_correos)
    resultados = None
    if lectura is not None:
        resultados = _guardar_resultados(lectura, tabla, usuario, codmes,
                                         [d["Archivo"] for d in detalle if d["Formato"] == "SEARCH"])
        _marcar_guardada(CARPETA_RESULTADOS / resultados["Token"], codmes, tabla)
    return {"Codmes": codmes, "Carteras": texto_carteras, "Dni": len(tabla),
            "Insertados": insertados, "Reemplazados": reemplazados, "SbsDetalle": sbs_filas,
            "CrucePorCartera": cruce, "Archivos": detalle, "Avisos": avisos, "Resultados": resultados,
            "Correos": correos_filas}


# ---------------------------------------------------------------- previa y confirmación (pantalla)
def _sin_tildes(valor: Any) -> str:
    import unicodedata
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return ""
    t = unicodedata.normalize("NFD", str(valor).strip().upper())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def calidad(tabla: pd.DataFrame, zonas: Sequence[Tuple[str, str]] = ()) -> Dict[str, Any]:
    """Qué trae la carga, con las mismas reglas que usará el generador (situación laboral estimada)."""
    total = len(tabla)
    cod = tabla["ruc_estado"].map(lambda v: _sin_tildes(v))
    cod = cod.map(lambda e: "A" if e in ("A", "DEPENDIENTE", "ACTIVO") else "C" if e in ("C", "D", "CESADO")
                  else "P" if e in ("P", "PENSIONISTA") else "I" if e == "INDEPENDIENTE" else "")
    cobro = pd.to_numeric(tabla["anio_mes_cobro"], errors="coerce")
    ref = cobro.max()
    meses = (ref // 100 * 12 + ref % 100) - (cobro // 100 * 12 + cobro % 100) if pd.notna(ref) else None

    def situacion(i):
        c = cod.iat[i]
        if c == "I":
            return "INDEPENDIENTE"
        if c == "A":
            return ("DEPENDIENTE" if meses is not None and pd.notna(meses.iat[i]) and meses.iat[i] <= 2
                    else "DEPENDIENTE SIN APORTE RECIENTE")
        if c == "C":
            return "CESADO"
        if c == "P":
            return "PENSIONISTA"
        return "INDEPENDIENTE" if pd.isna(cobro.iat[i]) else "SIN DATO"

    situaciones = pd.Series([situacion(i) for i in range(total)], dtype=object).value_counts().to_dict()
    dep = tabla["departamento"].map(_sin_tildes)
    prov = tabla["provincia"].map(_sin_tildes)
    dist = tabla["distrito"].map(_sin_tildes)
    en_zona = pd.Series(False, index=tabla.index)
    for nivel, valor in zonas:
        serie = {"DEPARTAMENTO": dep, "PROVINCIA": prov, "DISTRITO": dist}.get(str(nivel).upper())
        if serie is not None:
            en_zona |= serie == _sin_tildes(valor)
    return {"Dni": total,
            "ConDepartamento": int((dep != "").sum()),
            "ConEntidades": int(pd.to_numeric(tabla["cantidad_empresas"], errors="coerce").notna().sum()),
            "PeriodoCobroMasReciente": int(ref) if pd.notna(ref) else None,
            "SituacionLaboral": {k: int(v) for k, v in situaciones.items()},
            "EnZonaRestringida": int(en_zona.sum())}


def _cruce_previo(dnis: Sequence[str], codmes: int, engine) -> Tuple[List[Dict[str, Any]], int, int]:
    """Sin escribir nada: clientes de cada cartera que están en la carga, cuántos ya tenían datos y
    cuántos se reemplazarían en el mismo período. Usa una tabla temporal de la sesión."""
    with engine.connect() as conn:
        conn.execute(text("CREATE TABLE #dni (DNI NVARCHAR(20) COLLATE DATABASE_DEFAULT PRIMARY KEY);"))
        lista = [{"d": d} for d in dict.fromkeys(dnis)]
        for i in range(0, len(lista), FILAS_POR_INSERT):
            conn.execute(text("INSERT INTO #dni (DNI) VALUES (:d)"), lista[i:i + FILAS_POR_INSERT])
        cruce = conn.execute(text("""
            SELECT c.IdCartera, COUNT(*) AS ClientesCartera, COUNT(i.DNI) AS EnLaCarga,
                   SUM(CASE WHEN i.DNI IS NOT NULL AND x.DNI IS NULL THEN 1 ELSE 0 END) AS NuevosConDato
            FROM (SELECT DISTINCT IdCartera, LTRIM(RTRIM(CONVERT(VARCHAR(20), DNI))) COLLATE DATABASE_DEFAULT AS DNI
                  FROM score.BaseTrabajoCliente) AS c
            LEFT JOIN #dni AS i ON i.DNI = c.DNI
            LEFT JOIN score.DatoComplementario AS x ON x.DNI = c.DNI
            GROUP BY c.IdCartera
            HAVING COUNT(i.DNI) > 0
            ORDER BY c.IdCartera""")).mappings().all()
        ya_con_dato = conn.execute(text(
            "SELECT COUNT(*) FROM #dni AS i WHERE EXISTS (SELECT 1 FROM score.DatoComplementario AS x WHERE x.DNI = i.DNI)"
        )).scalar() or 0
        reemplaza = conn.execute(text(f"""
            SELECT COUNT(*) FROM #dni AS i
            WHERE EXISTS (SELECT 1 FROM {TABLA} AS d WHERE d.CODMES = :codmes AND d.DOCUMENTO = i.DNI)"""),
            {"codmes": int(codmes)}).scalar() or 0
        conn.execute(text("DROP TABLE #dni;"))
    filas = [{"IdCartera": int(f["IdCartera"]), "ClientesCartera": int(f["ClientesCartera"]),
              "EnLaCarga": int(f["EnLaCarga"]), "NuevosConDato": int(f["NuevosConDato"] or 0)} for f in cruce]
    return filas, int(ya_con_dato), int(reemplaza)


def _zonas_activas(engine) -> List[Tuple[str, str]]:
    try:
        with engine.connect() as conn:
            return [(f[0], f[1]) for f in conn.execute(text("""
                SELECT Nivel, Valor FROM score.ZonaRestringida
                WHERE Activo = 1 AND Desde <= CAST(GETDATE() AS DATE)
                  AND (Hasta IS NULL OR Hasta >= CAST(GETDATE() AS DATE))""")).fetchall()]
    except Exception:
        logger.warning("Previa de datos complementarios: no se pudieron leer las zonas restringidas.")
        return []


def previa(archivos: Sequence[Tuple[str, bytes]], usuario: str, codmes: Optional[int] = None,
           *, engine=None) -> Dict[str, Any]:
    """Lee y valida la carga SIN guardarla. Deja lo leído en disco (24 h) para confirmar sin volver a subir."""
    usuario = str(usuario or "").strip()[:50]
    if not usuario:
        raise ValueError("Indica el usuario de la carga.")
    codmes = _validar_periodo(codmes, archivos)
    tabla, avisos, detalle, lectura = preparar(archivos)
    if tabla.empty:
        raise ValueError("Los archivos no tienen filas con DOCUMENTO.")
    if engine is None:
        from app.core.db_siscob import engine_siscob as engine
    cruce, ya_con_dato, reemplaza = _cruce_previo(tabla["DOCUMENTO"].tolist(), codmes, engine)
    if not any(f["EnLaCarga"] for f in cruce):
        avisos.append("Ningún DNI de la carga es cliente de una cartera del generador.")
    archivos_search = [d["Archivo"] for d in detalle if d["Formato"] == "SEARCH"]
    if lectura is not None:
        resultados = _guardar_resultados(lectura, tabla, usuario, codmes, archivos_search)
    else:
        resultados = _guardar_resultados(None, tabla, usuario, codmes, [])
    carpeta = CARPETA_RESULTADOS / resultados["Token"]
    tabla.to_pickle(carpeta / "tabla.pkl")
    meta = json.loads((carpeta / "meta.json").read_text(encoding="utf-8"))
    meta.update(detalle=detalle, avisos=avisos, confirmado=None, telefonos=resultados.get("Telefonos"))
    (carpeta / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return {"Token": resultados["Token"], "Codmes": codmes, "Archivos": detalle, "Avisos": avisos,
            "Calidad": calidad(tabla, _zonas_activas(engine)), "CrucePorCartera": cruce,
            "YaTenianDato": ya_con_dato, "SeReemplazanEnElPeriodo": reemplaza,
            "Telefonos": resultados.get("Telefonos"), "TelefonosDescartados": resultados.get("TelefonosDescartados"),
            "VenceEnHoras": HORAS_RESULTADOS}


def confirmar(token: str, usuario: str, codmes: Optional[int] = None, carteras: Any = None,
              *, es_admin: bool = False, engine=None) -> Dict[str, Any]:
    """Guarda una carga ya revisada en la previa. Una previa se confirma una sola vez."""
    carpeta, meta = _abrir(token, usuario, es_admin)
    if meta.get("confirmado"):
        raise ValueError("Esta carga ya se guardó. Para volver a cargarla, súbela de nuevo.")
    codmes = _validar_periodo(codmes if codmes is not None else meta["codmes"])
    tabla = pd.read_pickle(carpeta / "tabla.pkl")
    texto_carteras = _carteras_texto(carteras)
    if engine is None:
        from app.core.db_siscob import engine_siscob as engine
    insertados, reemplazados, cruce = _insertar(tabla, codmes, str(usuario)[:50], texto_carteras, engine)
    archivo_sbs = carpeta / "sbs_detalle.pkl"
    sbs_filas, aviso_sbs = _insertar_sbs(pd.read_pickle(archivo_sbs) if archivo_sbs.exists() else None, codmes, engine)
    archivo_correos = carpeta / "correos.pkl"
    correos_filas, aviso_correos = guardar_correos_search(
        pd.read_pickle(archivo_correos) if archivo_correos.exists() else None,
        list(meta.get("archivos") or []), usuario, engine)
    meta = _marcar_guardada(carpeta, codmes, tabla)
    avisos = list(meta.get("avisos", [])) + ([aviso_sbs] if aviso_sbs else []) + ([aviso_correos] if aviso_correos else [])
    return {"Token": token, "Codmes": codmes, "Carteras": texto_carteras, "Dni": len(tabla),
            "Insertados": insertados, "Reemplazados": reemplazados, "SbsDetalle": sbs_filas, "CrucePorCartera": cruce,
            "Archivos": meta.get("detalle", []), "Avisos": avisos,
            "Telefonos": meta.get("telefonos"), "Correos": correos_filas}


# ---------------------------------------------------------------- qué falta buscar en Search
_SQL_CLIENTES = """
    SELECT u.IdCartera, LTRIM(RTRIM(CONVERT(VARCHAR(20), u.DNI))) COLLATE DATABASE_DEFAULT AS DNI
    FROM score.TelefonoUniverso AS u {filtro_u}
    UNION
    SELECT b.IdCartera, LTRIM(RTRIM(CONVERT(VARCHAR(20), b.DNI))) COLLATE DATABASE_DEFAULT
    FROM score.BaseTrabajoCliente AS b {filtro_b}
"""


def cobertura(engine=None) -> List[Dict[str, Any]]:
    """Por cartera del generador: clientes, cuántos tienen datos complementarios y la búsqueda más reciente."""
    if engine is None:
        from app.core.db_siscob import engine_siscob as engine
    sql = text(f"""
        WITH cli AS ({_SQL_CLIENTES.format(filtro_u="", filtro_b="")})
        SELECT c.IdCartera, COUNT(*) AS Clientes, COUNT(x.DNI) AS ConDato, MAX(x.Codmes) AS UltimaBusqueda
        FROM cli AS c
        LEFT JOIN score.DatoComplementario AS x ON x.DNI = c.DNI
        WHERE c.DNI <> ''
        GROUP BY c.IdCartera
        ORDER BY c.IdCartera""")
    with engine.connect() as conn:
        filas = conn.execute(sql).mappings().all()
    return [{"IdCartera": int(f["IdCartera"]), "Clientes": int(f["Clientes"]), "ConDato": int(f["ConDato"]),
             "SinDato": int(f["Clientes"]) - int(f["ConDato"]),
             "UltimaBusqueda": int(f["UltimaBusqueda"]) if f["UltimaBusqueda"] is not None else None}
            for f in filas]


def dni_sin_dato(carteras: Sequence[int], engine=None) -> List[str]:
    """DNI de esas carteras sin datos complementarios (para llevarlos a Search)."""
    carteras = sorted({int(c) for c in carteras})
    if not carteras:
        raise ValueError("Elige al menos una cartera.")
    if engine is None:
        from app.core.db_siscob import engine_siscob as engine
    marcas = ", ".join(f":c{i}" for i in range(len(carteras)))
    sql = text(f"""
        WITH cli AS ({_SQL_CLIENTES.format(filtro_u=f"WHERE u.IdCartera IN ({marcas})",
                                            filtro_b=f"WHERE b.IdCartera IN ({marcas})")})
        SELECT DISTINCT c.DNI
        FROM cli AS c
        WHERE c.DNI <> '' AND NOT EXISTS (SELECT 1 FROM score.DatoComplementario AS x WHERE x.DNI = c.DNI)
        ORDER BY c.DNI""")
    with engine.connect() as conn:
        return [str(f[0]) for f in conn.execute(sql, {f"c{i}": c for i, c in enumerate(carteras)}).fetchall()]


def zip_dni_para_search(dnis: Sequence[str], carteras: Sequence[int]) -> Tuple[str, bytes]:
    """Zip con .txt de hasta 20.000 DNI (límite de Search), sin cabecera, un DNI por línea (CRLF)."""
    import zipfile
    if not dnis:
        raise ValueError("Esas carteras no tienen clientes sin datos complementarios.")
    etiqueta = "-".join(str(c) for c in sorted({int(c) for c in carteras}))
    partes = [dnis[i:i + search.LIMITE_DNI_SEARCH] for i in range(0, len(dnis), search.LIMITE_DNI_SEARCH)]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, parte in enumerate(partes, 1):
            z.writestr(f"DNI_SEARCH_{etiqueta}_parte{n}de{len(partes)}.txt", "\r\n".join(parte) + "\r\n")
    return f"DNI_SEARCH_{etiqueta}_{periodo_actual()}.zip", buf.getvalue()


# ---------------------------------------------------------------- carteras y etiquetas de la pantalla
def grupo_cartera(nombre: str, entidad: Optional[str]) -> str:
    """Grupo con que se muestran las carteras en la pantalla: entidad + VIGENTE/CASTIGO si el nombre lo dice.
    (126, 128 y 133 quedan juntas como COMPARTAMOS VIGENTE: se buscan juntas.)"""
    nombre = str(nombre or "").upper()
    base = str(entidad or "").strip().upper() or (nombre.split()[0] if nombre.split() else "OTRAS")
    if "VIGENTE" in nombre:
        return f"{base} VIGENTE"
    if "CASTIGO" in nombre:
        return f"{base} CASTIGO"
    return base


def cambiar_carteras(codmes: int, archivo: Optional[str], anterior: Optional[str], nuevas: Any,
                     engine=None) -> int:
    """Corrige las carteras de referencia de una carga ya guardada (solo la etiqueta; el dato es por DNI)."""
    texto = _carteras_texto(nuevas)
    if engine is None:
        from app.core.db_siscob import engine_siscob as engine
    with engine.begin() as conn:
        filas = conn.execute(text(f"""
            UPDATE {TABLA} SET Carteras = :nuevas
            WHERE CODMES = :codmes AND ISNULL(Archivo, N'') = ISNULL(:archivo, N'')
              AND ISNULL(Carteras, N'') = ISNULL(:anterior, N'')"""),
            {"nuevas": texto, "codmes": int(codmes), "archivo": archivo, "anterior": anterior or None}).rowcount
    if not filas:
        raise ValueError("No se encontró esa carga; actualiza la lista y vuelve a intentar.")
    return int(filas)
