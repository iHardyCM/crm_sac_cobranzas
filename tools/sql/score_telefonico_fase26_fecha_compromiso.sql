/* =====================================================================================
   Score telefónico · Fase 26 · Fecha del compromiso en «Gestión cliente» (11/12/2026)

   Pedido (Hardy, 11/12/2026): trabajando PDP caídas, saber qué fecha de compromiso tuvo la promesa
   (sobre todo las de este mes) para poder evitar las que siguen dentro de los días de respeto.

   Qué PDP se toma (la misma que usa «PDP caída», fase 24):
     - si el cliente tiene PDP este mes: su última PDP del mes      (score.GestionCliente.FechaCompromiso)
     - si no tiene PDP este mes: su última PDP de los 6 meses previos (score.PdpAnteriorCliente.FechaCompromiso)
     - sin PDP en ninguno: vacío.
   Los datos ya existen (se arman en cada actualización, datos hasta ayer): solo se exponen en la vista.

   Campos nuevos en «Gestión cliente»:
     FECHA_COMPROMISO  Fecha de compromiso de la PDP   (FECHA: se filtra por año-mes)
     DIAS_COMPROMISO   Días desde el compromiso        (RANGO: hoy − fecha de compromiso, en días;
                       «Aún no vence» = hoy o después; 1 a 7 día por día; luego 8–15, 16–30, 31–60, 61+)
       Los días se calculan con la fecha de HOY al consultar (la vista), no con la del armado.
       Ejemplo: respeto de 5 días → desmarcar «Aún no vence» y 1 a 5.

   1. score.vw_BaseTrabajo: + FechaCompromisoPdp, DiasDesdeCompromiso (sobre la vista instalada, como las
      fases 16, 17 y 24; usa gc y pa, que la vista ya tiene: no agrega JOIN).
   2. Catálogo: los dos campos.
   3. Control (solo lectura).
   No borra ni cambia datos. Se puede ejecutar más de una vez.
   ===================================================================================== */
USE CobAuto;
GO

/* =====================================================================================
   BLOQUE 1 · vw_BaseTrabajo: + FechaCompromisoPdp, DiasDesdeCompromiso
   ===================================================================================== */
DECLARE @v NVARCHAR(MAX) = OBJECT_DEFINITION(OBJECT_ID('score.vw_BaseTrabajo'));
IF @v IS NULL THROW 52601, 'No existe score.vw_BaseTrabajo.', 1;
IF CHARINDEX(N'AS FechaCompromisoPdp', @v) > 0
    PRINT 'vw_BaseTrabajo ya tiene FechaCompromisoPdp: no se cambia.';
ELSE
BEGIN
    IF CHARINDEX(N'score.PdpAnteriorCliente', @v) = 0
        THROW 52602, 'vw_BaseTrabajo no tiene la PDP anterior (fase 16). No se cambió nada.', 1;
    DECLARE @c1 INT = CHARINDEX(N'gc.EstadoPdp,', @v);
    IF @c1 = 0
        THROW 52603, 'No se encontró el punto de inserción en vw_BaseTrabajo (gc.EstadoPdp,). No se cambió nada.', 1;
    DECLARE @cols NVARCHAR(MAX) = N'
       -- fase 26 · fecha de compromiso de la PDP (la del mes; si no hay, la de los 6 meses previos)
       CASE WHEN gc.DNI IS NULL THEN NULL
            WHEN gc.EstadoPdp <> N''SIN PDP'' THEN gc.FechaCompromiso
            ELSE pa.FechaCompromiso END AS FechaCompromisoPdp,
       DATEDIFF(DAY, CASE WHEN gc.DNI IS NULL THEN NULL
                          WHEN gc.EstadoPdp <> N''SIN PDP'' THEN gc.FechaCompromiso
                          ELSE pa.FechaCompromiso END, CAST(GETDATE() AS DATE)) AS DiasDesdeCompromiso,
       ';
    SET @v = STUFF(@v, @c1, 0, @cols);
    DECLARE @vc INT = CHARINDEX(N'CREATE', @v), @vv INT = CHARINDEX(N'VIEW', @v);
    SET @v = STUFF(@v, @vc, @vv - @vc, N'CREATE OR ALTER ');
    EXEC sys.sp_executesql @v;
    PRINT 'vw_BaseTrabajo: agregadas FechaCompromisoPdp y DiasDesdeCompromiso.';
END;
GO

/* =====================================================================================
   BLOQUE 2 · Catálogo (Gestión cliente)
   ===================================================================================== */
MERGE score.Campo AS t
USING (VALUES
    (N'FECHA_COMPROMISO', N'Fecha de compromiso de la PDP', N'FCOMP', N'GESTION_CLIENTE', N'FECHA', N'TRABAJO',
     N'FechaCompromisoPdp', NULL,
     N'Fecha de compromiso de la última PDP del mes; si el cliente no tiene PDP este mes, la de su última PDP de los 6 meses anteriores (la misma que usa «PDP caída»).',
     N'score.GestionCliente.FechaCompromiso / score.PdpAnteriorCliente.FechaCompromiso ← siscob.dbo.COMPROMISO',
     N'Cada actualización de la cartera (datos hasta ayer)', 1),
    (N'DIAS_COMPROMISO', N'Días desde el compromiso', N'DCOMP', N'GESTION_CLIENTE', N'RANGO', N'TRABAJO',
     N'DiasDesdeCompromiso', NULL,
     N'Días entre la fecha de compromiso de la PDP y hoy. «Aún no vence» = vence hoy o después. Para respetar N días después del vencimiento, desmarca «Aún no vence» y del 1 al N.',
     N'score.GestionCliente.FechaCompromiso / score.PdpAnteriorCliente.FechaCompromiso ← siscob.dbo.COMPROMISO',
     N'La fecha de la PDP, en cada actualización; los días, con la fecha de hoy', 1)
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
PRINT 'Catálogo: FECHA_COMPROMISO y DIAS_COMPROMISO listos.';
GO

/* =====================================================================================
   BLOQUE 3 · Control (solo lectura): PDP caídas por días desde el compromiso, por cartera
   ===================================================================================== */
;WITH cli AS (
    SELECT IdCartera, DNI, MAX(PdpCaida) AS PdpCaida, MAX(FechaCompromisoPdp) AS FechaCompromiso,
           MAX(DiasDesdeCompromiso) AS Dias
    FROM score.vw_BaseTrabajo
    GROUP BY IdCartera, DNI
)
SELECT IdCartera, PdpCaida,
       CASE WHEN Dias IS NULL THEN N'(sin fecha)' WHEN Dias < 1 THEN N'Aún no vence'
            WHEN Dias <= 7 THEN CONVERT(NVARCHAR(10), Dias) WHEN Dias <= 15 THEN N'8–15'
            WHEN Dias <= 30 THEN N'16–30' WHEN Dias <= 60 THEN N'31–60' ELSE N'61+' END AS DiasDesdeCompromiso,
       COUNT(*) AS Clientes, MIN(FechaCompromiso) AS Desde, MAX(FechaCompromiso) AS Hasta
FROM cli
WHERE PdpCaida IN (N'DEL MES', N'HISTÓRICA')
GROUP BY IdCartera, PdpCaida,
         CASE WHEN Dias IS NULL THEN N'(sin fecha)' WHEN Dias < 1 THEN N'Aún no vence'
              WHEN Dias <= 7 THEN CONVERT(NVARCHAR(10), Dias) WHEN Dias <= 15 THEN N'8–15'
              WHEN Dias <= 30 THEN N'16–30' WHEN Dias <= 60 THEN N'31–60' ELSE N'61+' END
ORDER BY IdCartera, PdpCaida, MIN(ISNULL(Dias, 99999));
GO
