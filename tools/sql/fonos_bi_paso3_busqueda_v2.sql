/* =====================================================================================
   PASO 3 · BÚSQUEDA DE TELÉFONOS DE BASES INTERNAS (V2) SOBRE LA ESTRUCTURA NUEVA · 05/12/2026 (rev. guardia de instancia)
   Va después de los pasos 1 y 2 (TB_FONOS_FUENTES, TB_FONOS_ATRIB, TB_FONOS_RESUMEN y SP_CARGA_FONOS).

   Qué hace:
     Bloque 0 · estado de la carga de fuentes (solo lectura).
     Bloque 1 · completar la carga de las fuentes pendientes (solo si el bloque 0 muestra PENDIENTE o ERROR).
     Bloque 2 · crea dbo.SP_BUSQUEDA_FONO_V2: misma entrada (base3.dbo.dni) y misma salida que
                master.dbo.SP_BUSQUEDA_FONO (IDCLIENTE, TELEFONO, ORIGEN, TIPOCONTACTO, PRIORIDAD), pero leyendo
                el resumen (1 fila por DNI + teléfono) en lugar de unir ~70 tablas en cada búsqueda.
     Bloque 3 · compara V1 contra V2 con los DNI que tengas hoy en base3.dbo.dni (solo lectura).

   Regla (la misma del SP actual):
     - teléfono de 9 dígitos que empieza con 9 (si viene más largo, los últimos 9), sin 999999999 ni 900000000;
     - solo registros con estado activo (estado NULL o en TB_FONOS_ESTADOS_INACTIVOS = no activo);
     - por DNI + teléfono, el registro activo más reciente: período DESC y letra de origen ASC.
   Diferencia esperada: V2 completa con ceros a la izquierda los DNI numéricos de menos de 8 dígitos (el paso 2
   ya los guarda así); la V1 comparaba el texto tal cual y podía no cruzarlos.

   Uso para una cartera (por ejemplo, vigente grupal):
     TRUNCATE TABLE base3.dbo.dni;  INSERT INTO base3.dbo.dni (dni) SELECT ...;  EXEC db_pruebas_tel.dbo.SP_BUSQUEDA_FONO_V2;
   ===================================================================================== */
/* ---------- Guardia · este script solo corre en la instancia de las bases internas ----------
   Va en BIZNES-ADM-227\SQLEXPRESS (192.168.9.227), donde están db_pruebas_tel, base3 y master.dbo.SP_BUSQUEDA_FONO.
   Si se abre en otra instancia (la del CRM, por ejemplo), se detiene aquí y no crea nada: SET NOEXEC ON hace que
   los bloques siguientes solo se compilen, sin ejecutarse. */
IF DB_ID(N'db_pruebas_tel') IS NULL OR DB_ID(N'base3') IS NULL
BEGIN
    RAISERROR(N'Instancia equivocada: aquí no existen db_pruebas_tel ni base3. Conéctate a BIZNES-ADM-227\SQLEXPRESS (192.168.9.227). No se ejecutó nada.', 16, 1);
    SET NOEXEC ON;
END;
GO
USE [db_pruebas_tel];
GO
SET NOCOUNT ON;
GO

/* ---------- Bloque 0 · estado de la carga (solo lectura) ---------- */
SELECT ESTADO_CARGA, COUNT(*) AS Fuentes, SUM(FILAS_CARGADAS) AS Filas, SUM(PARES_NUEVOS) AS ParesNuevos,
       MAX(FECHA_CARGA) AS UltimaCarga
FROM dbo.TB_FONOS_FUENTES
WHERE ACTIVO = 1
GROUP BY ESTADO_CARGA;

SELECT ID_FUENTE, FUENTE, ESTADO_CARGA, MENSAJE_ERROR
FROM dbo.TB_FONOS_FUENTES
WHERE ACTIVO = 1 AND ESTADO_CARGA <> 'OK'
ORDER BY ID_FUENTE;

SELECT COUNT_BIG(*) AS ParesDniTelefono,
       SUM(CASE WHEN ACT_ATRIB IS NOT NULL THEN 1 ELSE 0 END) AS ParesConRegistroActivo,
       COUNT(DISTINCT DNI) AS Dni
FROM dbo.TB_FONOS_RESUMEN;
GO

/* ---------- Bloque 1 · completar la carga (solo si el bloque 0 muestra PENDIENTE o ERROR) ----------
   Puede tardar: carga fuente por fuente y cada una queda confirmada aunque otra falle.
   Si una fuente queda en ERROR, revisar su MENSAJE_ERROR y su expresión en TB_FONOS_FUENTES.

EXEC dbo.SP_CARGA_FONOS;
*/
GO

/* ---------- Bloque 2 · búsqueda V2 ---------- */
CREATE OR ALTER PROCEDURE dbo.SP_BUSQUEDA_FONO_V2
AS
BEGIN
    SET NOCOUNT ON;

    IF OBJECT_ID('tempdb..#DNI', 'U') IS NOT NULL DROP TABLE #DNI;
    SELECT DISTINCT
           x.D0 AS IDCLIENTE,
           CASE WHEN x.D0 NOT LIKE '%[^0-9]%' AND LEN(x.D0) BETWEEN 1 AND 7
                THEN RIGHT('00000000' + x.D0, 8) ELSE x.D0 END AS DNI
    INTO #DNI
    FROM base3.dbo.dni AS b
    CROSS APPLY (SELECT CONVERT(VARCHAR(50), REPLACE(LTRIM(RTRIM(CONVERT(VARCHAR(50), b.dni))), '"', '')) AS D0) AS x
    WHERE NULLIF(x.D0, '') IS NOT NULL;
    CREATE CLUSTERED INDEX IX_DNI ON #DNI (DNI);

    SELECT d.IDCLIENTE,
           CONVERT(VARCHAR(9), r.TELEFONO) AS TELEFONO,
           a.ORIGEN,
           a.TIPO AS TIPOCONTACTO,
           'P' AS PRIORIDAD
    FROM #DNI AS d
    JOIN dbo.TB_FONOS_RESUMEN AS r ON r.DNI = d.DNI COLLATE DATABASE_DEFAULT
    JOIN dbo.TB_FONOS_ATRIB AS a ON a.ID_ATRIB = r.ACT_ATRIB
    ORDER BY d.IDCLIENTE, a.PERIODO DESC, a.LETRA, r.TELEFONO;
END;
GO

/* ---------- Bloque 3 · comparación V1 contra V2 con los DNI de base3.dbo.dni (solo lectura) ----------
   La V1 tarda lo de siempre (recorre todas las tablas). */
IF OBJECT_ID('tempdb..#V1', 'U') IS NOT NULL DROP TABLE #V1;
IF OBJECT_ID('tempdb..#V2', 'U') IS NOT NULL DROP TABLE #V2;
CREATE TABLE #V1 (IDCLIENTE VARCHAR(50), TELEFONO VARCHAR(50), ORIGEN VARCHAR(50), TIPOCONTACTO VARCHAR(100), PRIORIDAD VARCHAR(5));
CREATE TABLE #V2 (IDCLIENTE VARCHAR(50), TELEFONO VARCHAR(50), ORIGEN VARCHAR(50), TIPOCONTACTO VARCHAR(100), PRIORIDAD VARCHAR(5));

DECLARE @t0 DATETIME2 = SYSDATETIME();
INSERT INTO #V1 EXEC master.dbo.SP_BUSQUEDA_FONO;
DECLARE @t1 DATETIME2 = SYSDATETIME();
INSERT INTO #V2 EXEC dbo.SP_BUSQUEDA_FONO_V2;
DECLARE @t2 DATETIME2 = SYSDATETIME();

SELECT (SELECT COUNT(*) FROM base3.dbo.dni) AS DniBuscados,
       (SELECT COUNT(*) FROM #V1) AS FilasV1, (SELECT COUNT(DISTINCT IDCLIENTE) FROM #V1) AS DniV1,
       DATEDIFF(SECOND, @t0, @t1) AS SegundosV1,
       (SELECT COUNT(*) FROM #V2) AS FilasV2, (SELECT COUNT(DISTINCT IDCLIENTE) FROM #V2) AS DniV2,
       DATEDIFF(SECOND, @t1, @t2) AS SegundosV2;

-- Pares DNI + teléfono: en ambas, solo en V1, solo en V2
;WITH v1 AS (SELECT DISTINCT IDCLIENTE, TELEFONO FROM #V1), v2 AS (SELECT DISTINCT IDCLIENTE, TELEFONO FROM #V2)
SELECT SUM(CASE WHEN v1.IDCLIENTE IS NOT NULL AND v2.IDCLIENTE IS NOT NULL THEN 1 ELSE 0 END) AS EnAmbas,
       SUM(CASE WHEN v2.IDCLIENTE IS NULL THEN 1 ELSE 0 END) AS SoloV1,
       SUM(CASE WHEN v1.IDCLIENTE IS NULL THEN 1 ELSE 0 END) AS SoloV2
FROM v1 FULL JOIN v2 ON v2.IDCLIENTE = v1.IDCLIENTE AND v2.TELEFONO = v1.TELEFONO;

-- En los pares comunes, ¿coincide el origen elegido?
SELECT SUM(CASE WHEN a.ORIGEN = b.ORIGEN THEN 1 ELSE 0 END) AS MismoOrigen,
       SUM(CASE WHEN a.ORIGEN <> b.ORIGEN THEN 1 ELSE 0 END) AS OrigenDistinto
FROM #V1 AS a JOIN #V2 AS b ON b.IDCLIENTE = a.IDCLIENTE AND b.TELEFONO = a.TELEFONO;

-- Ejemplos de diferencias (20 de cada tipo) para revisar a mano
SELECT TOP (20) 'SOLO_V1' AS Tipo, a.* FROM #V1 AS a
WHERE NOT EXISTS (SELECT 1 FROM #V2 AS b WHERE b.IDCLIENTE = a.IDCLIENTE AND b.TELEFONO = a.TELEFONO)
UNION ALL
SELECT TOP (20) 'SOLO_V2', b.* FROM #V2 AS b
WHERE NOT EXISTS (SELECT 1 FROM #V1 AS a WHERE a.IDCLIENTE = b.IDCLIENTE AND a.TELEFONO = b.TELEFONO)
UNION ALL
SELECT TOP (20) 'ORIGEN_DISTINTO V1', a.* FROM #V1 AS a
JOIN #V2 AS b ON b.IDCLIENTE = a.IDCLIENTE AND b.TELEFONO = a.TELEFONO AND b.ORIGEN <> a.ORIGEN
UNION ALL
SELECT TOP (20) 'ORIGEN_DISTINTO V2', b.* FROM #V2 AS b
JOIN #V1 AS a ON a.IDCLIENTE = b.IDCLIENTE AND a.TELEFONO = b.TELEFONO AND a.ORIGEN <> b.ORIGEN;
GO

/* Fin: deja la sesión normal (por si la guardia la detuvo). */
SET NOEXEC OFF;
GO
