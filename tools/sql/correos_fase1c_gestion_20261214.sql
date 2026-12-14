/* =====================================================================================
   Correos de cobranza · FASE 1c · lista negra con alcance y correcciones de correos     (14/12/2026)
   Base: CobAuto. Ejecutar DESPUÉS de correos_fase1b_historico_20261214.sql. Se puede volver a ejecutar.

   Pedido de Hardy (14/12/2026)
     - Lista negra desde la pantalla, uno o dos casos a la vez, con alcance: general (todos los bancos), por banco o
       por cartera. Se puede levantar. Las listas cargadas por archivo siguen valiendo para su banco.
     - Corregir correos inválidos (casi siempre mal tipeados): uno a uno o por archivo (A original, B corregido).
       Una corrección vale para todos los bancos: el correo corregido reemplaza al original al armar la base.
   ===================================================================================== */
USE CobAuto;
GO

IF OBJECT_ID(N'correo.ListaNegra', N'U') IS NULL
    THROW 51500, 'Falta correo.ListaNegra: ejecutar primero correos_fase1_20261214.sql.', 1;
GO

-- 1. Lista negra: altas manuales (sin carga), alcance y levantamiento
IF EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'correo.ListaNegra') AND name = N'IdCarga' AND is_nullable = 0)
    ALTER TABLE correo.ListaNegra ALTER COLUMN IdCarga INT NULL;
IF COL_LENGTH('correo.ListaNegra', 'IdListaNegra') IS NULL
    ALTER TABLE correo.ListaNegra ADD IdListaNegra INT IDENTITY(1, 1) NOT NULL;
IF COL_LENGTH('correo.ListaNegra', 'Alcance') IS NULL
    ALTER TABLE correo.ListaNegra ADD Alcance VARCHAR(10) NULL;       -- TODOS · BANCO · CARTERA (NULL = BANCO de la carga)
IF COL_LENGTH('correo.ListaNegra', 'IdEntidad') IS NULL ALTER TABLE correo.ListaNegra ADD IdEntidad INT NULL;
IF COL_LENGTH('correo.ListaNegra', 'IdCartera') IS NULL ALTER TABLE correo.ListaNegra ADD IdCartera INT NULL;
IF COL_LENGTH('correo.ListaNegra', 'Motivo') IS NULL ALTER TABLE correo.ListaNegra ADD Motivo NVARCHAR(200) NULL;
IF COL_LENGTH('correo.ListaNegra', 'Usuario') IS NULL ALTER TABLE correo.ListaNegra ADD Usuario VARCHAR(20) NULL;
IF COL_LENGTH('correo.ListaNegra', 'FechaAlta') IS NULL
    ALTER TABLE correo.ListaNegra ADD FechaAlta DATETIME2(0) NOT NULL CONSTRAINT DF_correo_ListaNegra_Alta DEFAULT (SYSDATETIME());
IF COL_LENGTH('correo.ListaNegra', 'Activo') IS NULL
    ALTER TABLE correo.ListaNegra ADD Activo BIT NOT NULL CONSTRAINT DF_correo_ListaNegra_Activo DEFAULT (1);
IF COL_LENGTH('correo.ListaNegra', 'UsuarioBaja') IS NULL ALTER TABLE correo.ListaNegra ADD UsuarioBaja VARCHAR(20) NULL;
IF COL_LENGTH('correo.ListaNegra', 'FechaBaja') IS NULL ALTER TABLE correo.ListaNegra ADD FechaBaja DATETIME2(0) NULL;
GO
IF NOT EXISTS (SELECT 1 FROM sys.key_constraints WHERE name = N'PK_correo_ListaNegra')
    ALTER TABLE correo.ListaNegra ADD CONSTRAINT PK_correo_ListaNegra PRIMARY KEY (IdListaNegra);
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name = N'CK_correo_ListaNegra_Alcance')
    ALTER TABLE correo.ListaNegra ADD CONSTRAINT CK_correo_ListaNegra_Alcance
        CHECK (Alcance IS NULL OR (Alcance = 'TODOS') OR (Alcance = 'BANCO' AND IdEntidad IS NOT NULL)
               OR (Alcance = 'CARTERA' AND IdCartera IS NOT NULL));
GO
-- Lo cargado por archivo es de su banco
UPDATE l SET Alcance = 'BANCO', IdEntidad = k.IdEntidad
FROM correo.ListaNegra AS l INNER JOIN correo.Carga AS k ON k.IdCarga = l.IdCarga
WHERE l.Alcance IS NULL AND k.IdEntidad IS NOT NULL;
GO

-- 2. Correcciones de correos (para todos los bancos)
IF OBJECT_ID(N'correo.Correccion', N'U') IS NULL
CREATE TABLE correo.Correccion (
    EmailOriginal  NVARCHAR(320) NOT NULL CONSTRAINT PK_correo_Correccion PRIMARY KEY,
    EmailCorregido NVARCHAR(320) NOT NULL,
    Origen         VARCHAR(10)   NOT NULL CONSTRAINT DF_correo_Correccion_Origen DEFAULT ('MANUAL'),   -- MANUAL · ARCHIVO
    Usuario        VARCHAR(20)   NOT NULL,
    Fecha          DATETIME2(0)  NOT NULL CONSTRAINT DF_correo_Correccion_Fecha DEFAULT (SYSDATETIME()),
    Activo         BIT           NOT NULL CONSTRAINT DF_correo_Correccion_Activo DEFAULT (1)
);
GO

/* Verificación */
SELECT ISNULL(Alcance, '(sin alcance)') AS Alcance, COUNT(*) AS Filas, SUM(CASE WHEN Activo = 1 THEN 1 ELSE 0 END) AS Activas
FROM correo.ListaNegra GROUP BY ISNULL(Alcance, '(sin alcance)');
SELECT COUNT(*) AS Correcciones FROM correo.Correccion;
GO
