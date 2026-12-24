"""Correos de cobranza · gestión desde la pantalla (fase 1c, 14/12/2026).

Pedido de Hardy: acercarse al generador de bases, con lo mínimo de pasos.
  - Buscar un correo o un documento y ver de un vistazo sus devoluciones de Teleprom, de qué fuentes viene,
    si tiene corrección y si está en lista negra.
  - Corregir correos (casi siempre mal tipeados): uno a uno, varios desde la lista de inválidos de la base,
    o por archivo (columna A el original, B el corregido). Vale para todos los bancos.
  - Lista negra sin archivo, para los uno o dos casos que reportan: general, por banco o por cartera. Se levanta.
"""
from __future__ import annotations

import io
from typing import Any, Dict, List, Optional

import pandas as pd
from sqlalchemy import text

from app.services.correos_service import (CorreosInvalido, PATRON_EMAIL, clave, documento_texto, email_norm,
                                          leer_hojas, verificar_fase1c)

ALCANCES = ("TODOS", "BANCO", "CARTERA")


def _fechas(filas) -> List[Dict[str, Any]]:
    return [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(f).items()} for f in filas]


# ---------------------------------------------------------------- buscador
def buscar(conn, texto: str) -> Dict[str, Any]:
    verificar_fase1c(conn)
    texto = (texto or "").strip()
    if len(texto) < 3:
        raise CorreosInvalido("Escribe un correo o un documento.")
    if "@" in texto:
        emails = [email_norm(texto)]
        tipo, k = "CORREO", None
    else:
        k = clave(texto)
        tipo = "DOCUMENTO"
        emails = [str(e) for (e,) in conn.execute(text("""
            SELECT DISTINCT c.Email FROM correo.CorreoArchivo AS c
            INNER JOIN correo.Carga AS g ON g.IdCarga = c.IdCarga AND g.Estado = 'VIGENTE'
            WHERE c.Clave = :k"""), {"k": k}).fetchall()]
    # Correcciones: el correo buscado como original o como corregido
    correcciones = {}
    if emails:
        for o, c, u, f, t in conn.execute(text("""
                SELECT EmailOriginal, EmailCorregido, Usuario, Fecha, Tipo FROM correo.Correccion
                WHERE Activo = 1 AND (EmailOriginal IN :e OR EmailCorregido IN :e)""").bindparams(
                    _expandir("e")), {"e": emails}).fetchall():
            info = {"original": str(o), "corregido": str(c) if c else None, "tipo": t, "usuario": u,
                    "fecha": f.isoformat() if hasattr(f, "isoformat") else f}
            correcciones.setdefault(str(o), info)
            if c:
                correcciones.setdefault(str(c), info)
    correos = []
    for e in emails:
        devol = _fechas(conn.execute(text("""
            SELECT d.Categoria, d.Causa, ISNULL(en.Codigo, 'SIN BANCO') AS Banco, COUNT(*) AS Veces,
                   MAX(d.FechaHora) AS Ultima
            FROM correo.Devolucion AS d
            INNER JOIN correo.Carga AS k ON k.IdCarga = d.IdCarga AND k.Estado = 'VIGENTE'
            LEFT JOIN ControlCobranza.bl.Entidad AS en ON en.IdEntidad = ISNULL(d.IdEntidad, k.IdEntidad)
            WHERE d.Email = :e
            GROUP BY d.Categoria, d.Causa, ISNULL(en.Codigo, 'SIN BANCO')
            ORDER BY MAX(d.FechaHora) DESC"""), {"e": e}).mappings().all())
        fuentes = _fechas(conn.execute(text("""
            SELECT ISNULL(g.Fuente, 'ARCHIVO') AS Fuente, COUNT(DISTINCT c.Clave) AS Documentos,
                   MIN(c.Documento) AS UnDocumento
            FROM correo.CorreoArchivo AS c
            INNER JOIN correo.Carga AS g ON g.IdCarga = c.IdCarga AND g.Estado = 'VIGENTE'
            WHERE c.Email = :e GROUP BY ISNULL(g.Fuente, 'ARCHIVO')"""), {"e": e}).mappings().all())
        correos.append({"email": e, "devoluciones": devol, "fuentes": fuentes, "correccion": correcciones.get(e),
                        "sintaxis_ok": bool(PATRON_EMAIL.match(e))})
    lista = listar_lista_negra(conn, email=emails[0] if tipo == "CORREO" else None, clave_doc=k,
                               emails=emails if tipo == "DOCUMENTO" else None)
    return {"tipo": tipo, "texto": texto, "clave": k, "correos": correos, "lista_negra": lista}


def _expandir(nombre: str):
    from sqlalchemy import bindparam
    return bindparam(nombre, expanding=True)


# ---------------------------------------------------------------- correcciones
ACCIONES = ("CORREGIR", "VALIDO", "DESCARTAR")


def guardar_correcciones(conn, pares: List[Dict[str, Any]], usuario: str, origen: str = "MANUAL") -> Dict[str, Any]:
    """pares: [{original, accion?, corregido?}]. accion: CORREGIR (por defecto, con el corregido), VALIDO (el correo
    está bien: se ignoran sus devoluciones «inválido» hasta hoy) o DESCARTAR (no se puede corregir: no se usa ni vuelve
    a la lista de inválidos). Guarda o reemplaza cada una y devuelve las que no se guardaron."""
    verificar_fase1c(conn)
    filas, errores = {}, []
    for p in pares:
        o, c = email_norm(p.get("original")), email_norm(p.get("corregido"))
        accion = str(p.get("accion") or "CORREGIR").strip().upper()
        if not o:
            continue
        if accion not in ACCIONES:
            errores.append({"original": o, "corregido": c, "motivo": "Acción no reconocida"})
            continue
        if accion == "CORREGIR":
            if not c:
                continue
            if o == c:
                errores.append({"original": o, "corregido": c, "motivo": "Es el mismo correo: usa «Está bien, usarlo»"})
                continue
            if not PATRON_EMAIL.match(c):
                errores.append({"original": o, "corregido": c, "motivo": "El corregido no es un correo válido"})
                continue
        elif accion == "VALIDO" and not PATRON_EMAIL.match(o):
            errores.append({"original": o, "corregido": "", "motivo": "No se puede usar: tiene la sintaxis mal; corrígelo"})
            continue
        filas[o[:320]] = {"o": o[:320], "c": c[:320] if accion == "CORREGIR" else None, "t": accion, "g": origen[:10],
                          "u": str(usuario)[:20]}
    _escribir_correcciones(conn, list(filas.values()))
    return {"guardadas": len(filas), "errores": errores}


LOTE_CORRECCIONES = 300     # 3 parámetros por fila: lejos del límite de 2.100 de SQL Server


def _escribir_correcciones(conn, filas: List[Dict[str, Any]]) -> None:
    """Pocas: una por una. Muchas (acciones masivas, archivos): por lotes en una sola sentencia."""
    accion_sql = """
            WHEN MATCHED THEN UPDATE SET EmailCorregido = s.c, Tipo = s.t, Origen = :g, Usuario = :u, Fecha = SYSDATETIME(), Activo = 1
            WHEN NOT MATCHED THEN INSERT (EmailOriginal, EmailCorregido, Tipo, Origen, Usuario) VALUES (s.o, s.c, s.t, :g, :u);"""
    valor = "(CAST(:o{0} AS NVARCHAR(320)), CAST(:c{0} AS NVARCHAR(320)), CAST(:t{0} AS VARCHAR(10)))"
    if len(filas) <= 20:
        for f in filas:
            conn.execute(text("MERGE correo.Correccion AS t USING (VALUES " + valor.format("")
                              + ") AS s (o, c, t) ON t.EmailOriginal = s.o" + accion_sql), f)
        return
    for i in range(0, len(filas), LOTE_CORRECCIONES):
        lote = filas[i:i + LOTE_CORRECCIONES]
        params = {"g": lote[0]["g"], "u": lote[0]["u"]}
        for n, f in enumerate(lote):
            params.update({f"o{n}": f["o"], f"c{n}": f["c"], f"t{n}": f["t"]})
        conn.execute(text("MERGE correo.Correccion AS t USING (VALUES " + ", ".join(valor.format(n) for n in range(len(lote)))
                          + ") AS s (o, c, t) ON t.EmailOriginal = s.o" + accion_sql), params)


ACCIONES_MASIVAS = ("DESCARTAR", "SUGERENCIAS", "SUGERENCIAS_Y_DESCARTAR")


def pares_masivos(invalidos: List[List[str]], accion: str, marcados: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """invalidos: [[correo, sugerencia]] de la última base armada (todos, no solo los que se ven en pantalla).
    marcados: lo que el usuario ya decidió fila por fila; manda sobre la acción masiva."""
    accion = str(accion or "").strip().upper()
    if accion not in ACCIONES_MASIVAS:
        raise CorreosInvalido("Acción masiva no reconocida.")
    decididos = {email_norm(m.get("original")) for m in marcados}
    pares = list(marcados)
    for original, sugerido in invalidos:
        if email_norm(original) in decididos:
            continue
        if sugerido and accion != "DESCARTAR":
            pares.append({"original": original, "accion": "CORREGIR", "corregido": sugerido})
        elif accion != "SUGERENCIAS":
            pares.append({"original": original, "accion": "DESCARTAR"})
    return pares


def deshacer_masivo(conn, originales: List[str]) -> int:
    """Quita las marcas de una acción masiva (solo las que siguen siendo de origen MASIVO)."""
    total = 0
    for i in range(0, len(originales), 1000):
        r = conn.execute(text("UPDATE correo.Correccion SET Activo = 0 WHERE Activo = 1 AND Origen = 'MASIVO' "
                              "AND EmailOriginal IN :l").bindparams(_expandir("l")), {"l": originales[i:i + 1000]})
        total += int(r.rowcount or 0)
    return total


def anular_correccion(conn, original: str) -> bool:
    r = conn.execute(text("UPDATE correo.Correccion SET Activo = 0 WHERE EmailOriginal = :o AND Activo = 1"),
                     {"o": email_norm(original)})
    return bool(r.rowcount)


def leer_archivo_correcciones(contenido: bytes, archivo: str) -> Dict[str, Any]:
    """Primera hoja (o el CSV): columna A el correo original, columna B el corregido. La cabecera es opcional."""
    hojas = leer_hojas(contenido, archivo)
    df = next(iter(hojas.values()))
    filas = [list(df.columns)] + df.astype(object).where(pd.notna(df), None).values.tolist()
    pares, total = [], 0
    for fila in filas:
        if len(fila) < 2:
            continue
        o, c = email_norm(fila[0]), email_norm(fila[1])
        if "@" not in o or "@" not in c:        # cabecera o fila vacía
            continue
        total += 1
        pares.append({"original": o, "corregido": c})
    if not pares:
        raise CorreosInvalido("No encontré pares de correos: columna A el original y columna B el corregido.")
    pares = list({p["original"]: p for p in pares}.values())
    malos = [p for p in pares if not PATRON_EMAIL.match(p["corregido"]) or p["original"] == p["corregido"]]
    return {"pares": pares, "resumen": {"filas_archivo": total, "pares": len(pares), "con_error": len(malos),
                                        "ejemplos_error": malos[:10]}}


# ---------------------------------------------------------------- lista negra sin archivo
def agregar_lista_negra(conn, documento: Optional[str], email: Optional[str], alcance: str,
                        id_entidad: Optional[int], idcartera: Optional[int], motivo: Optional[str],
                        usuario: str) -> int:
    verificar_fase1c(conn)
    alcance = (alcance or "").strip().upper()
    if alcance not in ALCANCES:
        raise CorreosInvalido("Elige el alcance: todos los bancos, un banco o una cartera.")
    doc = documento_texto(documento) if documento else ""
    e = email_norm(email)
    if not doc and not e:
        raise CorreosInvalido("Escribe el documento, el correo o los dos.")
    if e and "@" not in e:
        raise CorreosInvalido("El correo no es válido.")
    if alcance == "BANCO" and not id_entidad:
        raise CorreosInvalido("Elige el banco.")
    if alcance == "CARTERA" and not idcartera:
        raise CorreosInvalido("Elige la cartera.")
    return int(conn.execute(text("""
        INSERT INTO correo.ListaNegra (IdCarga, Documento, Clave, Email, Alcance, IdEntidad, IdCartera, Motivo, Usuario)
        OUTPUT INSERTED.IdListaNegra
        VALUES (NULL, :d, :k, :e, :a, :en, :c, :m, :u)"""),
        {"d": doc[:30] or None, "k": clave(doc)[:30] if doc else None, "e": e[:320] or None, "a": alcance,
         "en": int(id_entidad) if alcance == "BANCO" else None, "c": int(idcartera) if alcance == "CARTERA" else None,
         "m": (motivo or "").strip()[:200] or None, "u": str(usuario)[:20]}).scalar())


def levantar_lista_negra(conn, id_lista: int, usuario: str) -> bool:
    r = conn.execute(text("""
        UPDATE correo.ListaNegra SET Activo = 0, UsuarioBaja = :u, FechaBaja = SYSDATETIME()
        WHERE IdListaNegra = :i AND Activo = 1"""), {"i": int(id_lista), "u": str(usuario)[:20]})
    return bool(r.rowcount)


def listar_lista_negra(conn, email: Optional[str] = None, clave_doc: Optional[str] = None,
                       emails: Optional[List[str]] = None, limite: int = 300) -> List[Dict[str, Any]]:
    """Entradas activas (manuales y de archivos vigentes) que tocan un correo o un documento (buscador)."""
    filtros, params = [], {"n": max(1, min(int(limite), 1000))}
    if email:
        filtros.append("l.Email = :e")
        params["e"] = email
    if clave_doc:
        filtros.append("l.Clave = :k")
        params["k"] = clave_doc
    if emails:
        filtros.append("l.Email IN :es")
        params["es"] = emails
    if not filtros:
        return []
    sql = text(SQL_LISTA + f" AND ({' OR '.join(filtros)}) ORDER BY ISNULL(l.FechaAlta, k.FechaCarga) DESC")
    if emails:
        sql = sql.bindparams(_expandir("es"))
    return _fechas(conn.execute(sql, params).mappings().all())


SQL_LISTA = """
    SELECT TOP (:n) l.IdListaNegra, l.Documento, l.Email, ISNULL(l.Alcance, 'BANCO') AS Alcance,
           ISNULL(en.Codigo, '') AS Banco, l.IdCartera, l.Motivo,
           CASE WHEN l.IdCarga IS NULL THEN 'MANUAL' ELSE CONCAT('ARCHIVO · carga ', l.IdCarga) END AS Origen,
           ISNULL(l.Usuario, k.Usuario) AS Usuario, ISNULL(l.FechaAlta, k.FechaCarga) AS Fecha
    FROM correo.ListaNegra AS l
    LEFT JOIN correo.Carga AS k ON k.IdCarga = l.IdCarga
    LEFT JOIN ControlCobranza.bl.Entidad AS en ON en.IdEntidad = ISNULL(l.IdEntidad, k.IdEntidad)
    WHERE l.Activo = 1 AND (l.IdCarga IS NULL OR k.Estado = 'VIGENTE')"""

POR_PAGINA = 25


def pagina_lista_negra(conn, q: Optional[str] = None, alcance: Optional[str] = None, origen: str = "MANUAL",
                       pagina: int = 1) -> Dict[str, Any]:
    """Tabla de la pantalla: por defecto solo las altas manuales, de 25 en 25, con filtro por documento o correo,
    alcance y origen (MANUAL · ARCHIVO · TODOS). Las listas por archivo pueden ser de miles: se cuentan aparte."""
    verificar_fase1c(conn)
    condiciones, params = [], {}
    q = (q or "").strip()
    if q:
        if "@" in q:
            condiciones.append("l.Email LIKE :q")
            params["q"] = f"%{email_norm(q)}%"
        else:
            condiciones.append("(l.Clave = :k OR l.Documento LIKE :q OR l.Email LIKE :q)")
            params.update(k=clave(q), q=f"%{q}%")
    if (alcance or "").upper() in ALCANCES:
        condiciones.append("ISNULL(l.Alcance, 'BANCO') = :a")
        params["a"] = alcance.upper()
    origen = (origen or "MANUAL").upper()
    if origen == "MANUAL":
        condiciones.append("l.IdCarga IS NULL")
    elif origen == "ARCHIVO":
        condiciones.append("l.IdCarga IS NOT NULL")
    extra = "".join(f" AND {c}" for c in condiciones)
    base = """FROM correo.ListaNegra AS l LEFT JOIN correo.Carga AS k ON k.IdCarga = l.IdCarga
              WHERE l.Activo = 1 AND (l.IdCarga IS NULL OR k.Estado = 'VIGENTE')"""
    total = int(conn.execute(text(f"SELECT COUNT(*) {base}{extra}"), params).scalar() or 0)
    conteo = conn.execute(text(f"""SELECT SUM(CASE WHEN l.IdCarga IS NULL THEN 1 ELSE 0 END),
                                          SUM(CASE WHEN l.IdCarga IS NULL THEN 0 ELSE 1 END) {base}""")).fetchall()
    manuales, por_archivo = (conteo[0] if conteo else (0, 0))
    pagina = max(1, int(pagina or 1))
    filas = _fechas(conn.execute(text(SQL_LISTA.replace("TOP (:n) ", "") + extra
                                      + " ORDER BY ISNULL(l.FechaAlta, k.FechaCarga) DESC, l.IdListaNegra DESC"
                                      + " OFFSET :o ROWS FETCH NEXT :n ROWS ONLY"),
                                 dict(params, o=(pagina - 1) * POR_PAGINA, n=POR_PAGINA)).mappings().all())
    return {"filas": filas, "total": total, "pagina": pagina, "por_pagina": POR_PAGINA,
            "manuales": int(manuales or 0), "por_archivo": int(por_archivo or 0)}
