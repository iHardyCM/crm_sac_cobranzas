/* =====================================================================================
   dni_para_search_sin_complementario.sql · 04/12/2026 · SOLO LECTURA
   DNI de las carteras indicadas que no tienen datos complementarios (score.DatoComplementario), para llevarlos
   a Search. Search acepta hasta 20.000 DNI por búsqueda: la columna Lote los separa en grupos de 20.000.

   Cómo sacar cada archivo:
     1. Cambia @Carteras si hace falta y ejecuta.
     2. En la grilla, filtra o copia solo la columna DNI de un Lote (Lote = 1, luego 2...).
     3. Pégala en un .txt sin cabecera (un DNI por línea) y súbelo a Search.
   Cuando tengas el resultado del exe, cárgalo en Search → "Datos complementarios (formato del exe)"
   y luego "Actualizar" las carteras en el generador.
   ===================================================================================== */
USE CobAuto;
SET NOCOUNT ON;

DECLARE @Carteras TABLE (IdCartera INT PRIMARY KEY);
INSERT INTO @Carteras VALUES (126), (128), (133);

;WITH cli AS (
    SELECT DISTINCT LTRIM(RTRIM(CONVERT(VARCHAR(20), u.DNI))) COLLATE DATABASE_DEFAULT AS DNI
    FROM score.TelefonoUniverso AS u
    JOIN @Carteras AS c ON c.IdCartera = u.IdCartera
    UNION
    SELECT LTRIM(RTRIM(CONVERT(VARCHAR(20), b.DNI))) COLLATE DATABASE_DEFAULT
    FROM score.BaseTrabajoCliente AS b
    JOIN @Carteras AS c ON c.IdCartera = b.IdCartera
),
falta AS (
    SELECT cli.DNI
    FROM cli
    WHERE cli.DNI <> ''
      AND NOT EXISTS (SELECT 1 FROM score.DatoComplementario AS x WHERE x.DNI = cli.DNI)
)
SELECT (ROW_NUMBER() OVER (ORDER BY DNI) - 1) / 20000 + 1 AS Lote, DNI
FROM falta
ORDER BY Lote, DNI;

-- Resumen: cuántos DNI por lote
;WITH cli AS (
    SELECT DISTINCT LTRIM(RTRIM(CONVERT(VARCHAR(20), u.DNI))) COLLATE DATABASE_DEFAULT AS DNI
    FROM score.TelefonoUniverso AS u JOIN @Carteras AS c ON c.IdCartera = u.IdCartera
    UNION
    SELECT LTRIM(RTRIM(CONVERT(VARCHAR(20), b.DNI))) COLLATE DATABASE_DEFAULT
    FROM score.BaseTrabajoCliente AS b JOIN @Carteras AS c ON c.IdCartera = b.IdCartera
)
SELECT COUNT(*) AS DniCarteras,
       SUM(CASE WHEN x.DNI IS NULL THEN 1 ELSE 0 END) AS SinComplementario,
       CEILING(SUM(CASE WHEN x.DNI IS NULL THEN 1 ELSE 0 END) / 20000.0) AS ArchivosParaSearch
FROM cli
LEFT JOIN score.DatoComplementario AS x ON x.DNI = cli.DNI
WHERE cli.DNI <> '';
