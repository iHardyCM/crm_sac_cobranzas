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
ALIAS = {"centro_laboral": "ruc_empresa", "dni": "DOCUMENTO", "nro_documento": "DOCUMENTO"}
FILAS_POR_INSERT = 5000
LARGO_MAXIMO = 500
HOJA_SEARCH = "BUSQUEDA PERSONAL"
CARPETA_RESULTADOS = Path(__file__).resolve().parents[2] / "uploads" / "search_resultados"
HORAS_RESULTADOS = 24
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


def _limpiar_resultados(ahora: float | None = None) -> None:
    if not CARPETA_RESULTADOS.exists():
        return
    limite = (ahora or reloj.time()) - HORAS_RESULTADOS * 3600
    for carpeta in CARPETA_RESULTADOS.iterdir():
        try:
            if carpeta.is_dir() and carpeta.stat().st_mtime < limite:
                shutil.rmtree(carpeta, ignore_errors=True)
        except OSError:
            pass


def _guardar_resultados(lectura, tabla: pd.DataFrame, usuario: str, codmes: int,
                        archivos: Sequence[str]) -> Dict[str, Any]:
    """Deja en disco (24 h) lo necesario para descargar teléfonos y resumen sin volver a subir los archivos."""
    _limpiar_resultados()
    token = secrets.token_urlsafe(18)
    carpeta = CARPETA_RESULTADOS / token
    carpeta.mkdir(parents=True, exist_ok=True)
    candidatos = search.candidatos_telefono(lectura)
    candidatos.to_pickle(carpeta / "telefonos.pkl")
    tabla[COLUMNAS_COMPATIBLES].to_pickle(carpeta / "resumen.pkl")
    referencia = str(codmes)
    opciones = {}
    for clave, opcion, meses in (("TODO", "TODO", 36), ("RECIENTES_36", "RECIENTES", 36),
                                 ("RECIENTES_24", "RECIENTES", 24)):
        r = search.exportar_telefonos(candidatos, opcion, meses, referencia).resumen
        opciones[clave] = {"telefonos": r["exportados"], "dni": r["dni_con_telefono"]}
    meta = {"usuario": usuario, "codmes": codmes, "archivos": list(archivos),
            "creado": datetime.now(ZoneInfo("America/Lima")).isoformat(timespec="seconds")}
    (carpeta / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return {"Token": token, "Telefonos": opciones,
            "TelefonosDescartados": int(candidatos["motivo"].notna().sum()) if len(candidatos) else 0,
            "DniResumen": len(tabla), "VenceEnHoras": HORAS_RESULTADOS}


def descarga(token: str, usuario: str, tipo: str, opcion: str = "TODO", meses: int = 36,
             excluir_ficticios: bool = True, es_admin: bool = False) -> Tuple[str, bytes]:
    """Excel de teléfonos (formato de carga + descartes) o resumen compatible de una carga reciente."""
    if not _TOKEN.match(token or ""):
        raise FileNotFoundError("La carga no existe o ya venció.")
    carpeta = (CARPETA_RESULTADOS / token).resolve()
    if carpeta.parent != CARPETA_RESULTADOS.resolve() or not (carpeta / "meta.json").exists():
        raise FileNotFoundError("La carga no existe o ya venció.")
    meta = json.loads((carpeta / "meta.json").read_text(encoding="utf-8"))
    if meta.get("usuario") != usuario and not es_admin:
        raise FileNotFoundError("La carga no existe o ya venció.")
    codmes = int(meta["codmes"])
    if tipo == "telefonos":
        candidatos = pd.read_pickle(carpeta / "telefonos.pkl")
        r = search.exportar_telefonos(candidatos, opcion, int(meses), str(codmes),
                                      excluir_ficticios=excluir_ficticios)
        sufijo = "TODO" if opcion.upper() == "TODO" else f"{opcion.upper()}_{int(meses)}M"
        return (f"FONOS_SEARCH_{sufijo}_{codmes}.xlsx",
                search.a_excel({"Carga": r.filas, "Descartes": r.descartes}))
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


def importar(archivos: Sequence[Tuple[str, bytes]], codmes: Optional[int], usuario: str,
             carteras: Any = None, *, engine=None) -> Dict[str, Any]:
    """Importa los archivos de una carga (crudo de Search o salida del exe).

    ``codmes`` None = se toma del nombre del primer archivo y, si no lo trae, el mes en curso.
    ``carteras`` es solo informativo. Devuelve también ``CrucePorCartera`` y, si hubo archivos crudos de
    Search, ``Resultados`` con el token para descargar teléfonos y resumen.
    """
    if codmes is None:
        codmes = (codmes_de_nombre(archivos[0][0]) if archivos else None) or periodo_actual()
    if not (200001 <= int(codmes) <= 209912) or not (1 <= int(codmes) % 100 <= 12):
        raise ValueError("El período de la búsqueda debe tener el formato AAAAMM.")
    usuario = str(usuario or "").strip()[:50]
    if not usuario:
        raise ValueError("Indica el usuario de la carga.")
    tabla, avisos, detalle, lectura = preparar(archivos)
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
    resultados = None
    if lectura is not None:
        resultados = _guardar_resultados(lectura, tabla, usuario, int(codmes),
                                         [d["Archivo"] for d in detalle if d["Formato"] == "SEARCH"])
    return {"Codmes": int(codmes), "Carteras": texto_carteras, "Dni": len(tabla),
            "Insertados": insertados, "Reemplazados": max(reemplazados or 0, 0),
            "CrucePorCartera": cruce, "Archivos": detalle, "Avisos": avisos, "Resultados": resultados}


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
