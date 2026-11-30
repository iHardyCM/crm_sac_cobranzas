/* G1 · Diagnóstico de campaña MiBanco. Solo lectura; no devuelve datos de clientes.
   Ejecutar Hardy en CobAuto. Clasifica la tabla completa de asignación, sin filtrar
   préstamos ni asignar descuento a las filas fuera de la matriz del 30/11/2026.
*/
USE CobAuto;
GO

-- 1. Préstamos por prioridad y tramo de MAX_MOR_CLI.
;WITH rangos AS (
    SELECT v.Tramo, v.Desde, v.Hasta
    FROM (VALUES
        (N'151-240', 151, 240), (N'241-360', 241, 360),
        (N'361-540', 361, 540), (N'541-720', 541, 720),
        (N'721-1080', 721, 1080), (N'1081-1440', 1081, 1440),
        (N'1441-1800', 1441, 1800), (N'1801-2160', 1801, 2160),
        (N'2161-2700', 2161, 2700), (N'2701-3240', 2701, 3240),
        (N'3241+', 3241, NULL)
    ) AS v(Tramo, Desde, Hasta)
), fuente AS (
    SELECT UPPER(LTRIM(RTRIM(CONVERT(NVARCHAR(80), PRIORIDAD_CAST_COBEX)))) AS Prioridad,
           TRY_CONVERT(DECIMAL(38, 10), MAX_MOR_CLI) AS Mora
    FROM DESARROLLO.dbo.ACT_MIBANCO_CASTIGO
)
SELECT CASE WHEN f.Prioridad IN (N'PRIORIDAD 1', N'PRIORIDAD 2', N'PRIORIDAD 3')
            THEN f.Prioridad ELSE N'OTRA_O_NULA' END AS Prioridad,
       COALESCE(r.Tramo, CASE WHEN f.Mora IS NULL THEN N'MORA_NULA_O_NO_NUMERICA'
                              WHEN f.Mora < 151 THEN N'MENOR_151'
                              ELSE N'ENTRE_TRAMOS' END) AS TramoMora,
       COUNT_BIG(*) AS Prestamos
FROM fuente AS f
LEFT JOIN rangos AS r ON f.Mora >= r.Desde AND (r.Hasta IS NULL OR f.Mora <= r.Hasta)
GROUP BY CASE WHEN f.Prioridad IN (N'PRIORIDAD 1', N'PRIORIDAD 2', N'PRIORIDAD 3')
              THEN f.Prioridad ELSE N'OTRA_O_NULA' END,
         COALESCE(r.Tramo, CASE WHEN f.Mora IS NULL THEN N'MORA_NULA_O_NO_NUMERICA'
                                WHEN f.Mora < 151 THEN N'MENOR_151'
                                ELSE N'ENTRE_TRAMOS' END)
ORDER BY Prioridad, TramoMora;
GO

-- 2. Préstamos sin campaña por motivo principal. El orden evita doble conteo.
;WITH rangos AS (
    SELECT v.Desde, v.Hasta
    FROM (VALUES (151, 240), (241, 360), (361, 540), (541, 720),
                 (721, 1080), (1081, 1440), (1441, 1800), (1801, 2160),
                 (2161, 2700), (2701, 3240), (3241, NULL)) AS v(Desde, Hasta)
), fuente AS (
    SELECT UPPER(LTRIM(RTRIM(CONVERT(NVARCHAR(80), PRIORIDAD_CAST_COBEX)))) AS Prioridad,
           TRY_CONVERT(DECIMAL(38, 10), MAX_MOR_CLI) AS Mora,
           TRY_CONVERT(DECIMAL(38, 10), SAL_PRE) AS Saldo
    FROM DESARROLLO.dbo.ACT_MIBANCO_CASTIGO
), clasificada AS (
    SELECT CASE
             WHEN f.Mora IS NULL THEN N'MORA_NULA_O_NO_NUMERICA'
             WHEN f.Mora < 151 THEN N'MORA_MENOR_151'
             WHEN f.Prioridad NOT IN (N'PRIORIDAD 1', N'PRIORIDAD 2', N'PRIORIDAD 3')
                  OR f.Prioridad IS NULL THEN N'PRIORIDAD_FUERA_1_A_3'
             WHEN r.Desde IS NULL THEN N'MORA_ENTRE_TRAMOS'
             WHEN f.Saldo IS NULL THEN N'SAL_PRE_NULO_O_NO_NUMERICO'
             ELSE N'CON_CAMPANIA_CALCULABLE'
           END AS Motivo
    FROM fuente AS f
    LEFT JOIN rangos AS r ON f.Mora >= r.Desde AND (r.Hasta IS NULL OR f.Mora <= r.Hasta)
)
SELECT Motivo, COUNT_BIG(*) AS Prestamos
FROM clasificada
GROUP BY Motivo
ORDER BY Motivo;
GO

-- 3. Clientes con más de un préstamo; nunca se muestra COD_CLI.
;WITH clientes AS (
    SELECT TRY_CONVERT(DECIMAL(30, 0), COD_CLI) AS CodigoCliente,
           COUNT_BIG(*) AS Prestamos
    FROM DESARROLLO.dbo.ACT_MIBANCO_CASTIGO
    GROUP BY TRY_CONVERT(DECIMAL(30, 0), COD_CLI)
)
SELECT SUM(CASE WHEN CodigoCliente IS NOT NULL AND Prestamos > 1 THEN CONVERT(BIGINT, 1) ELSE 0 END)
           AS ClientesConMasDeUnPrestamo,
       SUM(CASE WHEN CodigoCliente IS NOT NULL AND Prestamos > 1 THEN Prestamos ELSE CONVERT(BIGINT, 0) END)
           AS PrestamosDeEsosClientes,
       MAX(CASE WHEN CodigoCliente IS NOT NULL THEN Prestamos END) AS MaxPrestamosPorCliente,
       MAX(CASE WHEN CodigoCliente IS NULL THEN Prestamos ELSE CONVERT(BIGINT, 0) END)
           AS FilasConCodCliNuloONoNumerico
FROM clientes;
GO

-- 4. ¿MAX_MOR_CLI es siempre entero? No se devuelven valores de mora individuales.
;WITH fuente AS (
    SELECT TRY_CONVERT(DECIMAL(38, 10), MAX_MOR_CLI) AS Mora,
           CASE WHEN MAX_MOR_CLI IS NULL THEN 1 ELSE 0 END AS EraNulo
    FROM DESARROLLO.dbo.ACT_MIBANCO_CASTIGO
)
SELECT COUNT_BIG(*) AS Prestamos,
       SUM(CONVERT(BIGINT, CASE WHEN EraNulo = 1 THEN 1 ELSE 0 END)) AS MoraNula,
       SUM(CONVERT(BIGINT, CASE WHEN EraNulo = 0 AND Mora IS NULL THEN 1 ELSE 0 END)) AS MoraNoNumerica,
       SUM(CONVERT(BIGINT, CASE WHEN Mora IS NOT NULL AND Mora <> FLOOR(Mora) THEN 1 ELSE 0 END)) AS MoraDecimal,
       SUM(CONVERT(BIGINT, CASE WHEN Mora IS NOT NULL AND Mora = FLOOR(Mora) THEN 1 ELSE 0 END)) AS MoraEntera
FROM fuente;
GO
