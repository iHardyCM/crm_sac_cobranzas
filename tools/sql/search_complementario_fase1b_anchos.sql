/* =====================================================================================
   search_complementario_fase1b_anchos.sql · 04/12/2026
   Agranda columnas de texto del esquema [search] que quedaron justas.

   Por qué: en el lote Busqueda_02430221 el nombre de empresa más largo de EsSalud mide 199 caracteres
   (la columna admite 200), y Search trae filas corridas con direcciones dentro de SEXO o ESTADO CIVIL.
   Un texto más largo que la columna hace fallar el lote completo ("String or binary data would be truncated").

   Solo amplía tamaños (no borra ni cambia datos). Se puede correr más de una vez.
   ===================================================================================== */
USE CobAuto;
GO

/* Bloque 0 · tamaños actuales (solo lectura) */
SELECT t.name AS Tabla, c.name AS Columna, ty.name AS Tipo,
       CASE WHEN ty.name IN ('nvarchar','nchar') THEN c.max_length / 2 ELSE c.max_length END AS Largo
FROM sys.columns AS c
JOIN sys.tables AS t ON t.object_id = c.object_id
JOIN sys.schemas AS s ON s.schema_id = t.schema_id
JOIN sys.types AS ty ON ty.user_type_id = c.user_type_id
WHERE s.name = 'search'
  AND (t.name + '.' + c.name) IN ('Empleo.Empresa', 'Resumen.RucEmpresa', 'Resumen.EmpleoEmpresa',
                                  'Persona.SexoOriginal', 'Persona.EstadoCivil', 'Resumen.Sexo',
                                  'Resumen.EstadoCivil', 'Ruc.RazonSocial', 'Ruc.NombreComercial',
                                  'Direccion.Direccion', 'Resumen.Direccion')
ORDER BY t.name, c.name;
GO

/* Bloque 1 · ampliar */
ALTER TABLE search.Empleo    ALTER COLUMN Empresa         NVARCHAR(400) NULL;
ALTER TABLE search.Resumen   ALTER COLUMN RucEmpresa      NVARCHAR(400) NULL;
ALTER TABLE search.Resumen   ALTER COLUMN EmpleoEmpresa   NVARCHAR(400) NULL;
ALTER TABLE search.Persona   ALTER COLUMN SexoOriginal    NVARCHAR(300) NULL;
ALTER TABLE search.Persona   ALTER COLUMN EstadoCivil     NVARCHAR(300) NULL;
ALTER TABLE search.Resumen   ALTER COLUMN Sexo            NVARCHAR(300) NULL;
ALTER TABLE search.Resumen   ALTER COLUMN EstadoCivil     NVARCHAR(300) NULL;
ALTER TABLE search.Ruc       ALTER COLUMN RazonSocial     NVARCHAR(400) NULL;
ALTER TABLE search.Ruc       ALTER COLUMN NombreComercial NVARCHAR(400) NULL;
ALTER TABLE search.Direccion ALTER COLUMN Direccion       NVARCHAR(500) NULL;
ALTER TABLE search.Resumen   ALTER COLUMN Direccion       NVARCHAR(500) NULL;
GO

/* Bloque 2 · verificación: repetir el bloque 0 */
SELECT t.name AS Tabla, c.name AS Columna,
       CASE WHEN ty.name IN ('nvarchar','nchar') THEN c.max_length / 2 ELSE c.max_length END AS Largo
FROM sys.columns AS c
JOIN sys.tables AS t ON t.object_id = c.object_id
JOIN sys.schemas AS s ON s.schema_id = t.schema_id
JOIN sys.types AS ty ON ty.user_type_id = c.user_type_id
WHERE s.name = 'search'
  AND (t.name + '.' + c.name) IN ('Empleo.Empresa', 'Resumen.RucEmpresa', 'Resumen.EmpleoEmpresa',
                                  'Persona.SexoOriginal', 'Persona.EstadoCivil', 'Resumen.Sexo',
                                  'Resumen.EstadoCivil', 'Ruc.RazonSocial', 'Ruc.NombreComercial',
                                  'Direccion.Direccion', 'Resumen.Direccion')
ORDER BY t.name, c.name;
GO
