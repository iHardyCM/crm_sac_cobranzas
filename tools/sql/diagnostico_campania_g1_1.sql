/* G1.1 · Llaves y cobertura de montos por operación. SOLO LECTURA.
   Ejecutar Hardy en CobAuto. No devuelve DNI, teléfonos, nombres ni operaciones.
   Los cruces por DNI conservan ceros a la izquierda; solo quitan espacios extremos.
   La llave de 148 (NUM_CUENTA_CASTIGADO) es candidata: validar con el resultado.
*/
USE CobAuto;
GO

/* 1. Cobertura y operaciones por cliente para las diez carteras de la adenda.
   Se cuentan DNI distintos de vw_BaseTrabajo: un cliente puede tener varios teléfonos.
   Una fila de fuente con operación nula cuenta como cruce de DNI, pero no como operación.
*/
;WITH base AS (
    SELECT t.IdCartera,
           LTRIM(RTRIM(CONVERT(NVARCHAR(80), t.DNI))) COLLATE DATABASE_DEFAULT AS DNI
    FROM score.vw_BaseTrabajo AS t
    WHERE t.IdCartera IN (112, 117, 124, 126, 128, 132, 133, 137, 144, 148)
    GROUP BY t.IdCartera, LTRIM(RTRIM(CONVERT(NVARCHAR(80), t.DNI))) COLLATE DATABASE_DEFAULT
), fuentes AS (
    SELECT 112 AS IdCartera, LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.NRO_DOC))) COLLATE DATABASE_DEFAULT AS DNI,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.COD_PRE))), N'') COLLATE DATABASE_DEFAULT AS Operacion
    FROM Desarrollo.dbo.ACT_MIBANCO_CASTIGO AS a
    UNION ALL
    SELECT 117, LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.NRO_DOCUMENTO))) COLLATE DATABASE_DEFAULT,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.CJ))), N'') COLLATE DATABASE_DEFAULT
    FROM Desarrollo.dbo.Actualizacion_Interbank AS a
    UNION ALL
    SELECT 124, LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.NumDoc))) COLLATE DATABASE_DEFAULT,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.Operacion))), N'') COLLATE DATABASE_DEFAULT
    FROM Desarrollo.dbo.COMPARTAMOS_CASTIGO AS a
    UNION ALL
    SELECT 126, LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.NumDoc))) COLLATE DATABASE_DEFAULT,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.Operacion))), N'') COLLATE DATABASE_DEFAULT
    FROM Desarrollo.dbo.compartamos_individual AS a
    UNION ALL
    SELECT 128, LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.DNI))) COLLATE DATABASE_DEFAULT,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.Operacion))), N'') COLLATE DATABASE_DEFAULT
    FROM Desarrollo.dbo.compartamos_ccm AS a
    UNION ALL
    SELECT 132, LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.DNI))) COLLATE DATABASE_DEFAULT,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.NUM_CUENTA_ORI))), N'') COLLATE DATABASE_DEFAULT
    FROM Desarrollo.dbo.actualizacionfoh AS a
    UNION ALL
    SELECT 133, LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.NumDocumento))) COLLATE DATABASE_DEFAULT,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.Operacion))), N'') COLLATE DATABASE_DEFAULT
    FROM Desarrollo.dbo.compartamos_grupal AS a
    UNION ALL
    SELECT 137, LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.NRO_DOCUMENTO))) COLLATE DATABASE_DEFAULT,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.CJ))), N'') COLLATE DATABASE_DEFAULT
    FROM Desarrollo.dbo.CARTERA_IBK_PROPIA AS a
    UNION ALL
    SELECT 144, LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.NumDoc))) COLLATE DATABASE_DEFAULT,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.Operacion))), N'') COLLATE DATABASE_DEFAULT
    FROM Desarrollo.dbo.COMPARTAMOS_GRUPAL_CASTIGO AS a
    UNION ALL
    SELECT 148, LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.DOCUMENTO))) COLLATE DATABASE_DEFAULT,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.NUM_CUENTA_CASTIGADO))), N'') COLLATE DATABASE_DEFAULT
    FROM Desarrollo.dbo.propia_financieraoh AS a
), fuentes_base AS (
    SELECT f.IdCartera, f.DNI, f.Operacion
    FROM fuentes AS f
    INNER JOIN base AS b ON b.IdCartera = f.IdCartera AND b.DNI = f.DNI
), por_cliente AS (
    SELECT f.IdCartera, f.DNI, COUNT_BIG(*) AS FilasFuente,
           COUNT(DISTINCT f.Operacion) AS Operaciones,
           SUM(CONVERT(BIGINT, CASE WHEN f.Operacion IS NULL THEN 1 ELSE 0 END)) AS FilasSinOperacion
    FROM fuentes_base AS f
    WHERE f.DNI IS NOT NULL AND f.DNI <> N''
    GROUP BY f.IdCartera, f.DNI
)
SELECT b.IdCartera, k.DocumentoFuente, k.LlaveOperacion,
       COUNT_BIG(*) AS DniBase,
       SUM(CONVERT(BIGINT, CASE WHEN p.DNI IS NOT NULL THEN 1 ELSE 0 END)) AS DniConFuente,
       SUM(CONVERT(BIGINT, CASE WHEN p.DNI IS NULL THEN 1 ELSE 0 END)) AS DniSinFuente,
       AVG(CASE WHEN p.DNI IS NOT NULL THEN CONVERT(DECIMAL(18, 2), p.Operaciones) END)
           AS OperacionesPromedioPorClienteConFuente,
       MAX(p.Operaciones) AS OperacionesMaxPorCliente,
       SUM(CONVERT(BIGINT, CASE WHEN p.DNI IS NOT NULL AND p.Operaciones = 0 THEN 1 ELSE 0 END))
           AS DniConFuenteSinLlaveOperacion,
       SUM(CONVERT(BIGINT, CASE WHEN p.DNI IS NOT NULL AND p.FilasFuente > p.Operaciones THEN 1 ELSE 0 END))
           AS DniConFilasRepetidasOSinLlave
FROM base AS b
LEFT JOIN por_cliente AS p ON p.IdCartera = b.IdCartera AND p.DNI = b.DNI
INNER JOIN (VALUES
    (112, N'NRO_DOC', N'COD_PRE'), (117, N'NRO_DOCUMENTO', N'CJ'),
    (124, N'NumDoc', N'Operacion'), (126, N'NumDoc', N'Operacion'),
    (128, N'DNI', N'Operacion'), (132, N'DNI', N'NUM_CUENTA_ORI'),
    (133, N'NumDocumento', N'Operacion'), (137, N'NRO_DOCUMENTO', N'CJ'),
    (144, N'NumDoc', N'Operacion'), (148, N'DOCUMENTO', N'NUM_CUENTA_CASTIGADO')
) AS k(IdCartera, DocumentoFuente, LlaveOperacion) ON k.IdCartera = b.IdCartera
GROUP BY b.IdCartera, k.DocumentoFuente, k.LlaveOperacion
ORDER BY b.IdCartera;
GO

/* 2. Interbank 117: cobertura de la cascada y comparación de capital para
   los mismos DNI. Las sumas de asignación usan filas crudas; si hay CJ repetidos,
   la diferencia no se interpreta hasta resolverlos. Los vacíos no son cero.
*/
;WITH base AS (
    SELECT LTRIM(RTRIM(CONVERT(NVARCHAR(80), DNI))) COLLATE DATABASE_DEFAULT AS DNI,
           MIN(TRY_CONVERT(DECIMAL(38, 4), Capital)) AS CapitalMin,
           MAX(TRY_CONVERT(DECIMAL(38, 4), Capital)) AS CapitalBase
    FROM score.vw_BaseTrabajo
    WHERE IdCartera = 117
    GROUP BY LTRIM(RTRIM(CONVERT(NVARCHAR(80), DNI))) COLLATE DATABASE_DEFAULT
), cuentas AS (
    SELECT LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.NRO_DOCUMENTO))) COLLATE DATABASE_DEFAULT AS DNI,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.CJ))), N'') AS CJ,
           CASE WHEN NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.CAPITAL))), N'') IS NOT NULL
                THEN TRY_CONVERT(DECIMAL(38, 4), a.CAPITAL) END AS Capital,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.IMPORTE_CANCELACION_MAXIMO))), N'') AS MaximoTexto,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.IMPORTE_CANCELACION_OPTIMO))), N'') AS OptimoTexto,
           CASE WHEN NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.IMPORTE_CANCELACION_MAXIMO))), N'') IS NOT NULL
                THEN TRY_CONVERT(DECIMAL(38, 4), a.IMPORTE_CANCELACION_MAXIMO) END AS Maximo,
           CASE WHEN NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.IMPORTE_CANCELACION_OPTIMO))), N'') IS NOT NULL
                THEN TRY_CONVERT(DECIMAL(38, 4), a.IMPORTE_CANCELACION_OPTIMO) END AS Optimo
    FROM Desarrollo.dbo.Actualizacion_Interbank AS a
    INNER JOIN base AS b ON b.DNI = LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.NRO_DOCUMENTO))) COLLATE DATABASE_DEFAULT
), capital_cliente AS (
    SELECT DNI, SUM(Capital) AS CapitalAsignacion
    FROM cuentas GROUP BY DNI
), llaves AS (
    SELECT DNI, CJ, COUNT_BIG(*) AS Filas,
           MAX(CASE WHEN MaximoTexto IS NOT NULL THEN 1 ELSE 0 END) AS MaximoInformado,
           MAX(CASE WHEN OptimoTexto IS NOT NULL THEN 1 ELSE 0 END) AS OptimoInformado,
           MAX(CASE WHEN Maximo IS NOT NULL THEN 1 ELSE 0 END) AS TieneMaximo,
           MAX(CASE WHEN Optimo IS NOT NULL THEN 1 ELSE 0 END) AS TieneOptimo,
           MAX(CASE WHEN MaximoTexto IS NOT NULL AND Maximo IS NULL THEN 1 ELSE 0 END) AS MaximoNoNumerico,
           MAX(CASE WHEN OptimoTexto IS NOT NULL AND Optimo IS NULL THEN 1 ELSE 0 END) AS OptimoNoNumerico
    FROM cuentas WHERE CJ IS NOT NULL GROUP BY DNI, CJ
)
SELECT COUNT_BIG(*) AS DniBase,
       SUM(CONVERT(BIGINT, CASE WHEN b.CapitalMin <> b.CapitalBase THEN 1 ELSE 0 END)) AS DniConCapitalBaseInconsistente,
       SUM(CONVERT(BIGINT, CASE WHEN a.DNI IS NOT NULL THEN 1 ELSE 0 END)) AS DniComparables,
       SUM(CONVERT(BIGINT, CASE WHEN a.DNI IS NOT NULL AND b.CapitalBase IS NOT NULL
                                    AND a.CapitalAsignacion IS NOT NULL THEN 1 ELSE 0 END)) AS DniConAmbosCapitales,
       SUM(CASE WHEN a.CapitalAsignacion IS NOT NULL AND b.CapitalBase IS NOT NULL THEN b.CapitalBase END) AS CapitalBaseMismosDni,
       SUM(CASE WHEN a.CapitalAsignacion IS NOT NULL AND b.CapitalBase IS NOT NULL THEN a.CapitalAsignacion END) AS CapitalAsignacionMismosDni,
       SUM(CASE WHEN a.CapitalAsignacion IS NOT NULL AND b.CapitalBase IS NOT NULL
                THEN a.CapitalAsignacion - b.CapitalBase END) AS DiferenciaMismosDni,
       (SELECT COUNT_BIG(*) FROM llaves WHERE Filas > 1) AS CjRepetidosEnAsignacion,
       (SELECT COUNT_BIG(*) FROM cuentas WHERE CJ IS NULL) AS FilasSinCJ,
       (SELECT COUNT_BIG(*) FROM llaves WHERE TieneMaximo = 1) AS CuentasConMaximo,
       (SELECT COUNT_BIG(*) FROM llaves WHERE MaximoInformado = 0 AND TieneOptimo = 1) AS CuentasSinMaximoConOptimo,
       (SELECT COUNT_BIG(*) FROM llaves WHERE MaximoInformado = 0 AND OptimoInformado = 0) AS CuentasSinAmbos,
       (SELECT COUNT_BIG(*) FROM llaves WHERE MaximoNoNumerico = 1) AS CuentasConMaximoNoNumerico,
       (SELECT COUNT_BIG(*) FROM llaves WHERE OptimoNoNumerico = 1) AS CuentasConOptimoNoNumerico,
       (SELECT MIN(Maximo) FROM cuentas) AS MaximoMin,
       (SELECT MAX(Maximo) FROM cuentas) AS MaximoMax,
       (SELECT MIN(Optimo) FROM cuentas) AS OptimoMin,
       (SELECT MAX(Optimo) FROM cuentas) AS OptimoMax
FROM base AS b
LEFT JOIN capital_cliente AS a ON a.DNI = b.DNI;
GO

/* 3. SIP 132: presencia de cada LTD por cuenta de clientes de la base.
   Los conteos se solapan: una cuenta puede tener dos o tres valores.
*/
;WITH base AS (
    SELECT LTRIM(RTRIM(CONVERT(NVARCHAR(80), DNI))) COLLATE DATABASE_DEFAULT AS DNI
    FROM score.vw_BaseTrabajo WHERE IdCartera = 132
    GROUP BY LTRIM(RTRIM(CONVERT(NVARCHAR(80), DNI))) COLLATE DATABASE_DEFAULT
), cuentas AS (
    SELECT LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.DNI))) COLLATE DATABASE_DEFAULT AS DNI,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.NUM_CUENTA_ORI))), N'') AS Cuenta,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.LTD_PLUS))), N'') AS PlusTexto,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.LTD_ESPECIAL_FERIA))), N'') AS FeriaTexto,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.LTD))), N'') AS LtdTexto,
           CASE WHEN NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.LTD_PLUS))), N'') IS NOT NULL
                THEN TRY_CONVERT(DECIMAL(38, 4), a.LTD_PLUS) END AS LtdPlus,
           CASE WHEN NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.LTD_ESPECIAL_FERIA))), N'') IS NOT NULL
                THEN TRY_CONVERT(DECIMAL(38, 4), a.LTD_ESPECIAL_FERIA) END AS LtdFeria,
           CASE WHEN NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.LTD))), N'') IS NOT NULL
                THEN TRY_CONVERT(DECIMAL(38, 4), a.LTD) END AS Ltd
    FROM Desarrollo.dbo.actualizacionfoh AS a
    INNER JOIN base AS b ON b.DNI = LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.DNI))) COLLATE DATABASE_DEFAULT
), por_cuenta AS (
    SELECT DNI, Cuenta, COUNT_BIG(*) AS Filas,
           MAX(CASE WHEN PlusTexto IS NOT NULL THEN 1 ELSE 0 END) AS PlusInformado,
           MAX(CASE WHEN FeriaTexto IS NOT NULL THEN 1 ELSE 0 END) AS FeriaInformado,
           MAX(CASE WHEN LtdTexto IS NOT NULL THEN 1 ELSE 0 END) AS LtdInformado,
           MAX(CASE WHEN LtdPlus IS NOT NULL THEN 1 ELSE 0 END) AS TienePlus,
           MAX(CASE WHEN LtdFeria IS NOT NULL THEN 1 ELSE 0 END) AS TieneFeria,
           MAX(CASE WHEN Ltd IS NOT NULL THEN 1 ELSE 0 END) AS TieneLtd,
           MAX(CASE WHEN PlusTexto IS NOT NULL AND LtdPlus IS NULL THEN 1 ELSE 0 END) AS PlusNoNumerico,
           MAX(CASE WHEN FeriaTexto IS NOT NULL AND LtdFeria IS NULL THEN 1 ELSE 0 END) AS FeriaNoNumerico,
           MAX(CASE WHEN LtdTexto IS NOT NULL AND Ltd IS NULL THEN 1 ELSE 0 END) AS LtdNoNumerico,
           MIN(LtdPlus) AS PlusMin, MAX(LtdPlus) AS PlusMax,
           MIN(LtdFeria) AS FeriaMin, MAX(LtdFeria) AS FeriaMax,
           MIN(Ltd) AS LtdMin, MAX(Ltd) AS LtdMax
    FROM cuentas WHERE Cuenta IS NOT NULL GROUP BY DNI, Cuenta
)
SELECT (SELECT COUNT_BIG(*) FROM cuentas) AS FilasFuente,
       (SELECT COUNT_BIG(*) FROM cuentas WHERE Cuenta IS NULL) AS FilasSinCuenta,
       COUNT_BIG(*) AS CuentasDistintas,
       SUM(CONVERT(BIGINT, CASE WHEN Filas > 1 THEN 1 ELSE 0 END)) AS CuentasConFilasRepetidas,
       SUM(CONVERT(BIGINT, TienePlus)) AS CuentasConLtdPlus,
       SUM(CONVERT(BIGINT, TieneFeria)) AS CuentasConLtdEspecialFeria,
       SUM(CONVERT(BIGINT, TieneLtd)) AS CuentasConLtd,
       SUM(CONVERT(BIGINT, CASE WHEN PlusInformado = 0 AND FeriaInformado = 0 AND LtdInformado = 0 THEN 1 ELSE 0 END)) AS CuentasSinNingunLtd,
       SUM(CONVERT(BIGINT, PlusNoNumerico)) AS CuentasConLtdPlusNoNumerico,
       SUM(CONVERT(BIGINT, FeriaNoNumerico)) AS CuentasConLtdFeriaNoNumerico,
       SUM(CONVERT(BIGINT, LtdNoNumerico)) AS CuentasConLtdNoNumerico,
       MIN(PlusMin) AS LtdPlusMin, MAX(PlusMax) AS LtdPlusMax,
       MIN(FeriaMin) AS LtdFeriaMin, MAX(FeriaMax) AS LtdFeriaMax,
       MIN(LtdMin) AS LtdMin, MAX(LtdMax) AS LtdMax
FROM por_cuenta;
GO

/* 4. Castigo 124/144: fracción de campaña y cruce de operación con SAC.
   El cruce replica el relleno a 20 dígitos usado por Documentos, con TRY_CONVERT
   para informar operaciones no numéricas en vez de abortar el diagnóstico.
*/
;WITH base AS (
    SELECT IdCartera, LTRIM(RTRIM(CONVERT(NVARCHAR(80), DNI))) COLLATE DATABASE_DEFAULT AS DNI
    FROM score.vw_BaseTrabajo WHERE IdCartera IN (124, 144)
    GROUP BY IdCartera, LTRIM(RTRIM(CONVERT(NVARCHAR(80), DNI))) COLLATE DATABASE_DEFAULT
), asignacion AS (
    SELECT 124 AS IdCartera, TRY_CONVERT(BIGINT, a.Operacion) AS OperacionNumero,
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.Porcent_Camp))), N'') AS PorcentCampTexto,
           CASE WHEN NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.Porcent_Camp))), N'') IS NOT NULL
                THEN TRY_CONVERT(DECIMAL(38, 8), a.Porcent_Camp) END AS PorcentCamp
    FROM Desarrollo.dbo.COMPARTAMOS_CASTIGO AS a
    INNER JOIN base AS b ON b.IdCartera = 124
        AND b.DNI = LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.NumDoc))) COLLATE DATABASE_DEFAULT
    UNION ALL
    SELECT 144, TRY_CONVERT(BIGINT, a.Operacion),
           NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.Porcent_Camp))), N''),
           CASE WHEN NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), a.Porcent_Camp))), N'') IS NOT NULL
                THEN TRY_CONVERT(DECIMAL(38, 8), a.Porcent_Camp) END
    FROM Desarrollo.dbo.COMPARTAMOS_GRUPAL_CASTIGO AS a
    INNER JOIN base AS b ON b.IdCartera = 144
        AND b.DNI = LTRIM(RTRIM(CONVERT(NVARCHAR(80), a.NumDoc))) COLLATE DATABASE_DEFAULT
), sac AS (
    SELECT LTRIM(RTRIM(CONVERT(NVARCHAR(40), [Cod Operación]))) COLLATE DATABASE_DEFAULT AS Operacion20,
           COUNT_BIG(*) AS FilasSac,
           SUM(CONVERT(BIGINT, CASE WHEN [Deuda_Total ] IS NOT NULL THEN 1 ELSE 0 END)) AS FilasConDeuda
    FROM Desarrollo.dbo.SAC_CAR_BIZNESCOB
    GROUP BY LTRIM(RTRIM(CONVERT(NVARCHAR(40), [Cod Operación]))) COLLATE DATABASE_DEFAULT
)
SELECT a.IdCartera, COUNT_BIG(*) AS FilasAsignacion,
       COUNT(DISTINCT a.OperacionNumero) AS OperacionesNumericasDistintas,
       SUM(CONVERT(BIGINT, CASE WHEN a.OperacionNumero IS NULL THEN 1 ELSE 0 END)) AS OperacionesNoConvertibles,
       SUM(CONVERT(BIGINT, CASE WHEN a.PorcentCampTexto IS NULL THEN 1 ELSE 0 END)) AS PorcentCampNuloOVacio,
       SUM(CONVERT(BIGINT, CASE WHEN a.PorcentCampTexto IS NOT NULL AND a.PorcentCamp IS NULL THEN 1 ELSE 0 END)) AS PorcentCampNoNumerico,
       MIN(a.PorcentCamp) AS PorcentCampMin,
       MAX(a.PorcentCamp) AS PorcentCampMax,
       SUM(CONVERT(BIGINT, CASE WHEN a.PorcentCamp < 0 OR a.PorcentCamp > 1 THEN 1 ELSE 0 END)) AS FueraDeCeroAUno,
       SUM(CONVERT(BIGINT, CASE WHEN s.Operacion20 IS NOT NULL THEN 1 ELSE 0 END)) AS FilasConCruceSac,
       SUM(CONVERT(BIGINT, CASE WHEN s.Operacion20 IS NULL THEN 1 ELSE 0 END)) AS FilasSinCruceSac,
       SUM(CONVERT(BIGINT, CASE WHEN s.FilasSac > 1 THEN 1 ELSE 0 END)) AS FilasConCruceSacAmbiguo,
       SUM(CONVERT(BIGINT, CASE WHEN s.FilasConDeuda > 0 THEN 1 ELSE 0 END)) AS FilasConDeudaSac
FROM asignacion AS a
LEFT JOIN sac AS s ON s.Operacion20 = CASE WHEN a.OperacionNumero IS NOT NULL
    THEN RIGHT(REPLICATE('0', 20) + CONVERT(VARCHAR(20), a.OperacionNumero), 20) END
GROUP BY a.IdCartera
ORDER BY a.IdCartera;
GO
