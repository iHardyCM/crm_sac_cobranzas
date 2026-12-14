/* =====================================================================================
   Generador de bases · RANGO CAMPAÑA para Compartamos castigo (124 individual, 144 grupal)   (10/12/2026)
   *** RETIRADO el 14/12/2026: no volver a ejecutar. El rango de campaña de todas las carteras lo calcula el CRM
       (app/services/rango_campania_service.py) con la escala nueva; ver rango_campania_todas_20261214.sql. ***
   Base: CobAuto. Se puede volver a ejecutar completo (instala o actualiza el procedimiento).

   Regla de negocio (Hardy, 10/12/2026)
     Campaña real de la cuenta = (1 - Porcent_Camp) × saldo capital.
     CAMPANA_NORMAL y CAMPANA_MINIMA del dashboard NO se usan: llevan un % encima para cobrar más.

   Cómo se calcula (misma regla que ya usa el CRM en Documentos y en las descargas del generador:
   generador_descargas.campania_cuenta_castigo)
     Fuente   124: Desarrollo.dbo.COMPARTAMOS_CASTIGO          (asignación del mes en curso)
              144: Desarrollo.dbo.COMPARTAMOS_GRUPAL_CASTIGO   (asignación del mes en curso)
     Cuenta   (1 - Porcent_Camp) × SdoCap. Sin Porcent_Camp, o si el resultado no es positivo: el SdoCap.
              Cuenta sin SdoCap positivo: no tiene campaña.
     Cliente  NumDoc. Se suma la campaña de sus cuentas; si ninguna tiene campaña → "0. SIN INFORMACION".
     Escala (la del dashboard de Analytics, numerada para que ordene igual en 124 y 144):
       1. [0 - 199.99] · 2. [200 - 499.99] · 3. [500 - 999.99] · 4. [1000 - 1499.99] · 5. [1500 - 2499.99]
       6. [2500 - 3499.99] · 7. [3500 - 4999.99] · 8. [5000 - 9999.99] · 9. [10000 - +[ · 0. SIN INFORMACION

   Dónde queda
     Como segmento propio por cartera (score.SegmentoCarga / score.SegmentoCliente, IdCartera 124 y 144),
     código RANGO_CAMPANA. En el generador: pestaña Segmento cliente → "Rango de campaña".
     Requiere segmentos_por_cartera_20261210.sql instalado. No toca el procedimiento del corte.

   Uso
     EXEC score.sp_SegmentoRangoCampanaCastigo @APLICAR = 0;   -- vista previa: clientes, rangos, cruce con el score
     EXEC score.sp_SegmentoRangoCampanaCastigo @APLICAR = 1;   -- carga (reemplaza la vigente de cada cartera)
     Automático: score.sp_DespuesDeArmar lo ejecuta al actualizar la 124 o la 144 (botón Actualizar del generador)
     y en el job diario (@IdCartera = NULL). Si falla, el armado de la cartera no se deshace.
   ===================================================================================== */
USE CobAuto;
GO

IF COL_LENGTH('score.SegmentoCarga', 'IdCartera') IS NULL
    THROW 51200, 'Falta score.SegmentoCarga.IdCartera: ejecutar primero segmentos_por_cartera_20261210.sql.', 1;
GO

CREATE OR ALTER PROCEDURE score.sp_SegmentoRangoCampanaCastigo
    @APLICAR          BIT = 0,
    @USUARIO          NVARCHAR(128) = N'SISTEMA',
    @IdCartera        INT = NULL,     -- 124, 144 o NULL = las dos
    @DEVOLVER_RESUMEN BIT = 1         -- 0 desde score.sp_DespuesDeArmar (automático): sin vista previa
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE @Campo VARCHAR(60) = 'RANGO_CAMPANA',
            @Abrev VARCHAR(12) = 'RCAMP',
            @Segmento NVARCHAR(100) = N'Rango campaña',
            @Periodo CHAR(6) = CONVERT(CHAR(6), GETDATE(), 112);

    IF @IdCartera IS NOT NULL AND @IdCartera NOT IN (124, 144) RETURN;
    IF @APLICAR = 0 SET @DEVOLVER_RESUMEN = 1;

    /* 1. Cuentas de la asignación del mes (una fila por operación) y campaña de cada cuenta */
    IF OBJECT_ID('tempdb..#cta') IS NOT NULL DROP TABLE #cta;
    SELECT x.IdCartera, x.DNI,
           CASE WHEN x.SdoCap IS NULL OR x.SdoCap <= 0 THEN NULL
                WHEN x.Porcent_Camp IS NULL THEN x.SdoCap
                WHEN x.SdoCap * (1 - x.Porcent_Camp) > 0 THEN x.SdoCap * (1 - x.Porcent_Camp)
                ELSE x.SdoCap END AS Campana,
           CASE WHEN x.SdoCap IS NULL OR x.SdoCap <= 0 THEN 'SIN_CAPITAL'
                WHEN x.Porcent_Camp IS NULL OR x.SdoCap * (1 - x.Porcent_Camp) <= 0 THEN 'CAPITAL'
                ELSE 'PORCENT_CAMP' END AS FuenteCampana
    INTO #cta
    FROM (
        SELECT DISTINCT 124 AS IdCartera,
               LTRIM(RTRIM(CONVERT(VARCHAR(20), c.NumDoc))) COLLATE DATABASE_DEFAULT AS DNI,
               COALESCE(CONVERT(NVARCHAR(60), TRY_CONVERT(DECIMAL(38, 0), c.Operacion)), LTRIM(RTRIM(CONVERT(NVARCHAR(60), c.Operacion)))) COLLATE DATABASE_DEFAULT AS Operacion,
               TRY_CONVERT(FLOAT, c.SdoCap) AS SdoCap, TRY_CONVERT(FLOAT, c.Porcent_Camp) AS Porcent_Camp
        FROM Desarrollo.dbo.COMPARTAMOS_CASTIGO AS c WITH (NOLOCK)
        WHERE NULLIF(LTRIM(RTRIM(CONVERT(VARCHAR(20), c.NumDoc))), '') IS NOT NULL
        UNION ALL
        SELECT DISTINCT 144,
               LTRIM(RTRIM(CONVERT(VARCHAR(20), g.NumDoc))) COLLATE DATABASE_DEFAULT,
               COALESCE(CONVERT(NVARCHAR(60), TRY_CONVERT(DECIMAL(38, 0), g.Operacion)), LTRIM(RTRIM(CONVERT(NVARCHAR(60), g.Operacion)))) COLLATE DATABASE_DEFAULT,
               TRY_CONVERT(FLOAT, g.SdoCap), TRY_CONVERT(FLOAT, g.Porcent_Camp)
        FROM Desarrollo.dbo.COMPARTAMOS_GRUPAL_CASTIGO AS g WITH (NOLOCK)
        WHERE NULLIF(LTRIM(RTRIM(CONVERT(VARCHAR(20), g.NumDoc))), '') IS NOT NULL
    ) AS x;

    IF @IdCartera IS NOT NULL DELETE FROM #cta WHERE IdCartera <> @IdCartera;

    -- Una operación con dos filas distintas (capital o porcentaje diferente) se sumaría dos veces: avisar.
    -- Operacion puede venir como FLOAT: se pasa por DECIMAL(38,0); CONVERT(NVARCHAR, float) la redondea a 6 cifras
    -- (1.44951e+007) y junta operaciones distintas (falso repetido del 10/12/2026).
    IF @DEVOLVER_RESUMEN = 1
    SELECT IdCartera, COUNT(*) AS OperacionesConVariasVersiones, MAX(Versiones) AS MaxVersiones
    FROM (SELECT IdCartera, Operacion, COUNT(*) AS Versiones
    FROM (SELECT DISTINCT 124 AS IdCartera, COALESCE(CONVERT(NVARCHAR(60), TRY_CONVERT(DECIMAL(38, 0), c.Operacion)), LTRIM(RTRIM(CONVERT(NVARCHAR(60), c.Operacion)))) AS Operacion,
                 c.SdoCap, c.Porcent_Camp
          FROM Desarrollo.dbo.COMPARTAMOS_CASTIGO AS c WITH (NOLOCK)
          UNION ALL
          SELECT DISTINCT 144, COALESCE(CONVERT(NVARCHAR(60), TRY_CONVERT(DECIMAL(38, 0), g.Operacion)), LTRIM(RTRIM(CONVERT(NVARCHAR(60), g.Operacion)))), g.SdoCap, g.Porcent_Camp
          FROM Desarrollo.dbo.COMPARTAMOS_GRUPAL_CASTIGO AS g WITH (NOLOCK)) AS o
    GROUP BY IdCartera, Operacion
    HAVING COUNT(*) > 1) AS r
    GROUP BY IdCartera;

    /* 3. Campaña real por cliente y rango */
    IF OBJECT_ID('tempdb..#cli') IS NOT NULL DROP TABLE #cli;
    SELECT x.IdCartera, x.DNI, x.Cuentas, x.CuentasSinDato, x.CampanaReal,
           CAST(CASE
               WHEN x.CampanaReal IS NULL THEN N'0. SIN INFORMACION'
               WHEN x.CampanaReal < 200   THEN N'1. [0 - 199.99]'
               WHEN x.CampanaReal < 500   THEN N'2. [200 - 499.99]'
               WHEN x.CampanaReal < 1000  THEN N'3. [500 - 999.99]'
               WHEN x.CampanaReal < 1500  THEN N'4. [1000 - 1499.99]'
               WHEN x.CampanaReal < 2500  THEN N'5. [1500 - 2499.99]'
               WHEN x.CampanaReal < 3500  THEN N'6. [2500 - 3499.99]'
               WHEN x.CampanaReal < 5000  THEN N'7. [3500 - 4999.99]'
               WHEN x.CampanaReal < 10000 THEN N'8. [5000 - 9999.99]'
               ELSE N'9. [10000 - +[' END AS NVARCHAR(40)) AS Rango
    INTO #cli
    FROM (SELECT IdCartera, DNI, COUNT(*) AS Cuentas,
                 SUM(CASE WHEN FuenteCampana <> 'PORCENT_CAMP' THEN 1 ELSE 0 END) AS CuentasSinDato,
                 SUM(Campana) AS CampanaReal
          FROM #cta
          GROUP BY IdCartera, DNI) AS x;

    /* 4. Vista previa */
    IF @DEVOLVER_RESUMEN = 1
    BEGIN
    ;WITH ult AS (SELECT IdCartera, MAX(FechaCorte) AS FechaCorte FROM score.TelefonoScore
                  WHERE IdCartera IN (124, 144) GROUP BY IdCartera),
          sc AS (SELECT DISTINCT t.IdCartera, LTRIM(RTRIM(CONVERT(VARCHAR(20), t.DNI))) COLLATE DATABASE_DEFAULT AS DNI
                 FROM score.TelefonoScore AS t INNER JOIN ult AS u ON u.IdCartera = t.IdCartera AND u.FechaCorte = t.FechaCorte)
    SELECT c.IdCartera, @Periodo AS Periodo,
           COUNT(*) AS Clientes, SUM(c.Cuentas) AS Cuentas,
           SUM(CASE WHEN c.Rango = N'0. SIN INFORMACION' THEN 1 ELSE 0 END) AS ClientesSinInformacion,
           SUM(CASE WHEN c.CuentasSinDato > 0 THEN 1 ELSE 0 END) AS ClientesConCuentaSinPorcentajeOCapital,
           SUM(CASE WHEN sc.DNI IS NOT NULL THEN 1 ELSE 0 END) AS ClientesEnScoreVigente,
           CAST(SUM(c.CampanaReal) AS DECIMAL(18, 2)) AS CampanaTotal
    FROM #cli AS c LEFT JOIN sc ON sc.IdCartera = c.IdCartera AND sc.DNI = c.DNI
    GROUP BY c.IdCartera ORDER BY c.IdCartera;

    SELECT IdCartera, Rango, COUNT(*) AS Clientes, CAST(SUM(CampanaReal) AS DECIMAL(18, 2)) AS CampanaReal
    FROM #cli GROUP BY IdCartera, Rango ORDER BY IdCartera, Rango;

    SELECT IdCartera, FuenteCampana, COUNT(*) AS Cuentas, CAST(SUM(Campana) AS DECIMAL(18, 2)) AS Campana
    FROM #cta GROUP BY IdCartera, FuenteCampana ORDER BY IdCartera, FuenteCampana;
    END;

    IF @APLICAR = 0 RETURN;

    /* 5. Validaciones antes de cargar */
    IF (ISNULL(@IdCartera, 124) = 124 AND NOT EXISTS (SELECT 1 FROM #cli WHERE IdCartera = 124))
       OR (ISNULL(@IdCartera, 144) = 144 AND NOT EXISTS (SELECT 1 FROM #cli WHERE IdCartera = 144))
        THROW 51201, 'La asignación de 124 o de 144 en Desarrollo está vacía: no se reemplaza el rango vigente.', 1;
    IF EXISTS (SELECT 1 FROM score.Campo WHERE Codigo = @Campo AND ISNULL(Fuente, '') NOT LIKE N'score.SegmentoCliente%')
        THROW 51202, 'RANGO_CAMPANA ya existe en el generador con otro origen.', 1;
    IF EXISTS (SELECT 1 FROM score.Campo WHERE Abreviatura = @Abrev AND Codigo <> @Campo)
        THROW 51203, 'La abreviatura RCAMP ya la usa otro campo: cambiarla en este script.', 1;
    IF EXISTS (SELECT 1 FROM score.CampoCartera WHERE Campo = @Campo AND IdCartera IN (124, 144)
                                                  AND Tabla <> N'score.SegmentoCliente')
        THROW 51204, 'RANGO_CAMPANA ya sale de otra fuente en la 124 o la 144.', 1;

    DECLARE @Ent124 INT = (SELECT IdEntidad FROM ControlCobranza.bl.EntidadCartera WHERE IdCartera = 124),
            @Ent144 INT = (SELECT IdEntidad FROM ControlCobranza.bl.EntidadCartera WHERE IdCartera = 144);
    IF @Ent124 IS NULL OR @Ent144 IS NULL
        THROW 51205, 'La 124 o la 144 no está en ControlCobranza.bl.EntidadCartera.', 1;

    BEGIN TRANSACTION;

    MERGE score.Campo AS t
    USING (SELECT @Campo AS Codigo) AS s ON t.Codigo = s.Codigo
    WHEN MATCHED THEN UPDATE SET Etiqueta = N'Rango de campaña', Abreviatura = @Abrev, Grupo = 'SEGMENTO_PROPIO',
         TipoFiltro = 'LISTA', Origen = 'DATO', ColumnaOrigen = NULL,
         OrdenValores = N'9. [10000 - +[|8. [5000 - 9999.99]|7. [3500 - 4999.99]|6. [2500 - 3499.99]|5. [1500 - 2499.99]|4. [1000 - 1499.99]|3. [500 - 999.99]|2. [200 - 499.99]|1. [0 - 199.99]|0. SIN INFORMACION',
         Descripcion = N'Campaña por cliente: suma de (1 - Porcent_Camp) × SdoCap de sus cuentas (sin porcentaje, el capital), asignación del mes.',
         Fuente = N'score.SegmentoCliente ← score.sp_SegmentoRangoCampanaCastigo (Desarrollo: asignación de Compartamos castigo)',
         Actualizacion = N'Cuando se ejecuta el procedimiento (al actualizar la asignación)', Activo = 1
    WHEN NOT MATCHED THEN INSERT (Codigo, Etiqueta, Abreviatura, Grupo, TipoFiltro, Origen, ColumnaOrigen, OrdenValores,
                                  Descripcion, Fuente, Actualizacion)
         VALUES (@Campo, N'Rango de campaña', @Abrev, 'SEGMENTO_PROPIO', 'LISTA', 'DATO', NULL,
                 N'9. [10000 - +[|8. [5000 - 9999.99]|7. [3500 - 4999.99]|6. [2500 - 3499.99]|5. [1500 - 2499.99]|4. [1000 - 1499.99]|3. [500 - 999.99]|2. [200 - 499.99]|1. [0 - 199.99]|0. SIN INFORMACION',
                 N'Campaña por cliente: suma de (1 - Porcent_Camp) × SdoCap de sus cuentas (sin porcentaje, el capital), asignación del mes.',
                 N'score.SegmentoCliente ← score.sp_SegmentoRangoCampanaCastigo (Desarrollo: asignación de Compartamos castigo)',
                 N'Cuando se ejecuta el procedimiento (al actualizar la asignación)');

    MERGE score.CampoCartera AS t
    USING (VALUES (124), (144)) AS s (IdCartera) ON t.Campo = @Campo AND t.IdCartera = s.IdCartera
    WHEN MATCHED THEN UPDATE SET Nivel = 'CLIENTE', Tabla = N'score.SegmentoCliente',
         Columna = N'Rango campaña · (1 - Porcent_Camp) × SdoCap'
    WHEN NOT MATCHED THEN INSERT (Campo, IdCartera, Nivel, Tabla, Columna)
         VALUES (@Campo, s.IdCartera, 'CLIENTE', N'score.SegmentoCliente', N'Rango campaña · (1 - Porcent_Camp) × SdoCap');

    DECLARE @Cart INT, @Ent INT, @IdCarga INT, @Filas INT, @Clientes INT;
    DECLARE cur CURSOR LOCAL FAST_FORWARD FOR
        SELECT v.c FROM (VALUES (124), (144)) AS v (c) WHERE @IdCartera IS NULL OR v.c = @IdCartera;
    OPEN cur;
    FETCH NEXT FROM cur INTO @Cart;
    WHILE @@FETCH_STATUS = 0
    BEGIN
        SET @Ent = CASE @Cart WHEN 124 THEN @Ent124 ELSE @Ent144 END;
        SELECT @Filas = COUNT(*) FROM #cta WHERE IdCartera = @Cart;
        SELECT @Clientes = COUNT(*) FROM #cli WHERE IdCartera = @Cart;

        UPDATE score.SegmentoCarga SET Estado = 'REEMPLAZADA'
        WHERE IdEntidad = @Ent AND IdCartera = @Cart AND Segmento = @Segmento AND Estado = 'VIGENTE';

        INSERT INTO score.SegmentoCarga (IdEntidad, IdCartera, Fuente, Segmento, Periodo, Archivo, ColumnaClave, TipoClave,
                                         FilasArchivo, ClientesCargados, CodigosSinCruce, Estado, Usuario)
        VALUES (@Ent, @Cart, 'BIZNESCOB', @Segmento, @Periodo,
                CASE @Cart WHEN 124 THEN N'SP · Desarrollo.dbo.COMPARTAMOS_CASTIGO'
                           ELSE N'SP · Desarrollo.dbo.COMPARTAMOS_GRUPAL_CASTIGO' END,
                N'NumDoc', 'DNI', @Filas, @Clientes, 0, 'VIGENTE', @USUARIO);
        SET @IdCarga = SCOPE_IDENTITY();

        INSERT INTO score.SegmentoCliente (IdCarga, Campo, CodigoBanco, DNI, Valor)
        SELECT @IdCarga, @Campo, NULL, DNI, Rango FROM #cli WHERE IdCartera = @Cart;

        -- Corre en cada actualización: de las cargas reemplazadas se guarda la cabecera (historial), no el detalle
        DELETE s FROM score.SegmentoCliente AS s
        INNER JOIN score.SegmentoCarga AS k ON k.IdCarga = s.IdCarga
        WHERE k.IdEntidad = @Ent AND k.IdCartera = @Cart AND k.Segmento = @Segmento AND k.Estado = 'REEMPLAZADA';

        FETCH NEXT FROM cur INTO @Cart;
    END
    CLOSE cur; DEALLOCATE cur;

    COMMIT;

    IF @DEVOLVER_RESUMEN = 1
    SELECT k.IdCarga, k.IdCartera, k.Segmento, k.Periodo, k.ClientesCargados, k.Estado, k.FechaCarga
    FROM score.SegmentoCarga AS k
    WHERE k.Segmento = @Segmento AND k.IdCartera IN (124, 144) AND k.Estado = 'VIGENTE'
    ORDER BY k.IdCartera;
END
GO

-- Vista previa al instalar (no carga nada)
EXEC score.sp_SegmentoRangoCampanaCastigo @APLICAR = 0;
GO

/* -------------------------------------------------------------------------------------
   Automático: score.sp_DespuesDeArmar (versión de la fase 23 + rango de campaña).
   Lo llaman el botón "Actualizar" del generador (@IdCartera = cartera) y el job diario (@IdCartera = NULL).
   El rango va en TRY/CATCH: si falla (p. ej. asignación vacía en Desarrollo), el resto sigue y el
   rango vigente se queda como estaba.
   ------------------------------------------------------------------------------------- */
CREATE OR ALTER PROCEDURE score.sp_DespuesDeArmar
    @IdCartera INT = NULL      -- NULL = todas (job diario): además recarga score.DatoComplementario
AS
BEGIN
    SET NOCOUNT ON;
    IF @IdCartera IS NULL
    BEGIN
        EXEC score.sp_CargarDatoComplementario @Simular = 0;
        EXEC score.sp_VaciarDatosMesAnterior @IdCartera = NULL, @Simular = 0;
        DECLARE @id INT;
        DECLARE c CURSOR LOCAL FAST_FORWARD FOR SELECT IdCartera FROM score.BaseTrabajoEstado ORDER BY IdCartera;
        OPEN c; FETCH NEXT FROM c INTO @id;
        WHILE @@FETCH_STATUS = 0
        BEGIN
            EXEC score.sp_AgregarDatoComplementario @IdCartera = @id;
            FETCH NEXT FROM c INTO @id;
        END;
        CLOSE c; DEALLOCATE c;
    END
    ELSE
    BEGIN
        EXEC score.sp_VaciarDatosMesAnterior @IdCartera = @IdCartera, @Simular = 0;
        EXEC score.sp_AgregarDatoComplementario @IdCartera = @IdCartera;
    END;

    -- Rango de campaña de Compartamos castigo (10/12/2026)
    IF (@IdCartera IS NULL OR @IdCartera IN (124, 144))
       AND OBJECT_ID(N'score.sp_SegmentoRangoCampanaCastigo', N'P') IS NOT NULL
    BEGIN
        BEGIN TRY
            EXEC score.sp_SegmentoRangoCampanaCastigo @APLICAR = 1, @USUARIO = N'ACTUALIZACION',
                 @IdCartera = @IdCartera, @DEVOLVER_RESUMEN = 0;
        END TRY
        BEGIN CATCH
            IF XACT_STATE() <> 0 ROLLBACK;
            PRINT CONCAT('Rango de campaña no actualizado: ', ERROR_MESSAGE());
        END CATCH;
    END;
END;
GO
