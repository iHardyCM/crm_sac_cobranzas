/* ===========================================================================
   SISCOB - INFORMACION ADICIONAL - COMPARTAMOS VIGENTE GRUPAL (CSM)
   Reemplaza al script anterior. Mismas columnas de salida:
   IDCLIENTE, CARTERA, INFO, CREDITO1..CREDITO5.

   Cambios:
   1. La fila '[Mto_Sdo_paraContener_DESC%]' se reemplaza por cuatro filas 'CONTENER ...'
      que dicen que cuotas cubre el monto y cuanto cobrar si paga solo la mas atrasada.
   2. Los 22 bloques PIVOT + UNION se hacen en una sola pasada. Para agregar un dato,
      se agrega una linea en la lista VALUES.
   Solo lee tablas; crea temporales.
   Correrlo el dia de la asignacion, con el SAC de ESE dia: es una foto. Si se corre despues,
   los clientes que ya pagaron salen como 'YA PAGO CUOTAS'. El detalle del dia esta en el Radar.
=========================================================================== */
SET NOCOUNT ON;

/* ---------------------------------------------------------------------------
   SAC del día: capital y total con cargos de las 3 cuotas más atrasadas.
   Los nombres reales de la tabla traen espacios, por eso se buscan en sys.columns.
--------------------------------------------------------------------------- */
IF OBJECT_ID('tempdb..#SAC','U') IS NOT NULL DROP TABLE #SAC;
CREATE TABLE #SAC (
    OPERACION VARCHAR(30) NOT NULL, ULT INT NULL,
    C1 DECIMAL(18,2) NOT NULL, C2 DECIMAL(18,2) NOT NULL, C3 DECIMAL(18,2) NOT NULL,
    T1 DECIMAL(18,2) NOT NULL, T2 DECIMAL(18,2) NOT NULL, T3 DECIMAL(18,2) NOT NULL
);

DECLARE @sql NVARCHAR(MAX) = N'
SELECT OPERACION = CAST(TRY_CONVERT(BIGINT, S.{CodOperación}) AS VARCHAR(30)),
       ULT = TRY_CONVERT(INT, S.{Ult_CuotaAtrasada}),
       C1 = ISNULL(TRY_CONVERT(DECIMAL(18,2), S.{CT1}), 0),
       C2 = ISNULL(TRY_CONVERT(DECIMAL(18,2), S.{CT2}), 0),
       C3 = ISNULL(TRY_CONVERT(DECIMAL(18,2), S.{CT3}), 0),
       T1 = ISNULL(TRY_CONVERT(DECIMAL(18,2), ISNULL(S.{CT1},0) + ISNULL(S.{CT11},0) + ISNULL(S.{CT12},0) + ISNULL(S.{CT13},0) + ISNULL(S.{CT14},0) + ISNULL(S.{CT15},0)), 0),
       T2 = ISNULL(TRY_CONVERT(DECIMAL(18,2), ISNULL(S.{CT2},0) + ISNULL(S.{CT21},0) + ISNULL(S.{CT22},0) + ISNULL(S.{CT23},0) + ISNULL(S.{CT24},0) + ISNULL(S.{CT25},0)), 0),
       T3 = ISNULL(TRY_CONVERT(DECIMAL(18,2), ISNULL(S.{CT3},0) + ISNULL(S.{CT31},0) + ISNULL(S.{CT32},0) + ISNULL(S.{CT33},0) + ISNULL(S.{CT34},0) + ISNULL(S.{CT35},0)), 0)
FROM DESARROLLO.DBO.SAC_CAR_BIZNESCOB S WITH(NOLOCK)
WHERE TRY_CONVERT(BIGINT, S.{CodOperación}) IS NOT NULL;';

DECLARE @columna SYSNAME;
DECLARE cur CURSOR LOCAL FAST_FORWARD FOR
    SELECT name FROM DESARROLLO.sys.columns WHERE object_id = OBJECT_ID('DESARROLLO.DBO.SAC_CAR_BIZNESCOB');
OPEN cur;
FETCH NEXT FROM cur INTO @columna;
WHILE @@FETCH_STATUS = 0
BEGIN
    SET @sql = REPLACE(@sql, N'{' + REPLACE(@columna, N' ', N'') + N'}', QUOTENAME(@columna));
    FETCH NEXT FROM cur INTO @columna;
END;
CLOSE cur;
DEALLOCATE cur;

IF CHARINDEX(N'{', @sql) > 0
BEGIN
    RAISERROR('SAC_CAR_BIZNESCOB no tiene alguna de las columnas esperadas (CT, Ult_CuotaAtrasada o Cod Operacion). No se continua.', 16, 1);
    RETURN;
END;
INSERT INTO #SAC EXEC sys.sp_executesql @sql;

/* ---------------------------------------------------------------------------
   Contención: con qué cuotas cuadra el monto del banco.
     capital de las K cuotas más atrasadas x (1 - % campaña) = Mto_Sdo_paraContener_DESC%
   Si es igual a Mto CancelacionCliente, es la cancelación.
   Misma regla que app/services/contencion_grupal.py del CRM.
--------------------------------------------------------------------------- */
IF OBJECT_ID('tempdb..#CONTENCION','U') IS NOT NULL DROP TABLE #CONTENCION;
;WITH BASE AS (
    SELECT
        OPERACION   = CAST(CAST(G.OPERACION AS BIGINT) AS VARCHAR(30)),
        PRODUCTO    = CAST(G.ProductoCamp AS VARCHAR(100)),
        PCT_TEXTO   = CAST(G.[% Campaña Cliente] AS VARCHAR(50)),
        PCT100_TEXTO= CAST(G.[% Campaña Cliente 100%] AS VARCHAR(50)),
        APROBADAS   = TRY_CONVERT(INT, G.NroCuotas_Aprobadas),
        PAGADAS     = TRY_CONVERT(INT, G.NroCuotasPagadas),
        MONTO       = TRY_CONVERT(DECIMAL(18,4), G.[Mto_Sdo_paraContener_DESC%]),
        CANCELACION = TRY_CONVERT(DECIMAL(18,4), G.[Mto CancelacionCliente]),
        P           = P1.V, P100 = P2.V, PCANC = P3.V,
        EN_SAC      = CASE WHEN S.OPERACION IS NULL THEN 0 ELSE 1 END,
        S.ULT, S.C1, S.C2, S.C3, S.T1, S.T2, S.T3,
        N = ROW_NUMBER() OVER (PARTITION BY G.OPERACION ORDER BY (SELECT NULL))
    FROM DESARROLLO.DBO.compartamos_grupal G WITH(NOLOCK)
    LEFT JOIN #SAC S ON S.OPERACION = CAST(CAST(G.OPERACION AS BIGINT) AS VARCHAR(30))
    /* '45% Capital' -> 45. 'Sin Campaña' -> 0 (capital completo). Otra condición: NULL */
    CROSS APPLY (SELECT V = CASE WHEN G.[% Campaña Cliente] LIKE '%Sin%Campa%' THEN 0
        WHEN G.[% Campaña Cliente] LIKE '%[%]%Capital%'
        THEN TRY_CONVERT(DECIMAL(9,4), REPLACE(LEFT(G.[% Campaña Cliente], CHARINDEX('%', G.[% Campaña Cliente]) - 1), ',', '.')) END) P1
    CROSS APPLY (SELECT V = CASE WHEN G.[% Campaña Cliente 100%] LIKE '%Sin%Campa%' THEN 0
        WHEN G.[% Campaña Cliente 100%] LIKE '%[%]%Capital%'
        THEN TRY_CONVERT(DECIMAL(9,4), REPLACE(LEFT(G.[% Campaña Cliente 100%], CHARINDEX('%', G.[% Campaña Cliente 100%]) - 1), ',', '.')) END) P2
    CROSS APPLY (SELECT V = CASE WHEN G.[% Cancelación Cliente] LIKE '%[%]%Capital%'
        THEN TRY_CONVERT(DECIMAL(9,4), REPLACE(LEFT(G.[% Cancelación Cliente], CHARINDEX('%', G.[% Cancelación Cliente]) - 1), ',', '.')) END) P3
)
SELECT B.*,
    ESTADO = CASE
        WHEN B.EN_SAC = 0 THEN 'NO ESTA EN SAC'
        WHEN ISNULL(B.MONTO, 0) <= 0 OR B.C1 <= 0 THEN 'SIN DATO'
        WHEN ABS(B.CANCELACION - B.MONTO) <= 0.02 THEN 'CANCELACION'
        /* Si con esas cuotas termina el crédito, se cobra la cancelación, no la campaña de cuota */
        WHEN B.ULT + M.K - 1 >= B.APROBADAS AND B.CANCELACION > 0 THEN 'CANCELACION'
        WHEN M.K IS NOT NULL THEN 'CAMPANA'
        WHEN B.ULT > B.PAGADAS + 1 THEN 'YA PAGO CUOTAS'   /* avanzó de cuota desde la asignación */
        ELSE 'NO CUADRA' END,
    K = M.K,
    /* Descuento: el que cuadró; si es la cancelación o no cuadra, el del cliente */
    DSCTO = CASE WHEN ABS(B.CANCELACION - B.MONTO) <= 0.02 THEN B.P ELSE ISNULL(M.PCT, B.P) END
INTO #CONTENCION
FROM BASE B
OUTER APPLY (
    SELECT TOP 1 X.K, X.PCT
    FROM (
        SELECT K = 1, CAPITAL = B.C1, PCT = B.P,    ORDEN = 1 WHERE B.C1 > 0
        UNION ALL SELECT 1, B.C1, B.P100, 2                   WHERE B.C1 > 0
        UNION ALL SELECT 2, B.C1 + B.C2, B.P, 1               WHERE B.C1 > 0 AND B.C2 > 0
        UNION ALL SELECT 2, B.C1 + B.C2, B.P100, 2            WHERE B.C1 > 0 AND B.C2 > 0
        UNION ALL SELECT 3, B.C1 + B.C2 + B.C3, B.P, 1        WHERE B.C1 > 0 AND B.C2 > 0 AND B.C3 > 0
        UNION ALL SELECT 3, B.C1 + B.C2 + B.C3, B.P100, 2     WHERE B.C1 > 0 AND B.C2 > 0 AND B.C3 > 0
    ) X
    WHERE ABS(X.CAPITAL * (100 - X.PCT) / 100 - B.MONTO) <= 0.02
    ORDER BY X.K, X.ORDEN
) M
WHERE B.N = 1;

/* ---------------------------------------------------------------------------
   Comité del grupo (una presidenta y una tesorera por grupo)
--------------------------------------------------------------------------- */
IF OBJECT_ID('tempdb..#PRESIDENTE','U') IS NOT NULL DROP TABLE #PRESIDENTE;
SELECT CodigoGrupo, NomCliente, NumTelefono
INTO #PRESIDENTE
FROM (SELECT CodigoGrupo, NomCliente, Telef_01 NumTelefono,
             N = ROW_NUMBER() OVER (PARTITION BY CodigoGrupo ORDER BY OPERACION)
      FROM DESARROLLO.DBO.compartamos_grupal WHERE COMITÉ = 'PRESIDENTA') X
WHERE N = 1;

IF OBJECT_ID('tempdb..#TESORERA','U') IS NOT NULL DROP TABLE #TESORERA;
SELECT CodigoGrupo, NomCliente, NumTelefono
INTO #TESORERA
FROM (SELECT CodigoGrupo, NomCliente, Telef_01 NumTelefono,
             N = ROW_NUMBER() OVER (PARTITION BY CodigoGrupo ORDER BY OPERACION)
      FROM DESARROLLO.DBO.compartamos_grupal WHERE COMITÉ = 'TESORERA') X
WHERE N = 1;

/* ---------------------------------------------------------------------------
   Asignación: una fila por crédito
--------------------------------------------------------------------------- */
IF OBJECT_ID('tempdb..#ASIGNACION','U') IS NOT NULL DROP TABLE #ASIGNACION;
SELECT
    IDCLIENTE               = G.NUMDOCUMENTO,
    CARTERA                 = 'COMPARTAMOS VIGEN CSM',
    NRO_CREDITO             = ROW_NUMBER() OVER (PARTITION BY G.NUMDOCUMENTO ORDER BY G.OPERACION),
    CtaCliente              = CAST(CAST(G.CtaCliente AS BIGINT) AS VARCHAR(25)),
    OPERACION               = CAST(CAST(G.OPERACION AS BIGINT) AS VARCHAR(20)),
    MtoCapDesembolso        = CAST(G.MtoCapDesembolso AS VARCHAR(15)),
    FecDesembolso           = CAST(CONVERT(DATE, G.FecDesemb, 103) AS VARCHAR(15)),
    NroCuotas_Aprobadas     = CAST(G.NroCuotas_Aprobadas AS VARCHAR(5)),
    NroCuotas               = CAST(G.NroCuotas AS VARCHAR(5)),
    FECULTPAGO              = ISNULL(CAST(CONVERT(DATE, G.FECULTPAGO, 103) AS VARCHAR(15)), '0'),
    NroCuotasPagadas        = CAST(G.NroCuotasPagadas AS VARCHAR(5)),
    DiasAtraso              = CAST(G.Atraso_Base AS VARCHAR(5)),
    G.NomOficina,
    NOMGRUPO                = ISNULL(G.NomGrupo, 'DESVINCULADO'),
    CodigoGrupo             = CAST(CAST(G.CodigoGrupo AS BIGINT) AS VARCHAR(20)),
    CodCreGrupal            = CAST(CAST(G.CodCreGrupal AS BIGINT) AS VARCHAR(20)),
    Presidente              = ISNULL(P.NomCliente, '-'),
    Tel_Presi               = ISNULL(P.NumTelefono, '-'),
    Tesorero                = ISNULL(T.NomCliente, '-'),
    Tel_Teso                = ISNULL(T.NumTelefono, '-'),
    CAL_PROV                = CASE G.CAL_PROV
                                WHEN 0 THEN 'NORMAL'
                                WHEN 1 THEN 'CPP'
                                WHEN 2 THEN 'DEFICIENTE'
                                WHEN 3 THEN 'DUDOSO 1'
                                WHEN 4 THEN 'DUDOSO 2'
                                WHEN 5 THEN 'PERDIDA' END,
    SdoGru                  = CAST(G.SdoGru AS VARCHAR(15)),
    PCT_CANCELACION         = CAST(G.[% Cancelación Cliente] AS VARCHAR(15)),
    MTO_CANC_CLIENTE        = CAST(CEILING(G.[Mto CancelacionCliente]) AS VARCHAR(15)),
    MTO_CANC_GRUPO          = CAST(CEILING(G.[Mto CancelacionGrupo]) AS VARCHAR(15)),
    CONTENER_MONTO          = CAST(CEILING(CASE WHEN C.ESTADO = 'CANCELACION' THEN G.[Mto CancelacionCliente]
                                ELSE G.[Mto_Sdo_paraContener_DESC%] END) AS VARCHAR(15)),
    CONTENER_CUOTAS         = CAST(CASE C.ESTADO
                                WHEN 'CANCELACION' THEN 'ES LA CANCELACION DEL CREDITO'
                                WHEN 'CAMPANA' THEN CASE C.K
                                    WHEN 1 THEN 'SOLO CUOTA ' + CAST(C.ULT AS VARCHAR(5))
                                    WHEN 2 THEN 'CUOTAS ' + CAST(C.ULT AS VARCHAR(5)) + ' Y ' + CAST(C.ULT + 1 AS VARCHAR(5)) + ' JUNTAS'
                                    WHEN 3 THEN 'CUOTAS ' + CAST(C.ULT AS VARCHAR(5)) + ', ' + CAST(C.ULT + 1 AS VARCHAR(5)) + ' Y ' + CAST(C.ULT + 2 AS VARCHAR(5)) + ' JUNTAS' END
                                WHEN 'YA PAGO CUOTAS' THEN 'YA PAGO CUOTAS, NO APLICA'
                                WHEN 'NO CUADRA' THEN 'NO CUADRA CON SAC, VALIDAR'
                                WHEN 'NO ESTA EN SAC' THEN 'NO ESTA EN SAC, VALIDAR' END AS VARCHAR(60)),
    CONTENER_DETALLE        = CAST(CASE WHEN C.ESTADO = 'CAMPANA' AND C.K >= 2 THEN
                                  'C' + CAST(C.ULT AS VARCHAR(5)) + ': ' + CAST(CAST(C.C1 * (100 - C.DSCTO) / 100 AS DECIMAL(18,2)) AS VARCHAR(15))
                                + ' + C' + CAST(C.ULT + 1 AS VARCHAR(5)) + ': ' + CAST(CAST(C.C2 * (100 - C.DSCTO) / 100 AS DECIMAL(18,2)) AS VARCHAR(15))
                                + CASE WHEN C.K = 3 THEN ' + C' + CAST(C.ULT + 2 AS VARCHAR(5)) + ': ' + CAST(CAST(C.C3 * (100 - C.DSCTO) / 100 AS DECIMAL(18,2)) AS VARCHAR(15)) ELSE '' END
                              END AS VARCHAR(80)),
    CONTENER_SOLO_UNA       = CAST(CASE
                                WHEN C.C1 > 0 AND C.T1 < 100 THEN 'CUOTA ' + CAST(C.ULT AS VARCHAR(5)) + ': ' + CAST(C.T1 AS VARCHAR(15)) + ' SIN DSCTO'
                                WHEN C.C1 > 0 AND C.ULT >= C.APROBADAS AND C.CANCELACION > 0 THEN 'CUOTA ' + CAST(C.ULT AS VARCHAR(5)) + ': '
                                     + CAST(CAST(C.CANCELACION AS DECIMAL(18,2)) AS VARCHAR(15)) + ' CANCELA'
                                WHEN C.C1 > 0 AND C.DSCTO IS NOT NULL THEN 'CUOTA ' + CAST(C.ULT AS VARCHAR(5)) + ': '
                                     + CAST(CAST(C.C1 * (100 - C.DSCTO) / 100 AS DECIMAL(18,2)) AS VARCHAR(15))
                                     + CASE WHEN C.DSCTO > 0 THEN ' CON DSCTO' ELSE ' CAPITAL' END END AS VARCHAR(60))
INTO #ASIGNACION
FROM DESARROLLO.DBO.compartamos_grupal G
LEFT JOIN #PRESIDENTE P ON G.CodigoGrupo = P.CodigoGrupo
LEFT JOIN #TESORERA T ON G.CodigoGrupo = T.CodigoGrupo
LEFT JOIN #CONTENCION C ON C.OPERACION = CAST(CAST(G.OPERACION AS BIGINT) AS VARCHAR(30));

/* ---------------------------------------------------------------------------
   Resultado final para cargar al SISCOB
--------------------------------------------------------------------------- */
SELECT
    A.IDCLIENTE, A.CARTERA, V.INFO,
    CREDITO1 = ISNULL(MAX(CASE WHEN A.NRO_CREDITO = 1 THEN V.VALOR END), '-'),
    CREDITO2 = ISNULL(MAX(CASE WHEN A.NRO_CREDITO = 2 THEN V.VALOR END), '-'),
    CREDITO3 = ISNULL(MAX(CASE WHEN A.NRO_CREDITO = 3 THEN V.VALOR END), '-'),
    CREDITO4 = ISNULL(MAX(CASE WHEN A.NRO_CREDITO = 4 THEN V.VALOR END), '-'),
    CREDITO5 = ISNULL(MAX(CASE WHEN A.NRO_CREDITO = 5 THEN V.VALOR END), '-')
FROM #ASIGNACION A
CROSS APPLY (VALUES
    ('CTACLIENTE',               CAST(A.CtaCliente AS NVARCHAR(255))),
    ('OPERACION',                A.OPERACION),
    ('MTOCAPDESEMBOLSO',         A.MtoCapDesembolso),
    ('FECDESEMBOLSO',            A.FecDesembolso),
    ('NROCUOTAS_APROBADAS',      A.NroCuotas_Aprobadas),
    ('NROCUOTAS',                A.NroCuotas),
    ('FECULTPAGO',               A.FECULTPAGO),
    ('NroCuotasPagadas',         A.NroCuotasPagadas),
    ('DiasAtraso',               A.DiasAtraso),
    ('NomOficina',               A.NomOficina),
    ('NomGrupo',                 A.NOMGRUPO),
    ('CodigoGrupo',              A.CodigoGrupo),
    ('CodCreGrupal',             A.CodCreGrupal),
    ('Presiente',                A.Presidente),
    ('Tel_Presi',                A.Tel_Presi),
    ('Tesorero',                 A.Tesorero),
    ('Tel_Teso',                 A.Tel_Teso),
    ('Cal_prov',                 A.CAL_PROV),
    ('SdoGru',                   A.SdoGru),
    ('[% Cancelación Cliente]',  A.PCT_CANCELACION),
    ('[Mto CancelacionCliente]', A.MTO_CANC_CLIENTE),
    ('[Mto CancelacionGrupo]',   A.MTO_CANC_GRUPO),
    ('CONTENER 1: MONTO',        A.CONTENER_MONTO),
    ('CONTENER 2: QUE CUBRE',    A.CONTENER_CUOTAS),
    ('CONTENER 3: POR CUOTA',    A.CONTENER_DETALLE),
    ('CONTENER 4: SI PAGA 1',    A.CONTENER_SOLO_UNA)
) V (INFO, VALOR)
GROUP BY A.IDCLIENTE, A.CARTERA, V.INFO
ORDER BY A.IDCLIENTE, V.INFO;
