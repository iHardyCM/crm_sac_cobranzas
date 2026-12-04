/* Diagnóstico de solo lectura del 03/12/2026: cobertura de segmentos al filtrar
   clientes nuevos en Compartamos Castigo Individual (124), cruce noviembre/diciembre. */
USE CobAuto;
SET NOCOUNT ON;

SELECT IdCartera, Fuente, FechaCorteFuente, ClientesFuente, ClientesUniverso,
       UniversoSinDato, FilasDato, FechaArmado
FROM score.BaseTrabajoEstado
WHERE IdCartera = 124;

SELECT Campo, COUNT(*) AS Filas, COUNT(DISTINCT DNI) AS Clientes
FROM score.BaseTrabajoDato
WHERE IdCartera = 124
  AND Campo IN ('PRIORIDAD_BANCO', 'SEGMENTO', 'SEGMENTACION',
                'RANGO_MADURACION', 'CONDICION_SISCOB', 'RANGO_ENTIDADES')
GROUP BY Campo ORDER BY Campo;

;WITH nuevos AS (
    SELECT DISTINCT u.DNI COLLATE DATABASE_DEFAULT AS DNI
    FROM score.TelefonoUniverso AS u
    WHERE u.IdCartera = 124 AND u.ExcluidoListaNegra = 0
      AND EXISTS (
          SELECT 1 FROM score.TelefonoAtributoHist AS h0
          WHERE h0.IdCartera = 124
            AND h0.Desde < DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)
      )
      AND NOT EXISTS (
          SELECT 1 FROM score.TelefonoAtributoHist AS h
          WHERE h.IdCartera = 124 AND h.DNI = u.DNI
            AND h.Desde < DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)
            AND (h.Hasta IS NULL OR h.Hasta >= DATEADD(MONTH, -1, DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)))
      )
), segmento AS (
    SELECT DISTINCT DNI FROM score.BaseTrabajoDato
    WHERE IdCartera = 124 AND Campo = 'SEGMENTO'
)
SELECT COUNT(*) AS Nuevos,
       SUM(CASE WHEN b.DNI IS NOT NULL THEN 1 ELSE 0 END) AS EnBase,
       SUM(CASE WHEN b.DNI IS NULL THEN 1 ELSE 0 END) AS FueraBase,
       SUM(CASE WHEN d.DNI IS NOT NULL THEN 1 ELSE 0 END) AS ConSegmento
FROM nuevos AS n
LEFT JOIN score.BaseTrabajoCliente AS b ON b.IdCartera = 124 AND b.DNI = n.DNI
LEFT JOIN segmento AS d ON d.DNI = n.DNI;

SELECT PERIODO, COUNT(*) AS Cuentas, COUNT(DISTINCT DNI) AS Clientes,
       SUM(CASE WHEN SEGMENTO IS NOT NULL THEN 1 ELSE 0 END) AS ConSegmento,
       SUM(CASE WHEN SEGMENTACION IS NOT NULL THEN 1 ELSE 0 END) AS ConSegmentacion
FROM Compartamos_Castigo_Cobranzas.dbo.VW_CASTIGO_IND_ASIGNACION_BI_LIMPIA
WHERE PERIODO IN (202611, 202612)
GROUP BY PERIODO ORDER BY PERIODO DESC;

SELECT CONVERT(CHAR(7), FECHA_CORTE, 120) AS MesCorte,
       MAX(FECHA_CORTE) AS UltimoCorte, COUNT(*) AS Filas
FROM Compartamos_Castigo_Cobranzas.dbo.CASTIGO_IND_CLIENTE_BI_HISTORICO
WHERE FECHA_CORTE >= '2026-11-01'
GROUP BY CONVERT(CHAR(7), FECHA_CORTE, 120)
ORDER BY MesCorte DESC;

;WITH nuevos AS (
    SELECT DISTINCT u.DNI COLLATE DATABASE_DEFAULT AS DNI
    FROM score.TelefonoUniverso AS u
    WHERE u.IdCartera = 124 AND u.ExcluidoListaNegra = 0
      AND EXISTS (
          SELECT 1 FROM score.TelefonoAtributoHist AS h0
          WHERE h0.IdCartera = 124
            AND h0.Desde < DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)
      )
      AND NOT EXISTS (
          SELECT 1 FROM score.TelefonoAtributoHist AS h
          WHERE h.IdCartera = 124 AND h.DNI = u.DNI
            AND h.Desde < DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)
            AND (h.Hasta IS NULL OR h.Hasta >= DATEADD(MONTH, -1, DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)))
      )
), asignacion AS (
    SELECT DISTINCT LTRIM(RTRIM(CONVERT(VARCHAR(20), DNI))) COLLATE DATABASE_DEFAULT AS DNI
    FROM Compartamos_Castigo_Cobranzas.dbo.VW_CASTIGO_IND_ASIGNACION_BI_LIMPIA
    WHERE PERIODO = 202612
)
SELECT COUNT(*) AS Nuevos, SUM(CASE WHEN a.DNI IS NOT NULL THEN 1 ELSE 0 END) AS EnAsignacionDiciembre,
       SUM(CASE WHEN a.DNI IS NULL THEN 1 ELSE 0 END) AS FueraAsignacionDiciembre
FROM nuevos AS n LEFT JOIN asignacion AS a ON a.DNI = n.DNI;
