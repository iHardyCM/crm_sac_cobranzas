/* G1 · Inventario instalado del generador. Solo lectura y sin datos de clientes.
   Ejecutar Hardy en CobAuto para contrastar las fuentes estáticas de las notas.
*/
USE CobAuto;
GO

-- Carteras reales que listar_carteras puede ofrecer antes de filtrar permisos.
SELECT e.IdCartera, e.Fuente, e.FechaCorteFuente, e.FechaArmado
FROM score.BaseTrabajoEstado AS e
ORDER BY e.IdCartera;
GO

-- Combinadas activas; listar_carteras exige además miembros armados y permitidos.
IF OBJECT_ID('score.CarteraCombinada', 'U') IS NOT NULL
   AND OBJECT_ID('score.CarteraCombinadaMiembro', 'U') IS NOT NULL
BEGIN
    SELECT c.IdCartera, c.Nombre, m.IdCarteraMiembro
    FROM score.CarteraCombinada AS c
    INNER JOIN score.CarteraCombinadaMiembro AS m ON m.IdCartera = c.IdCartera
    WHERE c.Activo = 1
    ORDER BY c.IdCartera, m.IdCarteraMiembro;
END;
GO

-- Campos relevantes presentes en el catálogo instalado. Coincidencia de nombre
-- no equivale a una definición aprobada de deuda o campaña para el archivo.
SELECT c.Codigo, c.Origen, cc.IdCartera, cc.Nivel, cc.Tabla, cc.Columna
FROM score.Campo AS c
LEFT JOIN score.CampoCartera AS cc ON cc.Campo = c.Codigo
WHERE UPPER(c.Codigo) LIKE '%CAPITAL%'
   OR UPPER(c.Codigo) LIKE '%DEUDA%'
   OR UPPER(c.Codigo) LIKE '%CAMP%'
   OR UPPER(c.Codigo) LIKE '%DSCTO%'
ORDER BY c.Codigo, cc.IdCartera;
GO
