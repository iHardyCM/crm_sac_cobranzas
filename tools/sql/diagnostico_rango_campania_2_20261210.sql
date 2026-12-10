/* =====================================================================================
   Diagnóstico 2 · RANGO CAMPAÑA (Compartamos castigo 124 y 144)                 (10/12/2026)
   Solo lectura. Guardar en tools/salidas/RESULTADOS_diagnostico_rango_campania_2_20261210.TXT
   (Resultados a texto; los mensajes con la definición de las vistas también salen en el TXT).

   El diagnóstico 1 encontró la campaña en:
     VW_DASH_COMPARTAMOS_CASTIGO / VW_DASH_COMPARTAMOS_GRUPAL_CASTIGO : CAMPANA_MINIMA, CAMPANA_NORMAL, Rango_Campana
     SCORE_COMPARTAMOS_CASTIGO / SCORE_COMPARTAMOS_CASTIGO_GRUPAL     : CAMPANA, RANGO_CAMPANA
   Falta saber: cómo se calcula Rango_Campana, a qué nivel está (cliente o cuenta), de qué fecha es,
   y cuál monto es la campaña "especial" y cuál la "urgente".
   ===================================================================================== */
USE Compartamos_Castigo_Cobranzas;
SET NOCOUNT ON;

-- 1. Definición de las vistas (línea por línea en Mensajes)
DECLARE @v SYSNAME, @def NVARCHAR(MAX), @p INT, @linea NVARCHAR(4000);
DECLARE c CURSOR LOCAL FAST_FORWARD FOR
    SELECT name FROM sys.views
    WHERE name IN ('VW_DASH_COMPARTAMOS_CASTIGO', 'VW_DASH_COMPARTAMOS_GRUPAL_CASTIGO',
                   'SCORE_COMPARTAMOS_CASTIGO', 'SCORE_COMPARTAMOS_CASTIGO_GRUPAL')
    ORDER BY name;
OPEN c;
FETCH NEXT FROM c INTO @v;
WHILE @@FETCH_STATUS = 0
BEGIN
    PRINT '==================== ' + @v + ' ====================';
    SET @def = REPLACE(OBJECT_DEFINITION(OBJECT_ID(@v)), CHAR(13), '');
    WHILE LEN(@def) > 0
    BEGIN
        SET @p = CHARINDEX(CHAR(10), @def);
        IF @p = 0 SET @p = LEN(@def) + 1;
        SET @linea = LEFT(@def, @p - 1);
        IF LEN(LTRIM(@linea)) > 0 PRINT @linea;
        SET @def = SUBSTRING(@def, @p + 1, LEN(@def));
    END
    FETCH NEXT FROM c INTO @v;
END
CLOSE c; DEALLOCATE c;

-- 2. Muestra de filas (para ver columnas de fecha, DNI, cuenta)
SELECT TOP 3 'VW_DASH_COMPARTAMOS_CASTIGO' AS Vista, * FROM dbo.VW_DASH_COMPARTAMOS_CASTIGO;
SELECT TOP 3 'VW_DASH_COMPARTAMOS_GRUPAL_CASTIGO' AS Vista, * FROM dbo.VW_DASH_COMPARTAMOS_GRUPAL_CASTIGO;
SELECT TOP 3 'SCORE_COMPARTAMOS_CASTIGO' AS Vista, * FROM dbo.SCORE_COMPARTAMOS_CASTIGO;
SELECT TOP 3 'SCORE_COMPARTAMOS_CASTIGO_GRUPAL' AS Vista, * FROM dbo.SCORE_COMPARTAMOS_CASTIGO_GRUPAL;

-- 3. Distribución actual del rango de campaña (filas y montos)
SELECT 'IND · VW_DASH' AS Fuente, Rango_Campana, COUNT(*) AS Filas,
       SUM(CAMPANA_NORMAL) AS SumaNormal, SUM(CAMPANA_MINIMA) AS SumaMinima,
       MIN(CAMPANA_NORMAL) AS MinNormal, MAX(CAMPANA_NORMAL) AS MaxNormal
FROM dbo.VW_DASH_COMPARTAMOS_CASTIGO GROUP BY Rango_Campana ORDER BY Rango_Campana;

SELECT 'GRU · VW_DASH' AS Fuente, Rango_Campana, COUNT(*) AS Filas,
       SUM(CAMPANA_NORMAL) AS SumaNormal, SUM(CAMPANA_MINIMA) AS SumaMinima,
       MIN(CAMPANA_NORMAL) AS MinNormal, MAX(CAMPANA_NORMAL) AS MaxNormal
FROM dbo.VW_DASH_COMPARTAMOS_GRUPAL_CASTIGO GROUP BY Rango_Campana ORDER BY Rango_Campana;

SELECT 'IND · SCORE' AS Fuente, RANGO_CAMPANA, COUNT(*) AS Filas, SUM(CAMPANA) AS Suma, MIN(CAMPANA) AS Minimo, MAX(CAMPANA) AS Maximo
FROM dbo.SCORE_COMPARTAMOS_CASTIGO GROUP BY RANGO_CAMPANA ORDER BY RANGO_CAMPANA;

SELECT 'GRU · SCORE' AS Fuente, RANGO_CAMPANA, COUNT(*) AS Filas, SUM(CAMPANA) AS Suma, MIN(CAMPANA) AS Minimo, MAX(CAMPANA) AS Maximo
FROM dbo.SCORE_COMPARTAMOS_CASTIGO_GRUPAL GROUP BY RANGO_CAMPANA ORDER BY RANGO_CAMPANA;
