/* =====================================================================================
   score_telefonico_fase23b_importador_complementarios.sql · 04/12/2026
   REEMPLAZADA por la fase 23c (la tabla pasa a una fila por período y DNI, sin cartera). No volver a ejecutar.
   Tabla donde el importador deja los archivos con formato de datos complementarios (salida del exe) de las
   carteras que no tienen su tabla DATOS_COMPLEMENTARIOS en su base (112, 117, 126, 128, 137, 148...).

   Carga: python tools/importar_datos_complementarios.py --cartera 117 archivo.xlsx
   Uso: score.sp_CargarDatoComplementario la lee como una fuente más (se agrega en la corrección de la fase 23,
   después del diagnóstico de situación laboral).

   Una fila por cartera, período y DNI: reimportar la misma cartera y CODMES reemplaza solo los DNI que vienen.
   Se puede ejecutar más de una vez.
   ===================================================================================== */
USE CobAuto;
GO
IF OBJECT_ID('score.DatoComplementarioImportado', 'U') IS NULL
CREATE TABLE score.DatoComplementarioImportado (
    IdCartera               INT            NOT NULL,
    CODMES                  INT            NOT NULL,
    DOCUMENTO               NVARCHAR(20)   NOT NULL,
    fecha_nac               NVARCHAR(500)  NULL,
    sexo                    NVARCHAR(500)  NULL,
    estado_civil            NVARCHAR(500)  NULL,
    anio_mes_cobro          NVARCHAR(500)  NULL,
    ruc_trabajo             NVARCHAR(500)  NULL,
    ruc_empresa             NVARCHAR(500)  NULL,
    ruc_sueldo              NVARCHAR(500)  NULL,
    ruc_estado              NVARCHAR(500)  NULL,
    cantidad_empresas       NVARCHAR(500)  NULL,
    calificacion_normal     NVARCHAR(500)  NULL,
    calificacion_cpp        NVARCHAR(500)  NULL,
    calificacion_deficiente NVARCHAR(500)  NULL,
    calificacion_dudoso     NVARCHAR(500)  NULL,
    calificacion_perdida    NVARCHAR(500)  NULL,
    vehiculo_clase          NVARCHAR(500)  NULL,
    vehiculo_compra         NVARCHAR(500)  NULL,
    vehiculo_fabricacion    NVARCHAR(500)  NULL,
    vehiculo_marca          NVARCHAR(500)  NULL,
    vehiculo_placa          NVARCHAR(500)  NULL,
    numero_vehiculos        NVARCHAR(500)  NULL,
    numero_copropiedad      NVARCHAR(500)  NULL,
    departamento            NVARCHAR(500)  NULL,
    provincia               NVARCHAR(500)  NULL,
    distrito                NVARCHAR(500)  NULL,
    direccion               NVARCHAR(500)  NULL,
    data_procedencia        NVARCHAR(500)  NULL,
    Archivo                 NVARCHAR(500)  NULL,
    Usuario                 VARCHAR(50)    NOT NULL,
    FechaCarga              DATETIME2(0)   NOT NULL,
    CONSTRAINT PK_score_DatoComplementarioImportado PRIMARY KEY (IdCartera, CODMES, DOCUMENTO)
);
GO

/* Control de lo cargado */
SELECT IdCartera, CODMES, COUNT(*) AS Dni, COUNT(DISTINCT Archivo) AS Archivos, MAX(FechaCarga) AS UltimaCarga
FROM score.DatoComplementarioImportado
GROUP BY IdCartera, CODMES
ORDER BY IdCartera, CODMES;
GO
