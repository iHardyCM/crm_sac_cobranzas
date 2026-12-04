/* =====================================================================================
   score_telefonico_fase23d_ubicacion_faltante.sql · 04/12/2026
   Completa la ubicación que falta en el corte de la cartera con los datos complementarios.

   Por qué (resultados_fase23c.txt): 126 y 128 traen DEPARTAMENTO de su propio corte
   (VW_COMPARTAMOS_VIGENTE_CLIENTE_BI_ANALITICO), pero solo para 118 de ~3.900 clientes (126) y 38 (128).
   Como en la fase 23 "el corte gana", el resto quedaba sin departamento y la zona restringida no los alcanza.

   Regla nueva, solo para DEPARTAMENTO, PROVINCIA y DISTRITO:
     - si la cartera toma el campo de su corte y el cliente TIENE el dato → se usa el del corte (sin cambio);
     - si el cliente NO lo tiene en el corte → se completa con el complementario.
   Los demás campos (entidades reportantes, situación laboral) siguen igual.

   Para saber qué filas puso el complementario (y poder rehacerlas sin duplicar) se agrega a
   score.BaseTrabajoDato la columna Origen (NULL = corte; 'COMPLEMENTARIO' = esta fase y la 23).
   Es una columna que admite NULL: SQL Server la agrega sin reescribir la tabla. El armado de la fase 4
   inserta con lista de columnas, así que no le afecta.

   Bloques: 1 columna · 2 procedimiento · 3 SIMULACIÓN (solo lectura: cuánto se completa y cuántos
   clientes más quedan en zona restringida) · 4 aplicar · 5 verificación.
   Si la simulación no te convence, no corras los bloques 4 y 5: los bloques 1 y 2 no cambian datos.
   ===================================================================================== */
USE CobAuto;
GO
SET NOCOUNT ON;
GO

/* ---------- Bloque 1 · columna Origen ---------- */
IF COL_LENGTH('score.BaseTrabajoDato', 'Origen') IS NULL
    ALTER TABLE score.BaseTrabajoDato ADD Origen VARCHAR(20) NULL;
GO

/* ---------- Bloque 2 · agregar complementarios (reemplaza al de la fase 23) ---------- */
CREATE OR ALTER PROCEDURE score.sp_AgregarDatoComplementario
    @IdCartera INT,
    @Simular   BIT = 0
AS
BEGIN
    SET NOCOUNT ON;
    CREATE TABLE #cli (DNI VARCHAR(20) COLLATE DATABASE_DEFAULT PRIMARY KEY);
    INSERT INTO #cli (DNI)
    SELECT DNI COLLATE DATABASE_DEFAULT FROM score.TelefonoUniverso WHERE IdCartera = @IdCartera
    UNION
    SELECT DNI COLLATE DATABASE_DEFAULT FROM score.BaseTrabajoCliente WHERE IdCartera = @IdCartera;

    CREATE TABLE #nuevo (DNI VARCHAR(20) COLLATE DATABASE_DEFAULT, Campo VARCHAR(60) COLLATE DATABASE_DEFAULT,
                         Valor NVARCHAR(200), ValorNum DECIMAL(18, 4), FechaFuente DATE, Tipo VARCHAR(12));

    ;WITH v AS (
        SELECT x.DNI, k.Campo, k.Valor, k.ValorNum,
               CASE WHEN x.Codmes BETWEEN 190001 AND 299912 THEN DATEFROMPARTS(x.Codmes / 100, x.Codmes % 100, 1) END AS FechaFuente
        FROM #cli AS c
        JOIN score.DatoComplementario AS x ON x.DNI = c.DNI
        CROSS APPLY (VALUES
            ('DEPARTAMENTO',          CONVERT(NVARCHAR(200), x.Departamento), CONVERT(DECIMAL(18, 4), NULL)),
            ('PROVINCIA',             CONVERT(NVARCHAR(200), x.Provincia),    NULL),
            ('DISTRITO',              CONVERT(NVARCHAR(200), x.Distrito),     NULL),
            ('ENTIDADES_REPORTANTES', CONVERT(NVARCHAR(200), x.EntidadesReportantes), CONVERT(DECIMAL(18, 4), x.EntidadesReportantes)),
            ('SITUACION_LABORAL',     CONVERT(NVARCHAR(200), x.SituacionLaboral), NULL)
        ) AS k (Campo, Valor, ValorNum)
        WHERE k.Valor IS NOT NULL
    )
    INSERT INTO #nuevo (DNI, Campo, Valor, ValorNum, FechaFuente, Tipo)
    -- a) campos que la cartera toma enteros del complementario (fase 23)
    SELECT v.DNI, v.Campo, v.Valor, v.ValorNum, v.FechaFuente, 'CAMPO'
    FROM v
    JOIN score.CampoCartera AS cc ON cc.Campo = v.Campo AND cc.IdCartera = @IdCartera
                                 AND cc.Tabla = N'score.DatoComplementario'
    UNION ALL
    -- b) ubicación de su corte que le falta al cliente (fase 23d)
    SELECT v.DNI, v.Campo, v.Valor, v.ValorNum, v.FechaFuente, 'COMPLETA'
    FROM v
    JOIN score.CampoCartera AS cc ON cc.Campo = v.Campo AND cc.IdCartera = @IdCartera
                                 AND ISNULL(cc.Tabla, N'') <> N'score.DatoComplementario'
    WHERE v.Campo IN ('DEPARTAMENTO', 'PROVINCIA', 'DISTRITO')
      AND NOT EXISTS (SELECT 1 FROM score.BaseTrabajoDato AS d
                      WHERE d.IdCartera = @IdCartera AND d.DNI = v.DNI AND d.Campo = v.Campo
                        AND d.Origen IS NULL AND NULLIF(LTRIM(RTRIM(d.Valor)), N'') IS NOT NULL);

    IF @Simular = 1
    BEGIN
        SELECT @IdCartera AS IdCartera, Tipo, Campo, COUNT(*) AS Filas FROM #nuevo GROUP BY Tipo, Campo ORDER BY Tipo, Campo;
        RETURN;
    END;

    BEGIN TRAN;
        -- lo que dejó el complementario antes: marcado (Origen) o, de la fase 23, por el mapeo de la cartera
        DELETE FROM score.BaseTrabajoDato WHERE IdCartera = @IdCartera AND Origen = 'COMPLEMENTARIO';
        DELETE d
        FROM score.BaseTrabajoDato AS d
        JOIN score.CampoCartera AS cc ON cc.Campo = d.Campo AND cc.IdCartera = d.IdCartera
                                     AND cc.Tabla = N'score.DatoComplementario'
        WHERE d.IdCartera = @IdCartera;

        INSERT INTO score.BaseTrabajoDato (IdCartera, DNI, Campo, Cuenta, Valor, ValorNum, FechaFuente, Origen)
        SELECT @IdCartera, DNI, Campo, NULL, Valor, ValorNum, FechaFuente, 'COMPLEMENTARIO' FROM #nuevo;
        DECLARE @filas INT = @@ROWCOUNT;
    COMMIT;
    SELECT @IdCartera AS IdCartera, @filas AS FilasAgregadas,
           (SELECT COUNT(*) FROM #nuevo WHERE Tipo = 'COMPLETA') AS UbicacionCompletada;
END;
GO

/* ---------- Bloque 3 · SIMULACIÓN (solo lectura) ----------
   Por cartera: cuántos clientes reciben ubicación del complementario porque su corte no la trae, y cuántos
   de ellos caen en una zona restringida activa (son los que hoy se están quedando en el generador). */
PRINT '=== Clientes sin departamento en su corte que se completarían, y cuántos caen en zona restringida ===';
;WITH cli AS (
    SELECT IdCartera, DNI COLLATE DATABASE_DEFAULT AS DNI FROM score.TelefonoUniverso
    UNION
    SELECT IdCartera, DNI COLLATE DATABASE_DEFAULT FROM score.BaseTrabajoCliente
),
falta AS (
    SELECT c.IdCartera, c.DNI, x.Departamento, x.Provincia, x.Distrito
    FROM cli AS c
    JOIN score.CampoCartera AS cc ON cc.IdCartera = c.IdCartera AND cc.Campo = 'DEPARTAMENTO'
                                 AND ISNULL(cc.Tabla, N'') <> N'score.DatoComplementario'
    JOIN score.DatoComplementario AS x ON x.DNI = c.DNI
    WHERE x.Departamento IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM score.BaseTrabajoDato AS d
                      WHERE d.IdCartera = c.IdCartera AND d.DNI = c.DNI AND d.Campo = 'DEPARTAMENTO'
                        AND ISNULL(d.Origen, '') <> 'COMPLEMENTARIO'
                        AND NULLIF(LTRIM(RTRIM(d.Valor)), N'') IS NOT NULL)
)
SELECT f.IdCartera,
       COUNT(*) AS SeCompletanConDepartamento,
       SUM(CASE WHEN zr.IdZona IS NOT NULL THEN 1 ELSE 0 END) AS NuevosEnZonaRestringida
FROM falta AS f
OUTER APPLY (
    SELECT TOP (1) z.IdZona
    FROM score.ZonaRestringida AS z
    WHERE z.Activo = 1 AND z.Desde <= CAST(GETDATE() AS DATE)
      AND (z.Hasta IS NULL OR z.Hasta >= CAST(GETDATE() AS DATE))
      AND (z.AplicaTodas = 1 OR EXISTS (SELECT 1 FROM score.ZonaRestringidaCartera AS zc
                                        WHERE zc.IdZona = z.IdZona AND zc.IdCartera = f.IdCartera))
      AND ((z.Nivel = 'DEPARTAMENTO' AND f.Departamento COLLATE Latin1_General_CI_AI = z.Valor COLLATE Latin1_General_CI_AI)
        OR (z.Nivel = 'PROVINCIA'    AND f.Provincia    COLLATE Latin1_General_CI_AI = z.Valor COLLATE Latin1_General_CI_AI)
        OR (z.Nivel = 'DISTRITO'     AND f.Distrito     COLLATE Latin1_General_CI_AI = z.Valor COLLATE Latin1_General_CI_AI))
) AS zr
GROUP BY f.IdCartera
ORDER BY f.IdCartera;
GO

/* ---------- Bloque 4 · aplicar a todas las carteras ---------- */
EXEC score.sp_DespuesDeArmar @IdCartera = NULL;
GO

/* ---------- Bloque 5 · verificación (solo lectura) ---------- */
PRINT '=== Departamento por cartera: del corte y completado con complementario ===';
SELECT e.IdCartera,
       SUM(CASE WHEN d.Origen IS NULL THEN 1 ELSE 0 END)              AS DelCorte,
       SUM(CASE WHEN d.Origen = 'COMPLEMENTARIO' THEN 1 ELSE 0 END)   AS DelComplementario
FROM score.BaseTrabajoEstado AS e
LEFT JOIN score.BaseTrabajoDato AS d ON d.IdCartera = e.IdCartera AND d.Campo = 'DEPARTAMENTO'
GROUP BY e.IdCartera
ORDER BY e.IdCartera;

PRINT '=== Duplicados (debe salir vacío): un cliente con dos departamentos ===';
SELECT TOP (20) IdCartera, DNI, COUNT(*) AS Filas
FROM score.BaseTrabajoDato
WHERE Campo = 'DEPARTAMENTO' AND Cuenta IS NULL
GROUP BY IdCartera, DNI
HAVING COUNT(*) > 1;

PRINT '=== Zona restringida: clientes excluidos por cartera (antes: 126 = 15, 128 = 5) ===';
SELECT IdCartera, COUNT(DISTINCT DNI) AS ClientesExcluidos
FROM score.vw_ClienteZonaRestringida
GROUP BY IdCartera
ORDER BY IdCartera;
GO
