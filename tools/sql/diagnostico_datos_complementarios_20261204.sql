/* =====================================================================================
   diagnostico_datos_complementarios_20261204.sql · SOLO LECTURA
   Inventario de las tablas de datos complementarios (salida de Search_complementario.exe) en todas las
   bases, y cuánto cubren de cada cartera del generador: ubicación (para zona restringida), entidades
   reportantes y situación laboral.

   1. Tablas o vistas cuyo nombre contiene COMPLEMENT, en todas las bases en línea: filas y columnas.
   2. Para las que tienen DOCUMENTO: por cartera del generador, cuántos clientes cruzan, cuántos tienen
      departamento, cuántos en PIURA o TUMBES (hoy restringidas), con CANTIDAD_EMPRESAS y con ANIO_MES_COBRO.
      Si la tabla tiene CODMES, solo cuenta el último.
   Solo conteos, sin DNI.
   ===================================================================================== */
USE CobAuto;
GO
SET NOCOUNT ON;

IF OBJECT_ID('tempdb..#tab') IS NOT NULL DROP TABLE #tab;
CREATE TABLE #tab (Base SYSNAME, Esquema SYSNAME, Tabla SYSNAME, Tipo VARCHAR(10), Filas BIGINT NULL, Columnas NVARCHAR(MAX) NULL);

DECLARE @db SYSNAME, @sql NVARCHAR(MAX);
DECLARE bases CURSOR LOCAL FAST_FORWARD FOR
    SELECT name FROM sys.databases WHERE state_desc = 'ONLINE' AND database_id > 4 ORDER BY name;
OPEN bases; FETCH NEXT FROM bases INTO @db;
WHILE @@FETCH_STATUS = 0
BEGIN
    SET @sql = N'USE ' + QUOTENAME(@db) + N';
    INSERT INTO #tab (Base, Esquema, Tabla, Tipo, Filas, Columnas)
    SELECT DB_NAME(), s.name, o.name, o.type_desc,
           (SELECT SUM(p.rows) FROM sys.partitions AS p WHERE p.object_id = o.object_id AND p.index_id IN (0, 1)),
           STUFF((SELECT '', '' + c.name FROM sys.columns AS c WHERE c.object_id = o.object_id ORDER BY c.column_id
                  FOR XML PATH(''''), TYPE).value(''.'', ''NVARCHAR(MAX)''), 1, 2, '''')
    FROM sys.objects AS o JOIN sys.schemas AS s ON s.schema_id = o.schema_id
    WHERE o.type IN (''U'', ''V'') AND o.name LIKE ''%COMPLEMENT%'';';
    BEGIN TRY EXEC sp_executesql @sql; END TRY BEGIN CATCH END CATCH;
    FETCH NEXT FROM bases INTO @db;
END;
CLOSE bases; DEALLOCATE bases;

PRINT '=== 1. Tablas de datos complementarios ===';
SELECT Base, Esquema, Tabla, Tipo, Filas, Columnas FROM #tab ORDER BY Base, Tabla;

/* ---------- 2. Cobertura por cartera ---------- */
IF OBJECT_ID('tempdb..#uni') IS NOT NULL DROP TABLE #uni;
SELECT DISTINCT u.IdCartera, u.DNI COLLATE DATABASE_DEFAULT AS DNI
INTO #uni
FROM score.TelefonoUniverso AS u
WHERE u.ExcluidoListaNegra = 0;
CREATE CLUSTERED INDEX IX_uni ON #uni (DNI, IdCartera);

IF OBJECT_ID('tempdb..#cob') IS NOT NULL DROP TABLE #cob;
CREATE TABLE #cob (Fuente NVARCHAR(400), Periodo VARCHAR(20) NULL, IdCartera INT, ClientesCartera INT, Cruzan INT,
                   ConDepartamento INT, EnPiura INT, EnTumbes INT, ConEntidades INT, ConAnioMesCobro INT);

DECLARE @base SYSNAME, @esq SYSNAME, @tabla SYSNAME, @cols NVARCHAR(MAX), @fuente NVARCHAR(400), @filtro NVARCHAR(400),
        @dep NVARCHAR(200), @ent NVARCHAR(200), @cobro NVARCHAR(200), @per NVARCHAR(400);
DECLARE tablas CURSOR LOCAL FAST_FORWARD FOR
    SELECT Base, Esquema, Tabla, ',' + REPLACE(UPPER(Columnas), ' ', '') + ',' FROM #tab
    WHERE ',' + REPLACE(UPPER(Columnas), ' ', '') + ',' LIKE '%,DOCUMENTO,%';
OPEN tablas; FETCH NEXT FROM tablas INTO @base, @esq, @tabla, @cols;
WHILE @@FETCH_STATUS = 0
BEGIN
    SET @fuente = QUOTENAME(@base) + N'.' + QUOTENAME(@esq) + N'.' + QUOTENAME(@tabla);
    SET @filtro = CASE WHEN @cols LIKE '%,CODMES,%' THEN N' WHERE CODMES = (SELECT MAX(CODMES) FROM ' + @fuente + N')' ELSE N'' END;
    SET @per    = CASE WHEN @cols LIKE '%,CODMES,%' THEN N'(SELECT CONVERT(VARCHAR(20), MAX(CODMES)) FROM ' + @fuente + N')' ELSE N'NULL' END;
    SET @dep    = CASE WHEN @cols LIKE '%,DEPARTAMENTO,%' THEN N'NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), d.DEPARTAMENTO))), '''')' ELSE N'NULL' END;
    SET @ent    = CASE WHEN @cols LIKE '%,CANTIDAD_EMPRESAS,%' THEN N'd.CANTIDAD_EMPRESAS' ELSE N'NULL' END;
    SET @cobro  = CASE WHEN @cols LIKE '%,ANIO_MES_COBRO,%' THEN N'd.ANIO_MES_COBRO' ELSE N'NULL' END;
    SET @sql = N'
    ;WITH d AS (
        SELECT CASE WHEN LEN(x.Doc) BETWEEN 1 AND 7 AND x.Doc NOT LIKE ''%[^0-9]%'' THEN RIGHT(''0000000'' + x.Doc, 8) ELSE x.Doc END
                   COLLATE DATABASE_DEFAULT AS DNI,
               ' + @dep + N' AS Dep, ' + @ent + N' AS Ent, ' + @cobro + N' AS Cobro
        FROM ' + @fuente + N' AS d
        CROSS APPLY (SELECT LTRIM(RTRIM(CONVERT(VARCHAR(30), d.DOCUMENTO))) AS Doc) AS x' + @filtro + N'
    )
    INSERT INTO #cob
    SELECT @f, ' + @per + N', u.IdCartera, COUNT(DISTINCT u.DNI),
           COUNT(DISTINCT d.DNI),
           COUNT(DISTINCT CASE WHEN d.Dep IS NOT NULL THEN d.DNI END),
           COUNT(DISTINCT CASE WHEN d.Dep COLLATE Latin1_General_CI_AI = ''PIURA'' THEN d.DNI END),
           COUNT(DISTINCT CASE WHEN d.Dep COLLATE Latin1_General_CI_AI = ''TUMBES'' THEN d.DNI END),
           COUNT(DISTINCT CASE WHEN d.Ent IS NOT NULL THEN d.DNI END),
           COUNT(DISTINCT CASE WHEN d.Cobro IS NOT NULL THEN d.DNI END)
    FROM #uni AS u LEFT JOIN d ON d.DNI = u.DNI
    GROUP BY u.IdCartera;';
    BEGIN TRY EXEC sp_executesql @sql, N'@f NVARCHAR(400)', @f = @fuente; END TRY
    BEGIN CATCH INSERT INTO #cob (Fuente, IdCartera) VALUES (@fuente + N' · ERROR: ' + ERROR_MESSAGE(), -1); END CATCH;
    FETCH NEXT FROM tablas INTO @base, @esq, @tabla, @cols;
END;
CLOSE tablas; DEALLOCATE tablas;

PRINT '=== 2. Cobertura por tabla y cartera (solo filas donde cruza algún cliente) ===';
SELECT Fuente, Periodo, IdCartera, ClientesCartera, Cruzan, ConDepartamento, EnPiura, EnTumbes, ConEntidades, ConAnioMesCobro
FROM #cob
WHERE Cruzan > 0 OR IdCartera = -1
ORDER BY IdCartera, Cruzan DESC;

/* ---------- 3. Carteras sin DEPARTAMENTO propio en el generador ---------- */
PRINT '=== 3. Carteras sin DEPARTAMENTO en el generador (la zona restringida no las alcanza) ===';
SELECT e.IdCartera
FROM score.BaseTrabajoEstado AS e
WHERE NOT EXISTS (SELECT 1 FROM score.CampoCartera AS k WHERE k.IdCartera = e.IdCartera AND k.Campo = 'DEPARTAMENTO')
ORDER BY e.IdCartera;
GO
