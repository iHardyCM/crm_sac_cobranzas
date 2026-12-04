/* =====================================================================================
   respuestas_sms_fase2_envios.sql · 04/12/2026
   SMS que los usuarios envían desde el CRM (Respuestas SMS → "Responder").

   Por qué: hasta hoy el envío solo quedaba en el log. Con esta tabla, una respuesta del cliente que el agente
   contestó por SMS desde el CRM, pero sin gestión en SISCOB, se muestra como RESPONDIDA_SMS ("falta registrar
   la gestión") en vez de PENDIENTE. Los SMS que se envían desde la plataforma web de Mowa no pasan por el CRM
   y no quedan aquí: para que cuenten, el agente registra la gestión en SISCOB.

   La escribe /respuestas-mowa/enviar después de que Mowa confirma el envío. Si la tabla no existe, el CRM
   sigue funcionando igual que antes. Se puede ejecutar más de una vez.
   ===================================================================================== */
USE CobAuto;
GO
IF OBJECT_ID('dbo.CRM_SMS_ENVIO', 'U') IS NULL
CREATE TABLE dbo.CRM_SMS_ENVIO (
    IdEnvio           BIGINT IDENTITY(1, 1) NOT NULL CONSTRAINT PK_CRM_SMS_ENVIO PRIMARY KEY,
    Cuenta            VARCHAR(40)    NOT NULL,     -- cuenta Mowa
    CampaignIdOrigen  BIGINT         NOT NULL,     -- campaña de la respuesta que se contestó
    RespuestaId       BIGINT         NOT NULL,
    MessageIdOrigen   BIGINT         NOT NULL,
    IdCartera         INT            NOT NULL,
    IdCliente         INT            NOT NULL,
    Telefono          VARCHAR(20)    NOT NULL,
    Texto             NVARCHAR(200)  NOT NULL,
    MowaMensajeId     VARCHAR(40)    NOT NULL,     -- id que devolvió Mowa al enviar
    MowaCampaignId    VARCHAR(40)    NOT NULL,
    Usuario           VARCHAR(50)    NOT NULL,     -- DNI del usuario del CRM
    FechaEnvio        DATETIME2(0)   NOT NULL,
    FechaRegistro     DATETIME2(0)   NOT NULL CONSTRAINT DF_CRM_SMS_ENVIO_Registro DEFAULT (SYSDATETIME())
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_CRM_SMS_ENVIO_Cliente' AND object_id = OBJECT_ID('dbo.CRM_SMS_ENVIO'))
    CREATE INDEX IX_CRM_SMS_ENVIO_Cliente ON dbo.CRM_SMS_ENVIO (IdCartera, IdCliente, Telefono, FechaEnvio);
GO
SELECT COUNT(*) AS EnviosRegistrados, MAX(FechaEnvio) AS UltimoEnvio FROM dbo.CRM_SMS_ENVIO;
GO
