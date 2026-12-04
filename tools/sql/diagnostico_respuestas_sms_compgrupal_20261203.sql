/*
  Diagnóstico de la campaña COMPGRUPAL recibida el 02/12/2026.
  Solo lectura. Devuelve conteos y estados, sin DNI, teléfonos ni textos SMS.
  Ejecutar en el SQL Server de CobAuto y compartir los resultados de cada bloque.

  El Excel de Mowa entregado por el supervisor contiene 43 respuestas de esta
  campaña (26 "No Atendido", 17 "Atendido por automatización"). Esos estados
  Mowa no equivalen al estado de atención calculado por el CRM con SISCOB.
*/
USE CobAuto;
GO

DECLARE @Cuenta varchar(30) = 'COMPGRUPAL';
DECLARE @CampaignId bigint = 1112079;
DECLARE @Dia date = '20261202';

-- 1. Últimas cargas: ¿terminaron y tuvieron avisos?
SELECT TOP (12) IdSincronizacion, Tipo, Inicio, Fin, Resultado,
       CampanasNuevas, CampanasRevisadas, RespuestasNuevas,
       OrigenesCompletados, Avisos, Detalle
FROM dbo.CRM_SMS_SINCRONIZACION
ORDER BY IdSincronizacion DESC;

-- 2. ¿Se descubrió y revisó la campaña? TotalRespuestas es lo informado por Mowa
--    en la última revisión, no el número de pendientes del CRM.
SELECT Cuenta, CampaignId, FechaCreacion, FechaEnvio, FechaDescubierta,
       UltimaRevision, ProximaRevision, TotalRespuestas
FROM dbo.CRM_SMS_CAMPANA
WHERE Cuenta = @Cuenta AND CampaignId = @CampaignId;

-- 3. ¿Cuántas respuestas de esa campaña y día quedaron en CobAuto?
SELECT COUNT_BIG(*) AS RespuestasGuardadasDia,
       COUNT(DISTINCT RespuestaId) AS IdsRespuestaDistintos,
       COUNT(DISTINCT NULLIF(LTRIM(RTRIM(Dni)), '')) AS DniDistintosConOrigen,
       SUM(CASE WHEN Dni IS NULL OR LTRIM(RTRIM(Dni)) = '' THEN 1 ELSE 0 END) AS SinDni,
       SUM(CASE WHEN RecepcionConHora = 0 THEN 1 ELSE 0 END) AS SinHoraRecepcion,
       MIN(FechaRecepcion) AS PrimeraRecepcion,
       MAX(FechaRecepcion) AS UltimaRecepcion
FROM dbo.CRM_SMS_RESPUESTA
WHERE Cuenta = @Cuenta AND CampaignId = @CampaignId
  AND FechaRecepcion >= @Dia AND FechaRecepcion < DATEADD(DAY, 1, @Dia);

-- 4. Vínculo del SMS de origen: sin ese DNI/cartera no se puede clasificar
--    como cliente pendiente en la tarjeta.
SELECT OrigenEstado, CarteraMowa,
       COUNT_BIG(*) AS Respuestas,
       COUNT(DISTINCT NULLIF(LTRIM(RTRIM(Dni)), '')) AS DniDistintos,
       SUM(CASE WHEN Dni IS NULL OR LTRIM(RTRIM(Dni)) = '' THEN 1 ELSE 0 END) AS SinDni
FROM dbo.CRM_SMS_RESPUESTA
WHERE Cuenta = @Cuenta AND CampaignId = @CampaignId
  AND FechaRecepcion >= @Dia AND FechaRecepcion < DATEADD(DAY, 1, @Dia)
GROUP BY OrigenEstado, CarteraMowa
ORDER BY OrigenEstado, CarteraMowa;

-- 5. Cruce agregado con la cartera 133. Esto prueba existencia de cliente activo,
--    pero NO reproduce la regla de gestión posterior ni el contador final del CRM.
;WITH R AS (
    SELECT Dni
    FROM dbo.CRM_SMS_RESPUESTA
    WHERE Cuenta = @Cuenta AND CampaignId = @CampaignId
      AND FechaRecepcion >= @Dia AND FechaRecepcion < DATEADD(DAY, 1, @Dia)
), M AS (
    SELECT R.Dni,
           CASE WHEN EXISTS (
               SELECT 1 FROM SISCOB.dbo.CLIENTE C
               WHERE C.Dni = R.Dni AND C.IdCartera = 133 AND C.Estado IN ('A', 'N')
           ) THEN 1 ELSE 0 END AS TieneClienteActivo133
    FROM R
)
SELECT COUNT_BIG(*) AS RespuestasGuardadasDia,
       SUM(TieneClienteActivo133) AS RespuestasConClienteActivo133,
       SUM(CASE WHEN TieneClienteActivo133 = 0 THEN 1 ELSE 0 END) AS RespuestasSinClienteActivo133,
       COUNT(DISTINCT CASE WHEN TieneClienteActivo133 = 1 THEN Dni END) AS DniConClienteActivo133
FROM M;

-- 6. Clasificación agregada por primera gestión posterior del mismo cliente,
--    cartera 133 y teléfono. Sin datos personales en la salida.
;WITH R AS (
    SELECT R.Dni, R.FechaRecepcion, R.RecepcionConHora,
           CASE WHEN LEN(LTRIM(RTRIM(R.Msisdn))) = 12
                     AND LEFT(LTRIM(RTRIM(R.Msisdn)), 3) = '+51'
                THEN RIGHT(LTRIM(RTRIM(R.Msisdn)), 9)
                WHEN LEN(LTRIM(RTRIM(R.Msisdn))) = 11
                     AND LEFT(LTRIM(RTRIM(R.Msisdn)), 2) = '51'
                THEN RIGHT(LTRIM(RTRIM(R.Msisdn)), 9)
                ELSE LTRIM(RTRIM(R.Msisdn)) END AS Telefono
    FROM dbo.CRM_SMS_RESPUESTA R
    WHERE R.Cuenta = @Cuenta AND R.CampaignId = @CampaignId
      AND R.FechaRecepcion >= @Dia AND R.FechaRecepcion < DATEADD(DAY, 1, @Dia)
), V AS (
    SELECT R.*, C.IdCliente, C.Activos,
           CASE WHEN LEN(R.Telefono) = 9 AND R.Telefono LIKE '9%'
                     AND R.Telefono NOT LIKE '%[^0-9]%'
                THEN TRY_CONVERT(bigint, R.Telefono) END AS TelefonoNumerico
    FROM R
    OUTER APPLY (
        SELECT MIN(CL.IdCliente) AS IdCliente, COUNT_BIG(*) AS Activos
        FROM SISCOB.dbo.CLIENTE CL
        WHERE CL.Dni = R.Dni AND CL.IdCartera = 133
          AND UPPER(LTRIM(RTRIM(ISNULL(CL.Estado, '')))) IN ('A', 'N')
    ) C
), X AS (
    SELECT V.*,
           G.IdGestion, UPPER(LTRIM(RTRIM(G.TipoContacto))) AS TipoContacto,
           U.IdGestion AS GestionSinHora
    FROM V
    OUTER APPLY (
        SELECT TOP (1) G.IdGestion, I.TipoContacto
        FROM SISCOB.dbo.GESTION G
        LEFT JOIN SISCOB.dbo.Indicador I ON I.IdIndicador = G.IdIndicador
        WHERE V.Activos = 1 AND G.IdCliente = V.IdCliente AND G.IdCartera = 133
          AND G.telefono = V.TelefonoNumerico
          AND G.Fecha >= CONVERT(date, V.FechaRecepcion)
          AND (CONVERT(date, G.Fecha) > CONVERT(date, V.FechaRecepcion)
               OR TRY_CONVERT(time, G.Hora) > CONVERT(time, V.FechaRecepcion))
        ORDER BY G.Fecha, TRY_CONVERT(time, G.Hora), G.IdGestion
    ) G
    OUTER APPLY (
        SELECT TOP (1) G.IdGestion
        FROM SISCOB.dbo.GESTION G
        WHERE V.Activos = 1 AND G.IdCliente = V.IdCliente AND G.IdCartera = 133
          AND G.telefono = V.TelefonoNumerico
          AND CONVERT(date, G.Fecha) = CONVERT(date, V.FechaRecepcion)
          AND TRY_CONVERT(time, G.Hora) IS NULL
        ORDER BY G.IdGestion
    ) U
)
SELECT CASE WHEN Activos <> 1 THEN 'SIN_CLIENTE_ACTIVO_UNICO'
            WHEN RecepcionConHora = 0 OR TelefonoNumerico IS NULL OR GestionSinHora IS NOT NULL
                THEN 'SIN_VERIFICAR'
            WHEN IdGestion IS NULL THEN 'PENDIENTE'
            ELSE 'ATENDIDA' END AS EstadoCruce,
       CASE WHEN IdGestion IS NOT NULL AND GestionSinHora IS NULL
                 AND TipoContacto IN ('CEF', 'CNE', 'NOC') THEN TipoContacto
            WHEN IdGestion IS NOT NULL AND GestionSinHora IS NULL THEN 'SIN_CLASIFICAR'
            ELSE NULL END AS PrimeraGestion,
       COUNT_BIG(*) AS Respuestas
FROM X
GROUP BY CASE WHEN Activos <> 1 THEN 'SIN_CLIENTE_ACTIVO_UNICO'
              WHEN RecepcionConHora = 0 OR TelefonoNumerico IS NULL OR GestionSinHora IS NOT NULL
                  THEN 'SIN_VERIFICAR'
              WHEN IdGestion IS NULL THEN 'PENDIENTE'
              ELSE 'ATENDIDA' END,
         CASE WHEN IdGestion IS NOT NULL AND GestionSinHora IS NULL
                   AND TipoContacto IN ('CEF', 'CNE', 'NOC') THEN TipoContacto
              WHEN IdGestion IS NOT NULL AND GestionSinHora IS NULL THEN 'SIN_CLASIFICAR'
              ELSE NULL END
ORDER BY EstadoCruce, PrimeraGestion;
GO
