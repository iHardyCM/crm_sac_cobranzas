/* =====================================================================================
   Generador de bases · RANGO DE CAMPAÑA en todas las carteras con campaña          (14/12/2026)
   Base: CobAuto. Ejecutar por bloques, en el orden indicado.

   Decisiones de Hardy (14/12/2026)
     - Carteras: 112, 117, 124, 132, 137, 144, 148. Vigentes 126/128/133 no (su campaña es el capital).
     - Escala única (dashboard de Analytics + 20 mil a más):
         1. [0 - 199.99] · 2. [200 - 499.99] · 3. [500 - 999.99] · 4. [1000 - 1499.99] · 5. [1500 - 2499.99]
         6. [2500 - 3499.99] · 7. [3500 - 4999.99] · 8. [5000 - 9999.99] · 9. [10000 - 19999.99]
         10. [20000 - +[ · 0. SIN INFORMACION
       Cambia el tramo «9. [10000 - +[» de 124/144: pasa a 9 (10000 - 19999.99) y 10 (20000 a más).
     - MiBanco (112): campaña SISCOB = CEILING(SAL_PRE × (1.20 − descuento)).

   Dónde se calcula
     En el CRM (app/services/rango_campania_service.py), con la MISMA regla de campaña que las descargas del
     generador (generador_descargas.CAMPANIA_MARCADOR). Por eso se retira el procedimiento SQL de 124/144
     (score.sp_SegmentoRangoCampanaCastigo): con los dos, el job de la noche volvería a cargar la escala antigua.
     score.sp_DespuesDeArmar no se toca: solo llama a ese procedimiento si existe (OBJECT_ID).

   Cuándo se recalcula
     - Botón «Actualizar» del generador (cada cartera de la lista).
     - En el servidor, cada 5 minutos revisa si alguna cartera tuvo una actualización OK más nueva que su rango
       (job de la mañana incluido). Requiere RANGO_CAMPANA_AUTOMATICO=1 en el .env del servidor.

   ORDEN
     1. Bloque 1 (solo lectura).
     2. Bloque 2: retira el procedimiento antiguo.
     3. Subir el código, poner RANGO_CAMPANA_AUTOMATICO=1 en el .env del servidor y reiniciar el CRM.
        En menos de 5 minutos se cargan las 7 carteras (o pulsar «Actualizar» en una).
     4. Bloque 3 (solo lectura): verificación.
   ===================================================================================== */
USE CobAuto;
GO

/* ---------- Bloque 1 · Previo (solo lectura) ---------- */
-- 1a. Las 7 carteras deben estar en EntidadCartera (si falta una, el CRM no la carga y lo dice en el log)
SELECT v.IdCartera, ec.IdEntidad,
       CASE WHEN ec.IdEntidad IS NULL THEN 'FALTA en ControlCobranza.bl.EntidadCartera' ELSE 'OK' END AS Estado
FROM (VALUES (112), (117), (124), (132), (137), (144), (148)) AS v (IdCartera)
LEFT JOIN ControlCobranza.bl.EntidadCartera AS ec ON ec.IdCartera = v.IdCartera
ORDER BY v.IdCartera;

-- 1b. Rango vigente hoy (124/144 deberían salir con Archivo «SP · Desarrollo...», el procedimiento antiguo)
SELECT k.IdCartera, k.IdCarga, k.Periodo, k.Archivo, k.ClientesCargados, k.Usuario, k.FechaCarga
FROM score.SegmentoCarga AS k
WHERE k.Segmento = N'Rango campaña' AND k.Estado = 'VIGENTE'
ORDER BY k.IdCartera;

-- 1c. Nada debe chocar con el código o la abreviatura (0 filas)
SELECT 'Abreviatura RCAMP usada por otro campo' AS Problema, Codigo AS Detalle
FROM score.Campo WHERE Abreviatura = 'RCAMP' AND Codigo <> 'RANGO_CAMPANA'
UNION ALL
SELECT 'RANGO_CAMPANA sale de otra tabla', CONCAT(IdCartera, ' · ', Tabla)
FROM score.CampoCartera WHERE Campo = 'RANGO_CAMPANA' AND Tabla <> N'score.SegmentoCliente'
UNION ALL
SELECT 'RANGO_CAMPANA con otro origen', Fuente
FROM score.Campo WHERE Codigo = 'RANGO_CAMPANA' AND ISNULL(Fuente, '') NOT LIKE N'score.SegmentoCliente%';
GO

/* ---------- Bloque 2 · Retirar el procedimiento SQL de 124/144 ---------- */
IF OBJECT_ID(N'score.sp_DespuesDeArmar', N'P') IS NOT NULL
   AND OBJECT_DEFINITION(OBJECT_ID(N'score.sp_DespuesDeArmar')) LIKE N'%sp_SegmentoRangoCampanaCastigo%'
   AND OBJECT_DEFINITION(OBJECT_ID(N'score.sp_DespuesDeArmar')) NOT LIKE N'%OBJECT_ID(N''score.sp_SegmentoRangoCampanaCastigo''%'
    THROW 51300, 'sp_DespuesDeArmar llama al rango sin revisar si existe: no borrar el procedimiento, avisar.', 1;

IF OBJECT_ID(N'score.sp_SegmentoRangoCampanaCastigo', N'P') IS NOT NULL
    DROP PROCEDURE score.sp_SegmentoRangoCampanaCastigo;

SELECT CASE WHEN OBJECT_ID(N'score.sp_SegmentoRangoCampanaCastigo', N'P') IS NULL
            THEN 'Retirado: el rango de campaña lo calcula el CRM' ELSE 'SIGUE INSTALADO' END AS Estado;
GO

/* ---------- Bloque 3 · Verificación (después de reiniciar el CRM) ---------- */
-- 3a. Una carga vigente por cartera, hecha por el CRM y posterior a su última actualización
SELECT a.IdCartera, a.UltimaActualizacion, k.IdCarga, k.FechaCarga, k.Usuario, k.ClientesCargados, k.Archivo,
       CASE WHEN k.IdCarga IS NULL THEN 'SIN RANGO'
            WHEN k.Archivo NOT LIKE N'CRM · rango_campania%' THEN 'CARGA ANTIGUA (SQL)'
            WHEN k.FechaCarga < a.UltimaActualizacion THEN 'PENDIENTE (anterior a la actualización)'
            ELSE 'OK' END AS Estado
FROM (SELECT IdCartera, MAX(Fin) AS UltimaActualizacion FROM score.ActualizacionCartera
      WHERE Estado = 'OK' AND Modo = 'REAL' AND IdCartera IN (112, 117, 124, 132, 137, 144, 148)
      GROUP BY IdCartera) AS a
LEFT JOIN score.SegmentoCarga AS k
       ON k.IdCartera = a.IdCartera AND k.Segmento = N'Rango campaña' AND k.Estado = 'VIGENTE'
ORDER BY a.IdCartera;

-- 3b. Clientes por tramo y cartera (comparar SIN INFORMACION entre carteras: si es alto, revisar la asignación)
SELECT k.IdCartera, s.Valor AS Rango, COUNT(*) AS Clientes,
       CAST(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY k.IdCartera) AS DECIMAL(5, 1)) AS Pct
FROM score.SegmentoCarga AS k
INNER JOIN score.SegmentoCliente AS s ON s.IdCarga = k.IdCarga AND s.Campo = 'RANGO_CAMPANA'
WHERE k.Segmento = N'Rango campaña' AND k.Estado = 'VIGENTE'
GROUP BY k.IdCartera, s.Valor
ORDER BY k.IdCartera, TRY_CONVERT(INT, LEFT(s.Valor, CHARINDEX('.', s.Valor) - 1)) DESC;

-- 3c. Lo que lee el generador: clientes del último score con rango (debe coincidir con ClientesCargados)
SELECT IdCartera, COUNT(DISTINCT DNI) AS ClientesConRango
FROM score.vw_DatoCliente
WHERE Campo = 'RANGO_CAMPANA'
GROUP BY IdCartera
ORDER BY IdCartera;
GO
