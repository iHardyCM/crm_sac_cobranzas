# Pendientes para Codex · Bandeja SMS con estados (04/12/2026)

Escrito por Claude. Lee todo antes de tocar código. Reglas: las de la sección 0 de
`docs/PENDIENTES_CODEX_ZONAS_Y_ALERTAS.md` (CRLF, `?v=` por SHA-1, pruebas con cada cambio, textos en español).

## 1. Qué cambió (backend, ya hecho por Claude; no cambies sus reglas)
**Problema reportado:** al agente se le "borraban" de la bandeja los clientes asignados en cuanto los gestionaba,
incluso con un NOC. La bandeja solo mostraba pendientes.

**Reglas acordadas con Hardy:**
- Por cada respuesta se toma la **mejor gestión SISCOB posterior** en el mismo cliente, cartera y teléfono:
  CEF > CNE > otro tipo > NOC (antes se tomaba la primera).
- Estado de la respuesta:
  - `ATENDIDA`: hay CEF, CNE u otro contacto posterior;
  - `INTENTADA`: solo hay NOC posteriores (`intentos_noc` = cuántos);
  - `RESPONDIDA_SMS`: no hay gestión, pero el agente respondió por SMS **desde el CRM** (tabla nueva
    `CobAuto.dbo.CRM_SMS_ENVIO`, `tools/sql/respuestas_sms_fase2_envios.sql`). Falta registrar la gestión;
  - `PENDIENTE`: nada después de la respuesta;
  - `SIN_VERIFICAR`, `SIN_VINCULAR`, `INACTIVO`: igual que antes.
- **Estado del cliente = estado de su respuesta más reciente.** Si vuelve a responder después de ser atendido,
  vuelve a "Por atender".
- **Por atender** = `PENDIENTE` + `INTENTADA` + `RESPONDIDA_SMS`. Antes solo `PENDIENTE`: los contadores de
  "sin atender" suben porque los NOC dejan de contarse como atendidos.
- **Atendidos** se siguen mostrando al agente mientras sigan asignados.
- Un SMS enviado desde la plataforma web de Mowa no pasa por el CRM: no se ve. Para que cuente, el agente
  registra la gestión en SISCOB.

## 2. Contrato de la API (lo que ya devuelve)
- **Filas de respuesta** (`/consultar`, `/recibidas`, grupos de todas las rutas): campos nuevos
  `intentos_noc`, `gestiones_posteriores`, `respuesta_crm` (fecha ISO o null), `respuesta_crm_usuario`.
  `estado` puede ser `INTENTADA` o `RESPONDIDA_SMS`.
- **`GET /respuestas-mowa/bandeja`:**
  - `grupos`: clientes por atender del agente; cada grupo trae `estado` (`PENDIENTE` | `INTENTADA` | `RESPONDIDA_SMS`)
    y sus respuestas no atendidas;
  - `por_estado`: `{"PENDIENTE": n, "INTENTADA": n, "RESPONDIDA_SMS": n}`;
  - `atendidos`: clientes atendidos que siguen asignados (estado `ATENDIDA`, todas sus respuestas, el más reciente primero);
  - `clientes_atendidos`.
- **`GET /respuestas-mowa/sin-atender`** y **`/sin-atender/detalle`:** agregan `por_estado`; los grupos traen `estado`.
- **`GET /respuestas-mowa/control-asignaciones`:** agrega `por_estado` y `atendidos_asignados`; cada agente trae
  `sin_gestion`, `intentados`, `respondidos_sms` y `atendidos` (además de `clientes`, que son los por atender).
- **`POST /respuestas-mowa/enviar`:** agrega `registrado` (true si quedó en `CRM_SMS_ENVIO`). Si es false, el SMS
  sí salió; solo no se podrá marcar como respondido.

## 3. Tareas
### S1 · Bandeja del agente (`frontend/js/respuestas_mowa.js`, vista de agente)
- Dos secciones: **Por atender** y **Atendidos** (`atendidos`), con sus conteos.
- En Por atender, una etiqueta por cliente:
  - `PENDIENTE` → "Sin gestión";
  - `INTENTADA` → "Intentado · NOC" + cantidad de intentos y hora de la última gestión (`gestion_posterior`);
  - `RESPONDIDA_SMS` → "Respondido por SMS · falta registrar gestión" + hora (`respuesta_crm`).
- En Atendidos: resultado (`gestion_posterior_tipo`), indicador, hora y texto de la gestión. Se puede seguir abriendo
  el historial y responder por SMS.
- Después de "Responder" con éxito, recargar la bandeja: el cliente debe pasar a "Respondido por SMS". Si `registrado`
  es false, avisar "El SMS se envió, pero no quedó registrado en el CRM".

### S2 · Vista general y supervisor
- Etiquetas (`etiquetaEstado` ~línea 1329): agregar `INTENTADA: "Intentada (NOC)"` y `RESPONDIDA_SMS: "Respondida por SMS"`.
- El cálculo de `grupo.estado` (~línea 937) y las tarjetas/filtros (~línea 949) deben reconocer los dos estados nuevos.
  Hoy, un grupo con solo `INTENTADA` quedaría sin estado.
- "Sin atender": mostrar el desglose `por_estado` (sin gestión / intentados NOC / respondidos por SMS).
- Control de asignaciones: columnas por agente `sin_gestion`, `intentados`, `respondidos_sms`, `atendidos`.

### S3 · Excel (opcional, sin urgencia)
- Hoja "Respuestas": columnas `intentos_noc` y `respuesta_crm`. Si cambias encabezados, ajusta las pruebas del export.

**Terminado cuando:** pruebas JS de la bandeja con los cuatro estados y prueba de que un grupo solo `INTENTADA`
tiene estado y etiqueta. Suite de `tests/test_respuestas_*` y `tests/test_asignaciones_sms.py` en verde.

**Despliegue:** el backend y la pantalla van juntos al servidor. Con el backend nuevo y la pantalla vieja, los
clientes `INTENTADA` o `RESPONDIDA_SMS` se verían sin etiqueta.

## 4. Notas de Codex
- S1 y S2 aplicadas en `respuestas_mowa.html`, `respuestas_mowa.js` y `respuestas_mowa.css`: bandeja con Por atender y Atendidos, paginación de atendidos, etiquetas de los estados nuevos, desglose por estado y cuatro columnas del control por agente.
- El envío exitoso desde la bandeja la recarga. Si `registrado=false`, se muestra el aviso de que salió el SMS pero no quedó registrado en el CRM. No se modificaron las reglas del backend.
- S3 (columnas adicionales del Excel) queda pendiente por ser opcional. Pruebas: 3 archivos JS de bandeja/control aprobados y 85 pruebas Python de Respuestas SMS/asignaciones aprobadas. No se ejecutó Mowa ni SISCOB reales.
- Suite completa `python -m pytest -q`: 630 aprobadas, 1 fallo ajeno a SMS (`test_ia_reporteria_cache.py`, atributo `_REPORTERIA_CACHE` ausente en `ia_audio_service.py`), 146 subpruebas aprobadas.

## 5. Revisión de Claude (04/12/2026): S1 y S2 aprobadas
- El estado del grupo sale de la respuesta más reciente (`grupo.estado = ultimo.estado`), igual que en el backend.
- `MOWA_POR_ATENDER` coincide con `POR_ATENDER` del backend; las etiquetas y el desglose `por_estado` también.
- El aviso con `registrado === false` y la recarga después de responder están bien.
- `?v=` de `respuestas_mowa.js` coincide con su SHA-1.
- S3 (Excel) queda para después. `test_ia_reporteria_cache.py` es ajena a SMS.

