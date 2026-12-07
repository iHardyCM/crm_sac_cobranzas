/* =====================================================================================
   BASES INTERNAS · PASO 4 · ACCESO DEL CRM CON UN USUARIO DE SOLO BÚSQUEDA · 05/12/2026
   Instancia: BIZNES-ADM-227\SQLEXPRESS (192.168.9.227). Se ejecuta con sa.

   Qué crea:
     - tipo dbo.TT_DOCUMENTOS: la lista de DNI que manda el CRM en cada búsqueda (parámetro de tabla);
     - dbo.SP_BUSQUEDA_FONO_CRM y dbo.SP_BUSQUEDA_EMAIL_CRM: misma lógica y salida que las V2, pero reciben los DNI
       como parámetro. El CRM NO usa base3.dbo.dni, así no se mezcla con lo que cargan los analistas;
     - login crm_bi_lectura: solo puede EJECUTAR esas dos búsquedas. No puede leer tablas, ni escribir, ni entrar a
       base3, master u otras bases. Las búsquedas leen el resumen porque el SP y las tablas son del mismo dueño (dbo).

   La clave NO se guarda en el repositorio: escríbela en @Clave al ejecutar, NO guardes el archivo con ella, y ponla
   solo en el .env del servidor del CRM.

   Bloque 0 · guardia de instancia y modo de autenticación (solo lectura).
   Bloque 1 · tipo y SP de búsqueda para el CRM.
   Bloque 2 · login y permisos.
   Bloque 3 · prueba de permisos con el usuario nuevo (debe poder buscar y NO debe poder leer tablas).
   ===================================================================================== */

/* ---------- Bloque 0 ---------- */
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

-- Un usuario de SQL (no de Windows) necesita el modo mixto. 1 = solo Windows: hay que cambiarlo (ver al final).
SELECT CASE CONVERT(INT, SERVERPROPERTY('IsIntegratedSecurityOnly'))
            WHEN 1 THEN 'SOLO WINDOWS: cambiar a modo mixto y reiniciar el servicio'
            ELSE 'MIXTO: OK' END AS ModoAutenticacion,
       (SELECT TOP (1) CONVERT(VARCHAR(10), local_tcp_port) FROM sys.dm_exec_connections
         WHERE session_id = @@SPID) AS PuertoTcpDeEstaConexion;   -- NULL si entraste por memoria compartida
GO

/* ---------- Bloque 1 · tipo y búsquedas para el CRM ---------- */
IF TYPE_ID(N'dbo.TT_DOCUMENTOS') IS NULL
    CREATE TYPE dbo.TT_DOCUMENTOS AS TABLE (DOC VARCHAR(50) NOT NULL);
GO

CREATE OR ALTER PROCEDURE dbo.SP_BUSQUEDA_FONO_CRM
    @Docs dbo.TT_DOCUMENTOS READONLY
AS
BEGIN
    SET NOCOUNT ON;
    IF (SELECT COUNT(*) FROM @Docs) > 200000
    BEGIN
        RAISERROR('Máximo 200.000 documentos por búsqueda.', 16, 1);
        RETURN;
    END;

    IF OBJECT_ID('tempdb..#DNI', 'U') IS NOT NULL DROP TABLE #DNI;
    SELECT DISTINCT
           x.D0 AS IDCLIENTE,
           CASE WHEN x.D0 NOT LIKE '%[^0-9]%' AND LEN(x.D0) BETWEEN 1 AND 7
                THEN RIGHT('00000000' + x.D0, 8) ELSE x.D0 END AS DNI
    INTO #DNI
    FROM @Docs AS b
    CROSS APPLY (SELECT CONVERT(VARCHAR(50), REPLACE(LTRIM(RTRIM(b.DOC)), '"', '')) AS D0) AS x
    WHERE NULLIF(x.D0, '') IS NOT NULL;
    CREATE CLUSTERED INDEX IX_DNI ON #DNI (DNI);

    -- Misma salida y regla que SP_BUSQUEDA_FONO_V2 (registro activo más reciente por DNI + teléfono)
    SELECT d.IDCLIENTE,
           CONVERT(VARCHAR(9), r.TELEFONO) AS TELEFONO,
           a.ORIGEN,
           a.TIPO AS TIPOCONTACTO,
           'P' AS PRIORIDAD
    FROM #DNI AS d
    JOIN dbo.TB_FONOS_RESUMEN AS r ON r.DNI = d.DNI COLLATE DATABASE_DEFAULT
    JOIN dbo.TB_FONOS_ATRIB AS a ON a.ID_ATRIB = r.ACT_ATRIB
    ORDER BY d.IDCLIENTE, a.PERIODO DESC, a.LETRA, r.TELEFONO;
END;
GO

-- Requiere el paso 1 de correos (TB_CORREOS_RESUMEN). Se puede crear antes; fallará al ejecutarse hasta que exista.
CREATE OR ALTER PROCEDURE dbo.SP_BUSQUEDA_EMAIL_CRM
    @Docs dbo.TT_DOCUMENTOS READONLY
AS
BEGIN
    SET NOCOUNT ON;
    IF (SELECT COUNT(*) FROM @Docs) > 200000
    BEGIN
        RAISERROR('Máximo 200.000 documentos por búsqueda.', 16, 1);
        RETURN;
    END;

    IF OBJECT_ID('tempdb..#DNI', 'U') IS NOT NULL DROP TABLE #DNI;
    SELECT DISTINCT
           x.D0 AS IDCLIENTE,
           CASE WHEN x.D0 NOT LIKE '%[^0-9]%' AND LEN(x.D0) BETWEEN 1 AND 7
                THEN RIGHT('00000000' + x.D0, 8) ELSE x.D0 END AS DNI
    INTO #DNI
    FROM @Docs AS b
    CROSS APPLY (SELECT CONVERT(VARCHAR(50), REPLACE(LTRIM(RTRIM(b.DOC)), '"', '')) AS D0) AS x
    WHERE NULLIF(x.D0, '') IS NOT NULL;
    CREATE CLUSTERED INDEX IX_DNI ON #DNI (DNI);

    IF OBJECT_ID('tempdb..#R', 'U') IS NOT NULL DROP TABLE #R;
    SELECT d.IDCLIENTE, r.EMAIL, r.ULT_PERIODO, r.N_FUENTES
    INTO #R
    FROM #DNI AS d
    JOIN dbo.TB_CORREOS_RESUMEN AS r ON r.DNI = d.DNI COLLATE DATABASE_DEFAULT;

    -- Misma salida que SP_BUSQUEDA_EMAIL_V2
    SELECT r.IDCLIENTE AS RUC_DNI, r.EMAIL, r.ULT_PERIODO, r.N_FUENTES, m.DNI_MISMO_CORREO
    FROM #R AS r
    JOIN (SELECT e.EMAIL, COUNT_BIG(*) AS DNI_MISMO_CORREO
          FROM (SELECT DISTINCT EMAIL FROM #R) AS e
          JOIN dbo.TB_CORREOS_RESUMEN AS t ON t.EMAIL = e.EMAIL COLLATE DATABASE_DEFAULT
          GROUP BY e.EMAIL) AS m ON m.EMAIL = r.EMAIL
    ORDER BY r.IDCLIENTE, r.ULT_PERIODO DESC, r.N_FUENTES DESC, r.EMAIL;
END;
GO

/* ---------- Bloque 2 · login y permisos ---------- */
DECLARE @Clave NVARCHAR(128) = N'ESCRIBE_AQUI_LA_CLAVE';   -- 12+ caracteres; no guardes el archivo con la clave

-- La comparación arma el texto de ejemplo por partes para que un "reemplazar todo" no lo cambie también aquí.
IF @Clave = N'ESCRIBE_AQUI' + N'_LA_CLAVE' OR LEN(@Clave) < 12
    RAISERROR(N'Escribe una clave de 12 caracteres o más en @Clave. No se creó el login.', 16, 1);
ELSE
BEGIN
    IF SUSER_ID(N'crm_bi_lectura') IS NULL
    BEGIN
        DECLARE @sql NVARCHAR(MAX) =
            N'CREATE LOGIN [crm_bi_lectura] WITH PASSWORD = ' + QUOTENAME(@Clave, '''')
          + N', DEFAULT_DATABASE = [db_pruebas_tel], CHECK_POLICY = ON, CHECK_EXPIRATION = OFF;';
        -- CHECK_EXPIRATION = OFF: si la clave vence, el CRM deja de buscar sin aviso.
        EXEC sys.sp_executesql @sql;
        PRINT N'Login crm_bi_lectura creado.';
    END
    ELSE
        PRINT N'El login crm_bi_lectura ya existía: no se cambió su clave (si hace falta: ALTER LOGIN ... WITH PASSWORD).';
END;
GO

IF SUSER_ID(N'crm_bi_lectura') IS NOT NULL AND USER_ID(N'crm_bi_lectura') IS NULL
    CREATE USER [crm_bi_lectura] FOR LOGIN [crm_bi_lectura] WITH DEFAULT_SCHEMA = dbo;
GO
IF USER_ID(N'crm_bi_lectura') IS NOT NULL
BEGIN
    GRANT EXECUTE ON TYPE::dbo.TT_DOCUMENTOS TO [crm_bi_lectura];
    GRANT EXECUTE ON OBJECT::dbo.SP_BUSQUEDA_FONO_CRM TO [crm_bi_lectura];
    GRANT EXECUTE ON OBJECT::dbo.SP_BUSQUEDA_EMAIL_CRM TO [crm_bi_lectura];
END;
GO

-- Permisos que quedaron (deben ser solo esos 3, más CONNECT)
SELECT dp.class_desc AS Clase, dp.permission_name AS Permiso, dp.state_desc AS Estado,
       COALESCE(OBJECT_NAME(dp.major_id), TYPE_NAME(dp.major_id)) AS Objeto
FROM sys.database_permissions AS dp
WHERE dp.grantee_principal_id = USER_ID(N'crm_bi_lectura')
ORDER BY Clase, Objeto;

SELECT r.name AS RolDeBaseConEsteUsuario
FROM sys.database_role_members AS m
JOIN sys.database_principals AS r ON r.principal_id = m.role_principal_id
WHERE m.member_principal_id = USER_ID(N'crm_bi_lectura');   -- esperado: vacío
GO

/* ---------- Bloque 3 · prueba de permisos (no muestra datos de clientes) ---------- */
IF SUSER_ID(N'crm_bi_lectura') IS NOT NULL
BEGIN
    IF OBJECT_ID('tempdb..#prueba') IS NOT NULL DROP TABLE #prueba;
    CREATE TABLE #prueba (Prueba NVARCHAR(100), Esperado NVARCHAR(20), Resultado NVARCHAR(400));
    IF OBJECT_ID('tempdb..#fonos') IS NOT NULL DROP TABLE #fonos;
    CREATE TABLE #fonos (IDCLIENTE VARCHAR(50), TELEFONO VARCHAR(9), ORIGEN VARCHAR(30), TIPOCONTACTO VARCHAR(100), PRIORIDAD CHAR(1));

    DECLARE @docs dbo.TT_DOCUMENTOS;
    INSERT INTO @docs (DOC) SELECT TOP (5) DNI FROM dbo.TB_FONOS_RESUMEN WHERE ACT_ATRIB IS NOT NULL;

    EXECUTE AS LOGIN = N'crm_bi_lectura';

    BEGIN TRY
        INSERT INTO #fonos EXEC dbo.SP_BUSQUEDA_FONO_CRM @Docs = @docs;
        INSERT INTO #prueba VALUES (N'Buscar teléfonos de 5 DNI', N'PERMITIDO',
                                    N'PERMITIDO · ' + CONVERT(NVARCHAR(10), (SELECT COUNT(*) FROM #fonos)) + N' filas');
    END TRY
    BEGIN CATCH
        INSERT INTO #prueba VALUES (N'Buscar teléfonos de 5 DNI', N'PERMITIDO', N'ERROR · ' + ERROR_MESSAGE());
    END CATCH;

    BEGIN TRY
        DECLARE @n BIGINT = (SELECT COUNT_BIG(*) FROM dbo.TB_FONOS_RESUMEN);
        INSERT INTO #prueba VALUES (N'Leer TB_FONOS_RESUMEN directo', N'DENEGADO', N'PERMITIDO (revisar permisos)');
    END TRY
    BEGIN CATCH
        INSERT INTO #prueba VALUES (N'Leer TB_FONOS_RESUMEN directo', N'DENEGADO', N'DENEGADO');
    END CATCH;

    BEGIN TRY
        DECLARE @m BIGINT = (SELECT COUNT_BIG(*) FROM base3.dbo.dni);
        INSERT INTO #prueba VALUES (N'Leer base3.dbo.dni', N'DENEGADO', N'PERMITIDO (revisar permisos)');
    END TRY
    BEGIN CATCH
        INSERT INTO #prueba VALUES (N'Leer base3.dbo.dni', N'DENEGADO', N'DENEGADO');
    END CATCH;

    REVERT;

    SELECT Prueba, Esperado, Resultado,
           CASE WHEN Resultado LIKE Esperado + N'%' THEN 'OK' ELSE 'REVISAR' END AS Estado
    FROM #prueba;
END;
GO

/* Fin: deja la sesión normal (por si la guardia la detuvo). */
SET NOEXEC OFF;
GO

/* =====================================================================================
   FUERA DE SQL (una sola vez, en la PC 192.168.9.227, como administrador)
   1. Modo mixto, si el bloque 0 dijo SOLO WINDOWS: SSMS > clic derecho en la instancia > Propiedades > Seguridad >
      "Modo de autenticación de SQL Server y Windows" > reiniciar el servicio SQL Server (SQLEXPRESS).
   2. TCP/IP con puerto fijo: SQL Server Configuration Manager > Configuración de red > Protocolos de SQLEXPRESS >
      TCP/IP = Habilitado > Direcciones IP > IPAll: "Puertos dinámicos TCP" vacío y "Puerto TCP" = 1433 >
      reiniciar el servicio.
   3. Firewall, solo para el servidor del CRM (PowerShell como administrador; cambia la IP por la del servidor del CRM):
        New-NetFirewallRule -DisplayName "SQLEXPRESS desde CRM" -Direction Inbound -Protocol TCP -LocalPort 1433 `
            -RemoteAddress <IP_DEL_SERVIDOR_CRM> -Action Allow
   4. Prueba desde el servidor del CRM (PowerShell):
        Test-NetConnection 192.168.9.227 -Port 1433        -> TcpTestSucceeded : True
   ===================================================================================== */
