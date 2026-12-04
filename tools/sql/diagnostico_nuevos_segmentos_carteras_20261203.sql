/* Solo lectura, 03/12/2026. Cobertura de datos del cliente para la condición
   "Cliente nuevo en el mes = Solo" en todas las carteras del generador.
   La cohorte usa la misma regla de score.TelefonoAtributoHist que el generador.
   Excluye lista negra; los conteos de pantalla también excluyen descartados y zonas.
*/
USE CobAuto;
SET NOCOUNT ON;

SELECT DISTINCT u.IdCartera, u.DNI COLLATE DATABASE_DEFAULT AS DNI
INTO #nuevos
FROM score.TelefonoUniverso AS u
JOIN score.BaseTrabajoEstado AS e ON e.IdCartera = u.IdCartera
WHERE u.ExcluidoListaNegra = 0
  AND EXISTS (
      SELECT 1 FROM score.TelefonoAtributoHist AS h0
      WHERE h0.IdCartera = u.IdCartera
        AND h0.Desde < DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)
  )
  AND NOT EXISTS (
      SELECT 1 FROM score.TelefonoAtributoHist AS h
      WHERE h.IdCartera = u.IdCartera AND h.DNI = u.DNI
        AND h.Desde < DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)
        AND (h.Hasta IS NULL OR h.Hasta >= DATEADD(MONTH, -1, DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)))
  );
CREATE UNIQUE CLUSTERED INDEX IX_nuevos ON #nuevos (IdCartera, DNI);

SELECT DISTINCT d.IdCartera, d.DNI COLLATE DATABASE_DEFAULT AS DNI
INTO #con_dato
FROM score.BaseTrabajoDato AS d
JOIN #nuevos AS n ON n.IdCartera = d.IdCartera AND n.DNI = d.DNI;
CREATE UNIQUE CLUSTERED INDEX IX_con_dato ON #con_dato (IdCartera, DNI);

SELECT e.IdCartera, e.FechaCorteFuente, e.FechaArmado,
       e.ClientesFuente, e.ClientesUniverso, e.UniversoSinDato,
       COUNT(n.DNI) AS ClientesNuevos,
       SUM(CASE WHEN n.DNI IS NOT NULL AND b.DNI IS NOT NULL THEN 1 ELSE 0 END) AS NuevosEnBase,
       SUM(CASE WHEN n.DNI IS NOT NULL AND b.DNI IS NULL THEN 1 ELSE 0 END) AS NuevosSinBase,
       SUM(CASE WHEN n.DNI IS NOT NULL AND d.DNI IS NOT NULL THEN 1 ELSE 0 END) AS NuevosConDato,
       SUM(CASE WHEN n.DNI IS NOT NULL AND d.DNI IS NULL THEN 1 ELSE 0 END) AS NuevosSinDato
FROM score.BaseTrabajoEstado AS e
LEFT JOIN #nuevos AS n ON n.IdCartera = e.IdCartera
LEFT JOIN score.BaseTrabajoCliente AS b ON b.IdCartera = n.IdCartera AND b.DNI = n.DNI
LEFT JOIN #con_dato AS d ON d.IdCartera = n.IdCartera AND d.DNI = n.DNI
GROUP BY e.IdCartera, e.FechaCorteFuente, e.FechaArmado,
         e.ClientesFuente, e.ClientesUniverso, e.UniversoSinDato
ORDER BY e.IdCartera;

/* Brecha adicional de 128: determinar si sus clientes sin base están en el
   corte analítico vigente. No aplica a la cohorte de clientes nuevos. */
;WITH sin_base AS (
    SELECT DISTINCT u.DNI COLLATE DATABASE_DEFAULT AS DNI
    FROM score.TelefonoUniverso AS u
    WHERE u.IdCartera = 128 AND u.ExcluidoListaNegra = 0
      AND NOT EXISTS (
          SELECT 1 FROM score.BaseTrabajoCliente AS b
          WHERE b.IdCartera = 128 AND b.DNI = u.DNI
      )
), fuente AS (
    SELECT DISTINCT c.DNI COLLATE DATABASE_DEFAULT AS DNI
    FROM Compartamos_Vigente_Cobranzas.dbo.VW_COMPARTAMOS_VIGENTE_CLIENTE_BI_ANALITICO AS c
    WHERE c.ID_CARTERA = 128
      AND c.FECHA_CORTE = (SELECT FechaCorteFuente FROM score.BaseTrabajoEstado WHERE IdCartera = 128)
)
SELECT COUNT(*) AS ClientesSinBase128,
       SUM(CASE WHEN f.DNI IS NOT NULL THEN 1 ELSE 0 END) AS EnCorteAnalitico,
       SUM(CASE WHEN f.DNI IS NULL THEN 1 ELSE 0 END) AS FueraCorteAnalitico
FROM sin_base AS s LEFT JOIN fuente AS f ON f.DNI = s.DNI;

/* Candidatos de 144: existen en la asignación de diciembre aunque el corte
   publicado que lee el generador siga en noviembre. */
;WITH fuente AS (
    SELECT DISTINCT LTRIM(RTRIM(CONVERT(VARCHAR(20), NumDoc))) COLLATE DATABASE_DEFAULT AS DNI
    FROM Desarrollo.dbo.compartamos_grupal_castigo
    WHERE MesAsig >= DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)
      AND MesAsig < DATEADD(MONTH, 1, DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1))
)
SELECT COUNT(*) AS Nuevos144,
       SUM(CASE WHEN f.DNI IS NOT NULL THEN 1 ELSE 0 END) AS EnAsignacionActual,
       SUM(CASE WHEN f.DNI IS NULL THEN 1 ELSE 0 END) AS FueraAsignacionActual
FROM #nuevos AS n LEFT JOIN fuente AS f ON f.DNI = n.DNI
WHERE n.IdCartera = 144;
