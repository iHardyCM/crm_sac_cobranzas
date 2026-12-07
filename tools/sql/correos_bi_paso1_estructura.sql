/* =====================================================================================
   CORREOS DE BASES INTERNAS · PASO 1 · ESTRUCTURA, VALIDACIÓN DE FUENTES Y PILOTO · 05/12/2026
   Instancia: BIZNES-ADM-227\SQLEXPRESS (192.168.9.227). Base: db_pruebas_tel.
   Mismo diseño que los teléfonos (TB_FONOS_*): cada fuente se lee UNA vez y queda un resumen con 1 fila por
   DNI + correo. La búsqueda ya no recorre las 41 tablas cada vez.

   Fuentes: las 41 tablas que hoy une master.dbo.SP_BUSQUEDA_EMAIL (copiadas tal cual, con las mismas columnas).
   El período sale del nombre de la tabla (no de los comentarios del SP, que en dos casos dicen otra operadora).
   tbl_limpieza y data_izy no tienen período: quedan con PERIODO NULL.
   data_izy conserva su regla: RUC que empieza con 10 y tiene 11 dígitos -> DNI = dígitos 3 a 10.

   Reglas de limpieza (solo de formato, no de negocio):
     - se quitan comillas, tabulaciones, saltos de línea y espacios no separables; se pasa a minúsculas;
     - un correo es válido si: 6 a 120 caracteres; solo a-z 0-9 @ . _ + -; una sola @; texto antes y después de la @;
       el dominio tiene un punto; sin ".." ni punto al inicio, al final o pegado a la @; terminación de 2+ letras;
     - correo vacío no cuenta; correo inválido no entra al resumen, pero se cuenta y se guarda una muestra para revisar;
     - DNI: se quitan comillas y espacios; numéricos de 1 a 7 dígitos se completan con ceros a 8 (igual que teléfonos).
   NO se aplica todavía ninguna exclusión de correos "de relleno" (sincorreo@, correos repetidos en muchos DNI, etc.):
   el paso 2 muestra cuáles hay y Hardy decide.

   Bloque 0 · guardia de instancia y espacio libre (solo lectura).
   Bloque 1 · tablas, función de limpieza y configuración de las 41 fuentes (se puede volver a correr).
   Bloque 2 · SP_VALIDAR_FUENTES_CORREOS: comprueba que cada tabla y columna exista y cuenta filas, sin leer datos.
   Bloque 3 · SP_CARGA_CORREOS: carga fuente por fuente; cada una queda confirmada aunque otra falle.
   Bloque 4 · SP_BUSQUEDA_EMAIL_V2: misma entrada que la V1 (base3.dbo.dni).
   Bloque 5 · validar fuentes + piloto con 3 fuentes + bytes por fila para proyectar el tamaño.
   ===================================================================================== */

/* ---------- Bloque 0 · guardia de instancia ---------- */
IF DB_ID(N'db_pruebas_tel') IS NULL OR DB_ID(N'base3') IS NULL
BEGIN
    RAISERROR(N'Instancia equivocada: aquí no existen db_pruebas_tel ni base3. Conéctate a BIZNES-ADM-227\SQLEXPRESS (192.168.9.227). No se ejecutó nada.', 16, 1);
    SET NOEXEC ON;
END;
GO
USE [db_pruebas_tel];
GO
SET NOCOUNT ON;
GO

/* Espacio: SQL Express limita cada base a 10.240 MB de datos. Los correos comparten base con TB_FONOS_RESUMEN. */
SELECT CONVERT(VARCHAR(100), SERVERPROPERTY('Edition')) AS Edicion,
       CAST(SUM(CASE WHEN type_desc = 'ROWS' THEN size END) * 8 / 1024.0 AS DECIMAL(18, 1)) AS ArchivoDatosMB,
       CAST(SUM(CASE WHEN type_desc = 'ROWS' THEN FILEPROPERTY(name, 'SpaceUsed') END) * 8 / 1024.0 AS DECIMAL(18, 1)) AS UsadoMB,
       CAST(10240 - SUM(CASE WHEN type_desc = 'ROWS' THEN FILEPROPERTY(name, 'SpaceUsed') END) * 8 / 1024.0 AS DECIMAL(18, 1)) AS LibreHastaLimiteExpressMB
FROM sys.database_files;

SELECT TOP (10) OBJECT_NAME(ps.object_id) AS Tabla,
       CAST(SUM(ps.reserved_page_count) * 8 / 1024.0 AS DECIMAL(18, 1)) AS ReservadoMB
FROM sys.dm_db_partition_stats AS ps
GROUP BY ps.object_id
ORDER BY SUM(ps.reserved_page_count) DESC;
GO

/* ---------- Bloque 1 · estructura ---------- */

-- 1.1 Limpieza y validación de un correo (una sola definición para la carga y para la comparación con la V1)
CREATE OR ALTER FUNCTION dbo.TVF_CORREO_NORMALIZADO (@e NVARCHAR(400))
RETURNS TABLE
AS
RETURN
SELECT n.EMAIL,
       CASE WHEN n.EMAIL = N'' THEN NULL                       -- vacío: no cuenta
            WHEN LEN(n.EMAIL) BETWEEN 6 AND 120
             AND n.EMAIL COLLATE Latin1_General_BIN NOT LIKE N'%[^abcdefghijklmnopqrstuvwxyz0123456789@._+-]%'
             AND LEN(n.EMAIL) - LEN(REPLACE(n.EMAIL, N'@', N'')) = 1
             AND n.EMAIL NOT LIKE N'@%'
             AND n.EMAIL NOT LIKE N'.%'
             AND n.EMAIL NOT LIKE N'%.'
             AND n.EMAIL NOT LIKE N'%.@%'
             AND n.EMAIL NOT LIKE N'%@.%'
             AND n.EMAIL NOT LIKE N'%..%'
             AND SUBSTRING(n.EMAIL, CHARINDEX(N'@', n.EMAIL) + 1, 400) LIKE N'_%._%'
             AND CHARINDEX(N'.', REVERSE(n.EMAIL)) > 2
             AND RIGHT(n.EMAIL, ABS(CHARINDEX(N'.', REVERSE(n.EMAIL)) - 1)) COLLATE Latin1_General_BIN
                 NOT LIKE N'%[^abcdefghijklmnopqrstuvwxyz]%'
            THEN 1 ELSE 0 END AS VALIDO
FROM (SELECT LOWER(LTRIM(RTRIM(
                 REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(ISNULL(@e, N''), N'"', N''), NCHAR(9), N''),
                         NCHAR(10), N''), NCHAR(13), N''), NCHAR(160), N'')))) AS EMAIL) AS n;
GO

-- 1.2 Configuración de fuentes
IF OBJECT_ID('dbo.TB_CORREOS_FUENTES', 'U') IS NULL
CREATE TABLE dbo.TB_CORREOS_FUENTES (
    ID_FUENTE         INT             NOT NULL CONSTRAINT PK_TB_CORREOS_FUENTES PRIMARY KEY,
    FUENTE            NVARCHAR(300)   NOT NULL,   -- base.esquema.tabla, sin corchetes
    EXPR_DOC          NVARCHAR(1000)  NOT NULL,   -- expresión del documento sobre el alias A
    EXPR_EMAIL        NVARCHAR(1000)  NOT NULL,   -- expresión del correo sobre el alias A
    LETRA             CHAR(1)         NOT NULL,   -- C claro · M movistar · E entel · L limpieza · I izy
    PERIODO           VARCHAR(6)      NULL,       -- AAAAMM del nombre de la tabla; NULL = sin período
    FILTRO            NVARCHAR(1000)  NULL,
    ACTIVO            BIT             NOT NULL CONSTRAINT DF_TB_CORREOS_FUENTES_ACTIVO DEFAULT (1),
    ESTADO_CARGA      VARCHAR(20)     NOT NULL CONSTRAINT DF_TB_CORREOS_FUENTES_ESTADO DEFAULT ('PENDIENTE'),
    FILAS_TABLA       BIGINT          NULL,       -- filas de la tabla (metadatos, sin leerla)
    PARES_LEIDOS      BIGINT          NULL,       -- DNI + correo distintos no vacíos
    PARES_VALIDOS     BIGINT          NULL,
    PARES_INVALIDOS   BIGINT          NULL,
    PARES_NUEVOS      BIGINT          NULL,       -- no estaban en el resumen
    PARES_EXISTENTES  BIGINT          NULL,       -- ya estaban (suma 1 a N_FUENTES)
    FECHA_CARGA       DATETIME2(0)    NULL,
    DURACION_SEG      INT             NULL,
    MENSAJE_ERROR     NVARCHAR(2000)  NULL
);
GO

-- 1.3 Resumen: 1 fila por DNI + correo
IF OBJECT_ID('dbo.TB_CORREOS_RESUMEN', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.TB_CORREOS_RESUMEN (
        DNI          VARCHAR(20)   NOT NULL,
        EMAIL        VARCHAR(120)  NOT NULL,
        ULT_FUENTE   INT           NOT NULL,   -- fuente más reciente donde aparece
        ULT_PERIODO  VARCHAR(6)    NULL,       -- su período (NULL = solo en fuentes sin período)
        N_FUENTES    SMALLINT      NOT NULL,   -- en cuántas tablas aparece
        CONSTRAINT PK_TB_CORREOS_RESUMEN PRIMARY KEY CLUSTERED (DNI, EMAIL) WITH (DATA_COMPRESSION = PAGE)
    );
    -- Para contar cuántos DNI comparten un mismo correo (correos de relleno o de empresa)
    CREATE NONCLUSTERED INDEX IX_TB_CORREOS_RESUMEN_EMAIL ON dbo.TB_CORREOS_RESUMEN (EMAIL)
        WITH (DATA_COMPRESSION = PAGE);
END;
GO

-- 1.4 Muestra de correos inválidos (los 20 más repetidos por fuente), para revisar la regla
IF OBJECT_ID('dbo.TB_CORREOS_INVALIDOS_MUESTRA', 'U') IS NULL
CREATE TABLE dbo.TB_CORREOS_INVALIDOS_MUESTRA (
    ID_FUENTE  INT            NOT NULL,
    EMAIL      NVARCHAR(400)  NOT NULL,
    PARES      INT            NOT NULL
);
GO

-- 1.5 Las 41 fuentes de master.dbo.SP_BUSQUEDA_EMAIL (solo agrega las que falten; no toca estados ya cargados)
;WITH F (ID_FUENTE, FUENTE, EXPR_DOC, EXPR_EMAIL, LETRA, PERIODO) AS (
    SELECT * FROM (VALUES
     ( 1, N'claro_2025.dbo.claro_202511',      N'A.DOCUMENTO',  N'A.CORREO', 'C', '202511'),
     ( 2, N'db_pruebas_tel.dbo.tbl_limpieza',  N'A.DNI',        N'A.EMAIL',  'L', NULL),
     ( 3, N'db_pruebas_tel.dbo.data_izy',
          N'CASE WHEN LEFT(REPLACE(A.NRORUC, ''"'', ''''), 2) = ''10'' AND LEN(REPLACE(A.NRORUC, ''"'', '''')) = 11 THEN SUBSTRING(REPLACE(A.NRORUC, ''"'', ''''), 3, 8) ELSE REPLACE(A.NRORUC, ''"'', '''') END',
          N'A.MAILRLEG', 'I', NULL),
     ( 4, N'claro_2025.dbo.claro_202506',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202506'),
     ( 5, N'claro_2025.dbo.claro_202505',      N'A.DOCUMENTO',  N'A.CORREO', 'C', '202505'),
     ( 6, N'claro_2025.dbo.claro_202504',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202504'),
     ( 7, N'claro_2025.dbo.claro_202503',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202503'),
     ( 8, N'claro_2025.dbo.claro_202502',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202502'),
     ( 9, N'claro_2025.dbo.CLARO_202501',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202501'),
     (10, N'claro_2024.dbo.Claro_202412_1',    N'A.RUC_DNI',    N'A.EMAIL',  'C', '202412'),
     (11, N'claro_2024.dbo.Claro_202411',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202411'),
     (12, N'claro_2024.dbo.CLARO_202409',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202409'),
     (13, N'claro_2024.dbo.claro_202408',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202408'),
     (14, N'claro_2024.dbo.claro_202407',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202407'),
     (15, N'entel_2024.dbo.entel_202406',      N'A.["VCHRUCCOMPANIA"]', N'A.["VCHEMAILCOMPANIA"]', 'E', '202406'),
     (16, N'claro_2024.dbo.claro_202406',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202406'),
     (17, N'claro_2024.dbo.claro_202405',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202405'),
     (18, N'movistar_2024.dbo.movistar_202405', N'A.VCHRUCCOMPANIA', N'A.VCHEMAILCOMPANIA', 'M', '202405'),
     (19, N'claro_2024.dbo.Claro_202404',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202404'),
     (20, N'claro_2024.dbo.Claro_202403',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202403'),
     (21, N'claro_2024.dbo.Claro_202402',      N'A.documento',  N'A.correo', 'C', '202402'),
     (22, N'claro_2024.dbo.Claro_202401',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202401'),
     (23, N'claro_2023.dbo.claro_202312',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202312'),
     (24, N'claro_2023.dbo.claro_202311',      N'A.RUC_DNI',    N'A.EMAIL',  'C', '202311'),
     (25, N'base8.dbo.claro_202310',           N'A.RUC_DNI',    N'A.EMAIL',  'C', '202310'),
     (26, N'base8.dbo.claro_202309',           N'A.RUC_DNI',    N'A.EMAIL',  'C', '202309'),
     (27, N'base8.dbo.claro_202308',           N'A.documento',  N'A.correo', 'C', '202308'),
     (28, N'base8.dbo.claro_202308_ULT2',      N'A.documento',  N'A.correo', 'C', '202308'),
     (29, N'base8.dbo.claro_202307_ULT2',      N'A.ruc_dni',    N'A.email',  'C', '202307'),
     (30, N'BASE6.dbo.movistar_202307',        N'A.IDENTIFICATION_DOCUMENT_1_NUMB', N'A.email_id', 'M', '202307'),
     (31, N'base5.dbo.entel_202306_control',   N'A.DOCUMENTO',  N'A.VCHEMAILCOMPANIA', 'E', '202306'),
     (32, N'base5.dbo.entel_202306_prepago',   N'A.DOCUMENTO',  N'A.VCHEMAIL',         'E', '202306'),
     (33, N'base5.dbo.entel_202305_control',   N'A.DOCUMENTO',  N'A.VCHEMAILCOMPANIA', 'E', '202305'),
     (34, N'base6.dbo.entel_202305_prepago',   N'A.DOCUMENTO',  N'A.VCHEMAIL',         'E', '202305'),
     (35, N'base6.dbo.entel_202304_control',   N'A.VCHRUCCOMPANIA', N'A.VCHEMAILCOMPANIA', 'E', '202304'),
     (36, N'base6.dbo.entel_202304_prepago',   N'A.DOCUMENTO',  N'A.VCHEMAIL',         'E', '202304'),
     (37, N'bases.dbo.entel_202302_control',   N'A.VCHRUCCOMPANIA', N'A.VCHEMAILCOMPANIA', 'E', '202302'),
     (38, N'bases.dbo.entel_202302_prepago',   N'A.VCHRUCCOMPANIA', N'A.VCHEMAIL',     'E', '202302'),
     (39, N'base5.dbo.movistar_202306_totalM', N'A.IDENTIFICATION_DOCUMENT_1_NUMB', N'A.email_id', 'M', '202306'),
     (40, N'base3.dbo.movistar_202306',        N'A.IDENTIFICATION_DOCUMENT_1_NUMB', N'A.email_id', 'M', '202306'),
     (41, N'base3.dbo.claro_202306_total',     N'A.ID_CARD_VALUE', N'A.CUSTOMER_EMAIL', 'C', '202306')
    ) AS v (ID_FUENTE, FUENTE, EXPR_DOC, EXPR_EMAIL, LETRA, PERIODO)
)
INSERT INTO dbo.TB_CORREOS_FUENTES (ID_FUENTE, FUENTE, EXPR_DOC, EXPR_EMAIL, LETRA, PERIODO)
SELECT F.ID_FUENTE, F.FUENTE, F.EXPR_DOC, F.EXPR_EMAIL, F.LETRA, F.PERIODO
FROM F
WHERE NOT EXISTS (SELECT 1 FROM dbo.TB_CORREOS_FUENTES AS T WHERE T.ID_FUENTE = F.ID_FUENTE);
GO

/* ---------- Bloque 2 · validar fuentes (no lee datos) ----------
   Para cada fuente no cargada: compila SELECT TOP (0) con sus expresiones (si falta la tabla o una columna, queda ERROR
   con el mensaje) y cuenta sus filas desde los metadatos. Deja VALIDADA o ERROR. */
CREATE OR ALTER PROCEDURE dbo.SP_VALIDAR_FUENTES_CORREOS
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @Id INT, @Fuente NVARCHAR(300), @Doc NVARCHAR(1000), @Email NVARCHAR(1000), @Filtro NVARCHAR(1000),
            @Tabla NVARCHAR(400), @Sql NVARCHAR(MAX), @Filas BIGINT;

    DECLARE cur CURSOR LOCAL FAST_FORWARD FOR
        SELECT ID_FUENTE, FUENTE, EXPR_DOC, EXPR_EMAIL, FILTRO
        FROM dbo.TB_CORREOS_FUENTES
        WHERE ACTIVO = 1 AND ESTADO_CARGA <> 'OK'
        ORDER BY ID_FUENTE;
    OPEN cur;
    FETCH NEXT FROM cur INTO @Id, @Fuente, @Doc, @Email, @Filtro;
    WHILE @@FETCH_STATUS = 0
    BEGIN
        BEGIN TRY
            SET @Tabla = QUOTENAME(PARSENAME(@Fuente, 3)) + N'.' + QUOTENAME(PARSENAME(@Fuente, 2)) + N'.'
                       + QUOTENAME(PARSENAME(@Fuente, 1));
            SET @Sql = N'SELECT TOP (0) ' + @Doc + N' AS D, ' + @Email + N' AS E FROM ' + @Tabla + N' AS A'
                     + ISNULL(N' WHERE (' + @Filtro + N')', N'') + N';';
            EXEC sys.sp_executesql @Sql;

            SET @Sql = N'SELECT @n = SUM(p.rows)
                FROM ' + QUOTENAME(PARSENAME(@Fuente, 3)) + N'.sys.partitions AS p
                JOIN ' + QUOTENAME(PARSENAME(@Fuente, 3)) + N'.sys.objects AS o ON o.object_id = p.object_id
                JOIN ' + QUOTENAME(PARSENAME(@Fuente, 3)) + N'.sys.schemas AS s ON s.schema_id = o.schema_id
                WHERE o.name = @t AND s.name = @s AND p.index_id IN (0, 1);';
            EXEC sys.sp_executesql @Sql, N'@t SYSNAME, @s SYSNAME, @n BIGINT OUTPUT',
                 @t = PARSENAME(@Fuente, 1), @s = PARSENAME(@Fuente, 2), @n = @Filas OUTPUT;

            UPDATE dbo.TB_CORREOS_FUENTES
               SET ESTADO_CARGA = 'VALIDADA', FILAS_TABLA = @Filas, MENSAJE_ERROR = NULL
             WHERE ID_FUENTE = @Id;
        END TRY
        BEGIN CATCH
            UPDATE dbo.TB_CORREOS_FUENTES
               SET ESTADO_CARGA = 'ERROR', MENSAJE_ERROR = N'Validación: ' + ERROR_MESSAGE()
             WHERE ID_FUENTE = @Id;
        END CATCH;
        FETCH NEXT FROM cur INTO @Id, @Fuente, @Doc, @Email, @Filtro;
    END;
    CLOSE cur;
    DEALLOCATE cur;

    SELECT ID_FUENTE, FUENTE, LETRA, PERIODO, ESTADO_CARGA, FILAS_TABLA, MENSAJE_ERROR
    FROM dbo.TB_CORREOS_FUENTES
    WHERE ACTIVO = 1
    ORDER BY CASE ESTADO_CARGA WHEN 'ERROR' THEN 0 ELSE 1 END, ID_FUENTE;
END;
GO

/* ---------- Bloque 3 · carga ----------
   Por cada fuente no cargada (PENDIENTE, VALIDADA o ERROR):
     a) lee la tabla una vez, limpia DNI y correo                         -> #SRC (con marca de válido)
     b) cuenta válidos e inválidos y guarda la muestra de inválidos
     c) fusiona los válidos con el resumen en una transacción (si falla, no queda a medias):
        existentes suman 1 a N_FUENTES y toman esta fuente como la más reciente si su período es mayor; nuevos se insertan.
   @IdFuente: solo esa fuente. @MaxFuentes: solo las N primeras (piloto). */
CREATE OR ALTER PROCEDURE dbo.SP_CARGA_CORREOS
    @IdFuente   INT = NULL,
    @MaxFuentes INT = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE @Id INT, @Fuente NVARCHAR(300), @Doc NVARCHAR(1000), @Email NVARCHAR(1000), @Filtro NVARCHAR(1000),
            @Periodo VARCHAR(6), @Tabla NVARCHAR(400), @Sql NVARCHAR(MAX), @Ini DATETIME2(0),
            @Leidos BIGINT, @Validos BIGINT, @Existentes BIGINT, @Nuevos BIGINT;

    IF @IdFuente IS NOT NULL
       AND EXISTS (SELECT 1 FROM dbo.TB_CORREOS_FUENTES WHERE ID_FUENTE = @IdFuente AND ESTADO_CARGA = 'OK')
    BEGIN
        RAISERROR('La fuente %d ya está cargada; volver a cargarla contaría dos veces N_FUENTES.', 16, 1, @IdFuente);
        RETURN;
    END;

    IF OBJECT_ID('tempdb..#SRC', 'U') IS NOT NULL DROP TABLE #SRC;
    CREATE TABLE #SRC (
        DNI     VARCHAR(20)    COLLATE DATABASE_DEFAULT NOT NULL,
        EMAIL   NVARCHAR(400)  COLLATE DATABASE_DEFAULT NOT NULL,
        VALIDO  BIT            NOT NULL
    );
    IF OBJECT_ID('tempdb..#VAL', 'U') IS NOT NULL DROP TABLE #VAL;
    CREATE TABLE #VAL (
        DNI    VARCHAR(20)   COLLATE DATABASE_DEFAULT NOT NULL,
        EMAIL  VARCHAR(120)  COLLATE DATABASE_DEFAULT NOT NULL,
        PRIMARY KEY CLUSTERED (DNI, EMAIL)
    );

    DECLARE cur CURSOR LOCAL FAST_FORWARD FOR
        SELECT TOP (ISNULL(@MaxFuentes, 2147483647)) ID_FUENTE, FUENTE, EXPR_DOC, EXPR_EMAIL, FILTRO, PERIODO
        FROM dbo.TB_CORREOS_FUENTES
        WHERE ACTIVO = 1 AND ESTADO_CARGA <> 'OK' AND (@IdFuente IS NULL OR ID_FUENTE = @IdFuente)
        ORDER BY ID_FUENTE;
    OPEN cur;
    FETCH NEXT FROM cur INTO @Id, @Fuente, @Doc, @Email, @Filtro, @Periodo;

    WHILE @@FETCH_STATUS = 0
    BEGIN
        SET @Ini = SYSDATETIME();
        BEGIN TRY
            UPDATE dbo.TB_CORREOS_FUENTES SET ESTADO_CARGA = 'CARGANDO', MENSAJE_ERROR = NULL WHERE ID_FUENTE = @Id;
            TRUNCATE TABLE #SRC;
            TRUNCATE TABLE #VAL;

            -- a) leer la fuente
            SET @Tabla = QUOTENAME(PARSENAME(@Fuente, 3)) + N'.' + QUOTENAME(PARSENAME(@Fuente, 2)) + N'.'
                       + QUOTENAME(PARSENAME(@Fuente, 1));
            SET @Sql = N'
            INSERT INTO #SRC (DNI, EMAIL, VALIDO)
            SELECT DISTINCT n.DNI, c.EMAIL, c.VALIDO
            FROM ' + @Tabla + N' AS A
            CROSS APPLY (SELECT D0 = REPLACE(LTRIM(RTRIM(CONVERT(VARCHAR(50), ' + @Doc + N'))), ''"'', '''')) AS d
            CROSS APPLY (SELECT DNI = CASE WHEN d.D0 NOT LIKE ''%[^0-9]%'' AND LEN(d.D0) BETWEEN 1 AND 7
                                           THEN RIGHT(''00000000'' + d.D0, 8) ELSE d.D0 END) AS n
            CROSS APPLY dbo.TVF_CORREO_NORMALIZADO(CONVERT(NVARCHAR(400), ' + @Email + N')) AS c
            WHERE n.DNI <> '''' AND LEN(n.DNI) <= 20 AND c.EMAIL <> N''''' + ISNULL(N'
              AND (' + @Filtro + N')', N'') + N';';
            EXEC sys.sp_executesql @Sql;

            -- b) conteos y muestra de inválidos
            SELECT @Leidos = COUNT_BIG(*), @Validos = SUM(CASE WHEN VALIDO = 1 THEN 1 ELSE 0 END) FROM #SRC;
            SET @Validos = ISNULL(@Validos, 0);

            INSERT INTO #VAL (DNI, EMAIL)
            SELECT DISTINCT DNI, CONVERT(VARCHAR(120), EMAIL) FROM #SRC WHERE VALIDO = 1;

            -- c) fusionar
            BEGIN TRANSACTION;
                DELETE FROM dbo.TB_CORREOS_INVALIDOS_MUESTRA WHERE ID_FUENTE = @Id;
                INSERT INTO dbo.TB_CORREOS_INVALIDOS_MUESTRA (ID_FUENTE, EMAIL, PARES)
                SELECT TOP (20) @Id, EMAIL, COUNT(*) FROM #SRC WHERE VALIDO = 0
                GROUP BY EMAIL ORDER BY COUNT(*) DESC, EMAIL;

                UPDATE T
                   SET T.N_FUENTES   = T.N_FUENTES + 1,
                       T.ULT_FUENTE  = CASE WHEN f.MAS_RECIENTE = 1 THEN @Id ELSE T.ULT_FUENTE END,
                       T.ULT_PERIODO = CASE WHEN f.MAS_RECIENTE = 1 THEN @Periodo ELSE T.ULT_PERIODO END
                FROM dbo.TB_CORREOS_RESUMEN AS T
                INNER JOIN #VAL AS S ON S.DNI = T.DNI AND S.EMAIL = T.EMAIL
                CROSS APPLY (SELECT MAS_RECIENTE = CASE WHEN @Periodo IS NOT NULL
                                                         AND (T.ULT_PERIODO IS NULL OR @Periodo > T.ULT_PERIODO)
                                                        THEN 1 ELSE 0 END) AS f;
                SET @Existentes = @@ROWCOUNT;

                INSERT INTO dbo.TB_CORREOS_RESUMEN (DNI, EMAIL, ULT_FUENTE, ULT_PERIODO, N_FUENTES)
                SELECT S.DNI, S.EMAIL, @Id, @Periodo, 1
                FROM #VAL AS S
                WHERE NOT EXISTS (SELECT 1 FROM dbo.TB_CORREOS_RESUMEN AS T WHERE T.DNI = S.DNI AND T.EMAIL = S.EMAIL);
                SET @Nuevos = @@ROWCOUNT;

                UPDATE dbo.TB_CORREOS_FUENTES
                   SET ESTADO_CARGA = 'OK', PARES_LEIDOS = @Leidos, PARES_VALIDOS = @Validos,
                       PARES_INVALIDOS = @Leidos - @Validos, PARES_NUEVOS = @Nuevos, PARES_EXISTENTES = @Existentes,
                       FECHA_CARGA = SYSDATETIME(), DURACION_SEG = DATEDIFF(SECOND, @Ini, SYSDATETIME())
                 WHERE ID_FUENTE = @Id;
            COMMIT TRANSACTION;
        END TRY
        BEGIN CATCH
            IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
            UPDATE dbo.TB_CORREOS_FUENTES
               SET ESTADO_CARGA = 'ERROR', MENSAJE_ERROR = ERROR_MESSAGE(),
                   DURACION_SEG = DATEDIFF(SECOND, @Ini, SYSDATETIME())
             WHERE ID_FUENTE = @Id;
        END CATCH;
        FETCH NEXT FROM cur INTO @Id, @Fuente, @Doc, @Email, @Filtro, @Periodo;
    END;
    CLOSE cur;
    DEALLOCATE cur;

    SELECT ID_FUENTE, FUENTE, ESTADO_CARGA, FILAS_TABLA, PARES_LEIDOS, PARES_VALIDOS, PARES_INVALIDOS,
           PARES_NUEVOS, PARES_EXISTENTES, DURACION_SEG, MENSAJE_ERROR
    FROM dbo.TB_CORREOS_FUENTES
    WHERE FECHA_CARGA >= DATEADD(HOUR, -24, SYSDATETIME()) OR ESTADO_CARGA = 'ERROR'
    ORDER BY ID_FUENTE;
END;
GO

/* ---------- Bloque 4 · búsqueda V2 ----------
   Entrada: base3.dbo.dni, como la V1. Salida: las 2 columnas de la V1 (RUC_DNI, EMAIL) y 3 de apoyo para decidir:
     ULT_PERIODO      · período más reciente en que aparece el correo para ese DNI;
     N_FUENTES        · en cuántas tablas aparece ese DNI + correo;
     DNI_MISMO_CORREO · cuántos DNI distintos tienen ese mismo correo en todas las bases (alto = relleno o empresa).
   Orden por DNI: más reciente primero, luego el que aparece en más fuentes. No se descarta ningún correo válido. */
CREATE OR ALTER PROCEDURE dbo.SP_BUSQUEDA_EMAIL_V2
AS
BEGIN
    SET NOCOUNT ON;

    IF OBJECT_ID('tempdb..#DNI', 'U') IS NOT NULL DROP TABLE #DNI;
    SELECT DISTINCT
           x.D0 AS IDCLIENTE,
           CASE WHEN x.D0 NOT LIKE '%[^0-9]%' AND LEN(x.D0) BETWEEN 1 AND 7
                THEN RIGHT('00000000' + x.D0, 8) ELSE x.D0 END AS DNI
    INTO #DNI
    FROM base3.dbo.dni AS b
    CROSS APPLY (SELECT CONVERT(VARCHAR(50), REPLACE(LTRIM(RTRIM(CONVERT(VARCHAR(50), b.dni))), '"', '')) AS D0) AS x
    WHERE NULLIF(x.D0, '') IS NOT NULL;
    CREATE CLUSTERED INDEX IX_DNI ON #DNI (DNI);

    IF OBJECT_ID('tempdb..#R', 'U') IS NOT NULL DROP TABLE #R;
    SELECT d.IDCLIENTE, r.EMAIL, r.ULT_PERIODO, r.N_FUENTES
    INTO #R
    FROM #DNI AS d
    JOIN dbo.TB_CORREOS_RESUMEN AS r ON r.DNI = d.DNI COLLATE DATABASE_DEFAULT;

    SELECT r.IDCLIENTE AS RUC_DNI, r.EMAIL, r.ULT_PERIODO, r.N_FUENTES, m.DNI_MISMO_CORREO
    FROM #R AS r
    JOIN (SELECT e.EMAIL, COUNT_BIG(*) AS DNI_MISMO_CORREO
          FROM (SELECT DISTINCT EMAIL FROM #R) AS e
          JOIN dbo.TB_CORREOS_RESUMEN AS t ON t.EMAIL = e.EMAIL COLLATE DATABASE_DEFAULT
          GROUP BY e.EMAIL) AS m ON m.EMAIL = r.EMAIL
    ORDER BY r.IDCLIENTE, r.ULT_PERIODO DESC, r.N_FUENTES DESC, r.EMAIL;
END;
GO

/* ---------- Bloque 5 · validar fuentes y piloto ---------- */
-- 5.1 Validación (rápida, no lee datos). Si alguna sale ERROR, mándame el MENSAJE_ERROR antes de cargar.
EXEC dbo.SP_VALIDAR_FUENTES_CORREOS;
GO

-- 5.2 Piloto con las 3 primeras fuentes que no estén cargadas
EXEC dbo.SP_CARGA_CORREOS @MaxFuentes = 3;
GO

-- 5.3 Tamaño real por fila del resumen (incluye el índice por correo). Proyección: BYTES_POR_FILA x pares finales.
SELECT OBJECT_NAME(ps.object_id) AS Tabla,
       SUM(CASE WHEN ps.index_id IN (0, 1) THEN ps.row_count ELSE 0 END) AS Filas,
       CAST(SUM(ps.reserved_page_count) * 8 / 1024.0 AS DECIMAL(18, 1)) AS ReservadoMB,
       CAST(SUM(ps.reserved_page_count) * 8192.0
            / NULLIF(SUM(CASE WHEN ps.index_id IN (0, 1) THEN ps.row_count ELSE 0 END), 0) AS DECIMAL(10, 1)) AS BytesPorFila
FROM sys.dm_db_partition_stats AS ps
WHERE ps.object_id = OBJECT_ID('dbo.TB_CORREOS_RESUMEN')
GROUP BY ps.object_id;

-- Inválidos más repetidos del piloto (para revisar que la regla no esté botando correos buenos)
SELECT TOP (60) m.ID_FUENTE, f.FUENTE, m.EMAIL, m.PARES
FROM dbo.TB_CORREOS_INVALIDOS_MUESTRA AS m
JOIN dbo.TB_CORREOS_FUENTES AS f ON f.ID_FUENTE = m.ID_FUENTE
ORDER BY m.ID_FUENTE, m.PARES DESC;
GO

/* ---------- Carga completa (después de revisar el piloto) ----------
EXEC dbo.SP_CARGA_CORREOS;
*/

/* Fin: deja la sesión normal (por si la guardia la detuvo). */
SET NOEXEC OFF;
GO
