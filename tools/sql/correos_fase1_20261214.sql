/* =====================================================================================
   Correos de cobranza · FASE 1 (versión para probar)                                (14/12/2026)
   Base: CobAuto. Esquema nuevo: correo. Se puede volver a ejecutar completo (no borra datos).

   Qué guarda
     correo.Carga         una fila por archivo subido desde la pantalla Correos del CRM
                          Tipo: DEVOLUCIONES (resultados de Teleprom: Fallido, Inválido, Detalles…),
                                CORREOS (correos que manda el banco, Search u otra base consolidada),
                                LISTA_NEGRA (clientes o correos a los que no se envía).
                          IdEntidad: el banco (buzón de salida) del archivo. Estado VIGENTE / ANULADA.
     correo.Devolucion    cada fila del resultado de Teleprom, tal cual, con su categoría:
                          EXITO, PENDIENTE, TEMPORAL, PERMANENTE, INVALIDO, DESUSCRITO, SPAM, OTRO.
                          Se guardan TODAS (también los éxitos y los temporales): hoy se usan solo para quitar,
                          más adelante pueden servir para priorizar (Hardy, 14/12/2026).
     correo.CorreoArchivo correos por documento de los archivos tipo CORREOS (una fila por documento y correo).
     correo.ListaNegra    documento y/o correo bloqueados por entidad.

   Reglas que aplica el CRM al armar la base (app/services/correos_service.py)
     - Inválidos, permanentes, temporales y otros fallidos: se quitan para TODOS los bancos
       (los temporales con opción a dejarlos entrar más adelante).
     - Desuscrito y spam: solo para la entidad del archivo (cada banco tiene su buzón de salida).
     - Lista negra: solo para su entidad.
   ===================================================================================== */
USE CobAuto;
GO

IF SCHEMA_ID(N'correo') IS NULL EXEC (N'CREATE SCHEMA correo');
GO

IF OBJECT_ID(N'correo.Carga', N'U') IS NULL
CREATE TABLE correo.Carga (
    IdCarga       INT IDENTITY(1, 1) NOT NULL CONSTRAINT PK_correo_Carga PRIMARY KEY,
    Tipo          VARCHAR(20)    NOT NULL CONSTRAINT CK_correo_Carga_Tipo CHECK (Tipo IN ('DEVOLUCIONES', 'CORREOS', 'LISTA_NEGRA')),
    IdEntidad     INT            NOT NULL,
    Fuente        NVARCHAR(60)   NULL,      -- etiqueta de la fuente (CORREOS): ARCHIVO BANCO, SEARCH, BASE CONSOLIDADA…
    Archivo       NVARCHAR(260)  NOT NULL,
    Hojas         NVARCHAR(400)  NULL,
    HashArchivo   CHAR(64)       NOT NULL,
    Filas         INT            NOT NULL,
    FilasGuardadas INT           NOT NULL,
    Usuario       VARCHAR(20)    NOT NULL,
    FechaCarga    DATETIME2(0)   NOT NULL CONSTRAINT DF_correo_Carga_Fecha DEFAULT (SYSDATETIME()),
    Estado        VARCHAR(10)    NOT NULL CONSTRAINT DF_correo_Carga_Estado DEFAULT ('VIGENTE')
                                 CONSTRAINT CK_correo_Carga_Estado CHECK (Estado IN ('VIGENTE', 'ANULADA'))
);
GO

IF OBJECT_ID(N'correo.Devolucion', N'U') IS NULL
CREATE TABLE correo.Devolucion (
    IdCarga    INT            NOT NULL CONSTRAINT FK_correo_Devolucion_Carga REFERENCES correo.Carga (IdCarga),
    Email      NVARCHAR(320)  NOT NULL,   -- en minúsculas y sin espacios
    Estado     NVARCHAR(60)   NULL,       -- tal cual Teleprom: Envío exitoso, Envío fallido, Inválido
    Causa      NVARCHAR(60)   NULL,       -- tal cual Teleprom: Mailbox_Full, Desuscripto…
    Categoria  VARCHAR(12)    NOT NULL,
    FechaHora  DATETIME2(0)   NULL,
    Documento  VARCHAR(30)    NULL        -- Dato1 cuando viene
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_correo_Devolucion_Email' AND object_id = OBJECT_ID(N'correo.Devolucion'))
    CREATE INDEX IX_correo_Devolucion_Email ON correo.Devolucion (Email) INCLUDE (Categoria, IdCarga);
GO

IF OBJECT_ID(N'correo.CorreoArchivo', N'U') IS NULL
CREATE TABLE correo.CorreoArchivo (
    IdCarga    INT            NOT NULL CONSTRAINT FK_correo_CorreoArchivo_Carga REFERENCES correo.Carga (IdCarga),
    Documento  VARCHAR(30)    NOT NULL,   -- como viene (texto)
    Clave      VARCHAR(30)    NOT NULL,   -- documento comparable: sin ceros a la izquierda si es numérico
    Email      NVARCHAR(320)  NOT NULL
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_correo_CorreoArchivo_Clave' AND object_id = OBJECT_ID(N'correo.CorreoArchivo'))
    CREATE INDEX IX_correo_CorreoArchivo_Clave ON correo.CorreoArchivo (Clave) INCLUDE (Email, IdCarga);
GO

IF OBJECT_ID(N'correo.ListaNegra', N'U') IS NULL
CREATE TABLE correo.ListaNegra (
    IdCarga    INT            NOT NULL CONSTRAINT FK_correo_ListaNegra_Carga REFERENCES correo.Carga (IdCarga),
    Documento  VARCHAR(30)    NULL,
    Clave      VARCHAR(30)    NULL,
    Email      NVARCHAR(320)  NULL,
    CONSTRAINT CK_correo_ListaNegra_Dato CHECK (Clave IS NOT NULL OR Email IS NOT NULL)
);
GO

/* Verificación */
SELECT s.name AS Esquema, t.name AS Tabla,
       (SELECT SUM(p.rows) FROM sys.partitions AS p WHERE p.object_id = t.object_id AND p.index_id IN (0, 1)) AS Filas
FROM sys.tables AS t INNER JOIN sys.schemas AS s ON s.schema_id = t.schema_id
WHERE s.name = N'correo'
ORDER BY t.name;
GO
