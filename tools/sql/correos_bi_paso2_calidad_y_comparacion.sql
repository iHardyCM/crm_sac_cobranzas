/* =====================================================================================
   CORREOS DE BASES INTERNAS · PASO 2 · CALIDAD Y COMPARACIÓN V1 CONTRA V2 · 05/12/2026 · SOLO LECTURA
   Instancia: BIZNES-ADM-227\SQLEXPRESS (192.168.9.227). Va después de la carga completa del paso 1.

   Bloque 0 · guardia de instancia.
   Bloque 1 · estado de la carga por fuente.
   Bloque 2 · calidad: correos por DNI, dominios más frecuentes, correos compartidos por muchos DNI y
              nombres de usuario repetidos (posibles correos de relleno). Es para que Hardy decida qué excluir;
              este script no excluye nada.
   Bloque 3 · comparación con master.dbo.SP_BUSQUEDA_EMAIL usando los DNI que tengas en base3.dbo.dni.
              La V1 tarda lo de siempre.
   ===================================================================================== */

/* ---------- Bloque 0 · guardia ---------- */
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

/* ---------- Bloque 1 · estado de la carga ---------- */
SELECT ESTADO_CARGA, COUNT(*) AS Fuentes, SUM(FILAS_TABLA) AS FilasTablas, SUM(PARES_LEIDOS) AS ParesLeidos,
       SUM(PARES_VALIDOS) AS ParesValidos, SUM(PARES_INVALIDOS) AS ParesInvalidos,
       CAST(100.0 * SUM(PARES_INVALIDOS) / NULLIF(SUM(PARES_LEIDOS), 0) AS DECIMAL(5, 1)) AS PctInvalidos,
       SUM(DURACION_SEG) AS Segundos
FROM dbo.TB_CORREOS_FUENTES
WHERE ACTIVO = 1
GROUP BY ESTADO_CARGA;

SELECT ID_FUENTE, FUENTE, LETRA, PERIODO, ESTADO_CARGA, FILAS_TABLA, PARES_LEIDOS, PARES_VALIDOS, PARES_INVALIDOS,
       CAST(100.0 * PARES_INVALIDOS / NULLIF(PARES_LEIDOS, 0) AS DECIMAL(5, 1)) AS PctInvalidos,
       PARES_NUEVOS, PARES_EXISTENTES, DURACION_SEG, MENSAJE_ERROR
FROM dbo.TB_CORREOS_FUENTES
WHERE ACTIVO = 1
ORDER BY ID_FUENTE;

SELECT COUNT_BIG(*) AS ParesDniCorreo, COUNT_BIG(DISTINCT DNI) AS Dni, COUNT_BIG(DISTINCT EMAIL) AS Correos
FROM dbo.TB_CORREOS_RESUMEN;
GO

/* ---------- Bloque 2 · calidad ---------- */
-- 2.1 Cuántos correos tiene cada DNI
SELECT CASE WHEN n >= 6 THEN '6 o más' ELSE CONVERT(VARCHAR(2), n) END AS CorreosPorDni, COUNT_BIG(*) AS Dni
FROM (SELECT DNI, COUNT(*) AS n FROM dbo.TB_CORREOS_RESUMEN GROUP BY DNI) AS x
GROUP BY CASE WHEN n >= 6 THEN '6 o más' ELSE CONVERT(VARCHAR(2), n) END
ORDER BY MIN(n);

-- 2.2 Dominios más frecuentes (para ver errores de tipeo como gmail.con o hotmail.co y dominios de relleno)
SELECT TOP (40) SUBSTRING(EMAIL, CHARINDEX('@', EMAIL) + 1, 120) AS Dominio,
       COUNT_BIG(*) AS Pares, COUNT_BIG(DISTINCT DNI) AS Dni
FROM dbo.TB_CORREOS_RESUMEN
GROUP BY SUBSTRING(EMAIL, CHARINDEX('@', EMAIL) + 1, 120)
ORDER BY COUNT_BIG(*) DESC;

-- 2.3 Cuántos correos se comparten entre varios DNI
SELECT CASE WHEN n = 1 THEN '1 DNI' WHEN n <= 3 THEN '2 a 3' WHEN n <= 10 THEN '4 a 10'
            WHEN n <= 100 THEN '11 a 100' ELSE 'más de 100' END AS DniConElMismoCorreo,
       COUNT_BIG(*) AS Correos, SUM(CAST(n AS BIGINT)) AS Pares
FROM (SELECT EMAIL, COUNT(*) AS n FROM dbo.TB_CORREOS_RESUMEN GROUP BY EMAIL) AS x
GROUP BY CASE WHEN n = 1 THEN '1 DNI' WHEN n <= 3 THEN '2 a 3' WHEN n <= 10 THEN '4 a 10'
              WHEN n <= 100 THEN '11 a 100' ELSE 'más de 100' END
ORDER BY MIN(n);

-- 2.4 Los 50 correos con más DNI (relleno o correo de empresa; no son de una persona)
SELECT TOP (50) EMAIL, COUNT_BIG(*) AS Dni
FROM dbo.TB_CORREOS_RESUMEN
GROUP BY EMAIL
HAVING COUNT_BIG(*) >= 10
ORDER BY COUNT_BIG(*) DESC;

-- 2.5 Nombres de usuario (antes de la @) que se repiten en muchos DNI con distintos dominios (sincorreo@, notiene@…)
SELECT TOP (40) LEFT(EMAIL, CHARINDEX('@', EMAIL) - 1) AS Usuario,
       COUNT_BIG(DISTINCT DNI) AS Dni,
       COUNT_BIG(DISTINCT SUBSTRING(EMAIL, CHARINDEX('@', EMAIL) + 1, 120)) AS Dominios
FROM dbo.TB_CORREOS_RESUMEN
GROUP BY LEFT(EMAIL, CHARINDEX('@', EMAIL) - 1)
HAVING COUNT_BIG(DISTINCT DNI) >= 20
ORDER BY COUNT_BIG(DISTINCT DNI) DESC;

-- 2.6 Inválidos más repetidos en todas las fuentes (revisar que la regla de formato no bote correos buenos)
SELECT TOP (60) EMAIL, SUM(PARES) AS Pares, COUNT(*) AS Fuentes
FROM dbo.TB_CORREOS_INVALIDOS_MUESTRA
GROUP BY EMAIL
ORDER BY SUM(PARES) DESC;
GO

/* ---------- Bloque 3 · comparación V1 contra V2 con los DNI de base3.dbo.dni ---------- */
IF OBJECT_ID('tempdb..#V1', 'U') IS NOT NULL DROP TABLE #V1;
IF OBJECT_ID('tempdb..#V2', 'U') IS NOT NULL DROP TABLE #V2;
CREATE TABLE #V1 (RUC_DNI NVARCHAR(100), EMAIL NVARCHAR(400));
CREATE TABLE #V2 (RUC_DNI NVARCHAR(100), EMAIL NVARCHAR(400), ULT_PERIODO VARCHAR(6), N_FUENTES SMALLINT, DNI_MISMO_CORREO BIGINT);

DECLARE @t0 DATETIME2 = SYSDATETIME();
INSERT INTO #V1 (RUC_DNI, EMAIL) EXEC master.dbo.SP_BUSQUEDA_EMAIL;
DECLARE @t1 DATETIME2 = SYSDATETIME();
INSERT INTO #V2 EXEC dbo.SP_BUSQUEDA_EMAIL_V2;
DECLARE @t2 DATETIME2 = SYSDATETIME();

-- Las dos salidas llevadas a la misma forma: DNI sin comillas ni espacios (con ceros a 8) y correo limpio
IF OBJECT_ID('tempdb..#N1', 'U') IS NOT NULL DROP TABLE #N1;
IF OBJECT_ID('tempdb..#N2', 'U') IS NOT NULL DROP TABLE #N2;
SELECT DISTINCT k.DNI, c.EMAIL, c.VALIDO
INTO #N1
FROM #V1 AS v
CROSS APPLY (SELECT REPLACE(LTRIM(RTRIM(v.RUC_DNI)), '"', '') AS D0) AS d
CROSS APPLY (SELECT CASE WHEN d.D0 NOT LIKE '%[^0-9]%' AND LEN(d.D0) BETWEEN 1 AND 7
                         THEN RIGHT('00000000' + d.D0, 8) ELSE d.D0 END AS DNI) AS k
CROSS APPLY dbo.TVF_CORREO_NORMALIZADO(v.EMAIL) AS c;

SELECT DISTINCT k.DNI, v.EMAIL
INTO #N2
FROM #V2 AS v
CROSS APPLY (SELECT REPLACE(LTRIM(RTRIM(v.RUC_DNI)), '"', '') AS D0) AS d
CROSS APPLY (SELECT CASE WHEN d.D0 NOT LIKE '%[^0-9]%' AND LEN(d.D0) BETWEEN 1 AND 7
                         THEN RIGHT('00000000' + d.D0, 8) ELSE d.D0 END AS DNI) AS k;

SELECT (SELECT COUNT(*) FROM base3.dbo.dni) AS DniBuscados,
       (SELECT COUNT(*) FROM #V1) AS FilasV1, (SELECT COUNT(DISTINCT RUC_DNI) FROM #V1) AS DniV1,
       DATEDIFF(SECOND, @t0, @t1) AS SegundosV1,
       (SELECT COUNT(*) FROM #V2) AS FilasV2, (SELECT COUNT(DISTINCT RUC_DNI) FROM #V2) AS DniV2,
       DATEDIFF(SECOND, @t1, @t2) AS SegundosV2;

-- Pares DNI + correo. Lo que solo trae la V1 se separa por motivo:
--   correo vacío o inválido por formato = esperado (la V1 no limpiaba);
--   correo válido que la V2 no trae      = hay que revisarlo (fuente no cargada o DNI que no cruza).
SELECT CASE WHEN n2.DNI IS NULL AND n1.VALIDO IS NULL THEN '1. Solo V1 · correo vacío'
            WHEN n2.DNI IS NULL AND n1.VALIDO = 0   THEN '2. Solo V1 · inválido por formato (esperado)'
            WHEN n2.DNI IS NULL                     THEN '3. Solo V1 · correo válido (REVISAR)'
            WHEN n1.DNI IS NULL                     THEN '4. Solo V2'
            ELSE '0. En ambas' END AS Tipo,
       COUNT_BIG(*) AS Pares
FROM #N1 AS n1
FULL JOIN #N2 AS n2 ON n2.DNI = n1.DNI AND n2.EMAIL = n1.EMAIL COLLATE DATABASE_DEFAULT
GROUP BY CASE WHEN n2.DNI IS NULL AND n1.VALIDO IS NULL THEN '1. Solo V1 · correo vacío'
              WHEN n2.DNI IS NULL AND n1.VALIDO = 0   THEN '2. Solo V1 · inválido por formato (esperado)'
              WHEN n2.DNI IS NULL                     THEN '3. Solo V1 · correo válido (REVISAR)'
              WHEN n1.DNI IS NULL                     THEN '4. Solo V2'
              ELSE '0. En ambas' END
ORDER BY 1;

-- Ejemplos para revisar a mano: 20 de cada diferencia que no es esperada
SELECT TOP (20) '3. Solo V1 · correo válido' AS Tipo, n1.DNI, n1.EMAIL
FROM #N1 AS n1
WHERE n1.VALIDO = 1 AND NOT EXISTS (SELECT 1 FROM #N2 AS n2 WHERE n2.DNI = n1.DNI AND n2.EMAIL = n1.EMAIL COLLATE DATABASE_DEFAULT)
UNION ALL
SELECT TOP (20) '4. Solo V2', n2.DNI, n2.EMAIL
FROM #N2 AS n2
WHERE NOT EXISTS (SELECT 1 FROM #N1 AS n1 WHERE n1.DNI = n2.DNI AND n1.EMAIL = n2.EMAIL COLLATE DATABASE_DEFAULT)
UNION ALL
SELECT TOP (20) '2. Inválido por formato', n1.DNI, n1.EMAIL
FROM #N1 AS n1
WHERE n1.VALIDO = 0;
GO

/* Fin: deja la sesión normal (por si la guardia la detuvo). */
SET NOEXEC OFF;
GO
