/* =====================================================================================
   search_complementario_fase1.sql · 04/12/2026
   Search en el CRM (reemplazo de Search_complementario.exe). Diseño: claude/diseno_search_complementario.md

   Crea en CobAuto el esquema [search]:
     - search.Carga: lo que sube el analista de una vez (Search busca hasta 20 mil DNI por vez,
       así que una cartera puede venir en 3 o 4 archivos);
     - search.Lote: un archivo de una carga = un lote en la cola. Los archivos se procesan en paralelo
       y nadie espera a otro analista.
     - una tabla por hoja de Search (detalle completo, nada se resume al guardar);
     - search.Resumen: una fila por DNI y lote (compatible con datos_complementarios + campos nuevos);
     - search.sp_TomarLote: el worker toma el siguiente lote en cola sin chocar con otro worker;
     - vistas de lo vigente: por DNI, el último lote LISTO que lo trae.

   Solo crea objetos nuevos; no toca tablas existentes. Se puede correr más de una vez.
   Bloque 0: comprobación previa (solo lectura).
   ===================================================================================== */
USE CobAuto;
GO

/* ---------- Bloque 0 · ¿ya existe algo? (solo lectura) ---------- */
SELECT s.name AS Esquema, o.name AS Objeto, o.type_desc AS Tipo
FROM sys.objects AS o
JOIN sys.schemas AS s ON s.schema_id = o.schema_id
WHERE s.name = 'search'
ORDER BY o.type_desc, o.name;
GO

/* ---------- Bloque 1 · esquema y cola de lotes ---------- */
IF SCHEMA_ID('search') IS NULL EXEC('CREATE SCHEMA [search]');
GO

IF OBJECT_ID('search.Carga') IS NULL
CREATE TABLE search.Carga (
    IdCarga        INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_search_Carga PRIMARY KEY,
    Descripcion    NVARCHAR(200)  NULL,          -- p. ej. "IBK asignación enero 2027"
    IdCartera      INT            NULL,
    Usuario        VARCHAR(100)   NOT NULL,
    FechaRegistro  DATETIME2(0)   NOT NULL CONSTRAINT DF_search_Carga_Fecha DEFAULT SYSDATETIME()
);
GO

IF OBJECT_ID('search.Lote') IS NULL
CREATE TABLE search.Lote (
    IdLote             INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_search_Lote PRIMARY KEY,
    IdCarga            INT            NULL CONSTRAINT FK_search_Lote_Carga REFERENCES search.Carga (IdCarga),
    Archivo            NVARCHAR(260)  NOT NULL,
    RutaArchivo        NVARCHAR(400)  NULL,          -- dónde quedó guardado el Excel en el servidor
    Descripcion        NVARCHAR(200)  NULL,
    IdCartera          INT            NULL,          -- opcional: Search es por persona; la cartera importa al exportar teléfonos
    Usuario            VARCHAR(100)   NOT NULL,
    FechaRegistro      DATETIME2(0)   NOT NULL CONSTRAINT DF_search_Lote_Fecha DEFAULT SYSDATETIME(),
    Estado             VARCHAR(12)    NOT NULL CONSTRAINT DF_search_Lote_Estado DEFAULT 'EN_COLA',
    Etapa              NVARCHAR(120)  NULL,          -- texto para el analista: "Cargando ESSALUD (3 de 11)"
    Avance             TINYINT        NOT NULL CONSTRAINT DF_search_Lote_Avance DEFAULT 0,
    TomadoPor          VARCHAR(100)   NULL,          -- worker que lo procesa
    FechaInicio        DATETIME2(0)   NULL,
    FechaFin           DATETIME2(0)   NULL,
    Intentos           INT            NOT NULL CONSTRAINT DF_search_Lote_Intentos DEFAULT 0,
    Error              NVARCHAR(MAX)  NULL,
    Avisos             NVARCHAR(MAX)  NULL,          -- JSON: lista de avisos de la lectura
    Conteos            NVARCHAR(MAX)  NULL,          -- JSON: filas y DNI por hoja
    DniTotal           INT            NULL,
    CONSTRAINT CK_search_Lote_Estado CHECK (Estado IN ('EN_COLA','PROCESANDO','LISTO','ERROR','ANULADO'))
);
GO
IF COL_LENGTH('search.Lote', 'IdCarga') IS NULL      -- por si el script se corrió antes de agregar las cargas
    ALTER TABLE search.Lote ADD IdCarga INT NULL CONSTRAINT FK_search_Lote_Carga REFERENCES search.Carga (IdCarga);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_search_Lote_Carga' AND object_id = OBJECT_ID('search.Lote'))
    CREATE INDEX IX_search_Lote_Carga ON search.Lote (IdCarga);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_search_Lote_Estado' AND object_id = OBJECT_ID('search.Lote'))
    CREATE INDEX IX_search_Lote_Estado ON search.Lote (Estado, FechaRegistro) INCLUDE (Usuario);
GO

/* ---------- Bloque 2 · detalle por hoja (IdLote + Orden = fila de la hoja) ---------- */
IF OBJECT_ID('search.Persona') IS NULL
CREATE TABLE search.Persona (
    IdLote INT NOT NULL, Orden INT NOT NULL, Dni VARCHAR(15) NULL,
    Paterno NVARCHAR(80) NULL, Materno NVARCHAR(80) NULL, Nombres NVARCHAR(150) NULL,
    FechaNacimiento DATE NULL, UbigeoTexto NVARCHAR(200) NULL,
    SexoOriginal NVARCHAR(100) NULL, Sexo CHAR(1) NULL, EstadoCivil NVARCHAR(60) NULL,
    Padre NVARCHAR(100) NULL, Madre NVARCHAR(100) NULL,
    FechaFallecimiento DATE NULL, Fallecido BIT NOT NULL CONSTRAINT DF_search_Persona_Fall DEFAULT 0,
    CONSTRAINT PK_search_Persona PRIMARY KEY (IdLote, Orden)
);
GO
IF OBJECT_ID('search.Telefono') IS NULL
CREATE TABLE search.Telefono (
    IdLote INT NOT NULL, Orden INT NOT NULL, Dni VARCHAR(15) NULL,
    TelefonoOriginal VARCHAR(30) NULL, Telefono VARCHAR(20) NULL, Tipo VARCHAR(20) NULL,
    FuenteTexto NVARCHAR(100) NULL, Fuente NVARCHAR(60) NULL, Letra CHAR(1) NULL, Periodo CHAR(6) NULL,
    FechaDato DATE NULL, PlanLinea NVARCHAR(120) NULL, FechaActivacion NVARCHAR(30) NULL, Modelo NVARCHAR(120) NULL,
    CONSTRAINT PK_search_Telefono PRIMARY KEY (IdLote, Orden)
);
GO
IF OBJECT_ID('search.Familiar') IS NULL
CREATE TABLE search.Familiar (
    IdLote INT NOT NULL, Orden INT NOT NULL, Dni VARCHAR(15) NULL, DniFamiliar VARCHAR(15) NULL,
    Paterno NVARCHAR(80) NULL, Materno NVARCHAR(80) NULL, Nombres NVARCHAR(150) NULL, FechaNacimiento DATE NULL,
    ParentescoOriginal NVARCHAR(30) NULL, Parentesco NVARCHAR(30) NULL,
    CONSTRAINT PK_search_Familiar PRIMARY KEY (IdLote, Orden)
);
GO
IF OBJECT_ID('search.Direccion') IS NULL
CREATE TABLE search.Direccion (
    IdLote INT NOT NULL, Orden INT NOT NULL, Dni VARCHAR(15) NULL, Direccion NVARCHAR(300) NULL,
    Departamento NVARCHAR(60) NULL, Provincia NVARCHAR(80) NULL, Distrito NVARCHAR(80) NULL,
    Fuente NVARCHAR(60) NULL, AnioFuente SMALLINT NULL, EsReniec BIT NOT NULL CONSTRAINT DF_search_Dir_Reniec DEFAULT 0,
    CONSTRAINT PK_search_Direccion PRIMARY KEY (IdLote, Orden)
);
GO
IF OBJECT_ID('search.Empleo') IS NULL
CREATE TABLE search.Empleo (
    IdLote INT NOT NULL, Orden INT NOT NULL, Dni VARCHAR(15) NULL, Periodo CHAR(6) NULL,
    Ruc VARCHAR(15) NULL, Empresa NVARCHAR(200) NULL, Sueldo DECIMAL(14,4) NULL, Situacion VARCHAR(10) NULL,
    CONSTRAINT PK_search_Empleo PRIMARY KEY (IdLote, Orden)
);
GO
IF OBJECT_ID('search.Vehiculo') IS NULL
CREATE TABLE search.Vehiculo (
    IdLote INT NOT NULL, Orden INT NOT NULL, Dni VARCHAR(15) NULL, Titular NVARCHAR(200) NULL,
    DniCopropietario VARCHAR(15) NULL, Copropietario NVARCHAR(200) NULL, Clase NVARCHAR(60) NULL,
    AnioCompra SMALLINT NULL, AnioFabricacion SMALLINT NULL, Marca NVARCHAR(60) NULL, Placa VARCHAR(15) NULL,
    Transferencias SMALLINT NULL, TipoPropiedad NVARCHAR(60) NULL,
    CONSTRAINT PK_search_Vehiculo PRIMARY KEY (IdLote, Orden)
);
GO
IF OBJECT_ID('search.Propiedad') IS NULL      -- hoja SUNARP (leída por posición)
CREATE TABLE search.Propiedad (
    IdLote INT NOT NULL, Orden INT NOT NULL, TipoDocumento VARCHAR(10) NULL, Dni VARCHAR(15) NULL,
    Titular NVARCHAR(200) NULL, Partida VARCHAR(30) NULL, ZonaRegistral NVARCHAR(120) NULL, Oficina NVARCHAR(80) NULL,
    CONSTRAINT PK_search_Propiedad PRIMARY KEY (IdLote, Orden)
);
GO
IF OBJECT_ID('search.Correo') IS NULL
CREATE TABLE search.Correo (
    IdLote INT NOT NULL, Orden INT NOT NULL, Dni VARCHAR(15) NULL, Correo NVARCHAR(200) NULL,
    CONSTRAINT PK_search_Correo PRIMARY KEY (IdLote, Orden)
);
GO
IF OBJECT_ID('search.Ruc') IS NULL            -- hoja SUNAT
CREATE TABLE search.Ruc (
    IdLote INT NOT NULL, Orden INT NOT NULL, Ruc VARCHAR(15) NULL, RazonSocial NVARCHAR(250) NULL, Dni VARCHAR(15) NULL,
    NombreComercial NVARCHAR(250) NULL, TipoEmpresa NVARCHAR(100) NULL, Direccion NVARCHAR(300) NULL,
    Ubigeo VARCHAR(10) NULL, FechaInscripcion NVARCHAR(30) NULL, Estado NVARCHAR(40) NULL, Fecha NVARCHAR(30) NULL,
    Baja NVARCHAR(30) NULL, Condicion NVARCHAR(40) NULL, TipoContribuyente NVARCHAR(100) NULL,
    Giro NVARCHAR(250) NULL, Telefonos NVARCHAR(100) NULL,
    CONSTRAINT PK_search_Ruc PRIMARY KEY (IdLote, Orden)
);
GO
IF OBJECT_ID('search.SbsResumen') IS NULL
CREATE TABLE search.SbsResumen (
    IdLote INT NOT NULL, Orden INT NOT NULL, Dni VARCHAR(15) NULL, Periodo CHAR(6) NULL, CodSbs VARCHAR(15) NULL,
    Ruc VARCHAR(15) NULL, CantidadEmpresas SMALLINT NULL, Normal DECIMAL(7,2) NULL, Cpp DECIMAL(7,2) NULL,
    Deficiente DECIMAL(7,2) NULL, Dudoso DECIMAL(7,2) NULL, Perdida DECIMAL(7,2) NULL,
    CONSTRAINT PK_search_SbsResumen PRIMARY KEY (IdLote, Orden)
);
GO
IF OBJECT_ID('search.SbsDetalle') IS NULL
CREATE TABLE search.SbsDetalle (
    IdLote INT NOT NULL, Orden INT NOT NULL, Dni VARCHAR(15) NULL, Periodo CHAR(6) NULL, Ruc VARCHAR(15) NULL,
    CodSbs VARCHAR(15) NULL, Entidad NVARCHAR(150) NULL, TipoCredito NVARCHAR(200) NULL, Condicion VARCHAR(10) NULL,
    Monto DECIMAL(16,2) NULL, DiasAtraso INT NULL,
    CONSTRAINT PK_search_SbsDetalle PRIMARY KEY (IdLote, Orden)
);
GO

/* Índices por DNI para las vistas de lo vigente */
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_search_Persona_Dni')
    CREATE INDEX IX_search_Persona_Dni ON search.Persona (Dni, IdLote);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_search_Telefono_Dni')
    CREATE INDEX IX_search_Telefono_Dni ON search.Telefono (Dni, IdLote) INCLUDE (Telefono, Periodo, Letra);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_search_Direccion_Dni')
    CREATE INDEX IX_search_Direccion_Dni ON search.Direccion (Dni, IdLote);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_search_Empleo_Dni')
    CREATE INDEX IX_search_Empleo_Dni ON search.Empleo (Dni, IdLote, Periodo);
GO

/* ---------- Bloque 3 · resumen por DNI y lote (lo calcula el CRM y lo guarda aquí) ---------- */
IF OBJECT_ID('search.Resumen') IS NULL
CREATE TABLE search.Resumen (
    IdLote INT NOT NULL, Dni VARCHAR(15) NOT NULL,
    -- compatibles con datos_complementarios (mismas reglas que Search_complementario.exe)
    FechaNac VARCHAR(20) NULL, Sexo NVARCHAR(100) NULL, EstadoCivil NVARCHAR(60) NULL,
    AnioMesCobro CHAR(6) NULL, RucTrabajo VARCHAR(15) NULL, RucEmpresa NVARCHAR(200) NULL,
    RucSueldo DECIMAL(14,4) NULL, RucEstado VARCHAR(10) NULL,
    CantidadEmpresas SMALLINT NULL, CalificacionNormal DECIMAL(7,2) NULL, CalificacionCpp DECIMAL(7,2) NULL,
    CalificacionDeficiente DECIMAL(7,2) NULL, CalificacionDudoso DECIMAL(7,2) NULL, CalificacionPerdida DECIMAL(7,2) NULL,
    VehiculoClase NVARCHAR(60) NULL, VehiculoCompra SMALLINT NULL, VehiculoFabricacion SMALLINT NULL,
    VehiculoMarca NVARCHAR(60) NULL, VehiculoPlaca VARCHAR(15) NULL, NumeroVehiculos SMALLINT NULL,
    NumeroCopropiedad SMALLINT NULL, Departamento NVARCHAR(60) NULL, Provincia NVARCHAR(80) NULL,
    Distrito NVARCHAR(80) NULL, Direccion NVARCHAR(300) NULL, DataProcedencia NVARCHAR(60) NULL,
    -- campos nuevos (aprobados 04/12/2026)
    SexoNormalizado CHAR(1) NULL, Fallecido BIT NULL, FechaFallecimiento VARCHAR(20) NULL,
    UbicacionDepartamento NVARCHAR(60) NULL, UbicacionProvincia NVARCHAR(80) NULL,
    UbicacionDistrito NVARCHAR(80) NULL, UbicacionFuente NVARCHAR(60) NULL,
    EmpleoPeriodo CHAR(6) NULL, EmpleoRuc VARCHAR(15) NULL, EmpleoEmpresa NVARCHAR(200) NULL,
    EmpleoSueldo DECIMAL(14,4) NULL, EmpleoSituacion VARCHAR(10) NULL, EmpleadoresUltimoMes SMALLINT NULL,
    SueldoTotalUltimoMes DECIMAL(14,4) NULL, EmpleoPeriodoReferencia CHAR(6) NULL, MesesDesdeUltimoAporte SMALLINT NULL,
    Correos SMALLINT NULL, Familiares SMALLINT NULL, PropiedadesSunarp SMALLINT NULL, TelefonosDistintos SMALLINT NULL,
    RucPropio VARCHAR(15) NULL, RucPropioEstado NVARCHAR(40) NULL, RucPropioCondicion NVARCHAR(40) NULL,
    CONSTRAINT PK_search_Resumen PRIMARY KEY (IdLote, Dni)
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_search_Resumen_Dni')
    CREATE INDEX IX_search_Resumen_Dni ON search.Resumen (Dni, IdLote);
GO

/* ---------- Bloque 4 · el worker toma el siguiente lote (sin chocar con otro worker) ---------- */
CREATE OR ALTER PROCEDURE search.sp_TomarLote
    @Worker VARCHAR(100)
AS
BEGIN
    SET NOCOUNT ON;
    ;WITH siguiente AS (
        SELECT TOP (1) *
        FROM search.Lote WITH (READPAST, UPDLOCK, ROWLOCK)
        WHERE Estado = 'EN_COLA'
        ORDER BY FechaRegistro, IdLote
    )
    UPDATE siguiente
       SET Estado = 'PROCESANDO', TomadoPor = @Worker, FechaInicio = SYSDATETIME(),
           Intentos = Intentos + 1, Etapa = N'Iniciando', Avance = 0, Error = NULL
    OUTPUT inserted.IdLote, inserted.IdCarga, inserted.Archivo, inserted.RutaArchivo, inserted.Usuario, inserted.IdCartera;
END
GO

/* ---------- Bloque 5 · lo vigente: por DNI, el último lote LISTO que lo trae ---------- */
CREATE OR ALTER VIEW search.vw_LoteVigenteDni
AS
SELECT x.Dni, x.IdLote, x.FechaFin
FROM (
    SELECT p.Dni, p.IdLote, l.FechaFin,
           ROW_NUMBER() OVER (PARTITION BY p.Dni ORDER BY l.FechaFin DESC, p.IdLote DESC) AS rn
    FROM (SELECT DISTINCT Dni, IdLote FROM search.Persona WHERE Dni IS NOT NULL) AS p
    JOIN search.Lote AS l ON l.IdLote = p.IdLote AND l.Estado = 'LISTO'
) AS x
WHERE x.rn = 1;
GO

/* Estado de cada carga a partir de sus archivos: LISTO solo si todos están listos */
CREATE OR ALTER VIEW search.vw_CargaEstado
AS
SELECT c.IdCarga, c.Descripcion, c.IdCartera, c.Usuario, c.FechaRegistro,
       COUNT(l.IdLote) AS Archivos,
       SUM(CASE WHEN l.Estado = 'LISTO' THEN 1 ELSE 0 END) AS Listos,
       SUM(CASE WHEN l.Estado = 'ERROR' THEN 1 ELSE 0 END) AS ConError,
       SUM(ISNULL(l.DniTotal, 0)) AS DniTotal,
       CASE WHEN COUNT(l.IdLote) = 0 THEN 'SIN_ARCHIVOS'
            WHEN SUM(CASE WHEN l.Estado = 'ERROR' THEN 1 ELSE 0 END) > 0 THEN 'CON_ERROR'
            WHEN SUM(CASE WHEN l.Estado = 'LISTO' THEN 1 ELSE 0 END) = COUNT(l.IdLote) THEN 'LISTO'
            ELSE 'EN_PROCESO' END AS Estado
FROM search.Carga AS c
LEFT JOIN search.Lote AS l ON l.IdCarga = c.IdCarga AND l.Estado <> 'ANULADO'
GROUP BY c.IdCarga, c.Descripcion, c.IdCartera, c.Usuario, c.FechaRegistro;
GO

CREATE OR ALTER VIEW search.vw_ResumenVigente
AS
SELECT r.*, v.FechaFin AS FechaBusqueda
FROM search.Resumen AS r
JOIN search.vw_LoteVigenteDni AS v ON v.Dni = r.Dni AND v.IdLote = r.IdLote;
GO

/* ---------- Bloque 6 · verificación (solo lectura) ---------- */
SELECT s.name AS Esquema, o.name AS Objeto, o.type_desc AS Tipo
FROM sys.objects AS o
JOIN sys.schemas AS s ON s.schema_id = o.schema_id
WHERE s.name = 'search' AND o.type IN ('U','V','P')
ORDER BY o.type_desc, o.name;
GO
