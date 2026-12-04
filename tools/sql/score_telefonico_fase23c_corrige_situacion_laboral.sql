/* =====================================================================================
   score_telefonico_fase23c_corrige_situacion_laboral.sql · 04/12/2026
   Corrige la fase 23 con lo que mostró diagnostico_situacion_laboral_20261204:

   1. En las tablas DATOS_COMPLEMENTARIOS de las bases, ruc_estado YA viene clasificado con palabras
      (INDEPENDIENTE, CESADO, DEPENDIENTE, PENSIONISTA). Solo Financiera_OH mezcla palabras y códigos (A, C, P).
      La fase 23 esperaba códigos y además guardaba el estado en VARCHAR(10): "DEPENDIENTE" se cortaba a
      "DEPENDIENT" y todo eso terminaba en SIN DATO (314.281 DNI). Ahora el estado se lee completo y se lleva a
      un código: A/DEPENDIENTE → A · C/D/CESADO → C · P/PENSIONISTA → P · INDEPENDIENTE → I.
   2. La regla de los 3 meses se sigue calculando aquí: un DEPENDIENTE de la tabla con último aporte viejo queda
      como DEPENDIENTE SIN APORTE RECIENTE.
   3. Se agrega como fuente score.DatoComplementarioImportado (importador del formato del exe).
   4. La tabla del importador pasa a una fila por período y DNI, SIN cartera obligatoria: 126, 128 y 133 llegan
      a veces juntas y un mismo archivo trae DNI de varias carteras. La cartera ya no hace falta para usar el dato
      (el generador cruza por DNI); queda un texto informativo "Carteras" (p. ej. "126,128,133").
      Si la tabla ya tiene filas, el bloque 1 se detiene y no toca nada.

   Clasificación final (por DNI, búsqueda más reciente):
     estado I                              → INDEPENDIENTE
     estado A, último aporte ≤ 2 meses antes del más reciente de su fuente → DEPENDIENTE
     estado A, aporte más antiguo o sin fecha → DEPENDIENTE SIN APORTE RECIENTE
     estado C                              → CESADO
     estado P                              → PENSIONISTA
     sin estado y sin período de cobro     → INDEPENDIENTE (sin registro en EsSalud)
     sin estado reconocible con período    → SIN DATO

   Bloques: 1 tabla del importador · 2 ancho de RucEstado · 3 carga corregida · 4 simulación (solo lectura)
            · 5 aplicar a todas las carteras · 6 verificación (solo lectura).
   ===================================================================================== */
USE CobAuto;
GO
SET NOCOUNT ON;
GO

/* ---------- Bloque 1 · tabla del importador: una fila por período y DNI ---------- */
IF OBJECT_ID('score.DatoComplementarioImportado', 'U') IS NOT NULL
   AND COL_LENGTH('score.DatoComplementarioImportado', 'IdCartera') IS NOT NULL
BEGIN
    IF EXISTS (SELECT 1 FROM score.DatoComplementarioImportado)
        THROW 50001, 'score.DatoComplementarioImportado ya tiene filas con la versión anterior: avisar a Claude antes de seguir.', 1;
    DROP TABLE score.DatoComplementarioImportado;
END;
GO
IF OBJECT_ID('score.DatoComplementarioImportado', 'U') IS NULL
CREATE TABLE score.DatoComplementarioImportado (
    CODMES                  INT            NOT NULL,
    DOCUMENTO               NVARCHAR(20)   NOT NULL,
    fecha_nac               NVARCHAR(500)  NULL,
    sexo                    NVARCHAR(500)  NULL,
    estado_civil            NVARCHAR(500)  NULL,
    anio_mes_cobro          NVARCHAR(500)  NULL,
    ruc_trabajo             NVARCHAR(500)  NULL,
    ruc_empresa             NVARCHAR(500)  NULL,
    ruc_sueldo              NVARCHAR(500)  NULL,
    ruc_estado              NVARCHAR(500)  NULL,
    cantidad_empresas       NVARCHAR(500)  NULL,
    calificacion_normal     NVARCHAR(500)  NULL,
    calificacion_cpp        NVARCHAR(500)  NULL,
    calificacion_deficiente NVARCHAR(500)  NULL,
    calificacion_dudoso     NVARCHAR(500)  NULL,
    calificacion_perdida    NVARCHAR(500)  NULL,
    vehiculo_clase          NVARCHAR(500)  NULL,
    vehiculo_compra         NVARCHAR(500)  NULL,
    vehiculo_fabricacion    NVARCHAR(500)  NULL,
    vehiculo_marca          NVARCHAR(500)  NULL,
    vehiculo_placa          NVARCHAR(500)  NULL,
    numero_vehiculos        NVARCHAR(500)  NULL,
    numero_copropiedad      NVARCHAR(500)  NULL,
    departamento            NVARCHAR(500)  NULL,
    provincia               NVARCHAR(500)  NULL,
    distrito                NVARCHAR(500)  NULL,
    direccion               NVARCHAR(500)  NULL,
    data_procedencia        NVARCHAR(500)  NULL,
    Carteras                NVARCHAR(100)  NULL,   -- informativo: "126,128,133"
    Archivo                 NVARCHAR(500)  NULL,
    Usuario                 VARCHAR(50)    NOT NULL,
    FechaCarga              DATETIME2(0)   NOT NULL,
    CONSTRAINT PK_score_DatoComplementarioImportado PRIMARY KEY (CODMES, DOCUMENTO)
);
GO

/* ---------- Bloque 2 · RucEstado completo ---------- */
IF COL_LENGTH('score.DatoComplementario', 'RucEstado') < 80
    ALTER TABLE score.DatoComplementario ALTER COLUMN RucEstado NVARCHAR(40) NULL;
GO

/* ---------- Bloque 3 · carga corregida ---------- */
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
    SELECT TOP (10) N'Estado no reconocido (queda SIN DATO si tiene período): ' + Estado + N' · '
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
                ELSE N'SIN DATO' END AS Situacion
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

/* ---------- Bloque 4 · simulación (solo lectura) ---------- */
EXEC score.sp_CargarDatoComplementario @Simular = 1;
GO

/* ---------- Bloque 5 · aplicar: recarga y agrega a todas las carteras ---------- */
EXEC score.sp_DespuesDeArmar @IdCartera = NULL;
GO

/* ---------- Bloque 6 · verificación (solo lectura) ---------- */
PRINT '=== Situación laboral por cartera ===';
SELECT d.IdCartera, d.Valor AS SituacionLaboral, COUNT(DISTINCT d.DNI) AS Clientes
FROM score.BaseTrabajoDato AS d
WHERE d.Campo = 'SITUACION_LABORAL'
GROUP BY d.IdCartera, d.Valor
ORDER BY d.IdCartera, Clientes DESC;

PRINT '=== Departamento por cartera: cuántos clientes lo tienen y de dónde ===';
SELECT e.IdCartera, e.FechaArmado,
       ISNULL(cc.Tabla, N'(sin mapeo)') AS FuenteDepartamento,
       (SELECT COUNT(DISTINCT d.DNI) FROM score.BaseTrabajoDato AS d
        WHERE d.IdCartera = e.IdCartera AND d.Campo = 'DEPARTAMENTO') AS ClientesConDepartamento
FROM score.BaseTrabajoEstado AS e
LEFT JOIN score.CampoCartera AS cc ON cc.IdCartera = e.IdCartera AND cc.Campo = 'DEPARTAMENTO'
ORDER BY e.IdCartera;

PRINT '=== Zona restringida: clientes excluidos por cartera ===';
SELECT IdCartera, COUNT(DISTINCT DNI) AS ClientesExcluidos
FROM score.vw_ClienteZonaRestringida
GROUP BY IdCartera
ORDER BY IdCartera;
GO
