/* =====================================================================================
   score_telefonico_fase21_resultados_bases.sql  ·  Resultados guardados por base (Hardy, 27/11/2026)

   Para qué: la tabla "Bases generadas" (30 días) del generador muestra el resultado de cada base
   (cobertura, CEF sobre la base, PDP). Calcularlo en cada clic es caro, así que el CRM lo calcula una
   sola vez y lo guarda aquí cuando la base ya no puede cambiar:
     - su ventana cerró (fin del día; si se generó desde las 18:00, fin del día siguiente), y
     - pasó un día más, porque la máquina del día llega a la copia local recién al día siguiente.
   Las bases de predictivo o IVR sin ninguna llamada de máquina en su ventana esperan hasta 3 días;
   después se guardan igual y la pantalla las marca "sin máquina".

   Misma regla que la tarjeta "Rendimiento de las bases" (generador_rendimiento_service.sql_rendimiento_bases):
   cada llamada va a la base de llamada más reciente que tenga ese teléfono con la ventana abierta; las bases SMS
   no se llevan llamadas (Exclusiva = 0, regla del 26/11).

   Solo crea la tabla. No modifica nada existente. Se puede correr más de una vez.
   ===================================================================================== */
USE CobAuto;
GO
SET NOCOUNT ON;
GO

IF OBJECT_ID('score.BaseRendimiento', 'U') IS NULL
BEGIN
    CREATE TABLE score.BaseRendimiento (
        IdBase            INT            NOT NULL CONSTRAINT PK_score_BaseRendimiento PRIMARY KEY
                                         CONSTRAINT FK_score_BaseRendimiento_Base REFERENCES score.Base (IdBase),
        Telefonos         INT            NOT NULL,
        Clientes          INT            NOT NULL,
        TelMarcados       INT            NOT NULL,   -- teléfonos de la base con al menos una llamada atribuida
        CliMarcados       INT            NOT NULL,
        Intentos          INT            NOT NULL,
        IntentosHumano    INT            NOT NULL,
        IntentosMaquina   INT            NOT NULL,
        TelCef            INT            NOT NULL,
        CliCef            INT            NOT NULL,   -- clientes con CEF (CEF sobre la base = CliCef / Clientes)
        Pdp               INT            NOT NULL,   -- PDP con monto > 0 en gestiones CEF atribuidas
        CliPdp            INT            NOT NULL,
        MontoPdp          DECIMAL(18, 2) NOT NULL,
        MaquinaEnVentana  INT            NOT NULL,   -- llamadas de máquina de la cartera en la ventana (0 = no llegó la copia)
        Exclusiva         BIT            NOT NULL,   -- 0 = SMS: muestra lo que pasó después del envío, no suma en totales
        VentanaFin        DATETIME2(0)   NOT NULL,
        Regla             VARCHAR(20)    NOT NULL,   -- versión de la regla de atribución con que se calculó
        FechaCalculo      DATETIME2(0)   NOT NULL CONSTRAINT DF_score_BaseRendimiento_Fecha DEFAULT (SYSDATETIME())
    );
    PRINT 'Creada score.BaseRendimiento.';
END
ELSE IF COL_LENGTH('score.BaseRendimiento', 'Regla') IS NULL OR COL_LENGTH('score.BaseRendimiento', 'CliCef') IS NULL
    THROW 52101, 'score.BaseRendimiento ya existe con otra estructura: revisar antes de seguir (no se modificó).', 1;
ELSE
    PRINT 'score.BaseRendimiento ya existía con la estructura esperada.';
GO

-- Control
SELECT COUNT(*) AS BasesConResultado, MIN(FechaCalculo) AS PrimerCalculo, MAX(FechaCalculo) AS UltimoCalculo
FROM score.BaseRendimiento;
GO
