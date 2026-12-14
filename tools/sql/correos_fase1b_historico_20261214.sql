/* =====================================================================================
   Correos de cobranza · FASE 1b · descarga histórica de Teleprom                     (14/12/2026)
   Base: CobAuto. Ejecutar DESPUÉS de correos_fase1_20261214.sql. Se puede volver a ejecutar.

   La descarga histórica de Teleprom (.zip con EMAIL_Full.csv) trae todos los envíos de todos los bancos juntos:
     Id, Nombre_base, Fecha_Hora, Mail_Remitente, Mail_Destino, Resultado, Detalle_Causa, Dato_1..Dato40.
   - Mail_Remitente es el buzón de salida: con él se sabe de qué banco es cada fila (desuscrito y spam valen solo
     para ese banco). correo.Remitente guarda esa relación.
   - Id es único por envío: las descargas se traslapan y una fila con un Id ya cargado no se vuelve a guardar.
   - Las columnas Dato no se guardan: cada envío las usa para otra cosa (Hardy, 14/12/2026).
   ===================================================================================== */
USE CobAuto;
GO

IF OBJECT_ID(N'correo.Devolucion', N'U') IS NULL
    THROW 51400, 'Falta correo.Devolucion: ejecutar primero correos_fase1_20261214.sql.', 1;
GO

-- 1. Una carga del histórico puede traer varios bancos (el banco sale del remitente)
IF EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'correo.Carga') AND name = N'IdEntidad' AND is_nullable = 0)
    ALTER TABLE correo.Carga ALTER COLUMN IdEntidad INT NULL;
GO

-- 2. Columnas nuevas de la devolución
IF COL_LENGTH('correo.Devolucion', 'IdTeleprom') IS NULL ALTER TABLE correo.Devolucion ADD IdTeleprom BIGINT NULL;
IF COL_LENGTH('correo.Devolucion', 'Remitente') IS NULL ALTER TABLE correo.Devolucion ADD Remitente NVARCHAR(320) NULL;
IF COL_LENGTH('correo.Devolucion', 'Base') IS NULL ALTER TABLE correo.Devolucion ADD Base NVARCHAR(120) NULL;
IF COL_LENGTH('correo.Devolucion', 'IdEntidad') IS NULL ALTER TABLE correo.Devolucion ADD IdEntidad INT NULL;
GO
-- Las devoluciones ya cargadas (formato Detalles) son del banco de su carga
UPDATE d SET IdEntidad = k.IdEntidad
FROM correo.Devolucion AS d INNER JOIN correo.Carga AS k ON k.IdCarga = d.IdCarga
WHERE d.IdEntidad IS NULL AND k.IdEntidad IS NOT NULL;
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_correo_Devolucion_IdTeleprom' AND object_id = OBJECT_ID(N'correo.Devolucion'))
    CREATE INDEX IX_correo_Devolucion_IdTeleprom ON correo.Devolucion (IdTeleprom) WHERE IdTeleprom IS NOT NULL;
GO

-- 3. Buzón de salida → banco
IF OBJECT_ID(N'correo.Remitente', N'U') IS NULL
CREATE TABLE correo.Remitente (
    Email      NVARCHAR(320) NOT NULL CONSTRAINT PK_correo_Remitente PRIMARY KEY,
    IdEntidad  INT           NOT NULL,
    Nota       NVARCHAR(200) NULL,
    Activo     BIT           NOT NULL CONSTRAINT DF_correo_Remitente_Activo DEFAULT (1)
);
GO
-- Los 4 buzones del histórico del 02/11 al 12/12/2026 (según las bases que envía cada uno)
MERGE correo.Remitente AS t
USING (
    SELECT v.Email, ec.IdEntidad, v.Nota
    FROM (VALUES (N'comunicate@biznescob.pe', 112, N'MiBanco (bases 112 MAIL)'),
                 (N'supervisor.interbank@biznescob.pe', 117, N'Interbank (bases 117 / MAIL IBK)'),
                 (N'supervisor.sip@biznescob.pe', 132, N'SIP (bases TARJETA SIP)'),
                 (N'atencionalcliente@biznescob.pe', 148, N'Propias (bases PROPIA OH)')) AS v (Email, IdCartera, Nota)
    INNER JOIN ControlCobranza.bl.EntidadCartera AS ec ON ec.IdCartera = v.IdCartera
) AS s ON t.Email = s.Email
WHEN NOT MATCHED THEN INSERT (Email, IdEntidad, Nota) VALUES (s.Email, s.IdEntidad, s.Nota);
GO

/* Verificación */
SELECT r.Email, r.IdEntidad, e.Codigo AS Banco, r.Nota, r.Activo
FROM correo.Remitente AS r LEFT JOIN ControlCobranza.bl.Entidad AS e ON e.IdEntidad = r.IdEntidad
ORDER BY r.Email;
SELECT name, is_nullable FROM sys.columns WHERE object_id = OBJECT_ID(N'correo.Devolucion') ORDER BY column_id;
GO
