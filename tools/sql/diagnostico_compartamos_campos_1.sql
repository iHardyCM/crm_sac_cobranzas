/* =====================================================================================
   COMPARTAMOS VIGENTE (126, 128, 133) · CAMPOS PARA LAS BASES USUALES (solo lectura)   27/11/2026
   No escribe nada. Guardar la salida en tools/salidas/diagnostico_compartamos_campos_1.txt (texto).

   Para llevar al generador (Hardy, 27/11):
     - Excluir por defecto en las bases usuales: IMPULSA (FLG_IMPULSO) y calificación NORMAL / CPP.
         126 IND : Desarrollo.dbo.compartamos_individual (FLG_IMPULSO, Calif_Provisiones)
         128 CCM : Desarrollo.dbo.compartamos_CCM        (FLG_IMPULSO, Calif_Provisiones)
         133 GRUP: Desarrollo.dbo.compartamos_grupal     (CAL_PROV)
     - No tocar NUNCA a los clientes con condición "PAGO <mes actual>" en 126, 128 y 133.

   1. Columnas de las tres tablas (para saber la llave del cliente y el periodo)
   2. Valores de FLG_IMPULSO y de la calificación, con cantidad de filas
   3. Columnas que parecen DNI / documento: cuántos valores distintos y cuántos cruzan con la base del score
   4. Lo que el generador ya tiene: SEGMENTO_IMPULSO (126/128) y CONDICION (133)
   5. Condiciones con "PAGO" en SISCOB (126, 128, 133) y en la CONDICION de la 133
   6. 126/128: departamento vacío en la fuente del generador (por qué solo ~3 % tiene departamento)

   Cada sección es un bloque aparte (GO): si una columna tiene otro nombre en alguna tabla, falla solo esa
   sección y las demás corren igual. Pásame también los mensajes de error, si salen.
   ===================================================================================== */
USE CobAuto;
GO
SET NOCOUNT ON;
GO

/* ---------------------------------------------------------------- 1. columnas */
PRINT '=== 1. Columnas de las tablas de Desarrollo ===';
SELECT c.TABLE_NAME, c.ORDINAL_POSITION, c.COLUMN_NAME, c.DATA_TYPE
FROM Desarrollo.INFORMATION_SCHEMA.COLUMNS AS c
WHERE c.TABLE_SCHEMA = 'dbo'
  AND c.TABLE_NAME IN ('compartamos_individual', 'compartamos_CCM', 'compartamos_grupal')
ORDER BY c.TABLE_NAME, c.ORDINAL_POSITION;

/* ---------------------------------------------------------------- 2. valores */
GO
PRINT '=== 2a. IND · FLG_IMPULSO x Calif_Provisiones (filas) ===';
SELECT CONVERT(NVARCHAR(50), FLG_IMPULSO) AS FLG_IMPULSO, CONVERT(NVARCHAR(50), Calif_Provisiones) AS Calif_Provisiones, COUNT(*) AS Filas
FROM Desarrollo.dbo.compartamos_individual WITH (NOLOCK)
GROUP BY CONVERT(NVARCHAR(50), FLG_IMPULSO), CONVERT(NVARCHAR(50), Calif_Provisiones)
ORDER BY 1, 2;

GO
PRINT '=== 2b. CCM · FLG_IMPULSO x Calif_Provisiones (filas) ===';
SELECT CONVERT(NVARCHAR(50), FLG_IMPULSO) AS FLG_IMPULSO, CONVERT(NVARCHAR(50), Calif_Provisiones) AS Calif_Provisiones, COUNT(*) AS Filas
FROM Desarrollo.dbo.compartamos_CCM WITH (NOLOCK)
GROUP BY CONVERT(NVARCHAR(50), FLG_IMPULSO), CONVERT(NVARCHAR(50), Calif_Provisiones)
ORDER BY 1, 2;

GO
PRINT '=== 2c. GRUPAL · CAL_PROV (filas) ===';
SELECT CONVERT(NVARCHAR(50), CAL_PROV) AS CAL_PROV, COUNT(*) AS Filas
FROM Desarrollo.dbo.compartamos_grupal WITH (NOLOCK)
GROUP BY CONVERT(NVARCHAR(50), CAL_PROV)
ORDER BY 1;

GO
/* ---------------------------------------------------------------- 3. llave del cliente */
-- Para cada columna cuyo nombre parece documento o fecha de corte: valores distintos y, si es documento,
-- cuántos cruzan con los clientes de la base del score de su cartera (score.BaseTrabajoCliente).
PRINT '=== 3. Columnas candidatas a llave (documento) y a periodo ===';
DECLARE @r TABLE (Tabla SYSNAME, Columna SYSNAME, Tipo VARCHAR(10), Distintos INT, CruzanConScore INT, Minimo NVARCHAR(60), Maximo NVARCHAR(60));
DECLARE @tab SYSNAME, @col SYSNAME, @car INT, @sql NVARCHAR(MAX);
DECLARE cur CURSOR LOCAL FAST_FORWARD FOR
    SELECT c.TABLE_NAME, c.COLUMN_NAME,
           CASE c.TABLE_NAME WHEN 'compartamos_individual' THEN 126 WHEN 'compartamos_CCM' THEN 128 ELSE 133 END
    FROM Desarrollo.INFORMATION_SCHEMA.COLUMNS AS c
    WHERE c.TABLE_SCHEMA = 'dbo'
      AND c.TABLE_NAME IN ('compartamos_individual', 'compartamos_CCM', 'compartamos_grupal')
      AND (c.COLUMN_NAME LIKE '%DNI%' OR c.COLUMN_NAME LIKE '%DOC%' OR c.COLUMN_NAME LIKE '%NRO%'
           OR c.COLUMN_NAME LIKE '%FECHA%' OR c.COLUMN_NAME LIKE '%PERIODO%' OR c.COLUMN_NAME LIKE '%CORTE%' OR c.COLUMN_NAME LIKE '%MES%');
OPEN cur;
FETCH NEXT FROM cur INTO @tab, @col, @car;
WHILE @@FETCH_STATUS = 0
BEGIN
    IF @col LIKE '%DNI%' OR @col LIKE '%DOC%' OR @col LIKE '%NRO%'
        SET @sql = N'SELECT @t, @c, ''DOCUMENTO'', COUNT(DISTINCT LTRIM(RTRIM(CONVERT(VARCHAR(20), x.' + QUOTENAME(@col) + N'))) ), '
                 + N'(SELECT COUNT(*) FROM score.BaseTrabajoCliente AS b WHERE b.IdCartera = @car AND EXISTS (SELECT 1 FROM Desarrollo.dbo.'
                 + QUOTENAME(@tab) + N' AS y WITH (NOLOCK) WHERE RIGHT(''00000000'' + LTRIM(RTRIM(CONVERT(VARCHAR(20), y.' + QUOTENAME(@col)
                 + N'))), 8) COLLATE DATABASE_DEFAULT = RIGHT(''00000000'' + b.DNI, 8))), NULL, NULL '
                 + N'FROM Desarrollo.dbo.' + QUOTENAME(@tab) + N' AS x WITH (NOLOCK);';
    ELSE
        SET @sql = N'SELECT @t, @c, ''PERIODO'', COUNT(DISTINCT x.' + QUOTENAME(@col) + N'), NULL, '
                 + N'CONVERT(NVARCHAR(60), MIN(x.' + QUOTENAME(@col) + N')), CONVERT(NVARCHAR(60), MAX(x.' + QUOTENAME(@col) + N')) '
                 + N'FROM Desarrollo.dbo.' + QUOTENAME(@tab) + N' AS x WITH (NOLOCK);';
    BEGIN TRY
        INSERT INTO @r EXEC sp_executesql @sql, N'@t SYSNAME, @c SYSNAME, @car INT', @t = @tab, @c = @col, @car = @car;
    END TRY
    BEGIN CATCH
        INSERT INTO @r VALUES (@tab, @col, 'ERROR', NULL, NULL, LEFT(ERROR_MESSAGE(), 60), NULL);
    END CATCH;
    FETCH NEXT FROM cur INTO @tab, @col, @car;
END;
CLOSE cur; DEALLOCATE cur;

SELECT r.*, (SELECT COUNT(*) FROM score.BaseTrabajoCliente AS b
             WHERE b.IdCartera = CASE r.Tabla WHEN 'compartamos_individual' THEN 126 WHEN 'compartamos_CCM' THEN 128 ELSE 133 END) AS ClientesScore
FROM @r AS r ORDER BY r.Tabla, r.Tipo, r.Columna;

GO
/* ---------------------------------------------------------------- 4. lo que el generador ya tiene */
PRINT '=== 4. Campos ya cargados en el generador (score.BaseTrabajoDato) ===';
SELECT d.IdCartera, d.Campo, d.Valor, COUNT(DISTINCT d.DNI) AS Clientes
FROM score.BaseTrabajoDato AS d
WHERE (d.IdCartera IN (126, 128) AND d.Campo = 'SEGMENTO_IMPULSO')
   OR (d.IdCartera = 133 AND d.Campo = 'CONDICION')
GROUP BY d.IdCartera, d.Campo, d.Valor
ORDER BY d.IdCartera, d.Campo, Clientes DESC;

GO
/* ---------------------------------------------------------------- 5. condiciones con PAGO */
PRINT '=== 5a. Condición SISCOB con "PAGO" (126, 128, 133): clientes por valor ===';
SELECT cl.IdCartera,
       COALESCE(NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(200), cn.Descripcion))), N''), CONVERT(NVARCHAR(200), cn.Codigo)) AS CondicionSiscob,
       COUNT(DISTINCT cl.Dni) AS Clientes
FROM siscob.dbo.Cliente AS cl WITH (NOLOCK)
INNER JOIN siscob.dbo.Condicion AS cn WITH (NOLOCK) ON cn.IdCondicion = cl.IdCondicion
WHERE cl.IdCartera IN (126, 128, 133)
  AND (CONVERT(NVARCHAR(200), cn.Descripcion) LIKE N'%PAGO%' OR CONVERT(NVARCHAR(200), cn.Codigo) LIKE N'%PAGO%')
GROUP BY cl.IdCartera, COALESCE(NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(200), cn.Descripcion))), N''), CONVERT(NVARCHAR(200), cn.Codigo))
ORDER BY cl.IdCartera, Clientes DESC;

GO
PRINT '=== 5b. Condición SISCOB en la base del score (126, 128, 133): todos los valores ===';
SELECT t.IdCartera, t.Condicion, COUNT(DISTINCT t.DNI) AS Clientes
FROM (SELECT DISTINCT b.IdCartera, b.DNI, b.Condicion FROM score.vw_BaseTrabajo AS b WHERE b.IdCartera IN (126, 128, 133)) AS t
GROUP BY t.IdCartera, t.Condicion
ORDER BY t.IdCartera, Clientes DESC;

GO
/* ---------------------------------------------------------------- 6. departamento vacío en 126/128 */
PRINT '=== 6. 126/128: clientes del último corte de la fuente con y sin DEPARTAMENTO ===';
SELECT c.ID_CARTERA, c.FECHA_CORTE, COUNT(*) AS Filas,
       SUM(CASE WHEN NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(200), c.DEPARTAMENTO))), N'') IS NULL THEN 1 ELSE 0 END) AS SinDepartamento
FROM Compartamos_Vigente_Cobranzas.dbo.VW_COMPARTAMOS_VIGENTE_CLIENTE_BI_ANALITICO AS c WITH (NOLOCK)
WHERE c.ID_CARTERA IN (126, 128)
  AND c.FECHA_CORTE = (SELECT MAX(x.FECHA_CORTE) FROM Compartamos_Vigente_Cobranzas.dbo.VW_COMPARTAMOS_VIGENTE_CLIENTE_BI_ANALITICO AS x WITH (NOLOCK)
                       WHERE x.ID_CARTERA = c.ID_CARTERA AND x.FECHA_CORTE <= CAST(GETDATE() AS DATE))
GROUP BY c.ID_CARTERA, c.FECHA_CORTE;
GO
