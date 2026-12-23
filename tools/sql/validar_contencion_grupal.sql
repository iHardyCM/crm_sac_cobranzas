/* ===========================================================================
   VALIDACION - CONTENCION COMPARTAMOS VIGENTE GRUPAL (133)
   Comprueba con que cuotas cuadra Mto_Sdo_paraContener_DESC% en toda la cartera.
   Solo lee tablas; crea temporales. Ejecutar completo y revisar los 4 resultados.
=========================================================================== */
SET NOCOUNT ON;

/* ---------------------------------------------------------------------------
   SAC del día: capital y total con cargos de las 3 cuotas más atrasadas.
   Los nombres reales de la tabla traen espacios, por eso se buscan en sys.columns.
--------------------------------------------------------------------------- */
IF OBJECT_ID('tempdb..#SAC','U') IS NOT NULL DROP TABLE #SAC;
CREATE TABLE #SAC (
    OPERACION VARCHAR(30) NOT NULL, ULT INT NULL,
    C1 DECIMAL(18,2) NOT NULL, C2 DECIMAL(18,2) NOT NULL, C3 DECIMAL(18,2) NOT NULL,
    T1 DECIMAL(18,2) NOT NULL, T2 DECIMAL(18,2) NOT NULL, T3 DECIMAL(18,2) NOT NULL
);

DECLARE @sql NVARCHAR(MAX) = N'
SELECT OPERACION = CAST(TRY_CONVERT(BIGINT, S.{CodOperación}) AS VARCHAR(30)),
       ULT = TRY_CONVERT(INT, S.{Ult_CuotaAtrasada}),
       C1 = ISNULL(TRY_CONVERT(DECIMAL(18,2), S.{CT1}), 0),
       C2 = ISNULL(TRY_CONVERT(DECIMAL(18,2), S.{CT2}), 0),
       C3 = ISNULL(TRY_CONVERT(DECIMAL(18,2), S.{CT3}), 0),
       T1 = ISNULL(TRY_CONVERT(DECIMAL(18,2), ISNULL(S.{CT1},0) + ISNULL(S.{CT11},0) + ISNULL(S.{CT12},0) + ISNULL(S.{CT13},0) + ISNULL(S.{CT14},0) + ISNULL(S.{CT15},0)), 0),
       T2 = ISNULL(TRY_CONVERT(DECIMAL(18,2), ISNULL(S.{CT2},0) + ISNULL(S.{CT21},0) + ISNULL(S.{CT22},0) + ISNULL(S.{CT23},0) + ISNULL(S.{CT24},0) + ISNULL(S.{CT25},0)), 0),
       T3 = ISNULL(TRY_CONVERT(DECIMAL(18,2), ISNULL(S.{CT3},0) + ISNULL(S.{CT31},0) + ISNULL(S.{CT32},0) + ISNULL(S.{CT33},0) + ISNULL(S.{CT34},0) + ISNULL(S.{CT35},0)), 0)
FROM DESARROLLO.DBO.SAC_CAR_BIZNESCOB S WITH(NOLOCK)
WHERE TRY_CONVERT(BIGINT, S.{CodOperación}) IS NOT NULL;';

DECLARE @columna SYSNAME;
DECLARE cur CURSOR LOCAL FAST_FORWARD FOR
    SELECT name FROM DESARROLLO.sys.columns WHERE object_id = OBJECT_ID('DESARROLLO.DBO.SAC_CAR_BIZNESCOB');
OPEN cur;
FETCH NEXT FROM cur INTO @columna;
WHILE @@FETCH_STATUS = 0
BEGIN
    SET @sql = REPLACE(@sql, N'{' + REPLACE(@columna, N' ', N'') + N'}', QUOTENAME(@columna));
    FETCH NEXT FROM cur INTO @columna;
END;
CLOSE cur;
DEALLOCATE cur;

IF CHARINDEX(N'{', @sql) > 0
BEGIN
    RAISERROR('SAC_CAR_BIZNESCOB no tiene alguna de las columnas esperadas (CT, Ult_CuotaAtrasada o Cod Operacion). No se continua.', 16, 1);
    RETURN;
END;
INSERT INTO #SAC EXEC sys.sp_executesql @sql;

/* ---------------------------------------------------------------------------
   Contención: con qué cuotas cuadra el monto del banco.
     capital de las K cuotas más atrasadas x (1 - % campaña) = Mto_Sdo_paraContener_DESC%
   Si es igual a Mto CancelacionCliente, es la cancelación.
   Misma regla que app/services/contencion_grupal.py del CRM.
--------------------------------------------------------------------------- */
IF OBJECT_ID('tempdb..#CONTENCION','U') IS NOT NULL DROP TABLE #CONTENCION;
;WITH BASE AS (
    SELECT
        OPERACION   = CAST(CAST(G.OPERACION AS BIGINT) AS VARCHAR(30)),
        PRODUCTO    = CAST(G.ProductoCamp AS VARCHAR(100)),
        PCT_TEXTO   = CAST(G.[% Campaña Cliente] AS VARCHAR(50)),
        PCT100_TEXTO= CAST(G.[% Campaña Cliente 100%] AS VARCHAR(50)),
        APROBADAS   = TRY_CONVERT(INT, G.NroCuotas_Aprobadas),
        PAGADAS     = TRY_CONVERT(INT, G.NroCuotasPagadas),
        MONTO       = TRY_CONVERT(DECIMAL(18,4), G.[Mto_Sdo_paraContener_DESC%]),
        CANCELACION = TRY_CONVERT(DECIMAL(18,4), G.[Mto CancelacionCliente]),
        P           = P1.V, P100 = P2.V, PCANC = P3.V,
        EN_SAC      = CASE WHEN S.OPERACION IS NULL THEN 0 ELSE 1 END,
        S.ULT, S.C1, S.C2, S.C3, S.T1, S.T2, S.T3,
        N = ROW_NUMBER() OVER (PARTITION BY G.OPERACION ORDER BY (SELECT NULL))
    FROM DESARROLLO.DBO.compartamos_grupal G WITH(NOLOCK)
    LEFT JOIN #SAC S ON S.OPERACION = CAST(CAST(G.OPERACION AS BIGINT) AS VARCHAR(30))
    /* '45% Capital' -> 45. 'Sin Campaña' -> 0 (capital completo). Otra condición: NULL */
    CROSS APPLY (SELECT V = CASE WHEN G.[% Campaña Cliente] LIKE '%Sin%Campa%' THEN 0
        WHEN G.[% Campaña Cliente] LIKE '%[%]%Capital%'
        THEN TRY_CONVERT(DECIMAL(9,4), REPLACE(LEFT(G.[% Campaña Cliente], CHARINDEX('%', G.[% Campaña Cliente]) - 1), ',', '.')) END) P1
    CROSS APPLY (SELECT V = CASE WHEN G.[% Campaña Cliente 100%] LIKE '%Sin%Campa%' THEN 0
        WHEN G.[% Campaña Cliente 100%] LIKE '%[%]%Capital%'
        THEN TRY_CONVERT(DECIMAL(9,4), REPLACE(LEFT(G.[% Campaña Cliente 100%], CHARINDEX('%', G.[% Campaña Cliente 100%]) - 1), ',', '.')) END) P2
    CROSS APPLY (SELECT V = CASE WHEN G.[% Cancelación Cliente] LIKE '%[%]%Capital%'
        THEN TRY_CONVERT(DECIMAL(9,4), REPLACE(LEFT(G.[% Cancelación Cliente], CHARINDEX('%', G.[% Cancelación Cliente]) - 1), ',', '.')) END) P3
)
SELECT B.*,
    ESTADO = CASE
        WHEN B.EN_SAC = 0 THEN 'NO ESTA EN SAC'
        WHEN ISNULL(B.MONTO, 0) <= 0 OR B.C1 <= 0 THEN 'SIN DATO'
        WHEN ABS(B.CANCELACION - B.MONTO) <= 0.02 THEN 'CANCELACION'
        /* Si con esas cuotas termina el crédito, se cobra la cancelación, no la campaña de cuota */
        WHEN B.ULT + M.K - 1 >= B.APROBADAS AND B.CANCELACION > 0 THEN 'CANCELACION'
        WHEN M.K IS NOT NULL THEN 'CAMPANA'
        WHEN B.ULT > B.PAGADAS + 1 THEN 'YA PAGO CUOTAS'   /* avanzó de cuota desde la asignación */
        ELSE 'NO CUADRA' END,
    K = M.K,
    /* Descuento: el que cuadró; si es la cancelación o no cuadra, el del cliente */
    DSCTO = CASE WHEN ABS(B.CANCELACION - B.MONTO) <= 0.02 THEN B.P ELSE ISNULL(M.PCT, B.P) END
INTO #CONTENCION
FROM BASE B
OUTER APPLY (
    SELECT TOP 1 X.K, X.PCT
    FROM (
        SELECT K = 1, CAPITAL = B.C1, PCT = B.P,    ORDEN = 1 WHERE B.C1 > 0
        UNION ALL SELECT 1, B.C1, B.P100, 2                   WHERE B.C1 > 0
        UNION ALL SELECT 2, B.C1 + B.C2, B.P, 1               WHERE B.C1 > 0 AND B.C2 > 0
        UNION ALL SELECT 2, B.C1 + B.C2, B.P100, 2            WHERE B.C1 > 0 AND B.C2 > 0
        UNION ALL SELECT 3, B.C1 + B.C2 + B.C3, B.P, 1        WHERE B.C1 > 0 AND B.C2 > 0 AND B.C3 > 0
        UNION ALL SELECT 3, B.C1 + B.C2 + B.C3, B.P100, 2     WHERE B.C1 > 0 AND B.C2 > 0 AND B.C3 > 0
    ) X
    WHERE ABS(X.CAPITAL * (100 - X.PCT) / 100 - B.MONTO) <= 0.02
    ORDER BY X.K, X.ORDEN
) M
WHERE B.N = 1;

/* 1. Resumen: que cubre el monto del banco */
SELECT ESTADO, CUOTAS = K, CREDITOS = COUNT(*),
       PORCENTAJE = CAST(100.0 * COUNT(*) / SUM(COUNT(*)) OVER () AS DECIMAL(5,1))
FROM #CONTENCION
GROUP BY ESTADO, K
ORDER BY CREDITOS DESC;

/* 2. Por producto: se cumple "14 dias = 2 cuotas, 28 dias = 1"? */
SELECT PRODUCTO, ESTADO, CUOTAS = K, CREDITOS = COUNT(*)
FROM #CONTENCION
GROUP BY PRODUCTO, ESTADO, K
ORDER BY PRODUCTO, CREDITOS DESC;

/* 3. Textos de campaña que trae la asignacion */
SELECT PCT_TEXTO, PCT100_TEXTO, ESTADO, CREDITOS = COUNT(*)
FROM #CONTENCION
GROUP BY PCT_TEXTO, PCT100_TEXTO, ESTADO
ORDER BY CREDITOS DESC;

/* 4. Muestra de los que no cuadran, para revisarlos a mano */
SELECT TOP 50 OPERACION, PRODUCTO, PCT_TEXTO, PCT100_TEXTO, MONTO, CANCELACION, ULT, PAGADAS, APROBADAS,
       C1, C2, C3, T1, T2, T3,
       PAGA_1 = CASE WHEN C1 > 0 THEN CAST(100 * MONTO / C1 AS DECIMAL(9,2)) END,
       PAGA_2 = CASE WHEN C1 + C2 > 0 THEN CAST(100 * MONTO / (C1 + C2) AS DECIMAL(9,2)) END,
       PAGA_3 = CASE WHEN C1 + C2 + C3 > 0 THEN CAST(100 * MONTO / (C1 + C2 + C3) AS DECIMAL(9,2)) END
FROM #CONTENCION
WHERE ESTADO = 'NO CUADRA'
ORDER BY MONTO DESC;
