/*
   Generador de bases: mostrar los segmentos cargados a los clientes del score vigente.

   El corte de Analytics (score.BaseTrabajoCliente) puede ir detrás de la asignación
   de SISCOB. Los datos propios de ese corte siguen intactos; solo cambia la
   condición que une los segmentos externos con las carteras de su entidad.

   Diagnóstico MiBanco 112, 03/12/2026 (solo lectura):
     Feria cargada: 7 182 DNI; 4 960 cruzan con BaseTrabajoCliente;
     7 017 están en el score vigente, incluidos 2 071 que hoy no reciben Feria.
   La vista continúa excluyendo clientes sin score vigente en esa cartera.

   Ejecutar después de revisar el diagnóstico y el corte actual. No modifica
   score.SegmentoCarga ni score.SegmentoCliente y no requiere recargar el Excel.
*/
USE CobAuto;
GO

IF OBJECT_ID(N'score.vw_DatoCliente', N'V') IS NULL
    THROW 51081, 'No existe score.vw_DatoCliente. Instalar primero la fase 8.', 1;
GO

CREATE OR ALTER VIEW score.vw_DatoCliente
AS
WITH ultimo_score AS (
    SELECT IdCartera, MAX(FechaCorte) AS FechaCorte
    FROM score.TelefonoScore
    GROUP BY IdCartera
)
SELECT d.IdCartera, d.DNI, d.Campo, d.Cuenta, d.Valor, d.ValorNum, d.FechaFuente
FROM score.BaseTrabajoDato AS d
UNION ALL
SELECT ec.IdCartera, s.DNI, s.Campo, CAST(NULL AS NVARCHAR(60)) AS Cuenta,
       CONVERT(NVARCHAR(200), s.Valor) AS Valor,
       TRY_CONVERT(DECIMAL(18, 4), s.Valor) AS ValorNum,
       CAST(k.FechaCarga AS DATE) AS FechaFuente
FROM score.SegmentoCarga AS k
INNER JOIN score.SegmentoCliente AS s ON s.IdCarga = k.IdCarga
INNER JOIN ControlCobranza.bl.EntidadCartera AS ec ON ec.IdEntidad = k.IdEntidad
INNER JOIN ultimo_score AS u ON u.IdCartera = ec.IdCartera
WHERE k.Estado = 'VIGENTE'
  AND EXISTS (
      SELECT 1
      FROM score.TelefonoScore AS t
      WHERE t.FechaCorte = u.FechaCorte
        AND t.IdCartera = ec.IdCartera
        AND t.DNI = s.DNI
  );
GO

-- Control: conteos por descuento de Feria, solo para clientes del score vigente.
SELECT Valor, COUNT(DISTINCT DNI) AS Clientes
FROM score.vw_DatoCliente
WHERE IdCartera = 112 AND Campo = N'DSCTO_FERIA'
GROUP BY Valor
ORDER BY Valor;
GO
