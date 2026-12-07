/* =====================================================================================
   BASES INTERNAS · PASO 5 · CARGA COMPLETA DE LAS FUENTES DE TELÉFONOS · 05/12/2026
   Instancia: BIZNES-ADM-227\SQLEXPRESS (192.168.9.227). Base: db_pruebas_tel.

   Por qué: la comparación del 05/12 con la grupal (35.215 DNI) dio V1 = 139.275 filas y V2 = 1.816, porque el resumen
   solo tiene 7 de 105 fuentes cargadas (piloto del 05/11): 1 quedó en CARGANDO (la 8, interrumpida) y 97 están
   PENDIENTE. La V2 todavía no sirve para cargar; para hoy se usa la V1 de siempre.

   Qué hace:
     Bloque 0 · estado, espacio y duración de lo ya cargado (solo lectura).
     Bloque 1 · carga fuente por fuente con SP_CARGA_FONOS (sin cambiarlo). Antes de cada fuente revisa el espacio y se
                detiene si quedan menos de @MinLibreMB hasta el límite de SQL Express (10.240 MB por base).
                Cada fuente queda confirmada al terminar: si se corta, se vuelve a ejecutar y sigue con las pendientes.
                Muestra un resultado por fuente (es lo que devuelve SP_CARGA_FONOS); el avance sale en "Mensajes".
     Bloque 2 · resumen final y tamaño.

   Cuándo: puede tardar horas y usa disco y memoria de la PC. Mejor de noche o en fin de semana, sin otras búsquedas.
   ===================================================================================== */

/* ---------- Guardia ---------- */
IF DB_ID(N'db_pruebas_tel') IS NULL OR DB_ID(N'base3') IS NULL
BEGIN
    RAISERROR(N'Instancia equivocada: aquí no existen db_pruebas_tel ni base3. Conéctate a BIZNES-ADM-227\SQLEXPRESS (192.168.9.227). No se ejecutó nada.', 16, 1);
    SET NOEXEC ON;
END;
GO
USE [db_pruebas_tel];
GO
SET NOCOUNT ON;
GO

/* ---------- Bloque 0 · estado y espacio (solo lectura) ---------- */
SELECT ESTADO_CARGA, COUNT(*) AS Fuentes, SUM(FILAS_CARGADAS) AS FilasLeidas, SUM(PARES_NUEVOS) AS ParesNuevos,
       SUM(DURACION_SEG) AS Segundos
FROM dbo.TB_FONOS_FUENTES
WHERE ACTIVO = 1
GROUP BY ESTADO_CARGA;

-- Las ya cargadas y la que quedó a medias, con su expresión de origen (para revisar las 55 diferencias de origen)
SELECT ID_FUENTE, FUENTE, EXPR_ORIGEN, ESTADO_CARGA, FILAS_CARGADAS, PARES_FUENTE, PARES_NUEVOS, DURACION_SEG, FECHA_CARGA
FROM dbo.TB_FONOS_FUENTES
WHERE ACTIVO = 1 AND ESTADO_CARGA IN ('OK', 'CARGANDO', 'ERROR')
ORDER BY ID_FUENTE;

SELECT CAST(SUM(FILEPROPERTY(name, 'SpaceUsed')) * 8 / 1024.0 AS DECIMAL(18, 1)) AS UsadoMB,
       CAST(10240 - SUM(FILEPROPERTY(name, 'SpaceUsed')) * 8 / 1024.0 AS DECIMAL(18, 1)) AS LibreHastaLimiteExpressMB
FROM sys.database_files
WHERE type_desc = 'ROWS';

SELECT OBJECT_NAME(ps.object_id) AS Tabla,
       SUM(CASE WHEN ps.index_id IN (0, 1) THEN ps.row_count ELSE 0 END) AS Filas,
       CAST(SUM(ps.reserved_page_count) * 8 / 1024.0 AS DECIMAL(18, 1)) AS ReservadoMB,
       CAST(SUM(ps.reserved_page_count) * 8192.0
            / NULLIF(SUM(CASE WHEN ps.index_id IN (0, 1) THEN ps.row_count ELSE 0 END), 0) AS DECIMAL(10, 1)) AS BytesPorFila
FROM sys.dm_db_partition_stats AS ps
WHERE ps.object_id IN (OBJECT_ID('dbo.TB_FONOS_RESUMEN'), OBJECT_ID('dbo.TB_FONOS_ATRIB'))
GROUP BY ps.object_id;
GO

/* ---------- Bloque 1 · carga con freno por espacio ---------- */
DECLARE @MinLibreMB INT = 1500;   -- margen para que la base no llegue al límite de Express
DECLARE @Id INT, @Fuente NVARCHAR(300), @LibreMB DECIMAL(18, 1), @Hecho INT = 0, @Ini DATETIME2(0), @Msg NVARCHAR(400);
DECLARE @Intentadas TABLE (ID_FUENTE INT PRIMARY KEY);

WHILE 1 = 1
BEGIN
    SET @Id = NULL;
    SELECT TOP (1) @Id = f.ID_FUENTE, @Fuente = f.FUENTE
    FROM dbo.TB_FONOS_FUENTES AS f
    WHERE f.ACTIVO = 1 AND f.ESTADO_CARGA <> 'OK'
      AND NOT EXISTS (SELECT 1 FROM @Intentadas AS i WHERE i.ID_FUENTE = f.ID_FUENTE)
    ORDER BY f.ID_FUENTE;
    IF @Id IS NULL BREAK;

    SELECT @LibreMB = 10240 - SUM(FILEPROPERTY(name, 'SpaceUsed')) * 8 / 1024.0
    FROM sys.database_files WHERE type_desc = 'ROWS';
    IF @LibreMB < @MinLibreMB
    BEGIN
        SET @Msg = CONCAT(N'DETENIDO por espacio: quedan ', @LibreMB, N' MB hasta el límite de Express. Fuentes cargadas en esta corrida: ', @Hecho, N'. Avísame antes de seguir.');
        RAISERROR(@Msg, 16, 1) WITH NOWAIT;
        BREAK;
    END;

    INSERT INTO @Intentadas (ID_FUENTE) VALUES (@Id);
    SET @Ini = SYSDATETIME();
    SET @Msg = CONCAT(CONVERT(VARCHAR(8), @Ini, 108), N' · fuente ', @Id, N' (', @Fuente, N') · libre ', @LibreMB, N' MB');
    RAISERROR(@Msg, 0, 1) WITH NOWAIT;

    EXEC dbo.SP_CARGA_FONOS @IdFuente = @Id;   -- si falla, la deja en ERROR y sigue con la siguiente
    SET @Hecho += 1;
END;
GO

/* ---------- Bloque 2 · resultado ---------- */
SELECT ESTADO_CARGA, COUNT(*) AS Fuentes, SUM(FILAS_CARGADAS) AS FilasLeidas, SUM(PARES_NUEVOS) AS ParesNuevos,
       SUM(PARES_ACTUALIZADOS) AS ParesActualizados, SUM(DURACION_SEG) AS Segundos
FROM dbo.TB_FONOS_FUENTES
WHERE ACTIVO = 1
GROUP BY ESTADO_CARGA;

SELECT ID_FUENTE, FUENTE, ESTADO_CARGA, MENSAJE_ERROR
FROM dbo.TB_FONOS_FUENTES
WHERE ACTIVO = 1 AND ESTADO_CARGA <> 'OK'
ORDER BY ID_FUENTE;

SELECT COUNT_BIG(*) AS ParesDniTelefono,
       SUM(CASE WHEN ACT_ATRIB IS NOT NULL THEN 1 ELSE 0 END) AS ParesConRegistroActivo,
       COUNT(DISTINCT DNI) AS Dni
FROM dbo.TB_FONOS_RESUMEN;

SELECT CAST(SUM(FILEPROPERTY(name, 'SpaceUsed')) * 8 / 1024.0 AS DECIMAL(18, 1)) AS UsadoMB,
       CAST(10240 - SUM(FILEPROPERTY(name, 'SpaceUsed')) * 8 / 1024.0 AS DECIMAL(18, 1)) AS LibreHastaLimiteExpressMB
FROM sys.database_files
WHERE type_desc = 'ROWS';
GO

/* Después: volver a correr el bloque 3 de fonos_bi_paso3_busqueda_v2.sql con los mismos DNI para comparar. */

/* Fin: deja la sesión normal (por si la guardia la detuvo). */
SET NOEXEC OFF;
GO
