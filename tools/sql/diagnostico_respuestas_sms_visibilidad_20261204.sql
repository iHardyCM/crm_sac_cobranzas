/* =====================================================================================
   diagnostico_respuestas_sms_visibilidad_20261204.sql · SOLO LECTURA
   ¿Por qué hay respuestas en Mowa que no aparecen en Respuestas SMS? ¿Cuántas atendidas quedaron en NOC?

   Recorre la cadena completa, por cuenta Mowa, para las respuestas recibidas desde @Desde:
     1. ¿La carga corre? (corridas por día, huecos, errores)
     2. ¿Se descubrieron las campañas? (por día de creación; compáralo con el panel de Mowa)
     3. ¿Mowa dice más respuestas de las que guardamos? (TotalRespuestas vs filas guardadas)
     4. Embudo de visibilidad: de cada respuesta guardada, en qué paso queda fuera de la vista
        (misma regla que respuestas_mowa_service._enriquecer_clientes + clasificar_respuestas)
     5. Valores de CarteraMowa por cuenta (si no coinciden con IdCartera de SISCOB, la respuesta se oculta)
     6. Resultado después de la respuesta, en el mismo DNI + teléfono:
        primera gestión y MEJOR gestión (CEF > CNE > NOC), con dos criterios de cruce:
          a) IdCliente + IdCartera + teléfono (lo que hace hoy el código local de Codex)
          b) DNI + teléfono en cualquier cartera de la cuenta (lo que pide Hardy)
   Devuelve solo conteos: sin DNI, teléfonos ni textos.
   ===================================================================================== */
USE CobAuto;
GO

DECLARE @Desde date = DATEADD(DAY, -14, CAST(GETDATE() AS date));

/* ---------- 1. ¿La carga corre? ---------- */
SELECT CAST(Inicio AS date) AS Dia,
       COUNT(*) AS Corridas,
       SUM(CASE WHEN Resultado = 'ERROR' THEN 1 ELSE 0 END) AS ConError,
       SUM(CASE WHEN Fin IS NULL THEN 1 ELSE 0 END) AS SinTerminar,
       MIN(CONVERT(time(0), Inicio)) AS Primera, MAX(CONVERT(time(0), Inicio)) AS Ultima,
       SUM(CampanasNuevas) AS CampanasNuevas, SUM(RespuestasNuevas) AS RespuestasNuevas
FROM dbo.CRM_SMS_SINCRONIZACION
WHERE Inicio >= @Desde
GROUP BY CAST(Inicio AS date)
ORDER BY Dia DESC;

-- Huecos de más de 30 minutos entre corridas (07:00-22:00). Un día sin corridas = campañas de ese día
-- nunca descubiertas: la carga programada solo busca hoy (y ayer antes de las 09:00).
;WITH c AS (
    SELECT Inicio, LAG(Inicio) OVER (ORDER BY Inicio) AS Anterior
    FROM dbo.CRM_SMS_SINCRONIZACION WHERE Inicio >= @Desde
)
SELECT TOP (30) Anterior, Inicio, DATEDIFF(MINUTE, Anterior, Inicio) AS MinutosSinCarga
FROM c
WHERE DATEDIFF(MINUTE, Anterior, Inicio) > 30
  AND CONVERT(time, Inicio) BETWEEN '07:00' AND '22:15'
ORDER BY MinutosSinCarga DESC;

/* ---------- 2. Campañas descubiertas por cuenta y día de creación ---------- */
SELECT Cuenta, CAST(FechaCreacion AS date) AS DiaCreacion, COUNT(*) AS Campanas,
       SUM(TotalRespuestas) AS RespuestasSegunMowa,
       SUM(CASE WHEN DATEDIFF(DAY, FechaCreacion, FechaDescubierta) >= 1 THEN 1 ELSE 0 END) AS DescubiertasTarde
FROM dbo.CRM_SMS_CAMPANA
WHERE FechaCreacion >= @Desde
GROUP BY Cuenta, CAST(FechaCreacion AS date)
ORDER BY Cuenta, DiaCreacion DESC;

/* ---------- 3. Mowa dice más respuestas de las que guardamos ---------- */
;WITH g AS (
    SELECT Cuenta, CampaignId, COUNT(*) AS Guardadas
    FROM dbo.CRM_SMS_RESPUESTA GROUP BY Cuenta, CampaignId
)
SELECT c.Cuenta,
       COUNT(*) AS CampanasConFaltantes,
       SUM(c.TotalRespuestas - ISNULL(g.Guardadas, 0)) AS RespuestasFaltantes,
       SUM(CASE WHEN c.ProximaRevision IS NULL THEN 1 ELSE 0 END) AS YaNoSeRevisan,
       SUM(CASE WHEN c.ProximaRevision < DATEADD(MINUTE, -30, SYSDATETIME()) THEN 1 ELSE 0 END) AS RevisionAtrasada
FROM dbo.CRM_SMS_CAMPANA AS c
LEFT JOIN g ON g.Cuenta = c.Cuenta AND g.CampaignId = c.CampaignId
WHERE c.FechaCreacion >= @Desde
  AND c.TotalRespuestas > ISNULL(g.Guardadas, 0)
GROUP BY c.Cuenta
ORDER BY RespuestasFaltantes DESC;
-- Nota: TotalRespuestas es lo que Mowa informó en la última revisión. Si la campaña
-- es anterior al 01/11, la diferencia puede ser el corte de respuestas, no un error.

/* ---------- 4. Embudo de visibilidad ---------- */
IF OBJECT_ID('tempdb..#r') IS NOT NULL DROP TABLE #r;
SELECT r.Cuenta, r.CampaignId, r.RespuestaId, r.FechaRecepcion, r.RecepcionConHora, r.OrigenEstado,
       NULLIF(LTRIM(RTRIM(r.Dni)), '') AS Dni, ISNULL(r.CarteraMowa, 0) AS CarteraMowa,
       CASE WHEN LTRIM(RTRIM(r.Msisdn)) LIKE '+519________' THEN TRY_CONVERT(bigint, RIGHT(LTRIM(RTRIM(r.Msisdn)), 9))
            WHEN LTRIM(RTRIM(r.Msisdn)) LIKE '519________' THEN TRY_CONVERT(bigint, RIGHT(LTRIM(RTRIM(r.Msisdn)), 9))
            WHEN LTRIM(RTRIM(r.Msisdn)) LIKE '9________' THEN TRY_CONVERT(bigint, LTRIM(RTRIM(r.Msisdn)))
       END AS Telefono
INTO #r
FROM dbo.CRM_SMS_RESPUESTA AS r
WHERE r.FechaRecepcion >= @Desde;

IF OBJECT_ID('tempdb..#v') IS NOT NULL DROP TABLE #v;
SELECT r.*, o.Opciones, o.Activas, o.CarterasOpciones, o.IdClienteActivo, o.IdCarteraActiva, e.DniEnOtraCartera,
       CASE
           WHEN r.Cuenta = 'MIBANCO_VIG'                     THEN '0. Cuenta oculta en la vista (MIBANCO_VIG)'
           WHEN r.OrigenEstado = 'PENDIENTE'                 THEN '1. Origen del SMS aún sin cargar'
           WHEN r.OrigenEstado = 'NO_ENCONTRADO'             THEN '2. Mowa no devolvió el SMS de origen'
           WHEN r.Dni IS NULL                                THEN '3. El SMS de origen no trae DNI'
           WHEN r.CarteraMowa <> 0 AND NOT EXISTS (SELECT 1 FROM dbo.CRM_SMS_CUENTA_CARTERA cc
                                                   WHERE cc.Cuenta = r.Cuenta AND cc.IdCartera = r.CarteraMowa)
                                                             THEN '4. CarteraMowa no es una cartera de la cuenta'
           WHEN o.Opciones = 0 AND e.DniEnOtraCartera = 1    THEN '5. DNI existe en SISCOB, pero en otra cartera'
           WHEN o.Opciones = 0                               THEN '6. DNI no existe en SISCOB'
           WHEN o.Activas = 0                                THEN '7. Cliente inactivo (se oculta y se cuenta)'
           WHEN o.Opciones = 1 OR (o.Activas = 1 AND o.CarterasOpciones = 1)
                                                             THEN '9. VISIBLE en la vista'
           ELSE                                                   '8. Varios clientes: requiere revisión (se oculta)'
       END AS Etapa
INTO #v
FROM #r AS r
OUTER APPLY (
    SELECT COUNT(*) AS Opciones,
           SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(cl.Estado, '')))) IN ('A', 'N') THEN 1 ELSE 0 END) AS Activas,
           COUNT(DISTINCT cl.IdCartera) AS CarterasOpciones,
           MAX(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(cl.Estado, '')))) IN ('A', 'N') THEN cl.IdCliente END) AS IdClienteActivo,
           MAX(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(cl.Estado, '')))) IN ('A', 'N') THEN cl.IdCartera END) AS IdCarteraActiva
    FROM SISCOB.dbo.CLIENTE AS cl WITH (NOLOCK)
    JOIN dbo.CRM_SMS_CUENTA_CARTERA AS cc ON cc.Cuenta = r.Cuenta AND cc.IdCartera = cl.IdCartera
    WHERE cl.Dni = r.Dni AND (r.CarteraMowa = 0 OR cl.IdCartera = r.CarteraMowa)
) AS o
OUTER APPLY (
    SELECT CASE WHEN EXISTS (SELECT 1 FROM SISCOB.dbo.CLIENTE x WITH (NOLOCK) WHERE x.Dni = r.Dni)
                THEN 1 ELSE 0 END AS DniEnOtraCartera
) AS e;

SELECT Cuenta, Etapa, COUNT(*) AS Respuestas, COUNT(DISTINCT Dni) AS Dni
FROM #v
GROUP BY Cuenta, Etapa
ORDER BY Cuenta, Etapa;

-- Total por etapa (todas las cuentas)
SELECT Etapa, COUNT(*) AS Respuestas, COUNT(DISTINCT Dni) AS Dni
FROM #v GROUP BY Etapa ORDER BY Etapa;

/* ---------- 5. CarteraMowa que trae el SMS, por cuenta ---------- */
SELECT r.Cuenta, r.CarteraMowa, COUNT(*) AS Respuestas,
       CASE WHEN r.CarteraMowa = 0 THEN 'sin cartera en el SMS'
            WHEN EXISTS (SELECT 1 FROM dbo.CRM_SMS_CUENTA_CARTERA cc
                         WHERE cc.Cuenta = r.Cuenta AND cc.IdCartera = r.CarteraMowa) THEN 'coincide'
            ELSE 'NO coincide con CRM_SMS_CUENTA_CARTERA' END AS Mapeo
FROM #r AS r
GROUP BY r.Cuenta, r.CarteraMowa
ORDER BY r.Cuenta, Respuestas DESC;

/* ---------- 6. Qué pasó después de la respuesta (solo las visibles) ---------- */
IF OBJECT_ID('tempdb..#g') IS NOT NULL DROP TABLE #g;
SELECT v.Cuenta, v.CampaignId, v.RespuestaId, v.RecepcionConHora, v.Telefono,
       a.Primera AS PrimeraA, a.Mejor AS MejorA, a.Gestiones AS GestionesA,
       b.Primera AS PrimeraB, b.Mejor AS MejorB, b.Gestiones AS GestionesB
INTO #g
FROM #v AS v
OUTER APPLY (   -- a) IdCliente + IdCartera + teléfono
    SELECT COUNT(*) AS Gestiones,
           MAX(CASE WHEN x.rn = 1 THEN x.Tipo END) AS Primera,
           CASE MAX(x.Rango) WHEN 3 THEN 'CEF' WHEN 2 THEN 'CNE' WHEN 1 THEN 'NOC' WHEN 0 THEN 'OTRO' END AS Mejor
    FROM (
        SELECT UPPER(LTRIM(RTRIM(i.TipoContacto))) AS Tipo,
               CASE UPPER(LTRIM(RTRIM(i.TipoContacto))) WHEN 'CEF' THEN 3 WHEN 'CNE' THEN 2 WHEN 'NOC' THEN 1 ELSE 0 END AS Rango,
               ROW_NUMBER() OVER (ORDER BY g.Fecha, TRY_CONVERT(time, g.Hora), g.IdGestion) AS rn
        FROM SISCOB.dbo.GESTION AS g WITH (NOLOCK)
        LEFT JOIN SISCOB.dbo.Indicador AS i WITH (NOLOCK) ON i.IdIndicador = g.IdIndicador
        WHERE g.IdCliente = v.IdClienteActivo AND g.IdCartera = v.IdCarteraActiva AND g.telefono = v.Telefono
          AND g.Fecha >= CONVERT(date, v.FechaRecepcion)
          AND (CONVERT(date, g.Fecha) > CONVERT(date, v.FechaRecepcion)
               OR TRY_CONVERT(time, g.Hora) > CONVERT(time, v.FechaRecepcion))
    ) AS x
) AS a
OUTER APPLY (   -- b) DNI + teléfono en cualquier cartera de la cuenta
    SELECT COUNT(*) AS Gestiones,
           MAX(CASE WHEN x.rn = 1 THEN x.Tipo END) AS Primera,
           CASE MAX(x.Rango) WHEN 3 THEN 'CEF' WHEN 2 THEN 'CNE' WHEN 1 THEN 'NOC' WHEN 0 THEN 'OTRO' END AS Mejor
    FROM (
        SELECT UPPER(LTRIM(RTRIM(i.TipoContacto))) AS Tipo,
               CASE UPPER(LTRIM(RTRIM(i.TipoContacto))) WHEN 'CEF' THEN 3 WHEN 'CNE' THEN 2 WHEN 'NOC' THEN 1 ELSE 0 END AS Rango,
               ROW_NUMBER() OVER (ORDER BY g.Fecha, TRY_CONVERT(time, g.Hora), g.IdGestion) AS rn
        FROM SISCOB.dbo.CLIENTE AS cl WITH (NOLOCK)
        JOIN dbo.CRM_SMS_CUENTA_CARTERA AS cc ON cc.Cuenta = v.Cuenta AND cc.IdCartera = cl.IdCartera
        JOIN SISCOB.dbo.GESTION AS g WITH (NOLOCK) ON g.IdCliente = cl.IdCliente AND g.IdCartera = cl.IdCartera
        LEFT JOIN SISCOB.dbo.Indicador AS i WITH (NOLOCK) ON i.IdIndicador = g.IdIndicador
        WHERE cl.Dni = v.Dni AND g.telefono = v.Telefono
          AND g.Fecha >= CONVERT(date, v.FechaRecepcion)
          AND (CONVERT(date, g.Fecha) > CONVERT(date, v.FechaRecepcion)
               OR TRY_CONVERT(time, g.Hora) > CONVERT(time, v.FechaRecepcion))
    ) AS x
) AS b
WHERE v.Etapa = '9. VISIBLE en la vista' AND v.Telefono IS NOT NULL AND v.RecepcionConHora = 1;

-- 6.1 Comparación de criterios: ¿cuántas cambian de pendiente a atendida al cruzar por DNI?
SELECT CASE WHEN GestionesA > 0 THEN 'Atendida' ELSE 'Pendiente' END AS ConIdClienteCartera,
       CASE WHEN GestionesB > 0 THEN 'Atendida' ELSE 'Pendiente' END AS ConDniTelefono,
       COUNT(*) AS Respuestas
FROM #g
GROUP BY CASE WHEN GestionesA > 0 THEN 'Atendida' ELSE 'Pendiente' END,
         CASE WHEN GestionesB > 0 THEN 'Atendida' ELSE 'Pendiente' END;

-- 6.2 Con DNI + teléfono: primera gestión vs mejor gestión después de la respuesta.
--     "Se quedó en NOC" = hubo gestión y la MEJOR fue NOC (nunca hubo CEF ni CNE en ese número).
SELECT Cuenta,
       ISNULL(PrimeraB, 'SIN GESTIÓN') AS PrimeraGestion,
       ISNULL(MejorB, 'SIN GESTIÓN') AS MejorGestion,
       COUNT(*) AS Respuestas
FROM #g
GROUP BY Cuenta, ISNULL(PrimeraB, 'SIN GESTIÓN'), ISNULL(MejorB, 'SIN GESTIÓN')
ORDER BY Cuenta, MejorGestion, PrimeraGestion;

-- 6.3 Resumen global con DNI + teléfono
SELECT CASE WHEN GestionesB = 0 THEN '1. Sin atender (sin gestión a ese número)'
            WHEN MejorB = 'CEF' THEN '2. Atendida con CEF'
            WHEN MejorB = 'CNE' THEN '3. Atendida con CNE'
            WHEN MejorB = 'NOC' THEN '4. Atendida pero se quedó en NOC'
            ELSE '5. Atendida, indicador sin tipo' END AS Resultado,
       COUNT(*) AS Respuestas
FROM #g
GROUP BY CASE WHEN GestionesB = 0 THEN '1. Sin atender (sin gestión a ese número)'
              WHEN MejorB = 'CEF' THEN '2. Atendida con CEF'
              WHEN MejorB = 'CNE' THEN '3. Atendida con CNE'
              WHEN MejorB = 'NOC' THEN '4. Atendida pero se quedó en NOC'
              ELSE '5. Atendida, indicador sin tipo' END
ORDER BY Resultado;
GO
