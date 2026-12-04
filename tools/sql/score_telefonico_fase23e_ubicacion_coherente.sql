/* =====================================================================================
   score_telefonico_fase23e_ubicacion_coherente.sql · 04/12/2026
   Ajuste a la fase 23d (resultados del 04/12, 17:01).

   148 trae DEPARTAMENTO en su corte, pero casi nunca PROVINCIA ni DISTRITO: la fase 23d completó 19.859
   filas de provincia y distrito con el complementario. Si el complementario ubica al cliente en otro
   departamento, el cliente quedaría con departamento del corte (p. ej. LIMA) y provincia de otro lado
   (p. ej. PIURA): un filtro o una zona por provincia lo trataría mal.

   Regla nueva: provincia y distrito del complementario se completan solo si el cliente no tiene departamento
   en su corte, o si el departamento del complementario es el mismo (sin tildes ni mayúsculas).

   Bloques: 1 simulación (solo lectura) · 2 procedimiento · 3 aplicar a todas las carteras (sin recargar
   score.DatoComplementario) · 4 verificación.
   ===================================================================================== */
USE CobAuto;
GO
SET NOCOUNT ON;
GO

/* ---------- Bloque 1 · SIMULACIÓN: provincias y distritos completados hoy que contradicen el departamento del corte ---------- */
PRINT '=== Filas de provincia/distrito del complementario que se quitarían, por cartera ===';
SELECT c.IdCartera, c.Campo, COUNT(*) AS FilasQueSeQuitan
FROM score.BaseTrabajoDato AS c
JOIN score.BaseTrabajoDato AS d ON d.IdCartera = c.IdCartera AND d.DNI = c.DNI AND d.Campo = 'DEPARTAMENTO'
                               AND d.Origen IS NULL AND NULLIF(LTRIM(RTRIM(d.Valor)), N'') IS NOT NULL
JOIN score.DatoComplementario AS x ON x.DNI = c.DNI
WHERE c.Origen = 'COMPLEMENTARIO' AND c.Campo IN ('PROVINCIA', 'DISTRITO')
  AND LTRIM(RTRIM(d.Valor)) COLLATE Latin1_General_CI_AI <> ISNULL(x.Departamento, N'') COLLATE Latin1_General_CI_AI
GROUP BY c.IdCartera, c.Campo
ORDER BY c.IdCartera, c.Campo;
GO

/* ---------- Bloque 2 · procedimiento ---------- */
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
                        AND d.Origen IS NULL AND NULLIF(LTRIM(RTRIM(d.Valor)), N'') IS NOT NULL)
      -- fase 23e: provincia y distrito solo si no contradicen el departamento del corte
      AND (v.Campo = 'DEPARTAMENTO' OR NOT EXISTS (
              SELECT 1 FROM score.BaseTrabajoDato AS d
              JOIN score.DatoComplementario AS x2 ON x2.DNI = v.DNI
              WHERE d.IdCartera = @IdCartera AND d.DNI = v.DNI AND d.Campo = 'DEPARTAMENTO'
                AND d.Origen IS NULL AND NULLIF(LTRIM(RTRIM(d.Valor)), N'') IS NOT NULL
                AND LTRIM(RTRIM(d.Valor)) COLLATE Latin1_General_CI_AI
                    <> ISNULL(x2.Departamento, N'') COLLATE Latin1_General_CI_AI));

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

/* ---------- Bloque 3 · aplicar a todas las carteras ---------- */
DECLARE @id INT;
DECLARE c CURSOR LOCAL FAST_FORWARD FOR SELECT IdCartera FROM score.BaseTrabajoEstado ORDER BY IdCartera;
OPEN c; FETCH NEXT FROM c INTO @id;
WHILE @@FETCH_STATUS = 0
BEGIN
    EXEC score.sp_AgregarDatoComplementario @IdCartera = @id;
    FETCH NEXT FROM c INTO @id;
END;
CLOSE c; DEALLOCATE c;
GO

/* ---------- Bloque 4 · verificación (solo lectura) ---------- */
PRINT '=== Ubicación completada con el complementario, por cartera y campo ===';
SELECT d.IdCartera, d.Campo, COUNT(*) AS Filas
FROM score.BaseTrabajoDato AS d
JOIN score.CampoCartera AS cc ON cc.IdCartera = d.IdCartera AND cc.Campo = d.Campo
                             AND ISNULL(cc.Tabla, N'') <> N'score.DatoComplementario'
WHERE d.Origen = 'COMPLEMENTARIO'
GROUP BY d.IdCartera, d.Campo
ORDER BY d.IdCartera, d.Campo;

PRINT '=== Contradicciones restantes (debe salir vacío) ===';
SELECT TOP (20) c.IdCartera, c.DNI, d.Valor AS DepartamentoCorte, x.Departamento AS DepartamentoComplementario, c.Campo, c.Valor
FROM score.BaseTrabajoDato AS c
JOIN score.BaseTrabajoDato AS d ON d.IdCartera = c.IdCartera AND d.DNI = c.DNI AND d.Campo = 'DEPARTAMENTO'
                               AND d.Origen IS NULL AND NULLIF(LTRIM(RTRIM(d.Valor)), N'') IS NOT NULL
JOIN score.DatoComplementario AS x ON x.DNI = c.DNI
WHERE c.Origen = 'COMPLEMENTARIO' AND c.Campo IN ('PROVINCIA', 'DISTRITO')
  AND LTRIM(RTRIM(d.Valor)) COLLATE Latin1_General_CI_AI <> ISNULL(x.Departamento, N'') COLLATE Latin1_General_CI_AI;

PRINT '=== Zona restringida: clientes excluidos por cartera ===';
SELECT IdCartera, COUNT(DISTINCT DNI) AS ClientesExcluidos
FROM score.vw_ClienteZonaRestringida
GROUP BY IdCartera
ORDER BY IdCartera;
GO
