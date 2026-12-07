/* =====================================================================================
   BASES INTERNAS · PASO 5b · CORRIGE SP_CARGA_FONOS (paso "reducir por par") · 06/12/2026
   Instancia: BIZNES-ADM-227\SQLEXPRESS (192.168.9.227). Base: db_pruebas_tel.

   Qué pasó: la fuente 8 (movistar_2026.dbo.movistar_202606, 128.099 filas) estuvo 20 horas en el paso c) del SP
   (sesión 51: 697 min de CPU, 530 GB de ordenamientos en tempdb). Las fuentes del piloto, de tamaño parecido o mayor,
   cargaron en 12 a 62 segundos. El paso c) era un WITH que usaba M dos veces; SQL Server lo recalculaba sin fin.

   Qué cambia: SOLO el paso c). M se guarda una vez en #M (con índice en el orden que necesita ROW_NUMBER) y el
   "último activo" se completa con un UPDATE. El resultado por DNI + teléfono es el mismo; los pasos a), b) y d), el
   catálogo y el resumen no cambian. Copia del SP entregado en el paso 2 (si el instalado tiene cambios posteriores,
   avísame antes de correr esto).

   Antes de correr: la carga de la sesión 51 debe estar cancelada.
   Bloque 0 · guardia y comprobación de que no queda otra carga corriendo.
   Bloque 1 · nueva versión del SP.
   Bloque 2 · prueba solo con la fuente 8 (debe tardar segundos, como las demás).
   Después: volver a correr fonos_bi_paso5_carga_completa.sql (sigue con las pendientes).
   ===================================================================================== */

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

/* ---------- Bloque 0 · ¿sigue corriendo la carga anterior? ---------- */
IF EXISTS (SELECT 1
           FROM sys.dm_exec_requests AS r
           CROSS APPLY sys.dm_exec_sql_text(r.sql_handle) AS t
           WHERE r.session_id <> @@SPID AND t.text LIKE N'%SP_CARGA_FONOS%')
BEGIN
    RAISERROR(N'Todavía hay una carga corriendo (sesión 51 u otra). Cancélala y espera a que termine de deshacer. No se cambió nada.', 16, 1);
    SET NOEXEC ON;
END;
GO

/* ---------- Bloque 1 · SP corregido ---------- */
CREATE OR ALTER PROCEDURE dbo.SP_CARGA_FONOS
    @IdFuente   INT = NULL,   -- NULL: todas las pendientes / con error. Valor: solo esa (si no está en OK)
    @MaxFuentes INT = NULL    -- NULL: sin límite
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE @Id INT, @Fuente NVARCHAR(300),
            @Doc NVARCHAR(1000), @Tel NVARCHAR(1000), @Org NVARCHAR(1000),
            @Tipo NVARCHAR(1000), @Est NVARCHAR(1000), @Filtro NVARCHAR(1000),
            @Sql NVARCHAR(MAX), @Ini DATETIME2(0),
            @FilasSrc BIGINT, @Pares BIGINT, @Nuevos BIGINT, @Actualizados BIGINT;

    IF @IdFuente IS NOT NULL
       AND EXISTS (SELECT 1 FROM dbo.TB_FONOS_FUENTES WHERE ID_FUENTE = @IdFuente AND ESTADO_CARGA = 'OK')
    BEGIN
        RAISERROR('La fuente %d ya está cargada. Para recargarla hay que reconstruir (sección 10.3).', 16, 1, @IdFuente);
        RETURN;
    END

    IF OBJECT_ID('tempdb..#SRC', 'U') IS NOT NULL DROP TABLE #SRC;
    CREATE TABLE #SRC (
        DNI        VARCHAR(50)  COLLATE DATABASE_DEFAULT NOT NULL,
        TELEFONO   INT          NOT NULL,
        PERIODO    VARCHAR(6)   COLLATE DATABASE_DEFAULT NULL,
        LETRA      CHAR(1)      COLLATE DATABASE_DEFAULT NULL,
        ES_ACTIVO  BIT          NOT NULL,
        ORIGEN     VARCHAR(30)  COLLATE DATABASE_DEFAULT NULL,
        TIPO       VARCHAR(100) COLLATE DATABASE_DEFAULT NULL,
        ESTADO     VARCHAR(100) COLLATE DATABASE_DEFAULT NULL,
        CLAVE      VARCHAR(250) COLLATE DATABASE_DEFAULT NOT NULL
    );

    IF OBJECT_ID('tempdb..#RES', 'U') IS NOT NULL DROP TABLE #RES;
    CREATE TABLE #RES (
        DNI          VARCHAR(50) COLLATE DATABASE_DEFAULT NOT NULL,
        TELEFONO     INT         NOT NULL,
        ULT_ATRIB    INT         NOT NULL,
        ULT_PERIODO  VARCHAR(6)  COLLATE DATABASE_DEFAULT NULL,
        ULT_LETRA    CHAR(1)     COLLATE DATABASE_DEFAULT NULL,
        ACT_ATRIB    INT         NULL,
        ACT_PERIODO  VARCHAR(6)  COLLATE DATABASE_DEFAULT NULL,
        ACT_LETRA    CHAR(1)     COLLATE DATABASE_DEFAULT NULL,
        PRIMARY KEY CLUSTERED (DNI, TELEFONO)
    );

    IF OBJECT_ID('tempdb..#M', 'U') IS NOT NULL DROP TABLE #M;
    CREATE TABLE #M (
        DNI        VARCHAR(50) COLLATE DATABASE_DEFAULT NOT NULL,
        TELEFONO   INT         NOT NULL,
        PERIODO    VARCHAR(6)  COLLATE DATABASE_DEFAULT NULL,
        LETRA      CHAR(1)     COLLATE DATABASE_DEFAULT NULL,
        ES_ACTIVO  BIT         NOT NULL,
        ID_ATRIB   INT         NOT NULL
    );
    CREATE CLUSTERED INDEX IX_M ON #M (DNI, TELEFONO, PERIODO DESC, LETRA);

    DECLARE cur CURSOR LOCAL FAST_FORWARD FOR
        SELECT TOP (ISNULL(@MaxFuentes, 2147483647))
               ID_FUENTE, FUENTE, EXPR_DOC, EXPR_TEL, EXPR_ORIGEN, EXPR_TIPO, EXPR_ESTADO, FILTRO
        FROM dbo.TB_FONOS_FUENTES
        WHERE ACTIVO = 1
          AND ESTADO_CARGA <> 'OK'
          AND (@IdFuente IS NULL OR ID_FUENTE = @IdFuente)
        ORDER BY ID_FUENTE;

    OPEN cur;
    FETCH NEXT FROM cur INTO @Id, @Fuente, @Doc, @Tel, @Org, @Tipo, @Est, @Filtro;

    WHILE @@FETCH_STATUS = 0
    BEGIN
        SET @Ini = SYSDATETIME();

        BEGIN TRY
            UPDATE dbo.TB_FONOS_FUENTES
               SET ESTADO_CARGA = 'CARGANDO', MENSAJE_ERROR = NULL
             WHERE ID_FUENTE = @Id;

            TRUNCATE TABLE #SRC;
            TRUNCATE TABLE #RES;

            ------------------------------------------------------------ a) leer fuente
            SET @Sql = N'
            INSERT INTO #SRC (DNI, TELEFONO, PERIODO, LETRA, ES_ACTIVO, ORIGEN, TIPO, ESTADO, CLAVE)
            SELECT DISTINCT
                n.DNI,
                TRY_CAST(t.TEL9 AS INT),
                RIGHT(o.ORIGEN, 6),
                LEFT(o.ORIGEN, 1),
                CASE WHEN x.ESTADO IS NOT NULL
                      AND NOT EXISTS (SELECT 1 FROM dbo.TB_FONOS_ESTADOS_INACTIVOS I WHERE I.ESTADO = x.ESTADO)
                     THEN 1 ELSE 0 END,
                o.ORIGEN,
                x.TIPO,
                x.ESTADO,
                CONCAT(ISNULL(o.ORIGEN, ''~N~''), ''|'', ISNULL(x.TIPO, ''~N~''), ''|'', ISNULL(x.ESTADO, ''~N~''))
            FROM ' + @Fuente + N' A
            CROSS APPLY (SELECT D0 = REPLACE(LTRIM(RTRIM(CONVERT(VARCHAR(50), ' + @Doc + N'))), ''"'', '''')) d
            CROSS APPLY (SELECT DNI = CASE WHEN d.D0 NOT LIKE ''%[^0-9]%'' AND LEN(d.D0) BETWEEN 1 AND 7
                                           THEN RIGHT(''00000000'' + d.D0, 8)
                                           ELSE d.D0 END) n
            CROSS APPLY (SELECT T0 = REPLACE(LTRIM(RTRIM(CONVERT(VARCHAR(50), ' + @Tel + N'))), ''"'', '''')) t0
            CROSS APPLY (SELECT TEL9 = CASE WHEN LEN(t0.T0) > 9 THEN RIGHT(t0.T0, 9) ELSE t0.T0 END) t
            CROSS APPLY (SELECT ORIGEN = CONVERT(VARCHAR(30), ' + @Org + N')) o
            CROSS APPLY (SELECT TIPO   = REPLACE(LTRIM(RTRIM(CONVERT(VARCHAR(100), ' + @Tipo + N'))), ''"'', ''''),
                                ESTADO = REPLACE(LTRIM(RTRIM(CONVERT(VARCHAR(100), ' + @Est  + N'))), ''"'', '''')) x
            WHERE n.DNI IS NOT NULL
              AND n.DNI <> ''''
              AND LEN(t0.T0) >= 9
              AND t.TEL9 LIKE ''9%''
              AND t.TEL9 NOT LIKE ''%[^0-9]%''
              AND t.TEL9 NOT IN (''999999999'', ''900000000'')' + ISNULL(N'
              AND (' + @Filtro + N')', N'') + N';';

            EXEC sys.sp_executesql @Sql;
            SET @FilasSrc = @@ROWCOUNT;

            ------------------------------------------------------------ b) catálogo
            INSERT INTO dbo.TB_FONOS_ATRIB (ID_FUENTE, ORIGEN, PERIODO, LETRA, TIPO, ESTADO, ES_ACTIVO, CLAVE)
            SELECT @Id, MIN(S.ORIGEN), MIN(S.PERIODO), MIN(S.LETRA), MIN(S.TIPO), MIN(S.ESTADO), MAX(CAST(S.ES_ACTIVO AS TINYINT)), S.CLAVE
            FROM #SRC S
            WHERE NOT EXISTS (SELECT 1 FROM dbo.TB_FONOS_ATRIB A WHERE A.ID_FUENTE = @Id AND A.CLAVE = S.CLAVE)
            GROUP BY S.CLAVE;

            ------------------------------------------------------------ c) reducir por par
            -- 06/12/2026: antes era un WITH con M referenciado dos veces. En la fuente 8 (128 mil filas) SQL Server
            -- eligió un plan que recalculaba M una y otra vez: 20 horas y 530 GB de tempdb sin terminar.
            -- Ahora M se materializa una sola vez en #M, indexada en el orden de los ROW_NUMBER. Mismo resultado.
            TRUNCATE TABLE #M;
            INSERT INTO #M (DNI, TELEFONO, PERIODO, LETRA, ES_ACTIVO, ID_ATRIB)
            SELECT S.DNI, S.TELEFONO, S.PERIODO, S.LETRA, S.ES_ACTIVO, A.ID_ATRIB
            FROM #SRC S
            INNER JOIN dbo.TB_FONOS_ATRIB A
                ON A.ID_FUENTE = @Id AND A.CLAVE = S.CLAVE;

            -- último registro del par (activo o no)
            INSERT INTO #RES (DNI, TELEFONO, ULT_ATRIB, ULT_PERIODO, ULT_LETRA)
            SELECT u.DNI, u.TELEFONO, u.ID_ATRIB, u.PERIODO, u.LETRA
            FROM (SELECT M.DNI, M.TELEFONO, M.ID_ATRIB, M.PERIODO, M.LETRA,
                         ROW_NUMBER() OVER (PARTITION BY M.DNI, M.TELEFONO
                                            ORDER BY M.PERIODO DESC, M.LETRA ASC, M.ES_ACTIVO DESC) AS RN
                  FROM #M M) u
            WHERE u.RN = 1
            OPTION (RECOMPILE);

            SET @Pares = @@ROWCOUNT;

            -- último registro activo del par
            UPDATE R
               SET R.ACT_ATRIB = a.ID_ATRIB, R.ACT_PERIODO = a.PERIODO, R.ACT_LETRA = a.LETRA
            FROM #RES R
            INNER JOIN (SELECT M.DNI, M.TELEFONO, M.ID_ATRIB, M.PERIODO, M.LETRA,
                               ROW_NUMBER() OVER (PARTITION BY M.DNI, M.TELEFONO
                                                  ORDER BY M.PERIODO DESC, M.LETRA ASC) AS RN
                        FROM #M M
                        WHERE M.ES_ACTIVO = 1) a
                ON a.DNI = R.DNI AND a.TELEFONO = R.TELEFONO AND a.RN = 1
            OPTION (RECOMPILE);

            ------------------------------------------------------------ d) fusionar
            BEGIN TRANSACTION;

                -- pares existentes: solo se tocan si esta fuente es más reciente
                UPDATE T
                   SET T.ULT_ATRIB = CASE WHEN f.MEJOR_ULT = 1 THEN S.ULT_ATRIB ELSE T.ULT_ATRIB END,
                       T.ACT_ATRIB = CASE WHEN f.MEJOR_ACT = 1 THEN S.ACT_ATRIB ELSE T.ACT_ATRIB END
                FROM dbo.TB_FONOS_RESUMEN T
                INNER JOIN #RES S
                    ON S.DNI = T.DNI AND S.TELEFONO = T.TELEFONO
                INNER JOIN dbo.TB_FONOS_ATRIB AU
                    ON AU.ID_ATRIB = T.ULT_ATRIB
                LEFT JOIN dbo.TB_FONOS_ATRIB AA
                    ON AA.ID_ATRIB = T.ACT_ATRIB
                CROSS APPLY (
                    SELECT
                        MEJOR_ULT = CASE WHEN S.ULT_PERIODO > AU.PERIODO
                                           OR (S.ULT_PERIODO = AU.PERIODO AND S.ULT_LETRA < AU.LETRA)
                                         THEN 1 ELSE 0 END,
                        MEJOR_ACT = CASE WHEN S.ACT_ATRIB IS NULL THEN 0
                                         WHEN T.ACT_ATRIB IS NULL THEN 1
                                         WHEN S.ACT_PERIODO > AA.PERIODO
                                           OR (S.ACT_PERIODO = AA.PERIODO AND S.ACT_LETRA < AA.LETRA)
                                         THEN 1 ELSE 0 END
                ) f
                WHERE f.MEJOR_ULT = 1 OR f.MEJOR_ACT = 1;

                SET @Actualizados = @@ROWCOUNT;

                -- pares nuevos
                INSERT INTO dbo.TB_FONOS_RESUMEN (DNI, TELEFONO, ULT_ATRIB, ACT_ATRIB)
                SELECT S.DNI, S.TELEFONO, S.ULT_ATRIB, S.ACT_ATRIB
                FROM #RES S
                WHERE NOT EXISTS (SELECT 1 FROM dbo.TB_FONOS_RESUMEN T
                                  WHERE T.DNI = S.DNI AND T.TELEFONO = S.TELEFONO);

                SET @Nuevos = @@ROWCOUNT;

                UPDATE dbo.TB_FONOS_FUENTES
                   SET ESTADO_CARGA       = 'OK',
                       FILAS_CARGADAS     = @FilasSrc,
                       PARES_FUENTE       = @Pares,
                       PARES_NUEVOS       = @Nuevos,
                       PARES_ACTUALIZADOS = @Actualizados,
                       FECHA_CARGA        = SYSDATETIME(),
                       DURACION_SEG       = DATEDIFF(SECOND, @Ini, SYSDATETIME())
                 WHERE ID_FUENTE = @Id;

            COMMIT TRANSACTION;
        END TRY
        BEGIN CATCH
            IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;

            UPDATE dbo.TB_FONOS_FUENTES
               SET ESTADO_CARGA  = 'ERROR',
                   MENSAJE_ERROR = ERROR_MESSAGE(),
                   DURACION_SEG  = DATEDIFF(SECOND, @Ini, SYSDATETIME())
             WHERE ID_FUENTE = @Id;
        END CATCH;

        FETCH NEXT FROM cur INTO @Id, @Fuente, @Doc, @Tel, @Org, @Tipo, @Est, @Filtro;
    END

    CLOSE cur;
    DEALLOCATE cur;

    SELECT ID_FUENTE, FUENTE, ESTADO_CARGA, FILAS_CARGADAS, PARES_FUENTE, PARES_NUEVOS, PARES_ACTUALIZADOS,
           DURACION_SEG, MENSAJE_ERROR
    FROM dbo.TB_FONOS_FUENTES
    WHERE FECHA_CARGA >= DATEADD(HOUR, -24, SYSDATETIME()) OR ESTADO_CARGA = 'ERROR'
    ORDER BY ID_FUENTE;
END;

GO

/* ---------- Bloque 2 · prueba con la fuente 8 ---------- */
DECLARE @t0 DATETIME2 = SYSDATETIME();
EXEC dbo.SP_CARGA_FONOS @IdFuente = 8;
SELECT DATEDIFF(SECOND, @t0, SYSDATETIME()) AS SegundosFuente8;
GO

/* Fin: deja la sesión normal (por si la guardia la detuvo). */
SET NOEXEC OFF;
GO
