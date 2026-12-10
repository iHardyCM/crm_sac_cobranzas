/* =====================================================================================
   Diagnóstico · RANGO CAMPAÑA en el generador de bases                          (10/12/2026)
   Solo lectura. Guardar el resultado en tools/salidas/RESULTADOS_diagnostico_rango_campania_20261210.TXT

   Pedido: así como existe RANGO_CAPITAL, un filtro RANGO_CAMPAÑA en las carteras que tienen campaña
   (Compartamos castigo: campaña ESPECIAL y URGENTE). Antes de construirlo hay que saber de qué tabla y
   columna sale el monto de campaña de cada cartera y si está por cliente o por cuenta.
   ===================================================================================== */
SET NOCOUNT ON;

-- 1. Columnas con pinta de campaña en las bases de Compartamos castigo
SELECT 'Compartamos_Castigo_Cobranzas' AS Base, s.name AS Esquema, o.name AS Objeto, o.type_desc AS Tipo,
       c.name AS Columna, t.name AS TipoDato
FROM Compartamos_Castigo_Cobranzas.sys.columns AS c
INNER JOIN Compartamos_Castigo_Cobranzas.sys.objects AS o ON o.object_id = c.object_id
INNER JOIN Compartamos_Castigo_Cobranzas.sys.schemas AS s ON s.schema_id = o.schema_id
INNER JOIN Compartamos_Castigo_Cobranzas.sys.types AS t ON t.user_type_id = c.user_type_id
WHERE o.type IN ('U', 'V')
  AND (c.name LIKE '%CAMP%' OR c.name LIKE '%ESPECIAL%' OR c.name LIKE '%URGENT%'
       OR c.name LIKE '%DSCTO%' OR c.name LIKE '%DESCUENTO%' OR c.name LIKE '%CONDONA%')
ORDER BY o.name, c.name;

-- 2. Lo mismo en CobAuto (score) y en el catálogo del generador
SELECT 'CobAuto' AS Base, s.name AS Esquema, o.name AS Objeto, c.name AS Columna
FROM CobAuto.sys.columns AS c
INNER JOIN CobAuto.sys.objects AS o ON o.object_id = c.object_id
INNER JOIN CobAuto.sys.schemas AS s ON s.schema_id = o.schema_id
WHERE o.type IN ('U', 'V')
  AND (c.name LIKE '%CAMP%' OR c.name LIKE '%ESPECIAL%' OR c.name LIKE '%URGENT%')
ORDER BY o.name, c.name;

SELECT c.Codigo, c.Etiqueta, c.Grupo, c.TipoFiltro, c.Origen, c.ColumnaOrigen, cc.IdCartera, cc.Nivel, cc.Tabla, cc.Columna
FROM CobAuto.score.Campo AS c
LEFT JOIN CobAuto.score.CampoCartera AS cc ON cc.Campo = c.Codigo
WHERE c.Codigo LIKE '%CAMP%' OR c.Etiqueta LIKE '%campa%' OR c.Codigo LIKE '%RANGO%'
ORDER BY c.Codigo, cc.IdCartera;
