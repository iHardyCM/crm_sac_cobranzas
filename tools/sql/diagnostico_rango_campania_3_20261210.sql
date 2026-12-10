/* =====================================================================================
   Diagnóstico 3 · RANGO CAMPAÑA (campaña real)                                  (10/12/2026)
   Solo lectura. Guardar en tools/salidas/RESULTADOS_diagnostico_rango_campania_3_20261210.TXT

   Regla de Hardy (10/12/2026): campaña real = (1 - Porcent_Camp) * saldo capital.
   CAMPANA_NORMAL y CAMPANA_MINIMA NO son la campaña real (llevan un % encima para cobrar más).
   Porcent_Camp está en dbo.compartamos_castigo, dbo.HIST_GRUPAL_CASTIGO y en las vistas
   reproceso_202611_v1.FUENTE_CI / FUENTE_CG. Falta saber columnas de DNI, capital y periodo, y el nivel
   (una fila por cuenta o por cliente) para sumar bien por cliente.
   ===================================================================================== */
USE Compartamos_Castigo_Cobranzas;
SET NOCOUNT ON;

-- 1. Columnas de las 4 fuentes
SELECT s.name AS Esquema, o.name AS Objeto, c.column_id AS N, c.name AS Columna, t.name AS Tipo
FROM sys.columns AS c
INNER JOIN sys.objects AS o ON o.object_id = c.object_id
INNER JOIN sys.schemas AS s ON s.schema_id = o.schema_id
INNER JOIN sys.types AS t ON t.user_type_id = c.user_type_id
WHERE (s.name = 'dbo' AND o.name IN ('compartamos_castigo', 'HIST_GRUPAL_CASTIGO'))
   OR (s.name = 'reproceso_202611_v1' AND o.name IN ('FUENTE_CI', 'FUENTE_CG'))
ORDER BY s.name, o.name, c.column_id;

-- 2. Muestra
SELECT TOP 3 'compartamos_castigo' AS Fuente, * FROM dbo.compartamos_castigo;
SELECT TOP 3 'HIST_GRUPAL_CASTIGO' AS Fuente, * FROM dbo.HIST_GRUPAL_CASTIGO;

-- 3. Escala del porcentaje (¿0.60 o 60?) y vacíos
SELECT 'compartamos_castigo' AS Fuente, COUNT(*) AS Filas, MIN(Porcent_Camp) AS Minimo, MAX(Porcent_Camp) AS Maximo,
       SUM(CASE WHEN Porcent_Camp IS NULL THEN 1 ELSE 0 END) AS SinPorcentaje
FROM dbo.compartamos_castigo
UNION ALL
SELECT 'HIST_GRUPAL_CASTIGO', COUNT(*), MIN(Porcent_Camp), MAX(Porcent_Camp),
       SUM(CASE WHEN Porcent_Camp IS NULL THEN 1 ELSE 0 END)
FROM dbo.HIST_GRUPAL_CASTIGO;
