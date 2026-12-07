/* =====================================================================================
   BASES INTERNAS · PASO 5 · DIAGNÓSTICO DE LA CARGA QUE NO AVANZA · 06/12/2026 · SOLO LECTURA
   Instancia: BIZNES-ADM-227\SQLEXPRESS (192.168.9.227).

   Situación: la carga completa arrancó el 05/12 a las 17:59 con la fuente 8 (movistar_2026.dbo.movistar_202606) y a las
   ~20 horas sigue en esa misma fuente (sesión 51).
   Este script NO detiene ni cambia nada. Ábrelo en una ventana NUEVA (no en la que está corriendo) y ejecútalo completo.

   Responde:
     1. qué está haciendo la sesión de la carga: ¿trabaja (CPU, lecturas) o está ESPERANDO a otra sesión?
     2. si otra sesión la bloquea o tiene una transacción abierta;
     3. espacio: tempdb, log y disco;
     4. avance del plan de ejecución (filas leídas frente a las estimadas, si SQL Server lo expone);
     5. tamaño de la fuente 8 y cuánto tardaron las 7 fuentes ya cargadas.
   ===================================================================================== */
SET NOCOUNT ON;
DECLARE @Sesion INT = 51;   -- la ventana de la carga dice "(51)"; cámbialo si es otro número

/* ---------- 1. La sesión de la carga ---------- */
SELECT r.session_id AS Sesion, r.status AS Estado, r.command AS Comando,
       r.wait_type AS EsperaActual, r.wait_time / 1000 AS SegundosEsperando, r.last_wait_type AS UltimaEspera,
       r.blocking_session_id AS BloqueadaPor,
       r.cpu_time / 60000 AS MinutosCPU, r.total_elapsed_time / 60000 AS MinutosTranscurridos,
       r.reads AS LecturasFisicas, r.logical_reads AS LecturasLogicas, r.writes AS Escrituras,
       r.granted_query_memory * 8 / 1024 AS MemoriaConsultaMB, r.percent_complete AS PctCompleto,
       r.open_transaction_count AS TransaccionesAbiertas,
       SUBSTRING(t.text, r.statement_start_offset / 2 + 1,
                 (CASE WHEN r.statement_end_offset = -1 THEN DATALENGTH(t.text) ELSE r.statement_end_offset END
                  - r.statement_start_offset) / 2 + 1) AS SentenciaActual
FROM sys.dm_exec_requests AS r
CROSS APPLY sys.dm_exec_sql_text(r.sql_handle) AS t
WHERE r.session_id = @Sesion;

-- Repetir esta misma consulta 1 minuto después: si LecturasLogicas y MinutosCPU no suben, no está avanzando.

/* ---------- 2. Bloqueos y transacciones abiertas de OTRAS sesiones ---------- */
SELECT r.session_id AS Sesion, r.blocking_session_id AS BloqueadaPor, r.wait_type, r.wait_time / 1000 AS SegEsperando,
       DB_NAME(r.database_id) AS Base, r.command
FROM sys.dm_exec_requests AS r
WHERE r.blocking_session_id <> 0;

SELECT s.session_id AS Sesion, s.login_name AS Usuario, s.host_name AS Equipo, s.program_name AS Programa,
       s.status AS Estado, s.last_request_end_time AS FinUltimaConsulta,
       MIN(at.transaction_begin_time) AS TransaccionDesde, COUNT(*) AS TranAbiertas
FROM sys.dm_tran_session_transactions AS tr
JOIN sys.dm_exec_sessions AS s ON s.session_id = tr.session_id
JOIN sys.dm_tran_active_transactions AS at ON at.transaction_id = tr.transaction_id
WHERE s.session_id <> @@SPID
GROUP BY s.session_id, s.login_name, s.host_name, s.program_name, s.status, s.last_request_end_time
ORDER BY TransaccionDesde;
-- Una sesión distinta de la 51 con transacción abierta y "FinUltimaConsulta" de hace horas puede estar bloqueando.

/* ---------- 3. Espacio: tempdb, log y disco ---------- */
SELECT DB_NAME(mf.database_id) AS Base, mf.type_desc AS Tipo, mf.name AS Archivo,
       CAST(mf.size * 8 / 1024.0 AS DECIMAL(18, 0)) AS TamanoMB,
       CASE WHEN mf.max_size = -1 THEN 'sin límite' ELSE CONVERT(VARCHAR(20), CAST(mf.max_size * 8 / 1024.0 AS DECIMAL(18, 0))) END AS MaximoMB,
       vs.volume_mount_point AS Disco,
       CAST(vs.available_bytes / 1048576.0 AS DECIMAL(18, 0)) AS LibreEnDiscoMB
FROM sys.master_files AS mf
CROSS APPLY sys.dm_os_volume_stats(mf.database_id, mf.file_id) AS vs
WHERE DB_NAME(mf.database_id) IN ('db_pruebas_tel', 'tempdb')
ORDER BY Base, Tipo;

SELECT name AS Base, recovery_model_desc AS ModeloRecuperacion, log_reuse_wait_desc AS LogEsperaPor
FROM sys.databases WHERE name IN ('db_pruebas_tel', 'tempdb');

-- tempdb usada por la sesión de la carga (ordenamientos, DISTINCT y tablas # que no caben en memoria)
SELECT su.session_id AS Sesion,
       CAST((su.user_objects_alloc_page_count + ISNULL(ts.u, 0)) * 8 / 1024.0 AS DECIMAL(18, 0)) AS TablasTemporalesMB,
       CAST((su.internal_objects_alloc_page_count + ISNULL(ts.i, 0)) * 8 / 1024.0 AS DECIMAL(18, 0)) AS OrdenamientosHashMB
FROM sys.dm_db_session_space_usage AS su
OUTER APPLY (SELECT SUM(user_objects_alloc_page_count) AS u, SUM(internal_objects_alloc_page_count) AS i
             FROM sys.dm_db_task_space_usage AS t WHERE t.session_id = su.session_id) AS ts
WHERE su.session_id = @Sesion;

/* ---------- 4. Avance del plan (si SQL Server lo expone; si sale vacío, no está disponible) ---------- */
SELECT p.node_id AS Nodo, p.physical_operator_name AS Operador, OBJECT_NAME(p.object_id, p.database_id) AS Objeto,
       p.row_count AS FilasProcesadas, p.estimate_row_count AS FilasEstimadas,
       CAST(100.0 * p.row_count / NULLIF(p.estimate_row_count, 0) AS DECIMAL(9, 1)) AS PctDelEstimado,
       p.elapsed_time_ms / 60000 AS Minutos
FROM sys.dm_exec_query_profiles AS p
WHERE p.session_id = @Sesion
ORDER BY p.node_id;

/* ---------- 5. La fuente 8 y lo ya cargado ---------- */
SELECT SUM(p.rows) AS FilasMovistar202606
FROM movistar_2026.sys.partitions AS p
JOIN movistar_2026.sys.objects AS o ON o.object_id = p.object_id
WHERE o.name = N'movistar_202606' AND p.index_id IN (0, 1);

SELECT i.name AS Indice, i.type_desc AS Tipo
FROM movistar_2026.sys.indexes AS i
JOIN movistar_2026.sys.objects AS o ON o.object_id = i.object_id
WHERE o.name = N'movistar_202606';

USE [db_pruebas_tel];
SELECT * FROM dbo.TB_FONOS_FUENTES WHERE ID_FUENTE = 8;            -- expresiones y filtro de la fuente 8

SELECT ID_FUENTE, FUENTE, ESTADO_CARGA, FILAS_CARGADAS, DURACION_SEG, DURACION_SEG / 60 AS Minutos, FECHA_CARGA
FROM dbo.TB_FONOS_FUENTES
WHERE ESTADO_CARGA = 'OK'
ORDER BY ID_FUENTE;                                                 -- referencia: cuánto tardaron las del piloto
