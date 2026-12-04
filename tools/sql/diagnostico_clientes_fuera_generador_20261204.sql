/* =====================================================================================
   diagnostico_clientes_fuera_generador_20261204.sql · SOLO LECTURA
   ¿Qué clientes activos de cada cartera no aparecen en el generador de bases, y por qué?

   El generador solo trae clientes con al menos un celular marcable (score.vw_BaseTrabajo) y aplica siempre
   dos pasos: "Sin descartados" y "Sin zona restringida". Este diagnóstico clasifica a TODOS los clientes
   activos de SISCOB (CLIENTE.Estado A/N) por el primer motivo que los deja fuera, en este orden:
     1. Sin celular en SISCOB (sin teléfonos o solo fijos): no están en score.TelefonoUniverso
     2. Todos sus celulares en lista negra
     3. Sin score (entraron después de la última actualización de la cartera)
     4. Todos sus celulares descartados (2 o más equivocados después del último CEF)
     5. Zona restringida (Piura, Tumbes…)
     6. En el generador
   Solo conteos, sin DNI.
   ===================================================================================== */
USE CobAuto;
GO

IF OBJECT_ID('tempdb..#act') IS NOT NULL DROP TABLE #act;
SELECT DISTINCT cl.IdCartera, LTRIM(RTRIM(cl.Dni)) COLLATE DATABASE_DEFAULT AS DNI
INTO #act
FROM SISCOB.dbo.CLIENTE AS cl WITH (NOLOCK)
WHERE UPPER(LTRIM(RTRIM(ISNULL(cl.Estado, '')))) IN ('A', 'N')
  AND cl.IdCartera IN (SELECT IdCartera FROM score.BaseTrabajoEstado);
CREATE CLUSTERED INDEX IX_act ON #act (IdCartera, DNI);

;WITH ult AS (SELECT IdCartera, MAX(FechaCorte) AS FechaCorte FROM score.TelefonoScore GROUP BY IdCartera),
uni AS (
    SELECT IdCartera, DNI, COUNT(*) AS Celulares,
           SUM(CASE WHEN ExcluidoListaNegra = 0 THEN 1 ELSE 0 END) AS Marcables
    FROM score.TelefonoUniverso GROUP BY IdCartera, DNI
),
sco AS (
    SELECT s.IdCartera, s.DNI, COUNT(*) AS ConScore, SUM(CASE WHEN s.Descartado = 0 THEN 1 ELSE 0 END) AS NoDescartados
    FROM score.TelefonoScore AS s
    JOIN ult ON ult.IdCartera = s.IdCartera AND ult.FechaCorte = s.FechaCorte
    GROUP BY s.IdCartera, s.DNI
),
clasif AS (
    SELECT a.IdCartera,
           CASE WHEN u.DNI IS NULL THEN '1. Sin celular en SISCOB (sin teléfonos o solo fijos)'
                WHEN u.Marcables = 0 THEN '2. Todos sus celulares en lista negra'
                WHEN s.DNI IS NULL THEN '3. Sin score (llegó después de la última actualización)'
                WHEN s.NoDescartados = 0 THEN '4. Todos sus celulares descartados'
                WHEN EXISTS (SELECT 1 FROM score.vw_ClienteZonaRestringida AS z
                             WHERE z.IdCartera = a.IdCartera AND z.DNI = a.DNI) THEN '5. Zona restringida'
                ELSE '6. En el generador' END AS Motivo
    FROM #act AS a
    LEFT JOIN uni AS u ON u.IdCartera = a.IdCartera AND u.DNI = a.DNI
    LEFT JOIN sco AS s ON s.IdCartera = a.IdCartera AND s.DNI = a.DNI
)
SELECT IdCartera, Motivo, COUNT(*) AS Clientes,
       CAST(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY IdCartera) AS DECIMAL(5, 1)) AS Pct
FROM clasif
GROUP BY IdCartera, Motivo
ORDER BY IdCartera, Motivo;
GO
