/* =====================================================================================
   diagnostico_situacion_laboral_20261204.sql · SOLO LECTURA
   Después de la fase 23 casi nadie salió DEPENDIENTE (43) y hay 314.281 "SIN DATO" (tienen anio_mes_cobro pero
   ruc_estado no es A/C/D/P). En el archivo del exe ruc_estado viene A/C/P y ~40% sale A, así que en las tablas
   algo viene distinto. Este script muestra qué valores reales tienen esas columnas y cómo se reparte la zona.
   Guardar la salida en tools/salidas/resultados_diagnostico_situacion_laboral.txt
   ===================================================================================== */
USE CobAuto;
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

CREATE TABLE #tipos (Fuente NVARCHAR(200), Columna SYSNAME, Tipo SYSNAME, Largo INT, Posicion INT);
CREATE TABLE #valores (Fuente NVARCHAR(200), Columna SYSNAME, Valor NVARCHAR(100), Largo INT, PrimerCaracter INT, Filas INT);

DECLARE @base SYSNAME, @tabla SYSNAME, @obj NVARCHAR(400), @sql NVARCHAR(MAX), @col SYSNAME;
DECLARE c CURSOR LOCAL FAST_FORWARD FOR SELECT Base, Tabla FROM @fuentes ORDER BY Orden;
OPEN c; FETCH NEXT FROM c INTO @base, @tabla;
WHILE @@FETCH_STATUS = 0
BEGIN
    SET @obj = QUOTENAME(@base) + N'.dbo.' + QUOTENAME(@tabla);
    -- 1. tipo de dato y posición de las columnas que usa la fase 23
    SET @sql = N'INSERT INTO #tipos SELECT @obj, c.name, t.name, c.max_length, c.column_id
                 FROM ' + QUOTENAME(@base) + N'.sys.columns AS c
                 JOIN ' + QUOTENAME(@base) + N'.sys.types AS t ON t.user_type_id = c.user_type_id
                 WHERE c.object_id = OBJECT_ID(@obj)
                   AND c.name IN (''DOCUMENTO'', ''CODMES'', ''anio_mes_cobro'', ''ruc_estado'', ''ruc_sueldo'',
                                  ''ruc_trabajo'', ''cantidad_empresas'', ''departamento'');';
    EXEC sp_executesql @sql, N'@obj NVARCHAR(400)', @obj = @obj;

    -- 2. valores más frecuentes de ruc_estado y anio_mes_cobro (con largo y código del primer carácter)
    DECLARE k CURSOR LOCAL FAST_FORWARD FOR SELECT v FROM (VALUES ('ruc_estado'), ('anio_mes_cobro')) AS x (v);
    OPEN k; FETCH NEXT FROM k INTO @col;
    WHILE @@FETCH_STATUS = 0
    BEGIN
        IF COL_LENGTH(@obj, @col) IS NOT NULL
        BEGIN
            SET @sql = N'INSERT INTO #valores
                SELECT TOP (12) @obj, @col, LEFT(CONVERT(NVARCHAR(100), d.' + QUOTENAME(@col) + N'), 100),
                       LEN(CONVERT(NVARCHAR(100), d.' + QUOTENAME(@col) + N')),
                       UNICODE(CONVERT(NVARCHAR(100), d.' + QUOTENAME(@col) + N')), COUNT(*)
                FROM ' + @obj + N' AS d
                GROUP BY LEFT(CONVERT(NVARCHAR(100), d.' + QUOTENAME(@col) + N'), 100),
                         LEN(CONVERT(NVARCHAR(100), d.' + QUOTENAME(@col) + N')),
                         UNICODE(CONVERT(NVARCHAR(100), d.' + QUOTENAME(@col) + N'))
                ORDER BY COUNT(*) DESC;';
            EXEC sp_executesql @sql, N'@obj NVARCHAR(400), @col SYSNAME', @obj = @obj, @col = @col;
        END;
        FETCH NEXT FROM k INTO @col;
    END;
    CLOSE k; DEALLOCATE k;
    FETCH NEXT FROM c INTO @base, @tabla;
END;
CLOSE c; DEALLOCATE c;

PRINT '=== 1. Tipo de dato de las columnas usadas ===';
SELECT Fuente, Columna, Tipo, Largo, Posicion FROM #tipos ORDER BY Fuente, Posicion;

PRINT '=== 2. Valores más frecuentes de ruc_estado y anio_mes_cobro por tabla ===';
SELECT Fuente, Columna, Valor, Largo, PrimerCaracter, Filas FROM #valores ORDER BY Fuente, Columna, Filas DESC;

PRINT '=== 3. Lo que quedó en score.DatoComplementario: situación por fuente ===';
SELECT Fuente, SituacionLaboral, COUNT(*) AS Dni, MIN(AnioMesCobro) AS CobroMin, MAX(AnioMesCobro) AS CobroMax,
       MAX(PeriodoReferencia) AS Referencia
FROM score.DatoComplementario
GROUP BY Fuente, SituacionLaboral
ORDER BY Fuente, Dni DESC;

PRINT '=== 4. "SIN DATO": qué trae RucEstado ===';
SELECT TOP (20) RucEstado, LEN(RucEstado) AS Largo, UNICODE(RucEstado) AS PrimerCaracter, COUNT(*) AS Dni
FROM score.DatoComplementario
WHERE SituacionLaboral = N'SIN DATO'
GROUP BY RucEstado
ORDER BY Dni DESC;

PRINT '=== 5. Zona restringida: clientes excluidos por cartera, nivel y valor ===';
SELECT z.IdCartera, z.Nivel, z.Valor,
       CASE WHEN cc.Tabla = N'score.DatoComplementario' THEN 'COMPLEMENTARIO' ELSE 'CORTE CARTERA' END AS OrigenDato,
       COUNT(DISTINCT z.DNI) AS Clientes
FROM score.vw_ClienteZonaRestringida AS z
LEFT JOIN score.CampoCartera AS cc ON cc.Campo = z.Nivel AND cc.IdCartera = z.IdCartera
GROUP BY z.IdCartera, z.Nivel, z.Valor, CASE WHEN cc.Tabla = N'score.DatoComplementario' THEN 'COMPLEMENTARIO' ELSE 'CORTE CARTERA' END
ORDER BY z.IdCartera, Clientes DESC;

PRINT '=== 6. Zonas restringidas activas ===';
SELECT IdZona, Nivel, Valor, Origen, AplicaTodas, Desde, Hasta FROM score.ZonaRestringida WHERE Activo = 1 ORDER BY IdZona;

DROP TABLE #tipos; DROP TABLE #valores;
