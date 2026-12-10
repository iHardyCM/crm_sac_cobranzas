/* =====================================================================================
   score_telefonico_fase25_sbs_detalle.sql · 09/12/2026
   Deudas por entidad de la hoja SBS DETALLE de Search, para ver en el CRM a qué bancos debe el cliente
   (Más datos del cliente → Sistema financiero). Hardy, 09/12/2026.

   - Crea score.DatoComplementarioSbsDetalle: una fila por entidad y tipo de crédito, por DNI y período de búsqueda
     (CODMES). La llena el importador de datos complementarios cuando el archivo es el Search crudo (no la salida
     del exe, que no trae esta hoja).
   - Reimportar el mismo CODMES reemplaza solo los DNI que vienen (igual que score.DatoComplementarioImportado).
   - Lo importado antes de instalar esto NO tiene detalle: hay que volver a importar esos archivos de Search.
   Solo crea objetos nuevos; no toca tablas existentes. Se puede correr más de una vez.
   ===================================================================================== */
USE CobAuto;
GO

/* ---------- Bloque 0 · ¿ya existe? (solo lectura) ---------- */
SELECT OBJECT_ID('score.DatoComplementarioSbsDetalle', 'U') AS ObjetoExistente;
GO

/* ---------- Bloque 1 · tabla ---------- */
IF OBJECT_ID('score.DatoComplementarioSbsDetalle', 'U') IS NULL
CREATE TABLE score.DatoComplementarioSbsDetalle (
    IdDetalle    BIGINT IDENTITY(1, 1) NOT NULL CONSTRAINT PK_score_DatoComplementarioSbsDetalle PRIMARY KEY,
    CODMES       INT            NOT NULL,   -- período de la búsqueda (el mismo de DatoComplementarioImportado)
    DOCUMENTO    NVARCHAR(20)   NOT NULL,   -- DNI con ceros a la izquierda
    Periodo      NVARCHAR(10)   NULL,       -- FECHA REPORTE SBS (AAAAMM)
    Entidad      NVARCHAR(150)  NULL,
    TipoCredito  NVARCHAR(200)  NULL,
    Condicion    NVARCHAR(20)   NULL,       -- calificación tal como viene en Search
    Monto        DECIMAL(16, 2) NULL,
    DiasAtraso   INT            NULL,
    FechaCarga   DATETIME2(0)   NOT NULL
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_score_DatoComplementarioSbsDetalle_Doc')
    CREATE INDEX IX_score_DatoComplementarioSbsDetalle_Doc
        ON score.DatoComplementarioSbsDetalle (DOCUMENTO, CODMES) INCLUDE (Entidad, TipoCredito, Condicion, Monto, DiasAtraso, Periodo);
GO

/* ---------- Bloque 2 · control (solo lectura) ---------- */
SELECT CODMES, COUNT(*) AS Filas, COUNT(DISTINCT DOCUMENTO) AS Dni, MAX(FechaCarga) AS UltimaCarga
FROM score.DatoComplementarioSbsDetalle
GROUP BY CODMES
ORDER BY CODMES;
GO
