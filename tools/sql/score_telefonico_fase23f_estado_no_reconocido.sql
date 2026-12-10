/* =====================================================================================
   score_telefonico_fase23f_estado_no_reconocido.sql · 05/12/2026
   En el filtro "Situación laboral" del generador salían dos valores parecidos (MiBanco, 05/12):
     - "SIN DATO" (1): categoría de la fase 23c = el DNI tiene período de cobro en EsSalud pero un estado
       que no es A/C/D/P ni una palabra conocida;
     - "Sin dato" (32): el generador para clientes SIN datos complementarios.
   Se renombra la primera a "ESTADO NO RECONOCIDO" para que no se confundan. No cambia ninguna otra regla.
   Bloques: 1 procedimiento · 2 catálogo · 3 aplicar (recarga y agrega a todas las carteras) · 4 verificación.
   ===================================================================================== */
USE CobAuto;
GO
SET NOCOUNT ON;
GO

/* ---------- Bloque 1 · procedimiento (igual a la fase 23c salvo el nombre de la categoría) ---------- */
CREATE OR ALTER PROCEDURE score.sp_CargarDatoComplementario
    @Simular BIT = 0
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @fuentes TABLE (Orden INT, Base SYSNAME, Esquema SYSNAME, Tabla SYSNAME);
    INSERT INTO @fuentes VALUES
        (0, N'CobAuto',                       N'score', N'DatoComplementarioImportado'),
        (1, N'Compartamos_Castigo_Cobranzas', N'dbo',   N'Datos_Complementario_Grupal'),
        (2, N'Compartamos_Castigo_Cobranzas', N'dbo',   N'Datos_Complementarios_Ind'),
        (3, N'Compartamos_Vigente_Cobranzas', N'dbo',   N'Datos_Complementarios_csm'),
        (4, N'Compartamos_Vigente_Cobranzas', N'dbo',   N'Datos_Complementarios_ind'),
        (5, N'Compartamos_Vigente_Cobranzas', N'dbo',   N'Datos_Complementarios_ccm'),
        (6, N'Financiera_OH_Cobranzas',       N'dbo',   N'DATOS_COMPLEMENTARIOS'),
        (7, N'PROPIA_COBRANZAS',              N'dbo',   N'Datos_Complementarios_FOH'),
        (8, N'MiBanco_Cobranzas',             N'dbo',   N'Datos_Complementarios'),
        (9, N'LOS_ANDES_COBRANZAS',           N'dbo',   N'DATOS_COMPLEMENTARIOS');

    CREATE TABLE #src (DNI VARCHAR(20) COLLATE DATABASE_DEFAULT, Orden INT, Fuente NVARCHAR(200), Codmes INT,
                       Dep NVARCHAR(100), Prov NVARCHAR(100), Dist NVARCHAR(100), Ent INT, Cobro INT,
                       Estado NVARCHAR(40), Cod CHAR(1));
    DECLARE @avisos TABLE (Aviso NVARCHAR(400));

    DECLARE @orden INT, @base SYSNAME, @esq SYSNAME, @tabla SYSNAME, @obj NVARCHAR(400), @sql NVARCHAR(MAX),
            @faltan NVARCHAR(400);
    DECLARE c CURSOR LOCAL FAST_FORWARD FOR SELECT Orden, Base, Esquema, Tabla FROM @fuentes ORDER BY Orden;
    OPEN c; FETCH NEXT FROM c INTO @orden, @base, @esq, @tabla;
    WHILE @@FETCH_STATUS = 0
    BEGIN
        SET @obj = QUOTENAME(@base) + N'.' + QUOTENAME(@esq) + N'.' + QUOTENAME(@tabla);
        IF OBJECT_ID(@obj) IS NULL OR COL_LENGTH(@obj, 'DOCUMENTO') IS NULL
            INSERT INTO @avisos VALUES (@obj + N': no existe o no tiene DOCUMENTO; se omite.');
        ELSE
        BEGIN
            SET @faltan = NULL;
            SELECT @faltan = ISNULL(@faltan + N', ', N'') + k
            FROM (VALUES ('CODMES'), ('departamento'), ('provincia'), ('distrito'),
                         ('cantidad_empresas'), ('anio_mes_cobro'), ('ruc_estado')) AS x (k)
            WHERE COL_LENGTH(@obj, k) IS NULL;
            IF @faltan IS NOT NULL INSERT INTO @avisos VALUES (@obj + N': sin columnas ' + @faltan + N' (quedan vacías).');

            SET @sql = N'
            INSERT INTO #src (DNI, Orden, Fuente, Codmes, Dep, Prov, Dist, Ent, Cobro, Estado)
            SELECT CASE WHEN LEN(x.Doc) BETWEEN 1 AND 7 AND x.Doc NOT LIKE ''%[^0-9]%'' THEN RIGHT(''0000000'' + x.Doc, 8) ELSE x.Doc END,
                   @orden, @fuente, '
              + CASE WHEN COL_LENGTH(@obj, 'CODMES') IS NULL THEN N'NULL'
                     ELSE N'TRY_CONVERT(INT, TRY_CONVERT(DECIMAL(10, 0), LTRIM(RTRIM(CONVERT(VARCHAR(30), d.CODMES)))))' END + N',
                   ' + CASE WHEN COL_LENGTH(@obj, 'departamento') IS NULL THEN N'NULL'
                            ELSE N'NULLIF(UPPER(LTRIM(RTRIM(CONVERT(NVARCHAR(100), d.departamento)))), N'''')' END + N',
                   ' + CASE WHEN COL_LENGTH(@obj, 'provincia') IS NULL THEN N'NULL'
                            ELSE N'NULLIF(UPPER(LTRIM(RTRIM(CONVERT(NVARCHAR(100), d.provincia)))), N'''')' END + N',
                   ' + CASE WHEN COL_LENGTH(@obj, 'distrito') IS NULL THEN N'NULL'
                            ELSE N'NULLIF(UPPER(LTRIM(RTRIM(CONVERT(NVARCHAR(100), d.distrito)))), N'''')' END + N',
                   ' + CASE WHEN COL_LENGTH(@obj, 'cantidad_empresas') IS NULL THEN N'NULL'
                            ELSE N'TRY_CONVERT(INT, TRY_CONVERT(DECIMAL(10, 0), LTRIM(RTRIM(CONVERT(VARCHAR(30), d.cantidad_empresas)))))' END + N',
                   ' + CASE WHEN COL_LENGTH(@obj, 'anio_mes_cobro') IS NULL THEN N'NULL'
                            ELSE N'TRY_CONVERT(INT, TRY_CONVERT(DECIMAL(10, 0), LTRIM(RTRIM(CONVERT(VARCHAR(30), d.anio_mes_cobro)))))' END + N',
                   ' + CASE WHEN COL_LENGTH(@obj, 'ruc_estado') IS NULL THEN N'NULL'
                            ELSE N'NULLIF(UPPER(LTRIM(RTRIM(REPLACE(REPLACE(CONVERT(NVARCHAR(40), d.ruc_estado), NCHAR(160), N'' ''), NCHAR(9), N'' '')))), N'''')' END + N'
            FROM ' + @obj + N' AS d
            CROSS APPLY (SELECT LTRIM(RTRIM(CONVERT(VARCHAR(30), d.DOCUMENTO))) AS Doc) AS x
            WHERE NULLIF(x.Doc, '''') IS NOT NULL;';
            BEGIN TRY
                EXEC sp_executesql @sql, N'@orden INT, @fuente NVARCHAR(200)', @orden = @orden, @fuente = @obj;
            END TRY
            BEGIN CATCH
                INSERT INTO @avisos VALUES (@obj + N': ' + ERROR_MESSAGE());
            END CATCH;
        END;
        FETCH NEXT FROM c INTO @orden, @base, @esq, @tabla;
    END;
    CLOSE c; DEALLOCATE c;

    -- Estado a código: las tablas traen palabras (DEPENDIENTE...) y el exe/importador códigos (A, C, P)
    UPDATE #src SET Cod = CASE
        WHEN Estado IN (N'A', N'DEPENDIENTE', N'ACTIVO')  THEN 'A'
        WHEN Estado IN (N'C', N'D', N'CESADO')            THEN 'C'
        WHEN Estado IN (N'P', N'PENSIONISTA')             THEN 'P'
        WHEN Estado = N'INDEPENDIENTE'                    THEN 'I' END;

    INSERT INTO @avisos
    SELECT TOP (10) N'Estado no reconocido (queda ESTADO NO RECONOCIDO si tiene período): ' + Estado + N' · '
                    + CONVERT(NVARCHAR(12), COUNT(*)) + N' filas'
    FROM #src WHERE Estado IS NOT NULL AND Cod IS NULL
    GROUP BY Estado ORDER BY COUNT(*) DESC;

    ;WITH r AS (SELECT Fuente, Codmes, MAX(Cobro) AS Ref FROM #src GROUP BY Fuente, Codmes),
    u AS (
        SELECT s.*, r.Ref,
               ROW_NUMBER() OVER (PARTITION BY s.DNI ORDER BY ISNULL(s.Codmes, 0) DESC, s.Orden) AS rn
        FROM #src AS s
        JOIN r ON r.Fuente = s.Fuente AND (r.Codmes = s.Codmes OR (r.Codmes IS NULL AND s.Codmes IS NULL))
    )
    SELECT DNI, Fuente, Codmes, Dep, Prov, Dist, Ent, Cobro, Estado, Ref,
           CASE WHEN Cod = 'I' THEN N'INDEPENDIENTE'
                WHEN Cod = 'A' AND Cobro IS NOT NULL AND Ref IS NOT NULL
                     AND (Ref / 100) * 12 + (Ref % 100) - ((Cobro / 100) * 12 + (Cobro % 100)) <= 2
                                 THEN N'DEPENDIENTE'
                WHEN Cod = 'A'   THEN N'DEPENDIENTE SIN APORTE RECIENTE'
                WHEN Cod = 'C'   THEN N'CESADO'
                WHEN Cod = 'P'   THEN N'PENSIONISTA'
                WHEN Cobro IS NULL THEN N'INDEPENDIENTE'
                ELSE N'ESTADO NO RECONOCIDO' END AS Situacion
    INTO #fin
    FROM u
    WHERE rn = 1;

    IF @Simular = 1
    BEGIN
        SELECT 'SIMULACION' AS Modo, COUNT(*) AS Dni, COUNT(Dep) AS ConDepartamento, COUNT(Ent) AS ConEntidades,
               (SELECT COUNT(*) FROM #src) AS FilasLeidas FROM #fin;
        SELECT Fuente, Situacion, COUNT(*) AS Dni FROM #fin GROUP BY Fuente, Situacion ORDER BY Fuente, Dni DESC;
        SELECT Situacion, COUNT(*) AS Dni FROM #fin GROUP BY Situacion ORDER BY Dni DESC;
        SELECT Aviso FROM @avisos;
        RETURN;
    END;

    BEGIN TRAN;
        TRUNCATE TABLE score.DatoComplementario;
        INSERT INTO score.DatoComplementario (DNI, Fuente, Codmes, Departamento, Provincia, Distrito,
                                              EntidadesReportantes, AnioMesCobro, RucEstado, PeriodoReferencia,
                                              SituacionLaboral, FechaCarga)
        SELECT DNI, Fuente, Codmes, Dep, Prov, Dist, Ent, Cobro, Estado, Ref, Situacion, SYSDATETIME() FROM #fin;
    COMMIT;
    SELECT 'CARGADO' AS Modo, COUNT(*) AS Dni FROM score.DatoComplementario;
    SELECT Aviso FROM @avisos;
END;
GO

/* ---------- Bloque 2 · catálogo ---------- */
UPDATE score.Campo
SET OrdenValores = N'DEPENDIENTE|DEPENDIENTE SIN APORTE RECIENTE|CESADO|PENSIONISTA|INDEPENDIENTE|ESTADO NO RECONOCIDO',
    Descripcion = N'Según EsSalud en la búsqueda de Search más reciente: A reciente = dependiente; A antiguo = sin aporte reciente '
                + N'(3 meses o más antes del último período de la fuente); C/D = cesado; P = pensionista; '
                + N'INDEPENDIENTE = sin registro en EsSalud; ESTADO NO RECONOCIDO = tiene período pero un estado desconocido. '
                + N'"Sin dato" = el cliente no tiene datos complementarios.'
WHERE Codigo = 'SITUACION_LABORAL';
GO

/* ---------- Bloque 3 · aplicar ---------- */
EXEC score.sp_DespuesDeArmar @IdCartera = NULL;
GO

/* ---------- Bloque 4 · verificación (solo lectura) ---------- */
SELECT SituacionLaboral, COUNT(*) AS Dni FROM score.DatoComplementario GROUP BY SituacionLaboral ORDER BY Dni DESC;
SELECT TOP (20) RucEstado, COUNT(*) AS Dni FROM score.DatoComplementario
WHERE SituacionLaboral = N'ESTADO NO RECONOCIDO' GROUP BY RucEstado ORDER BY Dni DESC;
GO
