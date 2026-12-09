/* =====================================================================================
   Score telefónico · Fase 24 · PDP caída del mes + histórica en un solo campo (09/12/2026)

   Regla (Hardy, 09/12/2026). Un cliente está en «PDP caída» si:
     - DEL MES    : su última PDP de este mes venció sin pagar            (EstadoPdp = CAÍDA), o
     - HISTÓRICA  : no tiene PDP este mes y su última PDP de los 6 meses  (EstadoPdp = SIN PDP y
                    anteriores venció sin pagar                            EstadoPdpAnterior = CAÍDA)
     - NO         : cualquier otro caso.
   Es la unión exacta de las bases usuales «PDP caídas del mes» y «PDP caídas históricas». Hace falta una
   columna porque el generador combina los filtros solo con «y».

   Qué hace:
     1. score.vw_BaseTrabajo: + PdpCaida (sobre la vista instalada, igual que las fases 16 y 17). Solo usa
        columnas que la vista ya tiene (gc.EstadoPdp y pa.EstadoPdpAnterior): no agrega JOIN.
     2. Catálogo: campo PDP_CAIDA en «Gestión cliente».
     3. Control: los conteos deben cuadrar con los dos campos de origen (diferencias en 0).

   No borra ni cambia datos. Se puede ejecutar más de una vez.
   ===================================================================================== */
USE CobAuto;
GO

/* =====================================================================================
   BLOQUE 1 · vw_BaseTrabajo: + PdpCaida
   ===================================================================================== */
DECLARE @v NVARCHAR(MAX) = OBJECT_DEFINITION(OBJECT_ID('score.vw_BaseTrabajo'));
IF @v IS NULL THROW 52401, 'No existe score.vw_BaseTrabajo.', 1;
IF CHARINDEX(N'AS PdpCaida', @v) > 0
    PRINT 'vw_BaseTrabajo ya tiene PdpCaida: no se cambia.';
ELSE
BEGIN
    IF CHARINDEX(N'score.PdpAnteriorCliente', @v) = 0
        THROW 52402, 'vw_BaseTrabajo no tiene la PDP anterior (fase 16). Ejecuta primero score_telefonico_fase16_recupero.sql. No se cambió nada.', 1;
    DECLARE @c1 INT = CHARINDEX(N'gc.EstadoPdp,', @v);
    IF @c1 = 0
        THROW 52403, 'No se encontró el punto de inserción en vw_BaseTrabajo (gc.EstadoPdp,). No se cambió nada.', 1;
    DECLARE @cols NVARCHAR(MAX) = N'
       -- fase 24 · PDP caída del mes o histórica (unión de las bases usuales de PDP caídas)
       CONVERT(NVARCHAR(12), CASE WHEN gc.DNI IS NULL THEN NULL
                                  WHEN gc.EstadoPdp = N''CAÍDA'' THEN N''DEL MES''
                                  WHEN gc.EstadoPdp = N''SIN PDP'' AND pa.EstadoPdpAnterior = N''CAÍDA'' THEN N''HISTÓRICA''
                                  ELSE N''NO'' END) AS PdpCaida,
       ';
    SET @v = STUFF(@v, @c1, 0, @cols);
    DECLARE @vc INT = CHARINDEX(N'CREATE', @v), @vv INT = CHARINDEX(N'VIEW', @v);
    SET @v = STUFF(@v, @vc, @vv - @vc, N'CREATE OR ALTER ');
    EXEC sys.sp_executesql @v;
    PRINT 'vw_BaseTrabajo: agregada PdpCaida.';
END;
GO

/* =====================================================================================
   BLOQUE 2 · Catálogo
   ===================================================================================== */
MERGE score.Campo AS t
USING (VALUES
    (N'PDP_CAIDA', N'PDP caída (mes + históricas)', N'PDPC', N'GESTION_CLIENTE', N'LISTA', N'TRABAJO', N'PdpCaida',
     N'DEL MES|HISTÓRICA|NO',
     N'DEL MES = la última PDP de este mes venció sin pagar. HISTÓRICA = sin PDP este mes y la última PDP de los 6 meses anteriores venció sin pagar. NO = cualquier otro caso. Marcar DEL MES e HISTÓRICA junta las dos bases usuales de PDP caídas.',
     N'score.GestionCliente.EstadoPdp + score.PdpAnteriorCliente.EstadoPdpAnterior', N'Cada actualización de la cartera (datos hasta ayer)', 1)
) AS s (Codigo, Etiqueta, Abreviatura, Grupo, TipoFiltro, Origen, ColumnaOrigen, OrdenValores, Descripcion, Fuente,
        Actualizacion, TodasLasCarteras)
ON t.Codigo = s.Codigo
WHEN MATCHED THEN UPDATE SET Etiqueta = s.Etiqueta, Abreviatura = s.Abreviatura, Grupo = s.Grupo,
     TipoFiltro = s.TipoFiltro, Origen = s.Origen, ColumnaOrigen = s.ColumnaOrigen, OrdenValores = s.OrdenValores,
     Descripcion = s.Descripcion, Fuente = s.Fuente, Actualizacion = s.Actualizacion, TodasLasCarteras = s.TodasLasCarteras
WHEN NOT MATCHED THEN INSERT (Codigo, Etiqueta, Abreviatura, Grupo, TipoFiltro, Origen, ColumnaOrigen, OrdenValores,
     Descripcion, Fuente, Actualizacion, TodasLasCarteras)
     VALUES (s.Codigo, s.Etiqueta, s.Abreviatura, s.Grupo, s.TipoFiltro, s.Origen, s.ColumnaOrigen, s.OrdenValores,
             s.Descripcion, s.Fuente, s.Actualizacion, s.TodasLasCarteras);
PRINT 'Catálogo: campo PDP_CAIDA listo.';
GO

/* =====================================================================================
   BLOQUE 3 · Control (solo lectura). Las tres columnas «Dif» deben salir en 0.
   ===================================================================================== */
;WITH cli AS (
    SELECT IdCartera, DNI, MAX(PdpCaida) AS PdpCaida, MAX(EstadoPdp) AS EstadoPdp,
           MAX(EstadoPdpAnterior) AS EstadoPdpAnterior
    FROM score.vw_BaseTrabajo
    GROUP BY IdCartera, DNI
)
SELECT IdCartera,
       SUM(CASE WHEN PdpCaida = N'DEL MES' THEN 1 ELSE 0 END)   AS DelMes,
       SUM(CASE WHEN PdpCaida = N'HISTÓRICA' THEN 1 ELSE 0 END) AS Historica,
       SUM(CASE WHEN PdpCaida = N'NO' THEN 1 ELSE 0 END)        AS No,
       SUM(CASE WHEN PdpCaida IS NULL THEN 1 ELSE 0 END)        AS SinGestion,
       SUM(CASE WHEN PdpCaida = N'DEL MES' THEN 1 ELSE 0 END)
         - SUM(CASE WHEN EstadoPdp = N'CAÍDA' THEN 1 ELSE 0 END)                                      AS DifDelMes,
       SUM(CASE WHEN PdpCaida = N'HISTÓRICA' THEN 1 ELSE 0 END)
         - SUM(CASE WHEN EstadoPdp = N'SIN PDP' AND EstadoPdpAnterior = N'CAÍDA' THEN 1 ELSE 0 END) AS DifHistorica,
       SUM(CASE WHEN PdpCaida IS NULL THEN 1 ELSE 0 END)
         - SUM(CASE WHEN EstadoPdp IS NULL THEN 1 ELSE 0 END)                                        AS DifSinGestion
FROM cli
GROUP BY IdCartera
ORDER BY IdCartera;
GO
