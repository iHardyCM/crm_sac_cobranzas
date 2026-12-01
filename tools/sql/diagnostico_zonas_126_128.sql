/* C6 · Departamento de Vigente IND (126) y CCM (128). Solo lectura.
   Ejecutar Hardy en SSMS. No devuelve DNI ni datos individuales.
   Compara el ultimo corte disponible por cartera con la base de trabajo actual.
   Los conteos no prueban equivalencia de fechas entre ambas fuentes. */
USE CobAuto;
GO

-- 1. Mapeo instalado: la columna de origen y su nivel son metadatos; no son la llave del JOIN.
SELECT cc.IdCartera, cc.Campo, cc.Nivel, cc.Tabla, cc.Columna,
       N'BaseTrabajo.DNI = vista.DNI (texto recortado; ver score_telefonico_fase4.sql)' AS LlaveUsadaPorArmado
FROM score.CampoCartera AS cc
WHERE cc.IdCartera IN (126, 128)
  AND cc.Campo = N'DEPARTAMENTO'
ORDER BY cc.IdCartera;
GO

-- 2. Cobertura de las llaves candidatas. Exacta reproduce la conversion del armado.
--    Las otras dos son hipotesis de formato, no cambios propuestos.
WITH ultimos AS (
    SELECT ID_CARTERA, MAX(FECHA_CORTE) AS FECHA_CORTE
    FROM Compartamos_Vigente_Cobranzas.dbo.VW_COMPARTAMOS_VIGENTE_CLIENTE_BI_ANALITICO
    WHERE ID_CARTERA IN (126, 128) AND FECHA_CORTE <= CONVERT(date, GETDATE())
    GROUP BY ID_CARTERA
), base AS (
    SELECT DISTINCT b.IdCartera,
           NULLIF(LTRIM(RTRIM(CONVERT(varchar(20), b.DNI))), '') COLLATE DATABASE_DEFAULT AS DNI
    FROM score.vw_BaseTrabajo AS b
    WHERE b.IdCartera IN (126, 128)
), fuente AS (
    SELECT DISTINCT c.ID_CARTERA AS IdCartera,
           NULLIF(LTRIM(RTRIM(CONVERT(varchar(20), c.DNI))), '') COLLATE DATABASE_DEFAULT AS DNI,
           CASE WHEN NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(200), c.DEPARTAMENTO))), N'') IS NULL
                THEN 0 ELSE 1 END AS TieneDepartamento
    FROM Compartamos_Vigente_Cobranzas.dbo.VW_COMPARTAMOS_VIGENTE_CLIENTE_BI_ANALITICO AS c
    JOIN ultimos AS u ON u.ID_CARTERA = c.ID_CARTERA AND u.FECHA_CORTE = c.FECHA_CORTE
), base_llaves AS (
    SELECT b.IdCartera, b.DNI, v.Candidata, v.Llave
    FROM base AS b
    CROSS APPLY (VALUES
        (N'DNI exacto (armado actual)', b.DNI),
        (N'DNI rellenado a 8', CASE WHEN LEN(b.DNI) BETWEEN 1 AND 8 THEN RIGHT('00000000' + b.DNI, 8) END),
        (N'DNI numerico', CONVERT(varchar(20), TRY_CONVERT(bigint, b.DNI)))
    ) AS v(Candidata, Llave)
), fuente_llaves AS (
    SELECT f.IdCartera, f.DNI, f.TieneDepartamento, v.Candidata, v.Llave
    FROM fuente AS f
    CROSS APPLY (VALUES
        (N'DNI exacto (armado actual)', f.DNI),
        (N'DNI rellenado a 8', CASE WHEN LEN(f.DNI) BETWEEN 1 AND 8 THEN RIGHT('00000000' + f.DNI, 8) END),
        (N'DNI numerico', CONVERT(varchar(20), TRY_CONVERT(bigint, f.DNI)))
    ) AS v(Candidata, Llave)
)
SELECT b.IdCartera, b.Candidata, u.FECHA_CORTE AS CorteFuente,
       COUNT(DISTINCT b.DNI) AS DniBaseConLlave,
       COUNT(DISTINCT f.DNI) AS DniFuenteQueCruzan,
       COUNT(DISTINCT CASE WHEN f.DNI IS NOT NULL THEN b.DNI END) AS DniBaseQueCruzan,
       COUNT(DISTINCT CASE WHEN f.TieneDepartamento = 1 THEN b.DNI END) AS DniBaseQueCruzanConDepartamento
FROM base_llaves AS b
LEFT JOIN fuente_llaves AS f
  ON f.IdCartera = b.IdCartera AND f.Candidata = b.Candidata
 AND f.Llave = b.Llave AND f.Llave IS NOT NULL
LEFT JOIN ultimos AS u ON u.ID_CARTERA = b.IdCartera
WHERE b.Llave IS NOT NULL
GROUP BY b.IdCartera, b.Candidata, u.FECHA_CORTE
ORDER BY b.IdCartera, b.Candidata;
GO

-- 3. Cobertura que quedo guardada en score para contrastarla con la fuente.
SELECT b.IdCartera,
       COUNT(DISTINCT b.DNI) AS DniBase,
       COUNT(DISTINCT CASE WHEN d.DNI IS NOT NULL THEN b.DNI END) AS DniConDepartamentoGuardado
FROM score.vw_BaseTrabajo AS b
LEFT JOIN score.vw_DatoCliente AS d
  ON d.IdCartera = b.IdCartera AND d.DNI = b.DNI AND d.Campo = N'DEPARTAMENTO'
WHERE b.IdCartera IN (126, 128)
GROUP BY b.IdCartera
ORDER BY b.IdCartera;
GO
