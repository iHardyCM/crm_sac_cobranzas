/* =====================================================================================
   score_telefonico_fase23_datos_complementarios.sql · 04/12/2026
   Datos complementarios (salida de Search_complementario) en el generador de bases.
   Diseño: claude/diseno_datos_complementarios_generador.md (proyecto crm_cobranzas).

   Por qué:
     - 124, 132, 133 y 144 no tienen DEPARTAMENTO en el generador: la zona restringida (Piura, Tumbes)
       no las alcanza. Según los datos complementarios hay ~8.600 clientes de esas carteras en esas zonas
       (diagnostico_datos_complementarios_20261204: 124 → 865, 132 → 1.227, 133 → 118, 144 → 6.453).
     - Hardy (04/12): situación laboral, entidades reportantes y demás datos complementarios también van
       como filtros del generador.

   Qué crea:
     1. score.DatoComplementario: una fila por DNI (la búsqueda más reciente entre todas las tablas
        DATOS_COMPLEMENTARIOS de las bases) con ubicación, entidades reportantes y situación laboral.
     2. score.sp_CargarDatoComplementario: la arma desde las 9 tablas encontradas el 04/12.
     3. Catálogo: campo nuevo SITUACION_LABORAL y, en score.CampoCartera, las carteras que toman
        DEPARTAMENTO, PROVINCIA, DISTRITO, ENTIDADES_REPORTANTES y SITUACION_LABORAL de los complementarios
        (solo donde la cartera no tiene ese campo de su propio corte: el corte siempre gana).
     4. score.sp_AgregarDatoComplementario @IdCartera: copia esos campos a score.BaseTrabajoDato de la
        cartera. El armado de la cartera borra BaseTrabajoDato, por eso se vuelve a agregar después.
     5. score.sp_DespuesDeArmar @IdCartera: vaciar datos del mes de corte anterior (fase 22) + agregar
        complementarios. Con @IdCartera NULL (job diario) además recarga score.DatoComplementario.

   Situación laboral (regla de Hardy, 04/12), con el período de cobro más reciente del DNI:
     DEPENDIENTE                      situación A y período dentro de los 3 meses del más reciente de su fuente
     DEPENDIENTE SIN APORTE RECIENTE  situación A, período más antiguo
     CESADO                           situación C o D
     PENSIONISTA                      situación P
     INDEPENDIENTE                    sin registro en EsSalud (sin período de cobro)
   "Período más reciente de su fuente" = el mayor anio_mes_cobro de la misma tabla y CODMES: EsSalud llega
   con ~5 meses de atraso, por eso no se compara contra hoy.

   Bloques: 0 lectura · 1-4 instalan (se pueden repetir) · 5 simulación · 6 aplica · 7 verificación.
   ===================================================================================== */
USE CobAuto;
GO
SET NOCOUNT ON;
GO

/* ---------- Bloque 1 · tabla ---------- */
IF OBJECT_ID('score.DatoComplementario', 'U') IS NULL
CREATE TABLE score.DatoComplementario (
    DNI                   VARCHAR(20)    NOT NULL CONSTRAINT PK_score_DatoComplementario PRIMARY KEY,
    Fuente                NVARCHAR(200)  NOT NULL,   -- base.tabla de donde salió
    Codmes                INT            NULL,       -- período de la búsqueda
    Departamento          NVARCHAR(100)  NULL,
    Provincia             NVARCHAR(100)  NULL,
    Distrito              NVARCHAR(100)  NULL,
    EntidadesReportantes  INT            NULL,
    AnioMesCobro          INT            NULL,
    RucEstado             VARCHAR(10)    NULL,
    PeriodoReferencia     INT            NULL,       -- mayor anio_mes_cobro de la misma fuente y CODMES
    SituacionLaboral      NVARCHAR(40)   NOT NULL,
    FechaCarga            DATETIME2(0)   NOT NULL
);
GO

/* ---------- Bloque 2 · carga ---------- */
CREATE OR ALTER PROCEDURE score.sp_CargarDatoComplementario
    @Simular BIT = 0
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @fuentes TABLE (Orden INT, Base SYSNAME, Tabla SYSNAME);
    INSERT INTO @fuentes VALUES
        (1, N'Compartamos_Castigo_Cobranzas', N'Datos_Complementario_Grupal'),
        (2, N'Compartamos_Castigo_Cobranzas', N'Datos_Complementarios_Ind'),
        (3, N'Compartamos_Vigente_Cobranzas', N'Datos_Complementarios_csm'),
        (4, N'Compartamos_Vigente_Cobranzas', N'Datos_Complementarios_ind'),
        (5, N'Compartamos_Vigente_Cobranzas', N'Datos_Complementarios_ccm'),
        (6, N'Financiera_OH_Cobranzas',       N'DATOS_COMPLEMENTARIOS'),
        (7, N'PROPIA_COBRANZAS',              N'Datos_Complementarios_FOH'),
        (8, N'MiBanco_Cobranzas',             N'Datos_Complementarios'),
        (9, N'LOS_ANDES_COBRANZAS',           N'DATOS_COMPLEMENTARIOS');

    CREATE TABLE #src (DNI VARCHAR(20) COLLATE DATABASE_DEFAULT, Orden INT, Fuente NVARCHAR(200), Codmes INT,
                       Dep NVARCHAR(100), Prov NVARCHAR(100), Dist NVARCHAR(100), Ent INT, Cobro INT, Estado VARCHAR(10));
    DECLARE @avisos TABLE (Aviso NVARCHAR(400));

    DECLARE @orden INT, @base SYSNAME, @tabla SYSNAME, @obj NVARCHAR(400), @sql NVARCHAR(MAX);
    DECLARE c CURSOR LOCAL FAST_FORWARD FOR SELECT Orden, Base, Tabla FROM @fuentes ORDER BY Orden;
    OPEN c; FETCH NEXT FROM c INTO @orden, @base, @tabla;
    WHILE @@FETCH_STATUS = 0
    BEGIN
        SET @obj = QUOTENAME(@base) + N'.dbo.' + QUOTENAME(@tabla);
        IF OBJECT_ID(@obj) IS NULL OR COL_LENGTH(@obj, 'DOCUMENTO') IS NULL
            INSERT INTO @avisos VALUES (@obj + N': no existe o no tiene DOCUMENTO; se omite.');
        ELSE
        BEGIN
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
                            ELSE N'NULLIF(UPPER(LTRIM(RTRIM(CONVERT(VARCHAR(10), d.ruc_estado)))), '''')' END + N'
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
        FETCH NEXT FROM c INTO @orden, @base, @tabla;
    END;
    CLOSE c; DEALLOCATE c;

    -- Período de referencia de cada fuente y búsqueda (mayor anio_mes_cobro de la misma tabla y CODMES)
    ;WITH r AS (SELECT Fuente, Codmes, MAX(Cobro) AS Ref FROM #src GROUP BY Fuente, Codmes),
    -- Una fila por DNI: la búsqueda más reciente; si empata, el orden de la lista de fuentes
    u AS (
        SELECT s.*, r.Ref,
               ROW_NUMBER() OVER (PARTITION BY s.DNI ORDER BY ISNULL(s.Codmes, 0) DESC, s.Orden) AS rn
        FROM #src AS s
        JOIN r ON r.Fuente = s.Fuente AND (r.Codmes = s.Codmes OR (r.Codmes IS NULL AND s.Codmes IS NULL))
    )
    SELECT DNI, Fuente, Codmes, Dep, Prov, Dist, Ent, Cobro, Estado, Ref,
           CASE WHEN Cobro IS NULL THEN N'INDEPENDIENTE'
                WHEN Estado = 'A' AND (Ref / 100) * 12 + (Ref % 100) - ((Cobro / 100) * 12 + (Cobro % 100)) <= 2
                                    THEN N'DEPENDIENTE'
                WHEN Estado = 'A'   THEN N'DEPENDIENTE SIN APORTE RECIENTE'
                WHEN Estado IN ('C', 'D') THEN N'CESADO'
                WHEN Estado = 'P'   THEN N'PENSIONISTA'
                ELSE N'SIN DATO' END AS Situacion
    INTO #fin
    FROM u
    WHERE rn = 1;

    IF @Simular = 1
    BEGIN
        SELECT 'SIMULACION' AS Modo, COUNT(*) AS Dni, COUNT(Dep) AS ConDepartamento, COUNT(Ent) AS ConEntidades,
               (SELECT COUNT(*) FROM #src) AS FilasLeidas FROM #fin;
        SELECT Fuente, COUNT(*) AS DniElegidos, MIN(Codmes) AS CodmesMin, MAX(Codmes) AS CodmesMax
        FROM #fin GROUP BY Fuente ORDER BY DniElegidos DESC;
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

/* ---------- Bloque 3 · catálogo ---------- */
IF NOT EXISTS (SELECT 1 FROM score.Campo WHERE Codigo = 'SITUACION_LABORAL')
    INSERT INTO score.Campo (Codigo, Etiqueta, Abreviatura, Grupo, TipoFiltro, Origen, ColumnaOrigen, OrdenValores,
                             Descripcion, Fuente, Actualizacion)
    VALUES (N'SITUACION_LABORAL', N'Situación laboral', N'SLAB', N'CLIENTE', N'LISTA', N'DATO', NULL,
            N'DEPENDIENTE|DEPENDIENTE SIN APORTE RECIENTE|CESADO|PENSIONISTA|INDEPENDIENTE|SIN DATO',
            N'Según EsSalud en la búsqueda de Search más reciente: A reciente = dependiente; A antiguo = sin aporte reciente '
            + N'(3 meses o más antes del último período de la fuente); C/D = cesado; P = pensionista; '
            + N'INDEPENDIENTE = sin registro en EsSalud (puede ser independiente, informal o sin trabajo).',
            N'score.DatoComplementario ← DATOS_COMPLEMENTARIOS de las bases (Search)', N'Job diario y cada actualización de la cartera');
GO

-- Carteras que toman cada campo de los complementarios: solo donde la cartera NO lo tiene de su propio corte.
INSERT INTO score.CampoCartera (Campo, IdCartera, Nivel, Tabla, Columna)
SELECT k.Campo, e.IdCartera, 'CLIENTE', N'score.DatoComplementario', k.Columna
FROM score.BaseTrabajoEstado AS e
CROSS JOIN (VALUES ('DEPARTAMENTO', N'Departamento'), ('PROVINCIA', N'Provincia'), ('DISTRITO', N'Distrito'),
                   ('ENTIDADES_REPORTANTES', N'EntidadesReportantes'), ('SITUACION_LABORAL', N'SituacionLaboral')) AS k (Campo, Columna)
WHERE EXISTS (SELECT 1 FROM score.Campo AS c WHERE c.Codigo = k.Campo)
  AND NOT EXISTS (SELECT 1 FROM score.CampoCartera AS cc WHERE cc.Campo = k.Campo AND cc.IdCartera = e.IdCartera);
GO
SELECT Campo, IdCartera, Tabla, Columna FROM score.CampoCartera
WHERE Tabla = N'score.DatoComplementario' ORDER BY Campo, IdCartera;
GO

/* ---------- Bloque 4 · al generador ---------- */
CREATE OR ALTER PROCEDURE score.sp_AgregarDatoComplementario
    @IdCartera INT
AS
BEGIN
    SET NOCOUNT ON;
    CREATE TABLE #cli (DNI VARCHAR(20) COLLATE DATABASE_DEFAULT PRIMARY KEY);
    INSERT INTO #cli (DNI)
    SELECT DNI COLLATE DATABASE_DEFAULT FROM score.TelefonoUniverso WHERE IdCartera = @IdCartera
    UNION
    SELECT DNI COLLATE DATABASE_DEFAULT FROM score.BaseTrabajoCliente WHERE IdCartera = @IdCartera;

    BEGIN TRAN;
        DELETE d
        FROM score.BaseTrabajoDato AS d
        JOIN score.CampoCartera AS cc ON cc.Campo = d.Campo AND cc.IdCartera = d.IdCartera
                                     AND cc.Tabla = N'score.DatoComplementario'
        WHERE d.IdCartera = @IdCartera;

        INSERT INTO score.BaseTrabajoDato (IdCartera, DNI, Campo, Cuenta, Valor, ValorNum, FechaFuente)
        SELECT @IdCartera, x.DNI, v.Campo, NULL, v.Valor, v.ValorNum,
               CASE WHEN x.Codmes BETWEEN 190001 AND 299912 THEN DATEFROMPARTS(x.Codmes / 100, x.Codmes % 100, 1) END
        FROM #cli AS c
        JOIN score.DatoComplementario AS x ON x.DNI = c.DNI
        CROSS APPLY (VALUES
            ('DEPARTAMENTO',          CONVERT(NVARCHAR(200), x.Departamento), CONVERT(DECIMAL(18, 4), NULL)),
            ('PROVINCIA',             CONVERT(NVARCHAR(200), x.Provincia),    NULL),
            ('DISTRITO',              CONVERT(NVARCHAR(200), x.Distrito),     NULL),
            ('ENTIDADES_REPORTANTES', CONVERT(NVARCHAR(200), x.EntidadesReportantes), CONVERT(DECIMAL(18, 4), x.EntidadesReportantes)),
            ('SITUACION_LABORAL',     CONVERT(NVARCHAR(200), x.SituacionLaboral), NULL)
        ) AS v (Campo, Valor, ValorNum)
        JOIN score.CampoCartera AS cc ON cc.Campo = v.Campo AND cc.IdCartera = @IdCartera
                                     AND cc.Tabla = N'score.DatoComplementario'
        WHERE v.Valor IS NOT NULL;
        DECLARE @filas INT = @@ROWCOUNT;
    COMMIT;
    SELECT @IdCartera AS IdCartera, @filas AS FilasAgregadas;
END;
GO

CREATE OR ALTER PROCEDURE score.sp_DespuesDeArmar
    @IdCartera INT = NULL      -- NULL = todas (job diario): además recarga score.DatoComplementario
AS
BEGIN
    SET NOCOUNT ON;
    IF @IdCartera IS NULL
    BEGIN
        EXEC score.sp_CargarDatoComplementario @Simular = 0;
        EXEC score.sp_VaciarDatosMesAnterior @IdCartera = NULL, @Simular = 0;
        DECLARE @id INT;
        DECLARE c CURSOR LOCAL FAST_FORWARD FOR SELECT IdCartera FROM score.BaseTrabajoEstado ORDER BY IdCartera;
        OPEN c; FETCH NEXT FROM c INTO @id;
        WHILE @@FETCH_STATUS = 0
        BEGIN
            EXEC score.sp_AgregarDatoComplementario @IdCartera = @id;
            FETCH NEXT FROM c INTO @id;
        END;
        CLOSE c; DEALLOCATE c;
        RETURN;
    END;
    EXEC score.sp_VaciarDatosMesAnterior @IdCartera = @IdCartera, @Simular = 0;
    EXEC score.sp_AgregarDatoComplementario @IdCartera = @IdCartera;
END;
GO

/* ---------- Bloque 5 · simulación (solo lectura) ---------- */
EXEC score.sp_CargarDatoComplementario @Simular = 1;
GO

/* ---------- Bloque 6 · aplicar: cargar y agregar a todas las carteras ---------- */
EXEC score.sp_DespuesDeArmar @IdCartera = NULL;
GO

/* ---------- Bloque 7 · verificación (solo lectura) ---------- */
PRINT '=== Clientes con dato complementario por cartera y campo ===';
SELECT d.IdCartera, d.Campo, COUNT(DISTINCT d.DNI) AS Clientes
FROM score.BaseTrabajoDato AS d
JOIN score.CampoCartera AS cc ON cc.Campo = d.Campo AND cc.IdCartera = d.IdCartera AND cc.Tabla = N'score.DatoComplementario'
GROUP BY d.IdCartera, d.Campo
ORDER BY d.IdCartera, d.Campo;

PRINT '=== Situación laboral por cartera ===';
SELECT d.IdCartera, d.Valor AS SituacionLaboral, COUNT(DISTINCT d.DNI) AS Clientes
FROM score.BaseTrabajoDato AS d
WHERE d.Campo = 'SITUACION_LABORAL'
GROUP BY d.IdCartera, d.Valor
ORDER BY d.IdCartera, Clientes DESC;

PRINT '=== Zona restringida: clientes excluidos hoy por cartera (antes: 124, 132, 133 y 144 en 0) ===';
SELECT IdCartera, COUNT(DISTINCT DNI) AS ClientesExcluidos
FROM score.vw_ClienteZonaRestringida
GROUP BY IdCartera
ORDER BY IdCartera;
GO

/* ---------- Job diario (a mano en SQL Server Agent) ----------
   Cambiar el paso 2 "vaciar_datos_mes_anterior" para que ejecute:
       EXEC CobAuto.score.sp_DespuesDeArmar;
   (hace lo de la fase 22 y además recarga y agrega los complementarios a todas las carteras).
   El botón "Actualizar" del generador llama a score.sp_DespuesDeArmar @IdCartera = <cartera>.
   ----------------------------------------------------------- */
