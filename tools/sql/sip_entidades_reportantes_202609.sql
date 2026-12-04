/* SIP (132): cantidad de entidades reportantes desde DATOS_COMPLEMENTARIOS.
   Primero ejecutar con @Aplicar = 0: muestra cobertura y no escribe.
   Con @Aplicar = 1 instala el campo y ajusta solo la rama SIP del procedimiento
   actualmente instalado. No arma la cartera; después simular y actualizar 132.
   El período queda fijo en 202609 hasta que se acuerde su actualización.
*/
USE CobAuto;
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @Aplicar BIT = 0;
DECLARE @Campo VARCHAR(60) = 'ENTIDADES_REPORTANTES';
DECLARE @Marca NVARCHAR(60) = '''ENTIDADES_REPORTANTES''';
DECLARE @Periodo INT = 202609;

SELECT @Periodo AS CODMES,
       COUNT(*) AS FilasFuente,
       COUNT(DISTINCT LTRIM(RTRIM(CONVERT(VARCHAR(20), DOCUMENTO)))) AS Documentos,
       SUM(CASE WHEN CANTIDAD_EMPRESAS IS NULL THEN 1 ELSE 0 END) AS SinCantidad,
       MIN(CANTIDAD_EMPRESAS) AS Minimo,
       MAX(CANTIDAD_EMPRESAS) AS Maximo
FROM Financiera_OH_Cobranzas.dbo.DATOS_COMPLEMENTARIOS
WHERE CODMES = @Periodo;

SELECT COUNT(*) AS DocumentosRepetidos
FROM (
    SELECT LTRIM(RTRIM(CONVERT(VARCHAR(20), DOCUMENTO))) AS DNI
    FROM Financiera_OH_Cobranzas.dbo.DATOS_COMPLEMENTARIOS
    WHERE CODMES = @Periodo
    GROUP BY LTRIM(RTRIM(CONVERT(VARCHAR(20), DOCUMENTO)))
    HAVING COUNT(*) > 1
) AS repetidos;

;WITH sip AS (
    SELECT DISTINCT LTRIM(RTRIM(CONVERT(VARCHAR(20), DNI))) COLLATE DATABASE_DEFAULT AS DNI
    FROM Financiera_OH_Cobranzas.dbo.TBL_SIP_CLIENTE_BI_HISTORICO
    WHERE FECHA_CORTE = (
        SELECT MAX(FECHA_CORTE)
        FROM Financiera_OH_Cobranzas.dbo.TBL_SIP_CLIENTE_BI_HISTORICO
        WHERE FECHA_CORTE <= CONVERT(DATE, GETDATE())
    )
), complementarios AS (
    SELECT LTRIM(RTRIM(CONVERT(VARCHAR(20), DOCUMENTO))) COLLATE DATABASE_DEFAULT AS DNI,
           CANTIDAD_EMPRESAS
    FROM Financiera_OH_Cobranzas.dbo.DATOS_COMPLEMENTARIOS
    WHERE CODMES = @Periodo
)
SELECT COUNT(*) AS ClientesSip,
       SUM(CASE WHEN d.DNI IS NOT NULL AND d.CANTIDAD_EMPRESAS IS NOT NULL THEN 1 ELSE 0 END) AS ConDato,
       SUM(CASE WHEN d.DNI IS NULL OR d.CANTIDAD_EMPRESAS IS NULL THEN 1 ELSE 0 END) AS SinDato
FROM sip AS s LEFT JOIN complementarios AS d ON d.DNI = s.DNI;

IF @Aplicar = 0
BEGIN
    SELECT 'SOLO_LECTURA' AS Modo, 'Cambiar @Aplicar a 1 para instalar catálogo y proceso de carga' AS SiguientePaso;
    RETURN;
END;

IF EXISTS (
    SELECT 1
    FROM Financiera_OH_Cobranzas.dbo.DATOS_COMPLEMENTARIOS
    WHERE CODMES = @Periodo
      AND NULLIF(LTRIM(RTRIM(CONVERT(VARCHAR(20), DOCUMENTO))), '') IS NOT NULL
    GROUP BY LTRIM(RTRIM(CONVERT(VARCHAR(20), DOCUMENTO)))
    HAVING COUNT(*) > 1
)
    THROW 50453, 'DATOS_COMPLEMENTARIOS tiene DOCUMENTO repetido en CODMES 202609.', 1;

DECLARE @Def NVARCHAR(MAX) = OBJECT_DEFINITION(OBJECT_ID('score.sp_ArmarBaseTrabajoCliente'));
IF @Def IS NULL
    THROW 50454, 'No se pudo leer score.sp_ArmarBaseTrabajoCliente; no se instala el campo.', 1;

SET @Def = REPLACE(@Def, CHAR(13), '');
DECLARE @Ancla NVARCHAR(100) = CHAR(10) + '    END' + CHAR(10) + '    ELSE IF (@IdCartera = 133)';
IF CHARINDEX(@Marca, @Def) = 0
   AND (CHARINDEX(@Ancla, @Def) = 0 OR CHARINDEX(@Ancla, @Def, CHARINDEX(@Ancla, @Def) + 1) > 0)
    THROW 50455, 'La rama SIP instalada no coincide con el ancla esperada; revisar el procedimiento.', 1;

DECLARE @Bloque NVARCHAR(MAX) = N'
        -- Dato complementario de septiembre de 2026, fijo hasta actualizar la fuente.
        IF EXISTS (
            SELECT 1
            FROM Financiera_OH_Cobranzas.dbo.DATOS_COMPLEMENTARIOS AS d
            WHERE d.CODMES = 202609
              AND NULLIF(LTRIM(RTRIM(CONVERT(VARCHAR(20), d.DOCUMENTO))), '''') IS NOT NULL
            GROUP BY LTRIM(RTRIM(CONVERT(VARCHAR(20), d.DOCUMENTO)))
            HAVING COUNT(*) > 1
        )
            THROW 50453, ''DATOS_COMPLEMENTARIOS tiene DOCUMENTO repetido en CODMES 202609; revisar la fuente SIP.'', 1;

        INSERT INTO #dato (DNI, Campo, Cuenta, Valor, ValorNum, FechaFuente)
        SELECT c.DNI, ''ENTIDADES_REPORTANTES'', NULL, NULL,
               TRY_CONVERT(DECIMAL(18, 4), d.CANTIDAD_EMPRESAS), CONVERT(DATE, ''20260930'', 112)
        FROM #cli AS c
        INNER JOIN Financiera_OH_Cobranzas.dbo.DATOS_COMPLEMENTARIOS AS d
            ON c.DNI = LTRIM(RTRIM(CONVERT(VARCHAR(20), d.DOCUMENTO))) COLLATE DATABASE_DEFAULT
           AND d.CODMES = 202609
        WHERE TRY_CONVERT(DECIMAL(18, 4), d.CANTIDAD_EMPRESAS) IS NOT NULL;
';

BEGIN TRY
    BEGIN TRAN;
    IF EXISTS (SELECT 1 FROM score.Campo WHERE Codigo = @Campo)
        UPDATE score.Campo
        SET Etiqueta = N'Entidades reportantes', Abreviatura = N'ENTR', Grupo = N'CLIENTE',
            TipoFiltro = N'RANGO', Origen = N'DATO', ColumnaOrigen = NULL, OrdenValores = NULL,
            Descripcion = N'Cantidad de empresas que reportan al cliente en datos complementarios de SIP; permite filtrar por mínimo y máximo.',
            Fuente = N'Financiera_OH_Cobranzas.dbo.DATOS_COMPLEMENTARIOS (CODMES = 202609)',
            Actualizacion = N'Período fijo 202609 hasta actualizar la fuente'
        WHERE Codigo = @Campo;
    ELSE
        INSERT INTO score.Campo
            (Codigo, Etiqueta, Abreviatura, Grupo, TipoFiltro, Origen, ColumnaOrigen,
             OrdenValores, Descripcion, Fuente, Actualizacion)
        VALUES
            (@Campo, N'Entidades reportantes', N'ENTR', N'CLIENTE', N'RANGO', N'DATO', NULL,
             NULL, N'Cantidad de empresas que reportan al cliente en datos complementarios de SIP; permite filtrar por mínimo y máximo.',
             N'Financiera_OH_Cobranzas.dbo.DATOS_COMPLEMENTARIOS (CODMES = 202609)',
             N'Período fijo 202609 hasta actualizar la fuente');

    IF EXISTS (SELECT 1 FROM score.CampoCartera WHERE Campo = @Campo AND IdCartera = 132)
        UPDATE score.CampoCartera
        SET Nivel = 'CLIENTE', Tabla = N'Financiera_OH_Cobranzas.dbo.DATOS_COMPLEMENTARIOS',
            Columna = N'CANTIDAD_EMPRESAS (CODMES = 202609; DOCUMENTO = DNI)'
        WHERE Campo = @Campo AND IdCartera = 132;
    ELSE
        INSERT INTO score.CampoCartera (Campo, IdCartera, Nivel, Tabla, Columna)
        VALUES (@Campo, 132, 'CLIENTE', N'Financiera_OH_Cobranzas.dbo.DATOS_COMPLEMENTARIOS',
                N'CANTIDAD_EMPRESAS (CODMES = 202609; DOCUMENTO = DNI)');

    IF CHARINDEX(@Marca, @Def) = 0
    BEGIN
        DECLARE @Nuevo NVARCHAR(MAX) = REPLACE(@Def, @Ancla, @Bloque + @Ancla);
        DECLARE @Crear INT = CHARINDEX('CREATE', @Nuevo);
        DECLARE @Procedimiento INT = CHARINDEX('PROCEDURE score.sp_ArmarBaseTrabajoCliente', @Nuevo);
        IF @Crear = 0 OR @Procedimiento - @Crear NOT BETWEEN 7 AND 20
            THROW 50456, 'No se pudo convertir CREATE en ALTER de forma segura.', 1;
        SET @Nuevo = STUFF(@Nuevo, @Crear, @Procedimiento - @Crear + LEN('PROCEDURE'), 'ALTER PROCEDURE');
        EXEC sys.sp_executesql @Nuevo;
    END;
    COMMIT;
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK;
    THROW;
END CATCH;

SELECT 'INSTALADO' AS Modo, c.Codigo, c.Etiqueta, c.TipoFiltro,
       cc.IdCartera, cc.Tabla, cc.Columna
FROM score.Campo AS c
JOIN score.CampoCartera AS cc ON cc.Campo = c.Codigo
WHERE c.Codigo = @Campo AND cc.IdCartera = 132;
