# search_complementario.py
"""Lectura de la búsqueda de "Search" y armado de datos complementarios y teléfonos (reemplaza Search_complementario.exe).

Diseño: claude/diseno_search_complementario.md (proyecto crm_cobranzas), decisiones de Hardy del 04/12/2026.

Qué hace (sin base de datos; la carga a CobAuto y la cola de lotes van aparte):
  1. leer_search: lee las 11 hojas del Excel de Search y las deja normalizadas, una tabla por hoja.
  2. resumen_compatible: las 27 columnas del exe con sus mismas reglas (verificadas al 100 % contra su salida
     del lote Busqueda_02430221, 4.848 DNI). Sirve para seguir llenando datos_complementarios.
  3. resumen_ampliado: lo compatible más los campos nuevos aprobados (ubicación para zonas, empleo de mayor
     sueldo, fallecido, conteos).
  4. candidatos_telefono + exportar_telefonos: la regla de Desarrollo.dbo.VW_FONOS_VALIDOS con años relativos,
     tres opciones de descarga (todo, recientes, antiguos) y descarte de lo que ya trae la asignación o BI.
  5. Varios archivos por carga (Search busca hasta 20 mil DNI por vez): unir_lecturas;
     partir_archivo para entregar en partes; dni_por_buscar para la asignación del mes siguiente.

Reglas del exe (reconstruidas, no hay código fuente):
  - Persona: nacimiento, sexo y estado civil tal cual vienen.
  - Empleo: la primera fila del DNI en ESSALUD (la hoja viene ordenada por período descendente).
  - SBS: la primera fila del DNI.
  - Dirección: primero las fuentes que no son RENIEC (operador, fijos), en el orden de la hoja; si no hay,
    el RENIEC de año más reciente.
  - Vehículo: el de fabricación más reciente; número de vehículos = filas; copropiedad = filas con segundo titular.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import pandas as pd


class SearchInvalido(ValueError):
    pass


# ---------------------------------------------------------------- utilidades de texto
def _norm(valor: Any) -> str:
    """Nombre de columna u hoja para comparar: sin tildes, mayúsculas, espacios simples."""
    s = unicodedata.normalize("NFKD", str(valor or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[\s_.]+", " ", s).strip().upper()


def _arreglar_tildes(valor: Any) -> Any:
    """Corrige textos UTF-8 leídos como Windows-1252 ("FERREÃ‘AFE" → "FERREÑAFE"). Si no aplica, no toca nada."""
    if not isinstance(valor, str) or ("Ã" not in valor and "Â" not in valor):
        return valor
    try:
        return valor.encode("cp1252").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return valor


def _texto(valor: Any) -> Optional[str]:
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    s = _arreglar_tildes(str(valor)).strip()
    return s or None


def _str(valor: Any) -> str:
    """Texto o cadena vacía (None y NaN cuentan como vacío)."""
    return _texto(valor) or ""


def _documento(valor: Any) -> Optional[str]:
    """DNI de 8 dígitos (rellena ceros que Excel pierde). Otros documentos se dejan tal cual, sin espacios."""
    s = _texto(valor)
    if s is None:
        return None
    if re.fullmatch(r"\d+\.0", s):
        s = s[:-2]
    if s.isdigit() and len(s) <= 8:
        return s.zfill(8)
    return s


def _numero(valor: Any) -> Optional[float]:
    s = _texto(valor)
    if s is None:
        return None
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def _entero(valor: Any) -> Optional[int]:
    n = _numero(valor)
    return None if n is None else int(n)


# ---------------------------------------------------------------- definición de hojas
# Columnas por nombre (se aceptan variantes); SUNARP se lee por posición porque Search le pone las cabeceras de SBS.
HOJAS: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "persona": {
        "dni": ("DOCUMENTO",), "paterno": ("PATERNO",), "materno": ("MATERNO",), "nombres": ("NOMBRES",),
        "fecha_nacimiento": ("NACIMIENTO",), "ubigeo_texto": ("DIRECCION",), "sexo_original": ("SEXO",),
        "estado_civil": ("ESTADO CIVIL",), "padre": ("PADRE",), "madre": ("MADRE",),
        "fecha_fallecimiento": ("FALLECIMIENTO",),
    },
    "telefono": {
        "dni": ("DOCUMENTO",), "telefono_original": ("TELEFONO",), "tipo": ("TIPO TELEFONO",),
        "fuente_texto": ("ORGIGEN DATA", "ORIGEN DATA", "ORIGEN"), "fecha_dato": ("FECHA DATA",),
        "plan": ("PLAN",), "fecha_activacion": ("FECHA ACTIVACION",), "modelo": ("MODELO",),
    },
    "familiar": {
        "dni": ("DOCUMENTO",), "dni_familiar": ("DOCUMENTO FAM",), "paterno": ("PATERNO FAM",),
        "materno": ("MATERNO FAM",), "nombres": ("NOMBRES FAM",), "fecha_nacimiento": ("NACIMIENTO FAM",),
        "parentesco_original": ("TIPO FAM",),
    },
    "direccion": {
        "dni": ("DOCUMENTO",), "direccion": ("DIRECCION",), "departamento": ("DEPARTAMENTO",),
        "provincia": ("PROVINCIA",), "distrito": ("DISTRITO",), "fuente": ("DATA PROCEDENCIA",),
    },
    "empleo": {
        "dni": ("DOCUMENTO",), "periodo": ("FECHA",), "ruc": ("RUC",), "empresa": ("NOMBRE EMPRESA",),
        "sueldo": ("SUELDO",), "situacion": ("SITUACION",),
    },
    "vehiculo": {
        "dni": ("DOCUMENTO 1",), "titular": ("NOMBRE COMPLETO 1",), "dni_copropietario": ("DOCUMENTO 2",),
        "copropietario": ("NOMBRE COMPLETO 2",), "clase": ("CLASE",), "anio_compra": ("COMPRA",),
        "anio_fabricacion": ("FABRICACION",), "marca": ("MARCA",), "placa": ("PLACA",),
        "transferencias": ("# TRANSFERENCIA", "TRANSFERENCIA"), "tipo_propiedad": ("TIPO PROPIEDAD",),
    },
    "correo": {"dni": ("DOCUMENTO",), "correo": ("CORREO",)},
    "ruc": {
        "ruc": ("RUC",), "razon_social": ("RAZON SOCIAL",), "dni": ("DOCUMENTO 2",),
        "nombre_comercial": ("NOMBRE COMERCIAL",), "tipo_empresa": ("TIPO EMPRESA",), "direccion": ("DIRECCION",),
        "ubigeo": ("UBIGEO",), "fecha_inscripcion": ("FECHA INSCRIPCION",), "estado": ("ESTADO",),
        "fecha": ("FECHA",), "baja": ("BAJA",), "condicion": ("CONDICION",),
        "tipo_contribuyente": ("TIPO CONTRIBUYENTE",), "giro": ("GIRO",), "telefonos": ("TELEFONOS",),
    },
    "sbs": {
        "cod_sbs": ("COD SBS",), "periodo": ("FECHA REPORTE SBS",), "dni": ("DOCUMENTO",), "ruc": ("RUC",),
        "cantidad_empresas": ("CANTIDAD EMPRESAS",), "normal": ("CALIFICACION NORMAL",),
        "cpp": ("CALIFICACION CPP",), "deficiente": ("CALIFICACION DEFICIENTE",),
        "dudoso": ("CALIFICACION DUDOSO",), "perdida": ("CALIFICACION PERDIDAD", "CALIFICACION PERDIDA"),
    },
    "sbs_detalle": {
        "periodo": ("FECHA REPORTE SBS",), "dni": ("DOCUMENTO",), "ruc": ("RUC",), "cod_sbs": ("COD SBS",),
        "entidad": ("ENTIDAD",), "tipo_credito": ("TIPO CREDITO",), "condicion": ("CONDICION",),
        "monto": ("MONTO",), "dias_atraso": ("DIAS ATRASO",),
    },
}
# Posición de las columnas de SUNARP (0 = primera). 2 y 7-9 vienen vacías en los lotes revisados.
SUNARP_POSICIONES = {"tipo_documento": 0, "dni": 1, "titular": 3, "partida": 4, "zona_registral": 5, "oficina": 6}

NOMBRES_HOJA = {
    "BUSQUEDA PERSONAL": "persona", "TELEFONOS": "telefono", "FAMILIA": "familiar", "DIRECCIONES": "direccion",
    "ESSALUD": "empleo", "AUTOS": "vehiculo", "SUNARP": "propiedad", "CORREOS": "correo", "SUNAT": "ruc",
    "SBS": "sbs", "SBS DETALLE": "sbs_detalle",
}
COLUMNAS_DNI = {"persona", "telefono", "familiar", "direccion", "empleo", "vehiculo", "correo", "ruc", "sbs",
                "sbs_detalle", "propiedad"}

SEXO = {"1": "M", "2": "F", "M": "M", "F": "F"}
PARENTESCO = {"HERMANO": "HERMANO"}   # Pendiente de Hardy: H, C, N, G (se guardan tal cual en parentesco_original)

MESES = {"ENERO": "01", "FEBRERO": "02", "MARZO": "03", "ABRIL": "04", "MAYO": "05", "JUNIO": "06",
         "JULIO": "07", "AGOSTO": "08", "SETIEMBRE": "09", "SEPTIEMBRE": "09", "OCTUBRE": "10",
         "NOVIEMBRE": "11", "DICIEMBRE": "12"}

# Letra de ORIGEN por fuente. Reproduce VW_FONOS_VALIDOS en las fuentes recientes (B, C, E, F, M, W)
# y corrige las antiguas que la vista leería mal ("SEPTIEMBRE MOVISTAR 2020" → S, " CLARO MAYO 2025" → " ").
# MINSA queda en M como hoy (pendiente de Hardy). Lo que no está aquí toma su primera letra, como la vista.
LETRA_FUENTE = (
    ("MOVISTAR", "M"), ("CLARO", "C"), ("ENTEL", "E"), ("BITEL", "B"), ("WIN", "W"), ("FLASH", "F"),
    ("VIRGIN", "V"), ("GUINEA", "G"), ("MINSA", "M"),
)
TELEFONOS_RELLENO = {"999999999", "900000000", "000000000"}


@dataclass
class LecturaSearch:
    archivo: str
    tablas: Dict[str, pd.DataFrame]
    avisos: List[str] = field(default_factory=list)

    def tabla(self, nombre: str) -> pd.DataFrame:
        return self.tablas.get(nombre, pd.DataFrame())

    def conteos(self) -> Dict[str, Dict[str, int]]:
        res = {}
        for nombre, df in self.tablas.items():
            res[nombre] = {"filas": int(len(df)),
                           "dni": int(df["dni"].nunique()) if "dni" in df.columns and len(df) else 0}
        return res


# ---------------------------------------------------------------- lectura
def _mapear_columnas(df: pd.DataFrame, spec: Dict[str, Tuple[str, ...]], hoja: str, avisos: List[str]) -> pd.DataFrame:
    reales = {_norm(c): c for c in df.columns}
    datos = {}
    for destino, opciones in spec.items():
        real = next((reales[_norm(o)] for o in opciones if _norm(o) in reales), None)
        if real is None:
            avisos.append(f"La hoja {hoja} no trae la columna {opciones[0]}; queda vacía.")
            datos[destino] = [None] * len(df)
        else:
            datos[destino] = df[real].tolist()
    return pd.DataFrame(datos)


def _limpiar(df: pd.DataFrame, nombre: str, avisos: List[str]) -> pd.DataFrame:
    df = df.map(_texto) if hasattr(df, "map") else df.applymap(_texto)
    if "dni" in df.columns:
        df["dni"] = df["dni"].map(_documento)
    for col in ("dni_familiar", "dni_copropietario"):
        if col in df.columns:
            df[col] = df[col].map(_documento)
    df["orden"] = range(len(df))   # orden de la hoja: el exe depende de él

    if nombre == "persona":
        df["sexo"] = df["sexo_original"].map(lambda v: SEXO.get(_str(v).upper()))
        raros = df["sexo_original"].notna() & df["sexo"].isna()
        if raros.any():
            avisos.append(f"BUSQUEDA PERSONAL: {int(raros.sum())} filas con el sexo corrido o no reconocido (vienen así de Search).")
        df["fallecido"] = df["fecha_fallecimiento"].notna()
    elif nombre == "telefono":
        fuentes = df["fuente_texto"].map(_leer_fuente_telefono)
        df["fuente"] = [f[0] for f in fuentes]
        df["letra"] = [f[1] for f in fuentes]
        df["periodo"] = [f[2] for f in fuentes]
        df["telefono"] = df["telefono_original"].map(lambda v: re.sub(r"\D", "", _str(v)) or None)
    elif nombre == "familiar":
        df["parentesco"] = df["parentesco_original"].map(lambda v: PARENTESCO.get(_str(v).upper()))
    elif nombre == "direccion":
        df["es_reniec"] = df["fuente"].fillna("").str.upper().str.startswith("RENIEC")
        df["anio_fuente"] = df["fuente"].map(lambda v: _entero(m.group(0)) if (m := re.search(r"(19|20)\d{2}", _str(v))) else None)
    elif nombre == "empleo":
        df["periodo"] = df["periodo"].map(lambda v: str(_entero(v)) if _entero(v) else None)
        df["sueldo"] = df["sueldo"].map(_numero)
    elif nombre == "vehiculo":
        for col in ("anio_compra", "anio_fabricacion", "transferencias"):
            df[col] = df[col].map(_entero)
    elif nombre in ("sbs", "sbs_detalle"):
        df["periodo"] = df["periodo"].map(lambda v: str(_entero(v)) if _entero(v) else None)
        for col in ("cantidad_empresas", "normal", "cpp", "deficiente", "dudoso", "perdida", "monto", "dias_atraso"):
            if col in df.columns:
                df[col] = df[col].map(_numero)
    return df


def _leer_libro(contenido: bytes) -> Dict[str, pd.DataFrame]:
    """Todas las hojas como texto. Con python-calamine es unas 4 veces más rápido que openpyxl
    (archivo de 20 mil DNI: 8 s contra 33 s, mismo resultado salvo caracteres de control en MODELO);
    si no está instalado, se usa openpyxl."""
    try:
        return pd.read_excel(BytesIO(contenido), sheet_name=None, dtype=str, engine="calamine")
    except (ImportError, ValueError):
        return pd.read_excel(BytesIO(contenido), sheet_name=None, dtype=str, engine="openpyxl")


def leer_search(contenido: bytes, archivo: str = "search.xlsx") -> LecturaSearch:
    try:
        libro = _leer_libro(contenido)
    except Exception as exc:  # archivo dañado o no es Excel
        raise SearchInvalido(f"No se pudo leer el Excel de Search: {exc}") from exc

    avisos: List[str] = []
    tablas: Dict[str, pd.DataFrame] = {}
    for hoja, df in libro.items():
        nombre = NOMBRES_HOJA.get(_norm(hoja))
        if nombre is None:
            avisos.append(f"Se ignoró la hoja {hoja}: no es una hoja de Search conocida.")
            continue
        if nombre == "propiedad":
            datos = {destino: (df.iloc[:, pos].tolist() if df.shape[1] > pos else [None] * len(df))
                     for destino, pos in SUNARP_POSICIONES.items()}
            crudo = pd.DataFrame(datos)
        else:
            crudo = _mapear_columnas(df, HOJAS[nombre], hoja, avisos)
        tablas[nombre] = _limpiar(crudo, nombre, avisos)

    if "persona" not in tablas:
        raise SearchInvalido("El archivo no tiene la hoja BUSQUEDA PERSONAL: no parece una búsqueda de Search.")
    con_persona = set(tablas["persona"]["dni"].dropna())
    sin_persona = set()
    for nombre, df in tablas.items():
        if nombre != "persona" and "dni" in df.columns:
            sin_persona |= set(df["dni"].dropna()) - con_persona
    if sin_persona:
        avisos.append(f"{len(sin_persona)} DNI traen datos (teléfonos, EsSalud…) pero no vienen en BUSQUEDA PERSONAL: "
                      "no salen en datos complementarios, sí en teléfonos.")
    for hoja, nombre in NOMBRES_HOJA.items():
        if nombre not in tablas:
            avisos.append(f"El archivo no trae la hoja {hoja}.")
    return LecturaSearch(archivo=archivo, tablas=tablas, avisos=avisos)


def unir_lecturas(lecturas: List[LecturaSearch]) -> LecturaSearch:
    """Une varios archivos de una misma carga (Search busca hasta 20 mil DNI por vez).

    Si un DNI aparece en más de un archivo, se usan solo sus filas del último archivo de la lista: no se mezclan
    dos búsquedas del mismo DNI. El orden de las filas de cada archivo se conserva (las reglas del exe dependen de él).
    """
    if not lecturas:
        raise SearchInvalido("No hay archivos para unir.")
    if len(lecturas) == 1:
        return lecturas[0]
    dueno: Dict[str, int] = {}
    for i, lec in enumerate(lecturas):
        for dni in lec.tabla("persona")["dni"].dropna():
            dueno[dni] = i
    tablas: Dict[str, List[pd.DataFrame]] = {}
    avisos: List[str] = []
    desplazamiento: Dict[str, int] = {}
    repetidos = 0
    for i, lec in enumerate(lecturas):
        avisos += [f"{lec.archivo}: {a}" for a in lec.avisos]
        repetidos += int(sum(dueno.get(d) != i for d in lec.tabla("persona")["dni"].dropna()))
        for nombre, df in lec.tablas.items():
            if "dni" in df.columns:
                df = df[df["dni"].map(lambda d: dueno.get(d, i) == i).astype(bool)]
            df = df.copy()
            df["orden"] = df["orden"] + desplazamiento.get(nombre, 0)
            desplazamiento[nombre] = desplazamiento.get(nombre, 0) + len(lec.tabla(nombre)) + 1
            tablas.setdefault(nombre, []).append(df)
    if repetidos:
        avisos.append(f"{repetidos} DNI venían en más de un archivo: se tomó el último archivo de la carga.")
    unidas = {n: pd.concat(dfs, ignore_index=True) for n, dfs in tablas.items()}
    return LecturaSearch(archivo=" + ".join(l.archivo for l in lecturas), tablas=unidas, avisos=avisos)


# ---------------------------------------------------------------- resumen compatible con el exe
COLUMNAS_COMPATIBLES = [
    "DOCUMENTO", "fecha_nac", "sexo", "estado_civil", "anio_mes_cobro", "ruc_trabajo", "ruc_empresa", "ruc_sueldo",
    "ruc_estado", "cantidad_empresas", "calificacion_normal", "calificacion_cpp", "calificacion_deficiente",
    "calificacion_dudoso", "calificacion_perdida", "vehiculo_clase", "vehiculo_compra", "vehiculo_fabricacion",
    "vehiculo_marca", "vehiculo_placa", "numero_vehiculos", "numero_copropiedad", "departamento", "provincia",
    "distrito", "direccion", "data_procedencia",
]


def _primera_por_dni(df: pd.DataFrame, orden: List[str], ascendente: List[bool]) -> pd.DataFrame:
    if df.empty:
        return df.set_index("dni") if "dni" in df.columns else df
    return (df[df["dni"].notna()].sort_values(["dni"] + orden + ["orden"], ascending=[True] + ascendente + [True],
                                              na_position="last")
            .drop_duplicates("dni").set_index("dni"))


def _empleo_exe(lectura: LecturaSearch) -> pd.DataFrame:
    e = lectura.tabla("empleo")
    if e.empty:
        return e
    e = e[e["periodo"].notna()]
    return _primera_por_dni(e, ["periodo"], [False])   # último período; dentro de él, el primero de la hoja


def _direccion_exe(lectura: LecturaSearch) -> pd.DataFrame:
    d = lectura.tabla("direccion")
    if d.empty:
        return d
    d = d.copy()
    d["_grupo"] = d["es_reniec"].astype(int)                  # 0 = no RENIEC (va primero)
    d["_anio"] = d["anio_fuente"].where(d["es_reniec"], 0).fillna(0)
    return _primera_por_dni(d, ["_grupo", "_anio"], [True, False])


def _vehiculo_exe(lectura: LecturaSearch) -> Tuple[pd.DataFrame, pd.Series, pd.Series]:
    v = lectura.tabla("vehiculo")
    if v.empty:
        vacio = pd.Series(dtype=float)
        return v, vacio, vacio
    elegido = _primera_por_dni(v, ["anio_fabricacion"], [False])
    cantidad = v.groupby("dni").size()
    copro = v[v["dni_copropietario"].notna()].groupby("dni").size()
    return elegido, cantidad, copro


def resumen_compatible(lectura: LecturaSearch) -> pd.DataFrame:
    """Las 27 columnas del exe, una fila por DNI de BUSQUEDA PERSONAL, en el mismo orden."""
    p = lectura.tabla("persona")
    p = p[p["dni"].notna()].drop_duplicates("dni")
    base = pd.DataFrame({"DOCUMENTO": p["dni"].values, "fecha_nac": p["fecha_nacimiento"].values,
                         "sexo": p["sexo_original"].values, "estado_civil": p["estado_civil"].values})
    base = base.set_index("DOCUMENTO", drop=False)

    emp = _empleo_exe(lectura)
    if not emp.empty:
        base["anio_mes_cobro"] = emp["periodo"]
        base["ruc_trabajo"] = emp["ruc"]
        base["ruc_empresa"] = emp["empresa"]
        base["ruc_sueldo"] = emp["sueldo"]
        base["ruc_estado"] = emp["situacion"]

    sbs = _primera_por_dni(lectura.tabla("sbs"), [], []) if not lectura.tabla("sbs").empty else pd.DataFrame()
    if not sbs.empty:
        for destino, origen in (("cantidad_empresas", "cantidad_empresas"), ("calificacion_normal", "normal"),
                                ("calificacion_cpp", "cpp"), ("calificacion_deficiente", "deficiente"),
                                ("calificacion_dudoso", "dudoso"), ("calificacion_perdida", "perdida")):
            base[destino] = sbs[origen]

    veh, cantidad, copro = _vehiculo_exe(lectura)
    if not veh.empty:
        for destino, origen in (("vehiculo_clase", "clase"), ("vehiculo_compra", "anio_compra"),
                                ("vehiculo_fabricacion", "anio_fabricacion"), ("vehiculo_marca", "marca"),
                                ("vehiculo_placa", "placa")):
            base[destino] = veh[origen]
        base["numero_vehiculos"] = cantidad
        base["numero_copropiedad"] = copro

    dire = _direccion_exe(lectura)
    if not dire.empty:
        for col in ("departamento", "provincia", "distrito", "direccion"):
            base[col] = dire[col]
        base["data_procedencia"] = dire["fuente"]

    for col in COLUMNAS_COMPATIBLES:
        if col not in base.columns:
            base[col] = None
    return base[COLUMNAS_COMPATIBLES].reset_index(drop=True)


# ---------------------------------------------------------------- resumen ampliado (campos nuevos aprobados 04/12)
def _periodo_a_indice(periodo: Optional[str]) -> Optional[int]:
    periodo = _str(periodo)
    if not re.fullmatch(r"\d{6}", periodo):
        return None
    return int(periodo[:4]) * 12 + int(periodo[4:]) - 1


def _indice_a_periodo(indice: int) -> str:
    return f"{indice // 12:04d}{indice % 12 + 1:02d}"


def resumen_ampliado(lectura: LecturaSearch) -> pd.DataFrame:
    """Resumen compatible + campos nuevos. No decide umbrales (p. ej. cuántos meses es "dependiente"): da el dato."""
    base = resumen_compatible(lectura).set_index("DOCUMENTO", drop=False)
    p = lectura.tabla("persona").dropna(subset=["dni"]).drop_duplicates("dni").set_index("dni")
    base["sexo_normalizado"] = p["sexo"]
    base["fallecido"] = p["fallecido"].fillna(False)
    base["fecha_fallecimiento"] = p["fecha_fallecimiento"]

    # Ubicación para zonas: RENIEC más reciente que traiga departamento.
    d = lectura.tabla("direccion")
    if not d.empty:
        r = d[d["es_reniec"] & d["departamento"].notna()]
        r = _primera_por_dni(r, ["anio_fuente"], [False])
        base["ubicacion_departamento"] = r["departamento"]
        base["ubicacion_provincia"] = r["provincia"]
        base["ubicacion_distrito"] = r["distrito"]
        base["ubicacion_fuente"] = r["fuente"]

    # Empleo: último mes del DNI; el de mayor sueldo; cuántos empleadores y sueldo total ese mes.
    e = lectura.tabla("empleo")
    if not e.empty:
        e = e[e["periodo"].notna() & e["dni"].notna()].copy()
        e["_ultimo"] = e.groupby("dni")["periodo"].transform("max")
        ult = e[e["periodo"] == e["_ultimo"]]
        mayor = _primera_por_dni(ult, ["sueldo"], [False])
        base["empleo_periodo"] = mayor["periodo"]
        base["empleo_ruc"] = mayor["ruc"]
        base["empleo_empresa"] = mayor["empresa"]
        base["empleo_sueldo"] = mayor["sueldo"]
        base["empleo_situacion"] = mayor["situacion"]
        base["empleadores_ultimo_mes"] = ult.groupby("dni")["ruc"].nunique()
        base["sueldo_total_ultimo_mes"] = ult.groupby("dni")["sueldo"].sum()
        ref = _periodo_a_indice(e["periodo"].max())
        base["empleo_periodo_referencia"] = e["periodo"].max()
        base["meses_desde_ultimo_aporte"] = base["empleo_periodo"].map(
            lambda x: None if _periodo_a_indice(x) is None or ref is None else ref - _periodo_a_indice(x))

    for nombre, col in (("correo", "correos"), ("familiar", "familiares"), ("propiedad", "propiedades_sunarp")):
        t = lectura.tabla(nombre)
        if not t.empty:
            base[col] = t.dropna(subset=["dni"]).groupby("dni").size()
            base[col] = base[col].fillna(0).astype(int)
    t = lectura.tabla("telefono")
    if not t.empty:
        base["telefonos_distintos"] = t.dropna(subset=["dni", "telefono"]).groupby("dni")["telefono"].nunique()
        base["telefonos_distintos"] = base["telefonos_distintos"].fillna(0).astype(int)

    ruc = lectura.tabla("ruc")
    if not ruc.empty:
        propio = _primera_por_dni(ruc[ruc["ruc"].fillna("").str.startswith("10")], [], [])
        base["ruc_propio"] = propio["ruc"]
        base["ruc_propio_estado"] = propio["estado"]
        base["ruc_propio_condicion"] = propio["condicion"]
    return base.reset_index(drop=True)


# ---------------------------------------------------------------- teléfonos
def _leer_fuente_telefono(texto: Optional[str]) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """'CLARO NOVIEMBRE 2026' → ('CLARO', 'C', '202611'); 'SUNAT 201909' → ('SUNAT', 'S', '201909')."""
    if not _str(texto):
        return None, None, None
    t = _norm(texto)
    periodo = None
    m6 = re.search(r"\b((?:19|20)\d{2})(0[1-9]|1[0-2])\b", t)
    anio = re.search(r"\b(19|20)\d{2}\b", t)
    mes = next((num for nombre, num in MESES.items() if re.search(rf"\b{nombre}\b", t)), None)
    if mes and anio:
        periodo = anio.group(0) + mes
    elif m6:
        periodo = m6.group(1) + m6.group(2)
    fuente = re.sub(r"\b(" + "|".join(MESES) + r")\b|\b\d{4,6}\b", " ", t)
    fuente = re.sub(r"\s+", " ", fuente).strip() or None
    letra = next((l for clave, l in LETRA_FUENTE if clave in t), None) or (t[:1] if t else None)
    return fuente, letra, periodo


def _es_escalera(tel: str, largo: int = 5) -> bool:
    paso_sube = paso_baja = 1
    for a, b in zip(tel, tel[1:]):
        paso_sube = paso_sube + 1 if int(b) - int(a) == 1 else 1
        paso_baja = paso_baja + 1 if int(a) - int(b) == 1 else 1
        if paso_sube >= largo or paso_baja >= largo:
            return True
    return False


def candidatos_telefono(lectura: LecturaSearch, compartido_minimo: int = 3) -> pd.DataFrame:
    """Un registro por DNI + teléfono (últimos 9 dígitos) con su dato más reciente y el motivo si no sirve.

    Regla de VW_FONOS_VALIDOS: largo ≥ 9 → últimos 9 dígitos; más reciente por período y, si empatan, letra menor;
    válido si empieza con 9, solo dígitos y no es relleno (999999999, 900000000; se agrega 000000000).
    Ficticio (nuevo, aprobado 04/12): escalera de 5+ dígitos o un dígito repetido 6+ veces, y además el mismo
    número aparece en `compartido_minimo` o más DNI del lote (987654321 venía en 30 DNI).
    """
    t = lectura.tabla("telefono")
    if t.empty:
        return pd.DataFrame(columns=["dni", "telefono", "letra", "periodo", "fuente", "fuente_texto", "motivo"])
    t = t[t["dni"].notna() & t["telefono"].notna()].copy()
    t["largo"] = t["telefono"].str.len()
    t["telefono9"] = t["telefono"].str[-9:]
    t["_sin_periodo"] = t["periodo"].isna()
    t = t.sort_values(["dni", "telefono9", "_sin_periodo", "periodo", "letra", "orden"],
                      ascending=[True, True, True, False, True, True])
    mejor = t.drop_duplicates(["dni", "telefono9"]).copy()

    compartido = mejor.groupby("telefono9")["dni"].nunique()
    mejor["dni_que_comparten"] = mejor["telefono9"].map(compartido).astype(int)

    def motivo(fila) -> Optional[str]:
        tel = fila["telefono9"]
        if fila["largo"] < 9:
            return "MENOS_DE_9_DIGITOS"
        if not tel.startswith("9"):
            return "NO_ES_CELULAR"
        if tel in TELEFONOS_RELLENO:
            return "RELLENO"
        patron = _es_escalera(tel) or re.search(r"(\d)\1{5}", tel) is not None
        if patron and fila["dni_que_comparten"] >= compartido_minimo:
            return "FICTICIO"
        if fila["_sin_periodo"]:
            return "SIN_FECHA_DEL_DATO"
        return None

    mejor["motivo"] = mejor.apply(motivo, axis=1)
    mejor = mejor.rename(columns={"telefono": "telefono_completo", "telefono9": "telefono"})
    return mejor[["dni", "telefono", "telefono_completo", "letra", "periodo", "fuente", "fuente_texto",
                  "tipo", "plan", "dni_que_comparten", "motivo"]].reset_index(drop=True)


OPCIONES_DESCARGA = ("TODO", "RECIENTES", "ANTIGUOS")
COLUMNAS_CARGA = ["IDCLIENTE", "TELEFONO", "ORIGEN", "TIPOCONTACTO", "PRIORIDAD"]


@dataclass
class ExportTelefonos:
    filas: pd.DataFrame        # formato de carga
    descartes: pd.DataFrame    # dni, telefono, origen, motivo
    resumen: Dict[str, int]


def exportar_telefonos(candidatos: pd.DataFrame, opcion: str = "RECIENTES", meses: int = 36,
                       periodo_referencia: Optional[str] = None,
                       ya_cargados: Optional[Iterable[Tuple[str, str]]] = None,
                       excluir_ficticios: bool = True) -> ExportTelefonos:
    """Teléfonos de Search en el formato de carga.

    opcion: TODO · RECIENTES (dato de los últimos `meses`, contando el mes de referencia) · ANTIGUOS (dato más viejo).
    Cada DNI + teléfono va a una sola opción según su dato más reciente: un número que también salió en un mes
    reciente no aparece en ANTIGUOS. Con meses=36 y referencia 202612, RECIENTES = desde 202401 (lo que hoy
    hace la vista con 2024-2026).
    ya_cargados: pares (DNI, teléfono) que ya trae la asignación o BI; no se repiten (orden de carga de Hardy).
    """
    opcion = (opcion or "").upper()
    if opcion not in OPCIONES_DESCARGA:
        raise ValueError(f"Opción de descarga no válida: {opcion}. Use {', '.join(OPCIONES_DESCARGA)}.")
    if meses not in (24, 36) and opcion != "TODO":
        raise ValueError("La ventana es de 24 o 36 meses.")
    if periodo_referencia is None:
        periodo_referencia = pd.Timestamp.today().strftime("%Y%m")
    ref = _periodo_a_indice(periodo_referencia)
    if ref is None:
        raise ValueError("El período de referencia debe ser AAAAMM.")
    desde = _indice_a_periodo(ref - (meses - 1))

    c = candidatos.copy()
    c["ORIGEN"] = c["letra"].fillna("") + " " + c["periodo"].fillna("")
    c["motivo_descarte"] = c["motivo"]
    if not excluir_ficticios:
        c.loc[c["motivo_descarte"] == "FICTICIO", "motivo_descarte"] = None

    reciente = c["periodo"].fillna("") >= desde
    if opcion == "RECIENTES":
        c.loc[c["motivo_descarte"].isna() & ~reciente, "motivo_descarte"] = "FUERA_DE_LA_VENTANA"
    elif opcion == "ANTIGUOS":
        c.loc[c["motivo_descarte"].isna() & reciente, "motivo_descarte"] = "FUERA_DE_LA_VENTANA"

    cargados: Set[Tuple[str, str]] = {(_documento(d), str(t)[-9:]) for d, t in (ya_cargados or [])}
    if cargados:
        ya = [(d, t) in cargados for d, t in zip(c["dni"], c["telefono"])]
        c.loc[c["motivo_descarte"].isna() & pd.Series(ya, index=c.index), "motivo_descarte"] = "YA_CARGADO"

    ok = c[c["motivo_descarte"].isna()]
    filas = pd.DataFrame({"IDCLIENTE": ok["dni"].values, "TELEFONO": ok["telefono"].astype("int64").values,
                          "ORIGEN": ok["ORIGEN"].values, "TIPOCONTACTO": "SEARCH", "PRIORIDAD": "P"})
    descartes = c[c["motivo_descarte"].notna() & (c["motivo_descarte"] != "FUERA_DE_LA_VENTANA")][
        ["dni", "telefono_completo", "ORIGEN", "fuente_texto", "dni_que_comparten", "motivo_descarte"]]
    resumen = {"candidatos": int(len(c)), "exportados": int(len(filas)),
               "dni_con_telefono": int(filas["IDCLIENTE"].nunique()), "desde": desde, **{
                   f"descarte_{k.lower()}": int(v) for k, v in c["motivo_descarte"].value_counts().items()}}
    return ExportTelefonos(filas=filas.reset_index(drop=True), descartes=descartes.reset_index(drop=True),
                           resumen=resumen)


def partir_archivo(df: pd.DataFrame, max_filas: int = 20000, columna: str = "IDCLIENTE") -> List[pd.DataFrame]:
    """Parte un archivo en varios de hasta `max_filas`, sin separar las filas de un mismo DNI."""
    if max_filas <= 0:
        raise ValueError("max_filas debe ser mayor que cero.")
    if len(df) <= max_filas:
        return [df.reset_index(drop=True)]
    partes: List[pd.DataFrame] = []
    actual: List[pd.DataFrame] = []
    filas = 0
    for _, grupo in df.groupby(columna, sort=False):
        if filas and filas + len(grupo) > max_filas:
            partes.append(pd.concat(actual, ignore_index=True))
            actual, filas = [], 0
        actual.append(grupo)
        filas += len(grupo)
    if actual:
        partes.append(pd.concat(actual, ignore_index=True))
    return partes


LIMITE_DNI_SEARCH = 20000   # Search acepta hasta 20 mil DNI por búsqueda (Hardy, 04/12/2026)


def dni_por_buscar(dni_asignacion: Iterable[Any], ultima_busqueda: Optional[Dict[str, str]] = None,
                   meses_vigencia: Optional[int] = None, periodo_referencia: Optional[str] = None,
                   max_por_archivo: int = LIMITE_DNI_SEARCH) -> List[pd.DataFrame]:
    """DNI de una asignación nueva que hay que llevar a Search, en archivos de hasta `max_por_archivo` (20 mil).
    Para entregar a Search, cada parte se convierte con `dni_a_txt`.

    ultima_busqueda: DNI → AAAAMM de su búsqueda vigente en el CRM.
    Sin `meses_vigencia` solo salen los DNI nunca buscados. Con `meses_vigencia` = N también los buscados
    hace N meses o más (la decisión de N es de Hardy).
    """
    ultima_busqueda = ultima_busqueda or {}
    ref = _periodo_a_indice(periodo_referencia or pd.Timestamp.today().strftime("%Y%m"))
    filas = []
    vistos: Set[str] = set()
    for valor in dni_asignacion:
        dni = _documento(valor)
        if not dni or dni in vistos:
            continue
        vistos.add(dni)
        previa = _periodo_a_indice(ultima_busqueda.get(dni))
        if previa is None:
            filas.append((dni, "SIN_BUSQUEDA", None))
        elif meses_vigencia is not None and ref is not None and ref - previa >= meses_vigencia:
            filas.append((dni, "BUSQUEDA_ANTIGUA", ultima_busqueda.get(dni)))
    df = pd.DataFrame(filas, columns=["DOCUMENTO", "MOTIVO", "ULTIMA_BUSQUEDA"])
    if df.empty:
        return []
    return [df.iloc[i:i + max_por_archivo].reset_index(drop=True) for i in range(0, len(df), max_por_archivo)]


def dni_a_txt(parte: pd.DataFrame) -> bytes:
    """Archivo de entrada de Search: .txt sin cabecera, un DNI por línea (fin de línea de Windows)."""
    return "".join(f"{d}\r\n" for d in parte["DOCUMENTO"]).encode("ascii")


def leer_formato_carga(contenido: bytes, archivo: str = "fonos.xlsx") -> pd.DataFrame:
    """Lee un archivo con el formato de carga (IDCLIENTE, TELEFONO, ORIGEN, TIPOCONTACTO, PRIORIDAD), p. ej. el de BI."""
    if archivo.lower().endswith(".csv"):
        df = pd.read_csv(BytesIO(contenido), dtype=str, encoding="utf-8-sig", sep=None, engine="python")
    else:
        df = pd.read_excel(BytesIO(contenido), dtype=str)
    reales = {_norm(c): c for c in df.columns}
    faltan = [c for c in COLUMNAS_CARGA if _norm(c) not in reales]
    if faltan:
        raise SearchInvalido(f"Al archivo le faltan columnas: {', '.join(faltan)}.")
    out = pd.DataFrame({c: df[reales[_norm(c)]].map(_texto) for c in COLUMNAS_CARGA})
    out["IDCLIENTE"] = out["IDCLIENTE"].map(_documento)
    return out


def combinar_carga(primero: pd.DataFrame, despues: pd.DataFrame) -> pd.DataFrame:
    """Une dos archivos de carga respetando el orden: lo de `despues` que ya está en `primero` no se repite."""
    a = primero[COLUMNAS_CARGA].copy()
    b = despues[COLUMNAS_CARGA].copy()
    clave_a = set(zip(a["IDCLIENTE"].astype(str), a["TELEFONO"].astype(str)))
    nuevos = [(d, t) not in clave_a for d, t in zip(b["IDCLIENTE"].astype(str), b["TELEFONO"].astype(str))]
    return pd.concat([a, b[nuevos]], ignore_index=True)


def a_excel(hojas: Dict[str, pd.DataFrame]) -> bytes:
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for nombre, df in hojas.items():
            df.to_excel(w, sheet_name=nombre[:31], index=False)
    return buf.getvalue()
