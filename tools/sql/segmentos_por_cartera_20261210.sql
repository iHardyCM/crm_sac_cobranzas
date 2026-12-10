/* =====================================================================================
   Generador de bases · segmentos POR CARTERA                                    (10/12/2026)
   Base: CobAuto (esquema score). Se puede volver a ejecutar completo.

   Pedido de Hardy: cada segmento que se sube es de UNA cartera. El clúster de Compartamos castigo
   individual (124) es otro scoring que el de castigo grupal (144); hasta hoy la carga era por entidad
   y el segmento se pegaba a todas las carteras de COMPARTAMOS, por eso el segundo archivo chocaba con
   el primero ("ya lo llena el segmento vigente ...").
   En los archivos del 10/12 hay 842 DNI que están en los dos clústeres; 541 traen un clúster distinto.

   Qué hace
     1. score.SegmentoCarga.IdCartera (NULL = carga antigua de toda la entidad, sigue funcionando igual).
     2. score.vw_DatoCliente: una carga con cartera solo se pega a esa cartera.
     3. Muestra las cargas vigentes (para ver cuál bloqueaba la carga del clúster).
     4. OPCIONAL (@APLICAR = 1): pasar una carga antigua de toda la entidad a una sola cartera.

   ORDEN: ejecutar este archivo ANTES de reiniciar el CRM con el código nuevo (el código escribe IdCartera).
   ===================================================================================== */
USE CobAuto;
GO

-- 1. Cartera de la carga
IF COL_LENGTH('score.SegmentoCarga', 'IdCartera') IS NULL
    ALTER TABLE score.SegmentoCarga ADD IdCartera INT NULL;
GO

-- 2. Vista que lee el generador (misma lógica del 03/12/2026 + cartera de la carga)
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
INNER JOIN ControlCobranza.bl.EntidadCartera AS ec
        ON ec.IdEntidad = k.IdEntidad
       AND (k.IdCartera IS NULL OR ec.IdCartera = k.IdCartera)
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

-- 3. Cargas vigentes: cartera, campos que llenan y carteras a las que hoy se pegan
SELECT k.IdCarga, e.Codigo AS Entidad, ISNULL(CONVERT(VARCHAR(10), k.IdCartera), 'TODAS') AS Cartera,
       k.Segmento, k.Periodo, k.Archivo, k.ClientesCargados, k.Usuario, k.FechaCarga,
       STUFF((SELECT DISTINCT ', ' + s.Campo FROM score.SegmentoCliente AS s WHERE s.IdCarga = k.IdCarga
              FOR XML PATH('')), 1, 2, '') AS Campos,
       STUFF((SELECT ', ' + CONVERT(VARCHAR(10), ec.IdCartera) FROM ControlCobranza.bl.EntidadCartera AS ec
              WHERE ec.IdEntidad = k.IdEntidad AND (k.IdCartera IS NULL OR ec.IdCartera = k.IdCartera)
              ORDER BY ec.IdCartera FOR XML PATH('')), 1, 2, '') AS SePegaA
FROM score.SegmentoCarga AS k
LEFT JOIN ControlCobranza.bl.Entidad AS e ON e.IdEntidad = k.IdEntidad
WHERE k.Estado = 'VIGENTE'
ORDER BY e.Codigo, k.IdCarga;
GO

/* 4. OPCIONAL: una carga antigua de toda la entidad pasa a ser de UNA cartera.
      Úsalo si, por ejemplo, el clúster de castigo individual ya se cargó antes de este cambio
      (en el resultado 3 aparece con Cartera = TODAS y SePegaA = 124, 126, 128, 133, 144).
      Primero con @APLICAR = 0: muestra qué cambia. Luego con @APLICAR = 1.
      Quita de score.CampoCartera las otras carteras de la entidad para esos campos SOLO si ninguna
      otra carga vigente los llena ahí (así el filtro deja de aparecer vacío en las otras carteras). */
DECLARE @ID_CARGA   INT = NULL;   -- p. ej. el IdCarga del clúster de castigo individual
DECLARE @ID_CARTERA INT = NULL;   -- p. ej. 124
DECLARE @APLICAR    BIT = 0;

IF @ID_CARGA IS NOT NULL
BEGIN
    DECLARE @IdEntidad INT, @Actual INT, @Estado VARCHAR(20);
    SELECT @IdEntidad = IdEntidad, @Actual = IdCartera, @Estado = Estado
    FROM score.SegmentoCarga WHERE IdCarga = @ID_CARGA;

    IF @IdEntidad IS NULL THROW 51101, 'No existe esa carga.', 1;
    IF @Estado <> 'VIGENTE' THROW 51102, 'La carga no está VIGENTE.', 1;
    IF @Actual IS NOT NULL THROW 51103, 'La carga ya tiene cartera.', 1;
    IF NOT EXISTS (SELECT 1 FROM ControlCobranza.bl.EntidadCartera WHERE IdEntidad = @IdEntidad AND IdCartera = @ID_CARTERA)
        THROW 51104, 'Esa cartera no pertenece a la entidad de la carga.', 1;

    IF OBJECT_ID('tempdb..#quitar') IS NOT NULL DROP TABLE #quitar;
    SELECT cc.Campo, cc.IdCartera
    INTO #quitar
    FROM score.CampoCartera AS cc
    INNER JOIN ControlCobranza.bl.EntidadCartera AS ec ON ec.IdCartera = cc.IdCartera AND ec.IdEntidad = @IdEntidad
    WHERE cc.Tabla = N'score.SegmentoCliente'
      AND cc.IdCartera <> @ID_CARTERA
      AND cc.Campo IN (SELECT DISTINCT Campo FROM score.SegmentoCliente WHERE IdCarga = @ID_CARGA)
      AND NOT EXISTS (   -- otra carga vigente que llena ese campo en esa cartera
          SELECT 1 FROM score.SegmentoCarga AS k2
          INNER JOIN score.SegmentoCliente AS s2 ON s2.IdCarga = k2.IdCarga AND s2.Campo = cc.Campo
          WHERE k2.Estado = 'VIGENTE' AND k2.IdCarga <> @ID_CARGA AND k2.IdEntidad = @IdEntidad
            AND (k2.IdCartera IS NULL OR k2.IdCartera = cc.IdCartera));

    SELECT 'Antes' AS Momento, @ID_CARGA AS IdCarga, 'TODAS' AS CarteraActual, @ID_CARTERA AS CarteraNueva,
           (SELECT COUNT(*) FROM #quitar) AS FiltrosQueSeQuitanDeOtrasCarteras;
    SELECT Campo, IdCartera AS CarteraDondeDejaDeAparecer FROM #quitar ORDER BY Campo, IdCartera;

    IF @APLICAR = 1
    BEGIN
        BEGIN TRANSACTION;
            UPDATE score.SegmentoCarga SET IdCartera = @ID_CARTERA WHERE IdCarga = @ID_CARGA AND IdCartera IS NULL;
            DELETE cc FROM score.CampoCartera AS cc
            INNER JOIN #quitar AS q ON q.Campo = cc.Campo AND q.IdCartera = cc.IdCartera;
        COMMIT;
        SELECT 'Aplicado' AS Momento, IdCarga, IdCartera, Segmento FROM score.SegmentoCarga WHERE IdCarga = @ID_CARGA;
    END
END
GO
