/* =====================================================================================
   MIBANCO CASTIGO 112 · RANKING DE AGENTES DE NOVIEMBRE 2026 (01/11 – 30/11) · 07/12/2026 · SOLO LECTURA
   Mismas reglas que la pestaña Agentes de Biznescob Analytics (resumen_estandar/agentes.py, 11–12/11/2026), fijadas
   al mes cerrado. Sirve mientras Analytics no tenga el cierre de noviembre procesado (la página hoy da tiempo de espera).
   Ejecutar en la instancia del CRM / Analytics (SISCOB, Biznescob_Analytics). Sin tiempo límite en SSMS.
   Recomendado: Resultados a archivo (Ctrl+Shift+F) → tools\salidas\resultado_ranking_mibanco_202611.txt

   Reglas:
   - Agente = USUARIO de SISCOB de las gestiones humanas de la 112 en el mes. Entran GESTOR y SUPERVISOR en estado A o N
     con idCartera 112; fuera administradores, jefe, monitor, otros tipos, usuarios de otra cartera y el bot (12345678).
   - Clientes únicos por agente con su mejor resultado con ese agente (CEF > CNE > NOC).
   - PDP del agente = compromiso de SISCOB generado en una gestión suya. Tasa de cierre = clientes CEF con PDP suya
     generada en el mes ÷ clientes CEF. Calidad = pagado de sus PDP con compromiso en el mes ÷ monto de esas PDP.
   - Recupero del agente = pagado de sus PDP con fecha de pago en el mes. NO es el resultado oficial (los pagos del banco
     no traen agente); la suma se compara con el cierre de Mibanco (S/ 135.336,35).
   - Seguimientos = clientes tipificados con el indicador de seguimiento de la 112 (CFG_SEGUIMIENTO_INDICADOR).
   - Meta = Biznescob_Analytics.dbo.META_AGENTE (112, 202611), si está cargada.
   ===================================================================================== */
SET NOCOUNT ON;

DECLARE @Cartera int = 112, @Periodo int = 202611,
        @Ini datetime = '2026-11-01', @Fin datetime = '2026-12-01';

IF OBJECT_ID('tempdb..#Seg') IS NOT NULL DROP TABLE #Seg;
CREATE TABLE #Seg (IdIndicador int PRIMARY KEY);
IF OBJECT_ID('Biznescob_Analytics.dbo.CFG_SEGUIMIENTO_INDICADOR') IS NOT NULL
    INSERT INTO #Seg (IdIndicador)
    SELECT DISTINCT IDINDICADOR FROM Biznescob_Analytics.dbo.CFG_SEGUIMIENTO_INDICADOR
    WHERE IDCARTERA = @Cartera AND ESTADO = 'A' AND IDINDICADOR IS NOT NULL;

/* ---------- Gestiones humanas del mes: una fila por agente y cliente ---------- */
IF OBJECT_ID('tempdb..#G') IS NOT NULL DROP TABLE #G;
SELECT G.IdUsuario AS ID_USUARIO,
       LTRIM(RTRIM(COALESCE(NULLIF(CONVERT(nvarchar(40), G.DNI), ''), CONVERT(nvarchar(40), C.Dni)))) AS DNI,
       CASE WHEN LTRIM(RTRIM(I.TipoContacto)) IN ('CEF', 'CNE', 'NOC') THEN
                CASE LTRIM(RTRIM(I.TipoContacto)) WHEN 'CEF' THEN 1 WHEN 'CNE' THEN 2 ELSE 3 END
            WHEN TRY_CONVERT(int, G.TipoContacto) IN (1, 2, 3) THEN TRY_CONVERT(int, G.TipoContacto)
            ELSE 4 END AS TIPO,
       CASE WHEN EXISTS (SELECT 1 FROM #Seg s WHERE s.IdIndicador = G.IdIndicador) THEN 1 ELSE 0 END AS SEG
INTO #G
FROM SISCOB.dbo.Gestion AS G WITH (NOLOCK)
LEFT JOIN SISCOB.dbo.Cliente AS C WITH (NOLOCK) ON C.IdCliente = G.IdCliente
LEFT JOIN SISCOB.dbo.Indicador AS I WITH (NOLOCK) ON I.IdIndicador = G.IdIndicador
WHERE G.IdCartera = @Cartera AND G.Fecha >= @Ini AND G.Fecha < @Fin AND G.IdUsuario IS NOT NULL
OPTION (RECOMPILE);

IF OBJECT_ID('tempdb..#AD') IS NOT NULL DROP TABLE #AD;
SELECT ID_USUARIO, DNI, COUNT_BIG(*) AS GESTIONES, MIN(TIPO) AS MEJOR, MAX(SEG) AS SEGUIMIENTO
INTO #AD FROM #G WHERE DNI IS NOT NULL AND DNI <> '' GROUP BY ID_USUARIO, DNI;

/* ---------- PDP de la 112 que tocan el mes, con el agente de su gestión ---------- */
IF OBJECT_ID('tempdb..#P0') IS NOT NULL DROP TABLE #P0;
SELECT P.IdGestion, LTRIM(RTRIM(CONVERT(nvarchar(40), C.Dni))) AS DNI,
       CASE WHEN P.FechaGenero >= @Ini AND P.FechaGenero < @Fin THEN 1 ELSE 0 END AS GEN,
       TRY_CONVERT(decimal(20,2), P.Monto) AS MONTO,
       CASE WHEN P.FechaCompromiso >= @Ini AND P.FechaCompromiso < @Fin THEN 1 ELSE 0 END AS EXIG,
       CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(P.Pagado, '')))) = 'SI' AND P.FechaPago >= @Ini AND P.FechaPago < @Fin
            THEN TRY_CONVERT(decimal(20,2), P.MontoPagado) ELSE 0 END AS PAGADO_MES
INTO #P0
FROM SISCOB.dbo.Compromiso AS P WITH (NOLOCK)
JOIN SISCOB.dbo.Cliente AS C WITH (NOLOCK) ON C.IdCliente = P.IdCliente AND C.IdCartera = @Cartera
WHERE (P.FechaGenero >= @Ini AND P.FechaGenero < @Fin) OR (P.FechaCompromiso >= @Ini AND P.FechaCompromiso < @Fin)
   OR (P.FechaPago >= @Ini AND P.FechaPago < @Fin)
OPTION (HASH JOIN, RECOMPILE);

IF OBJECT_ID('tempdb..#PD') IS NOT NULL DROP TABLE #PD;
SELECT G.IdUsuario AS ID_USUARIO, P.DNI,
       SUM(P.GEN) AS PDP_GEN, SUM(CASE WHEN P.GEN = 1 THEN ISNULL(P.MONTO, 0) ELSE 0 END) AS MONTO_GEN,
       SUM(CASE WHEN P.EXIG = 1 THEN ISNULL(P.MONTO, 0) ELSE 0 END) AS MONTO_EXIG,
       SUM(CASE WHEN P.EXIG = 1 THEN P.PAGADO_MES ELSE 0 END) AS PAGADO_EXIG,
       SUM(P.PAGADO_MES) AS RECUPERO, SUM(CASE WHEN P.PAGADO_MES > 0 THEN 1 ELSE 0 END) AS PDP_PAGADAS
INTO #PD
FROM #P0 AS P JOIN SISCOB.dbo.Gestion AS G WITH (NOLOCK) ON G.IdGestion = P.IdGestion
WHERE G.IdUsuario IS NOT NULL AND P.DNI IS NOT NULL AND P.DNI <> ''
GROUP BY G.IdUsuario, P.DNI;

/* ---------- Hechos agente × cliente y usuarios ---------- */
IF OBJECT_ID('tempdb..#H') IS NOT NULL DROP TABLE #H;
SELECT COALESCE(A.ID_USUARIO, D.ID_USUARIO) AS ID_USUARIO, COALESCE(A.DNI, D.DNI) AS DNI,
       ISNULL(A.GESTIONES, 0) AS GESTIONES, A.MEJOR, ISNULL(A.SEGUIMIENTO, 0) AS SEGUIMIENTO,
       ISNULL(D.PDP_GEN, 0) AS PDP_GEN, ISNULL(D.MONTO_GEN, 0) AS MONTO_GEN, ISNULL(D.MONTO_EXIG, 0) AS MONTO_EXIG,
       ISNULL(D.PAGADO_EXIG, 0) AS PAGADO_EXIG, ISNULL(D.RECUPERO, 0) AS RECUPERO, ISNULL(D.PDP_PAGADAS, 0) AS PDP_PAGADAS
INTO #H
FROM #AD AS A FULL JOIN #PD AS D ON D.ID_USUARIO = A.ID_USUARIO AND D.DNI = A.DNI;

IF OBJECT_ID('tempdb..#US') IS NOT NULL DROP TABLE #US;
SELECT U.IdUsuario AS ID_USUARIO, LTRIM(RTRIM(U.USUARIO)) AS USUARIO,
       LTRIM(RTRIM(CONCAT(U.Nombres, ' ', U.Apellidos))) AS NOMBRE,
       UPPER(LTRIM(RTRIM(U.TipoUsuario))) AS TIPO_USUARIO, UPPER(LTRIM(RTRIM(U.Estado))) AS ESTADO, U.idCartera AS ID_CARTERA,
       CAST(CASE WHEN LTRIM(RTRIM(U.USUARIO)) = '12345678' THEN 'Usuario del bot'
                 WHEN UPPER(LTRIM(RTRIM(U.TipoUsuario))) NOT IN ('GESTOR', 'SUPERVISOR') THEN 'Tipo de usuario ' + ISNULL(LTRIM(RTRIM(U.TipoUsuario)), 'sin dato')
                 WHEN UPPER(LTRIM(RTRIM(U.Estado))) NOT IN ('A', 'N') THEN 'Estado ' + ISNULL(LTRIM(RTRIM(U.Estado)), 'sin dato')
                 WHEN ISNULL(U.idCartera, -1) <> @Cartera THEN 'Asignado a otra cartera (' + ISNULL(CONVERT(varchar(10), U.idCartera), 'sin cartera') + ')'
                 END AS varchar(80)) AS MOTIVO_FUERA
INTO #US
FROM SISCOB.dbo.USUARIO AS U WITH (NOLOCK)
WHERE U.IdUsuario IN (SELECT ID_USUARIO FROM #H);

-- Meta por agente (si la tabla existe y tiene el periodo)
IF OBJECT_ID('tempdb..#M') IS NOT NULL DROP TABLE #M;
CREATE TABLE #M (USUARIO nvarchar(100) COLLATE DATABASE_DEFAULT PRIMARY KEY, META decimal(18,2));
IF OBJECT_ID('Biznescob_Analytics.dbo.META_AGENTE') IS NOT NULL
    EXEC sp_executesql N'INSERT INTO #M (USUARIO, META)
        SELECT UPPER(LTRIM(RTRIM(USUARIO))), SUM(META) FROM Biznescob_Analytics.dbo.META_AGENTE
        WHERE IDCARTERA = @c AND PERIODO = @p GROUP BY UPPER(LTRIM(RTRIM(USUARIO)))',
        N'@c int, @p int', @c = @Cartera, @p = @Periodo;

/* ---------- 1. Ranking (orden: recupero de sus PDP) ---------- */
;WITH A AS (
    SELECT h.ID_USUARIO,
           SUM(h.GESTIONES) AS GESTIONES,
           SUM(CASE WHEN h.GESTIONES > 0 THEN 1 ELSE 0 END) AS CLIENTES,
           SUM(CASE WHEN h.GESTIONES > 0 AND h.MEJOR = 1 THEN 1 ELSE 0 END) AS CEF,
           SUM(CASE WHEN h.GESTIONES > 0 AND h.MEJOR = 2 THEN 1 ELSE 0 END) AS CNE,
           SUM(CASE WHEN h.GESTIONES > 0 AND h.MEJOR = 1 AND h.PDP_GEN > 0 THEN 1 ELSE 0 END) AS CEF_CON_PDP,
           SUM(h.PDP_GEN) AS PDP_GENERADAS, SUM(h.MONTO_GEN) AS MONTO_GENERADO,
           SUM(h.MONTO_EXIG) AS MONTO_EXIGIBLE, SUM(h.PAGADO_EXIG) AS PAGADO_EXIGIBLE,
           SUM(h.RECUPERO) AS RECUPERO, SUM(h.PDP_PAGADAS) AS PDP_PAGADAS,
           SUM(CASE WHEN h.SEGUIMIENTO = 1 THEN 1 ELSE 0 END) AS SEGUIMIENTOS
    FROM #H h JOIN #US u ON u.ID_USUARIO = h.ID_USUARIO
    WHERE u.MOTIVO_FUERA IS NULL
    GROUP BY h.ID_USUARIO
)
SELECT ROW_NUMBER() OVER (ORDER BY a.RECUPERO DESC, a.CLIENTES DESC, u.USUARIO) AS PUESTO,
       u.USUARIO, u.NOMBRE, CASE WHEN u.TIPO_USUARIO = 'SUPERVISOR' THEN 'Supervisor' ELSE 'Gestor' END AS ROL,
       a.GESTIONES, a.CLIENTES, a.CEF,
       CAST(100.0 * a.CEF / NULLIF(a.CLIENTES, 0) AS decimal(9,2)) AS PCT_CEF,
       CAST(100.0 * (a.CEF + a.CNE) / NULLIF(a.CLIENTES, 0) AS decimal(9,2)) AS PCT_CONTACTO,
       a.PDP_GENERADAS, a.MONTO_GENERADO,
       CAST(100.0 * a.CEF_CON_PDP / NULLIF(a.CEF, 0) AS decimal(9,2)) AS TASA_CIERRE,
       CAST(100.0 * a.PAGADO_EXIGIBLE / NULLIF(a.MONTO_EXIGIBLE, 0) AS decimal(9,2)) AS CALIDAD,
       a.PDP_PAGADAS, a.RECUPERO,
       CAST(a.RECUPERO / NULLIF(a.PDP_PAGADAS, 0) AS decimal(18,2)) AS TICKET_PDP,
       a.SEGUIMIENTOS,
       CASE WHEN u.TIPO_USUARIO = 'SUPERVISOR' THEN NULL ELSE m.META END AS META,
       CASE WHEN u.TIPO_USUARIO = 'SUPERVISOR' THEN NULL ELSE CAST(100.0 * a.RECUPERO / NULLIF(m.META, 0) AS decimal(9,2)) END AS AVANCE_META
FROM A a JOIN #US u ON u.ID_USUARIO = a.ID_USUARIO
LEFT JOIN #M m ON m.USUARIO = UPPER(u.USUARIO) COLLATE DATABASE_DEFAULT
ORDER BY PUESTO;

/* ---------- 2. Total de la cartera (agentes del ranking) y comparación con el cierre del banco ---------- */
SELECT COUNT(DISTINCT h.ID_USUARIO) AS AGENTES,
       SUM(h.GESTIONES) AS GESTIONES,
       SUM(h.PDP_GEN) AS PDP_GENERADAS, SUM(h.MONTO_GEN) AS MONTO_GENERADO,
       SUM(h.RECUPERO) AS RECUPERO_SISCOB, SUM(h.PDP_PAGADAS) AS PDP_PAGADAS,
       CAST(100.0 * SUM(h.PAGADO_EXIG) / NULLIF(SUM(h.MONTO_EXIG), 0) AS decimal(9,2)) AS CALIDAD,
       135336.35 AS RECAUDO_CIERRE_BANCO,
       (SELECT COUNT(*) FROM #M) AS AGENTES_CON_META, (SELECT SUM(META) FROM #M) AS META_AGENTES
FROM #H h JOIN #US u ON u.ID_USUARIO = h.ID_USUARIO
WHERE u.MOTIVO_FUERA IS NULL;

/* ---------- 3. Usuarios que quedaron fuera y lo que hicieron ---------- */
SELECT u.USUARIO, u.NOMBRE, u.MOTIVO_FUERA, SUM(h.GESTIONES) AS GESTIONES,
       SUM(CASE WHEN h.GESTIONES > 0 THEN 1 ELSE 0 END) AS CLIENTES, SUM(h.PDP_GEN) AS PDP_GENERADAS, SUM(h.RECUPERO) AS RECUPERO
FROM #H h JOIN #US u ON u.ID_USUARIO = h.ID_USUARIO
WHERE u.MOTIVO_FUERA IS NOT NULL
GROUP BY u.USUARIO, u.NOMBRE, u.MOTIVO_FUERA
ORDER BY SUM(h.GESTIONES) DESC;

SELECT COUNT(*) AS GestionesSinUsuarioEnSiscob FROM #H h WHERE NOT EXISTS (SELECT 1 FROM #US u WHERE u.ID_USUARIO = h.ID_USUARIO);
