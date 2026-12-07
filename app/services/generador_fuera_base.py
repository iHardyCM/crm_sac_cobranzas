"""Clientes activos que no llegan al generador; consulta de solo lectura."""
from __future__ import annotations

import io
from datetime import date
from typing import List, Tuple

import pandas as pd
from openpyxl import Workbook
from sqlalchemy import text

from app.core.db_siscob import engine_siscob
from app.services import generador_bases_service as generador


CAMPOS_OPCIONALES = (
    "RANGO_CAPITAL", "CUENTAS", "DEPARTAMENTO", "MEJOR_CONTACTO",
    "FECHA_ULTIMO_CEF", "ESTADO_PDP", "SITUACION_LABORAL",
)
MOTIVOS = {
    1: ("Sin celular en SISCOB", "Buscar en Search"),
    2: ("Todos sus celulares en lista negra", "Buscar en Search / revisar lista negra"),
    3: ("Sin score", "Actualizar la cartera en el generador"),
    4: ("Todos sus celulares descartados", "Buscar en Search"),
    5: ("Zona restringida", "No gestionar (zona restringida)"),
}
COLUMNAS = [
    "DNI", "IdCliente", "Nombre", "Motivo", "Accion sugerida", "Condicion SISCOB",
    "Celulares", "Celulares en lista negra", "Celulares descartados", "Capital", "Fecha corte datos",
]


def clasificar(en_universo: bool, marcables: int, con_score: bool,
               no_descartados: int, zona: bool) -> int:
    """Espejo comprobable del orden del CASE SQL validado en el diagnóstico."""
    if not en_universo:
        return 1
    if marcables == 0:
        return 2
    if not con_score:
        return 3
    if no_descartados == 0:
        return 4
    if zona:
        return 5
    return 0


def _preparar(conn, carteras: List[int]) -> None:
    """Reduce el universo una vez; índices locales para los cruces por cartera y DNI."""
    en = generador._en(carteras)
    conn.execute(text(f"""
        SET NOCOUNT ON;
        SELECT IdCartera, DNI, IdCliente, Nombre, Estado INTO #act
        FROM (
            SELECT cl.IdCartera, LTRIM(RTRIM(cl.Dni)) COLLATE DATABASE_DEFAULT AS DNI,
                   cl.IdCliente, cl.NOMBRECLIENTE AS Nombre, cl.Estado,
                   ROW_NUMBER() OVER (PARTITION BY cl.IdCartera, LTRIM(RTRIM(cl.Dni))
                                      ORDER BY cl.IdCliente DESC) AS rn
            FROM SISCOB.dbo.CLIENTE AS cl WITH (NOLOCK)
            WHERE UPPER(LTRIM(RTRIM(ISNULL(cl.Estado, '')))) IN ('A', 'N')
              AND cl.IdCartera IN ({en})
        ) AS x WHERE rn = 1;
        CREATE CLUSTERED INDEX IX_act ON #act (IdCartera, DNI);

        SELECT u.IdCartera, u.DNI, COUNT(*) AS Celulares,
               SUM(CASE WHEN u.ExcluidoListaNegra = 0 THEN 1 ELSE 0 END) AS Marcables,
               SUM(CASE WHEN u.ExcluidoListaNegra = 1 THEN 1 ELSE 0 END) AS ListaNegra
        INTO #uni FROM score.TelefonoUniverso AS u
        INNER JOIN #act AS a ON a.IdCartera = u.IdCartera AND a.DNI = u.DNI
        GROUP BY u.IdCartera, u.DNI;
        CREATE CLUSTERED INDEX IX_uni ON #uni (IdCartera, DNI);

        SELECT IdCartera, MAX(FechaCorte) AS FechaCorte INTO #ult
        FROM score.TelefonoScore WHERE IdCartera IN ({en}) GROUP BY IdCartera;
        CREATE UNIQUE CLUSTERED INDEX IX_ult ON #ult (IdCartera);

        SELECT s.IdCartera, s.DNI, COUNT(*) AS ConScore,
               SUM(CASE WHEN s.Descartado = 0 THEN 1 ELSE 0 END) AS NoDescartados,
               SUM(CASE WHEN s.Descartado = 1 THEN 1 ELSE 0 END) AS Descartados
        INTO #sco FROM score.TelefonoScore AS s
        INNER JOIN #ult AS ult ON ult.IdCartera = s.IdCartera AND ult.FechaCorte = s.FechaCorte
        INNER JOIN #act AS a ON a.IdCartera = s.IdCartera AND a.DNI = s.DNI
        GROUP BY s.IdCartera, s.DNI;
        CREATE CLUSTERED INDEX IX_sco ON #sco (IdCartera, DNI);

        SELECT DISTINCT z.IdCartera, z.DNI INTO #zona
        FROM score.vw_ClienteZonaRestringida AS z
        INNER JOIN #act AS a ON a.IdCartera = z.IdCartera AND a.DNI = z.DNI;
        CREATE UNIQUE CLUSTERED INDEX IX_zona ON #zona (IdCartera, DNI);

        SELECT a.IdCartera, a.DNI, a.IdCliente, a.Nombre, a.Estado,
               ISNULL(u.Celulares, 0) AS Celulares, ISNULL(u.ListaNegra, 0) AS ListaNegra,
               ISNULL(s.Descartados, 0) AS Descartados,
               CASE WHEN u.DNI IS NULL THEN 1 WHEN u.Marcables = 0 THEN 2
                    WHEN s.DNI IS NULL THEN 3 WHEN s.NoDescartados = 0 THEN 4
                    WHEN z.DNI IS NOT NULL THEN 5 ELSE 0 END AS MotivoCodigo
        INTO #clasif FROM #act AS a
        LEFT JOIN #uni AS u ON u.IdCartera = a.IdCartera AND u.DNI = a.DNI
        LEFT JOIN #sco AS s ON s.IdCartera = a.IdCartera AND s.DNI = a.DNI
        LEFT JOIN #zona AS z ON z.IdCartera = a.IdCartera AND z.DNI = a.DNI;
        CREATE CLUSTERED INDEX IX_clasif ON #clasif (IdCartera, DNI);

        -- En una cartera combinada, el mismo DNI queda dentro si entra por cualquier miembro.
        SELECT IdCartera, DNI, IdCliente, Nombre, Estado, Celulares, ListaNegra,
               Descartados, MotivoCodigo INTO #fuera
        FROM (
            SELECT c.*, ROW_NUMBER() OVER (PARTITION BY c.DNI
                      ORDER BY c.MotivoCodigo, c.IdCartera) AS rn,
                   MIN(c.MotivoCodigo) OVER (PARTITION BY c.DNI) AS primer_motivo
            FROM #clasif AS c
        ) AS x
        WHERE rn = 1 AND primer_motivo <> 0;
        CREATE UNIQUE CLUSTERED INDEX IX_fuera ON #fuera (DNI);
    """))


def _campos_disponibles(conn, carteras: List[int]) -> List[str]:
    catalogo = generador._leer_catalogo(conn, carteras)
    return [c for c in CAMPOS_OPCIONALES if c in catalogo and catalogo[c].disponible]


def _leer(conn, campos: List[str]) -> pd.DataFrame:
    datos = [c for c in campos if c in ("DEPARTAMENTO", "MEJOR_CONTACTO", "SITUACION_LABORAL")]
    if datos:
        codigos = ", ".join(f"'{c}'" for c in datos)  # lista fija del módulo
        conn.execute(text(f"""
            SELECT d.IdCartera, d.DNI, d.Campo, MAX(d.Valor) AS Valor
            INTO #dato FROM score.vw_DatoCliente AS d
            INNER JOIN #fuera AS c ON c.IdCartera = d.IdCartera AND c.DNI = d.DNI
            WHERE d.Campo IN ({codigos})
            GROUP BY d.IdCartera, d.DNI, d.Campo;
            CREATE CLUSTERED INDEX IX_dato ON #dato (IdCartera, DNI, Campo);
        """))
        # Un campo puede tener varias cuentas; MAX deja un valor representativo por cliente.
        join = "LEFT JOIN #dato AS d ON d.IdCartera = c.IdCartera AND d.DNI = c.DNI"
    else:
        join = ""
    # Los campos TRABAJO están en las tablas indicadas por score.Campo.ColumnaOrigen,
    # no en vw_DatoCliente (que reúne los campos DATO).
    fuentes = {
        "RANGO_CAPITAL": "b.RangoCapital", "CUENTAS": "b.Cuentas",
        "FECHA_ULTIMO_CEF": "b.FechaUltimoCef", "ESTADO_PDP": "g.EstadoPdp",
    }
    extras = []
    for campo in campos:
        origen = f"MAX(CASE WHEN d.Campo = '{campo}' THEN d.Valor END)" if campo in datos else fuentes[campo]
        extras.append(f"{origen} AS [{campo}]")
    extra_sql = ",\n" + ",\n".join(extras) if extras else ""
    group = ("GROUP BY c.IdCartera, c.DNI, c.IdCliente, c.Nombre, c.Estado, c.Celulares, "
             "c.ListaNegra, c.Descartados, c.MotivoCodigo, b.Capital, b.FechaCorteFuente, "
             "b.RangoCapital, b.Cuentas, b.FechaUltimoCef, g.EstadoPdp") if datos else ""
    gestion_join = ("LEFT JOIN score.GestionCliente AS g ON g.IdCartera = c.IdCartera AND g.DNI = c.DNI"
                    if "ESTADO_PDP" in campos else "")
    # Si hay datos agregados, g.EstadoPdp debe estar en GROUP BY; sin datos, no se agrupa.
    if datos and not gestion_join:
        group = group.replace(", g.EstadoPdp", "")
    filas = conn.execute(text(f"""
        SELECT c.IdCartera, c.DNI, c.IdCliente, c.Nombre, c.Estado,
               c.Celulares, c.ListaNegra, c.Descartados, c.MotivoCodigo,
               b.Capital, b.FechaCorteFuente{extra_sql}
        FROM #fuera AS c
        LEFT JOIN score.BaseTrabajoCliente AS b ON b.IdCartera = c.IdCartera AND b.DNI = c.DNI
        {gestion_join}
        {join}
        {group}
        ORDER BY c.IdCartera, c.DNI
    """)).mappings().all()
    salida = []
    for f in filas:
        motivo, accion = MOTIVOS[int(f["MotivoCodigo"])]
        fila = {
            "DNI": str(f["DNI"] or ""), "IdCliente": f["IdCliente"], "Nombre": f["Nombre"],
            "Motivo": motivo, "Accion sugerida": accion, "Condicion SISCOB": f["Estado"],
            "Celulares": int(f["Celulares"]), "Celulares en lista negra": int(f["ListaNegra"]),
            "Celulares descartados": int(f["Descartados"]), "Capital": f["Capital"],
            "Fecha corte datos": f["FechaCorteFuente"],
        }
        for campo in campos:
            fila[campo] = f[campo]
        salida.append(fila)
    return pd.DataFrame(salida, columns=COLUMNAS + campos)


def datos(idcartera: int) -> Tuple[pd.DataFrame, int, List[int]]:
    """Lectura única para las tres salidas, con total activo del mismo universo."""
    with engine_siscob.connect() as conn:
        carteras = generador.carteras_de(conn, idcartera)
        _preparar(conn, carteras)
        total = int(conn.execute(text("SELECT COUNT(DISTINCT DNI) FROM #act")).scalar() or 0)
        campos = _campos_disponibles(conn, carteras)
        return _leer(conn, campos), total, carteras


def clientes_fuera(idcartera: int) -> pd.DataFrame:
    return datos(idcartera)[0]


def resumen(df: pd.DataFrame, total_activos: int) -> pd.DataFrame:
    conteos = df["Motivo"].value_counts() if "Motivo" in df else {}
    filas = [{"Motivo": motivo, "Clientes": int(conteos.get(motivo, 0)),
              "Porcentaje": round(100 * int(conteos.get(motivo, 0)) / total_activos, 1) if total_activos else 0.0}
             for motivo, _ in MOTIVOS.values()]
    en_generador = max(0, total_activos - len(df))
    filas.append({"Motivo": "En el generador", "Clientes": en_generador,
                  "Porcentaje": round(100 * en_generador / total_activos, 1) if total_activos else 0.0})
    return pd.DataFrame(filas)


def _dni_search(df: pd.DataFrame) -> List[str]:
    motivos = {MOTIVOS[n][0] for n in (1, 2, 4)}
    return sorted({dni for dni in df.loc[df["Motivo"].isin(motivos), "DNI"].tolist() if dni})


def dni_para_search(idcartera: int) -> List[str]:
    return _dni_search(clientes_fuera(idcartera))


def _excel_datos(df: pd.DataFrame, total: int, idcartera: int) -> Tuple[str, bytes]:
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Resumen"
    hoja.append(["Motivo", "Clientes", "% activos"])
    for f in resumen(df, total).itertuples(index=False, name=None):
        hoja.append(f)
    hoja = libro.create_sheet("Clientes")
    hoja.append(list(df.columns))
    for fila in df.itertuples(index=False, name=None):
        hoja.append([v.to_pydatetime() if hasattr(v, "to_pydatetime") else v for v in fila])
        hoja.cell(hoja.max_row, 1).number_format = "@"
    salida = io.BytesIO()
    libro.save(salida)
    return f"Fuera_base_{int(idcartera)}_{date.today():%Y%m%d}.xlsx", salida.getvalue()


def excel(idcartera: int) -> Tuple[str, bytes]:
    df, total, _ = datos(idcartera)
    return _excel_datos(df, total, idcartera)
