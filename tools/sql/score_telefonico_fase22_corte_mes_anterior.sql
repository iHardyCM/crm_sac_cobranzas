/* =====================================================================================
   score_telefonico_fase22_corte_mes_anterior.sql · 04/12/2026
   Datos "del mes" que vienen de un corte de Analytics de un mes anterior.

   Problema (04/12): llegó la asignación de diciembre de 112, 117, 124, 132 y 144, pero Analytics no genera
   corte nuevo hasta tener la asignación cargada. El generador sigue con el corte del 30/11 y muestra datos de
   NOVIEMBRE como si fueran del mes: contacto directo del mes, gestiones del mes, PDP del mes, mejor contacto,
   pagos del mes. Una estrategia "CEF del mes" usaría los CEF de noviembre.

   Regla (aprobada por Hardy el 04/12): si el corte de Analytics de un cliente es de un mes anterior al mes en
   curso, los campos marcados como "del mes" en el catálogo (score.Campo.DelMes = 1) quedan vacíos ("sin dato").
   Capital, cuentas, segmentos y ubicación del corte se mantienen (la pantalla ya muestra la fecha del corte).

   Qué crea:
     - columna score.Campo.DelMes (catálogo: qué campos se reinician cada mes) y su marca en 13 campos;
     - score.sp_VaciarDatosMesAnterior @IdCartera, @Simular: aplica la regla. La llama el CRM después de cada
       "Actualizar" del generador; agregar también como paso del job diario (ver bloque 4).
   Se puede correr más de una vez.
   ===================================================================================== */
USE CobAuto;
GO

/* ---------- Bloque 0 · qué cambiaría hoy (solo lectura) ---------- */
DECLARE @Inicio0 DATE = DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1);
SELECT c.IdCartera, MIN(c.FechaCorteFuente) AS Corte, COUNT(*) AS ClientesCorteMesAnterior,
       SUM(CASE WHEN c.GestionesHumanasMes IS NOT NULL OR c.GestionesMaquinaMes IS NOT NULL
                  OR c.ContactoDirectoMes IS NOT NULL OR c.PdpGeneradasMes IS NOT NULL THEN 1 ELSE 0 END) AS ClientesConDatosDelMes
FROM score.BaseTrabajoCliente AS c
WHERE c.FechaCorteFuente < @Inicio0
GROUP BY c.IdCartera
ORDER BY c.IdCartera;
GO

/* ---------- Bloque 1 · catálogo: qué campos son "del mes" ---------- */
IF COL_LENGTH('score.Campo', 'DelMes') IS NULL
    ALTER TABLE score.Campo ADD DelMes BIT NOT NULL CONSTRAINT DF_score_Campo_DelMes DEFAULT (0);
GO
UPDATE score.Campo SET DelMes = 1
WHERE Codigo IN (N'GESTIONES_HUMANAS_MES', N'GESTIONES_MAQUINA_MES', N'CONTACTO_DIRECTO_MES', N'PDP_GENERADAS_MES',
                 N'MEJOR_CONTACTO', N'MEJOR_INDICADOR', N'MEJOR_GESTION', N'PDP_EXIGIBLES',
                 N'PAGO_ACUMULADO', N'PAGO_OFICIAL_ACUMULADO', N'PAGO_REGISTRADO_SISCOB', N'MONTO_PAGADO_MES',
                 N'NUEVO_MES')
  AND DelMes = 0;
GO
SELECT Codigo, Etiqueta, Origen, DelMes FROM score.Campo WHERE DelMes = 1 ORDER BY Origen, Codigo;
GO

/* ---------- Bloque 2 · procedimiento ---------- */
CREATE OR ALTER PROCEDURE score.sp_VaciarDatosMesAnterior
    @IdCartera INT = NULL,     -- NULL = todas
    @Simular   BIT = 0
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @Inicio DATE = DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1);

    IF @Simular = 1
    BEGIN
        SELECT 'SIMULACION' AS Modo, @Inicio AS InicioMes,
               (SELECT COUNT(*) FROM score.BaseTrabajoCliente AS c
                WHERE c.FechaCorteFuente < @Inicio AND (@IdCartera IS NULL OR c.IdCartera = @IdCartera)
                  AND (c.GestionesHumanasMes IS NOT NULL OR c.GestionesMaquinaMes IS NOT NULL
                       OR c.ContactoDirectoMes IS NOT NULL OR c.PdpGeneradasMes IS NOT NULL)) AS ClientesAVaciar,
               (SELECT COUNT(*) FROM score.BaseTrabajoDato AS d
                JOIN score.Campo AS k ON k.Codigo = d.Campo AND k.DelMes = 1
                WHERE d.FechaFuente < @Inicio AND (@IdCartera IS NULL OR d.IdCartera = @IdCartera)) AS DatosDelMesAQuitar;
        RETURN;
    END;

    DECLARE @Clientes INT, @Datos INT;
    BEGIN TRAN;
        UPDATE score.BaseTrabajoCliente
           SET GestionesHumanasMes = NULL, GestionesMaquinaMes = NULL,
               ContactoDirectoMes = NULL, PdpGeneradasMes = NULL
         WHERE FechaCorteFuente < @Inicio
           AND (@IdCartera IS NULL OR IdCartera = @IdCartera)
           AND (GestionesHumanasMes IS NOT NULL OR GestionesMaquinaMes IS NOT NULL
                OR ContactoDirectoMes IS NOT NULL OR PdpGeneradasMes IS NOT NULL);
        SET @Clientes = @@ROWCOUNT;

        DELETE d
        FROM score.BaseTrabajoDato AS d
        JOIN score.Campo AS k ON k.Codigo = d.Campo AND k.DelMes = 1
        WHERE d.FechaFuente < @Inicio
          AND (@IdCartera IS NULL OR d.IdCartera = @IdCartera);
        SET @Datos = @@ROWCOUNT;
    COMMIT;

    SELECT 'APLICADO' AS Modo, @Inicio AS InicioMes, @Clientes AS ClientesVaciados, @Datos AS DatosDelMesQuitados;
END;
GO

/* ---------- Bloque 3 · aplicar hoy a todas las carteras ---------- */
EXEC score.sp_VaciarDatosMesAnterior @Simular = 1;   -- revisar
EXEC score.sp_VaciarDatosMesAnterior @Simular = 0;   -- aplicar
GO

/* ---------- Bloque 4 · job diario (hacer a mano en SQL Server Agent) ----------
   En el job que ejecuta score.sp_ActualizarTodas, agregar un paso DESPUÉS de ese:
       EXEC CobAuto.score.sp_VaciarDatosMesAnterior;
   El botón "Actualizar" del generador ya lo llama desde el CRM (generador_bases_service._actualizar_una).
   --------------------------------------------------------------------------------------------------- */

/* ---------- Bloque 5 · verificación (solo lectura): repetir el bloque 0 ---------- */
DECLARE @Inicio5 DATE = DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1);
SELECT c.IdCartera, MIN(c.FechaCorteFuente) AS Corte, COUNT(*) AS ClientesCorteMesAnterior,
       SUM(CASE WHEN c.GestionesHumanasMes IS NOT NULL OR c.GestionesMaquinaMes IS NOT NULL
                  OR c.ContactoDirectoMes IS NOT NULL OR c.PdpGeneradasMes IS NOT NULL THEN 1 ELSE 0 END) AS ClientesConDatosDelMes
FROM score.BaseTrabajoCliente AS c
WHERE c.FechaCorteFuente < @Inicio5
GROUP BY c.IdCartera
ORDER BY c.IdCartera;
GO
