/* =====================================================================================
   LIMPIEZA · SP_BUSQUEDA_FONO_V2 CREADO POR ERROR EN LA INSTANCIA DEL CRM · 05/12/2026
   Se corre en la instancia del CRM (donde están CobAuto y SISCOB), NO en 192.168.9.227.

   Qué pasó: el 05/12 a las 16:46 se corrió fonos_bi_paso3_busqueda_v2.sql en la instancia del CRM. Ahí no existe
   db_pruebas_tel, así que el USE falló y el CREATE OR ALTER PROCEDURE del bloque 2 se ejecutó en la base que tenía
   abierta la sesión. SQL Server lo dejó crear aunque base3.dbo.dni no existe (resolución diferida de nombres);
   el error de la línea 9 del procedimiento lo confirma. Ese SP no sirve en esta instancia y hay que quitarlo.
   El script del paso 3 ya tiene una guardia para que no vuelva a pasar.

   Bloque 1 · solo lectura: en qué base quedó y cuándo se creó.
   Bloque 2 · borra el SP solo en las bases donde se creó desde el 05/12/2026 (no toca uno anterior con el mismo nombre).
   ===================================================================================== */
SET NOCOUNT ON;

/* ---------- Bloque 1 · ubicar (solo lectura) ---------- */
IF OBJECT_ID('tempdb..#sp') IS NOT NULL DROP TABLE #sp;
CREATE TABLE #sp (Base SYSNAME, Esquema SYSNAME, Nombre SYSNAME, Creado DATETIME, Modificado DATETIME);

DECLARE @db SYSNAME, @sql NVARCHAR(MAX);
DECLARE c CURSOR LOCAL FAST_FORWARD FOR
    SELECT name FROM sys.databases WHERE state_desc = 'ONLINE' AND HAS_DBACCESS(name) = 1;
OPEN c;
FETCH NEXT FROM c INTO @db;
WHILE @@FETCH_STATUS = 0
BEGIN
    SET @sql = N'INSERT INTO #sp SELECT ' + QUOTENAME(@db, '''') + N', s.name, p.name, p.create_date, p.modify_date
                 FROM ' + QUOTENAME(@db) + N'.sys.procedures AS p
                 JOIN ' + QUOTENAME(@db) + N'.sys.schemas AS s ON s.schema_id = p.schema_id
                 WHERE p.name = N''SP_BUSQUEDA_FONO_V2'';';
    EXEC sys.sp_executesql @sql;
    FETCH NEXT FROM c INTO @db;
END;
CLOSE c;
DEALLOCATE c;

SELECT Base, Esquema, Nombre, Creado, Modificado,
       CASE WHEN Creado >= '20261205' THEN 'SE BORRA EN EL BLOQUE 2' ELSE 'ANTERIOR AL 05/12: NO SE TOCA' END AS Accion
FROM #sp
ORDER BY Base;
-- Esperado: 1 fila, creada el 05/12/2026 cerca de las 16:46. Si sale vacío, no hay nada que limpiar.

/* ---------- Bloque 2 · borrar (revisa el bloque 1 antes) ----------
   Quita el comentario y ejecuta solo este bloque, en la misma sesión del bloque 1. */
/*
DECLARE @base SYSNAME, @esq SYSNAME, @borrar NVARCHAR(MAX);
DECLARE b CURSOR LOCAL FAST_FORWARD FOR
    SELECT Base, Esquema FROM #sp WHERE Creado >= '20261205';
OPEN b;
FETCH NEXT FROM b INTO @base, @esq;
WHILE @@FETCH_STATUS = 0
BEGIN
    SET @borrar = N'USE ' + QUOTENAME(@base) + N'; DROP PROCEDURE ' + QUOTENAME(@esq) + N'.SP_BUSQUEDA_FONO_V2;';
    EXEC sys.sp_executesql @borrar;
    PRINT N'Borrado en ' + @base;
    FETCH NEXT FROM b INTO @base, @esq;
END;
CLOSE b;
DEALLOCATE b;
*/
