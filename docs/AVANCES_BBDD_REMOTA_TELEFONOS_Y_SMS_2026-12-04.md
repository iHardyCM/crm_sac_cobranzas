# BBDD remota, teléfonos y respuestas SMS: estado del proyecto

**Fecha:** 4 de diciembre de 2026.  
**Alcance:** búsqueda mensual de teléfonos por documento en la instancia SQL del escritorio remoto; publicación para SISCOB, Consulta Teléfonos y marcador; conciliación de respuestas SMS de Mowa con gestiones de SISCOB.

Este documento distingue el proceso que hoy ejecuta el equipo, los hechos comprobados en archivos y código, los cambios locales preparados y las verificaciones que aún faltan en los servicios reales. **La integración de búsqueda de teléfonos desde el CRM no está implementada ni desplegada. Los cambios de Respuestas SMS tampoco están desplegados ni validados contra SQL/Mowa reales.**

## 1. BBDD del escritorio remoto: proceso actual

La captura de SSMS entregada por el usuario muestra la instancia `BIZNES-ADM-227\SQLEXPRESS`. El escritorio remoto está dentro de la red de la empresa. Esa observación no demuestra que el backend del CRM use hoy la misma instancia ni que la laptop tenga una conexión SQL directa a ella; la configuración efectiva del backend depende de su entorno de ejecución.

| Paso actual | Fuente o destino | Estado de la evidencia |
| --- | --- | --- |
| Llega la asignación mensual. Los analistas cargan DNI; a veces vacían la tabla y otras agregan filas. | `base3.dbo.dni` en la instancia del escritorio remoto | Descrito por el usuario y confirmado como entrada del SP adjunto. |
| Se ejecuta la búsqueda. | `master.dbo.SP_BUSQUEDA_FONO`, sin parámetros de cartera o lote | Confirmado en el texto del SP adjunto. |
| El SP une fuentes históricas de operadores y otras bases, filtra y deduplica números. | Bases `claro_*`, `movistar_*`, `entel_*`, `base2`–`base9`, `bases`, entre otras | Confirmado en el texto del SP y su plan. No implica que todas esas fuentes sean actuales o equivalentes. |
| El resultado se lleva a Excel y se sube a SISCOB. | Importación operativa de SISCOB | Flujo descrito por el usuario; no se verificó la pantalla, procedimiento ni tabla exacta que recibe esa importación. |
| Los agentes consultan teléfonos activos y la operación arma el marcador predictivo. | Consulta Teléfonos y generador de bases | Necesidad operativa indicada por el usuario; las fuentes de ambos módulos se describen abajo. |

**Problema de concurrencia observado:** cuando llega una segunda cartera mientras corre la primera búsqueda, el equipo espera a terminarla para cargar y buscar la siguiente. El SP lee una única tabla compartida `base3.dbo.dni` y no acepta identificador de lote o cartera. Por tanto, dos cargas simultáneas podrían mezclar sus DNI y resultados si se reutiliza esa tabla. No se ha demostrado que un bloqueo SQL sea la causa de la espera: las tablas temporales `#...` del SP son propias de cada sesión. La serialización puede ser una decisión operativa necesaria para proteger esa entrada compartida.

**Contrato de salida del SP:** `IDCLIENTE`, `TELEFONO`, `ORIGEN`, `TIPOCONTACTO`, `PRIORIDAD`. En el SP, `IDCLIENTE` sale del campo `RUC_DNI` de las fuentes; **es el documento, no se ha comprobado que sea `SISCOB.dbo.CLIENTE.IdCliente`**. Antes de cargarlo en otra tabla hay que resolver el cliente de la cartera y conservar el DNI original. El SP recorta números largos a los últimos nueve dígitos, deduplica por documento y teléfono, y excluye números no móviles o de relleno.

### Medición de la ejecución entregada

La captura de SSMS informó **597 teléfonos para menos de 200 clientes** y `00:12:57` en la interfaz. El plan de ejecución real adjunto corresponde a una ejecución de aproximadamente **13 minutos**:

| Medida del plan | Valor | Lectura |
| --- | ---: | --- |
| Primer `SELECT INTO #CONSOLIDADO_FONO` | 784 069 ms | Concentra prácticamente toda la duración del SP. |
| CPU de ese paso | 326 284 ms | Hubo trabajo importante de procesamiento además de lectura. |
| Espera `PAGEIOLATCH_SH` | 467 214 ms; 200 995 esperas | Predominó la espera por páginas leídas desde almacenamiento. |
| Operadores `Table Scan` en el plan | 220 | Hay muchas lecturas completas de tablas; no son 220 tablas distintas. |
| `UNION ALL` en el texto del SP | 107 | La consulta incorpora un número grande de ramas históricas. |
| Pasos temporales siguientes | 2–5 ms cada uno; salida final 746 ms | La formación posterior de `#FONOS_ACTIVOS`, `#FONOS_LARGO` y `#FONOS_VALIDOS` no explicó el tiempo principal de esta ejecución. |

Entre los mayores scans observados están `base5.dbo.movistar_202306_totalm` (25,0 millones de filas), `base3.dbo.claro_202306_total` (23,4 millones) y `movistar_2024.dbo.Movistar_202410` (19,5 millones). El plan sugiere un índice para la primera de esas tablas con impacto estimado de 14,53 %; **eso es una sugerencia del optimizador, no una autorización para crear el índice**. También hay comparaciones del tipo `REPLACE(columna_documento, '"', '') = B.dni`, que deben revisarse al medir alternativas porque transforman el documento durante el cruce.

La evidencia apunta a optimizar primero la búsqueda en fuentes grandes y a revisar qué fuentes históricas siguen siendo necesarias. Cualquier sustitución debe comparar resultados por documento, teléfono, origen, tipo y prioridad contra la ejecución de referencia; reducir el tiempo sin esa equivalencia podría quitar números útiles para la operación.

### Fuentes que hoy usa el CRM

El módulo existente de [Consulta Teléfonos](../app/services/telefonos_service.py) lee `DESARROLLO.dbo.TEMP_TELEFONOS`; su [ruta](../app/api/routes_telefonos.py) exige sesión y acota carteras en el backend. El [universo del generador](../tools/sql/score_telefonico_fase3.sql) parte de clientes activos de `siscob.dbo.Cliente` y móviles de `siscob.dbo.telefonos`. **Son rutas de datos diferentes:** una carga a SISCOB no prueba por sí sola que la vista de Consulta Teléfonos se actualizó, y una fila visible en `TEMP_TELEFONOS` no prueba que entró al universo del marcador.

Además, la investigación de [SIP y el universo telefónico](HALLAZGOS_SEGMENTOS_SCORE_SIP_2026-12-04.md) documenta una diferencia observada entre `TELEFONOS` de SISCOB de producción y la copia local `siscob.dbo.telefonos`. En ese caso el job SQL Agent `telefono` era el mecanismo de sincronización relevante y no había sido ejecutado como parte de la investigación. Es una dependencia que debe comprobarse para cualquier nueva publicación; **no se asume que esa diferencia afecte por igual a todas las carteras**.

### Acceso propuesto desde la laptop y flujo objetivo

La ruta propuesta es **laptop → CRM → servicio backend autorizado → SQL de búsqueda**, con el CRM como punto de carga, seguimiento y descarga. La cercanía de red del escritorio remoto hace viable estudiar esta conexión, pero aún faltan comprobar el endpoint TCP de SQL Express, permisos de la cuenta de servicio, rendimiento y método aprobado de publicación. No se requieren credenciales SQL en el navegador ni en un archivo exportado.

1. Registrar cada nueva cartera/asignación como un **lote identificado** (`LoteId`, cartera, período, usuario y DNI de entrada) sin vaciar una tabla global. Validar duplicados y dejar constancia de si el lote reemplaza o añade información.
2. Ejecutar la búsqueda usando únicamente los DNI de ese lote. Cada ejecución debe guardar estado, tiempos, errores y resultado por lote; limitar la concurrencia según una medición real del servidor.
3. Mostrar al analista la cobertura por DNI, números encontrados y descartados, y permitir la descarga del resultado con su origen. Comparar el nuevo motor contra los 597 registros de referencia y otros lotes representativos antes de reemplazar el SP.
4. Publicar los números mediante el proceso aprobado de SISCOB. Comprobar por DNI + cartera + teléfono qué llegó a SISCOB de producción, a la copia que usa el generador y a `TEMP_TELEFONOS`, según el contrato real de cada destino.
5. Solo después de esas comprobaciones, habilitar los números en Consulta Teléfonos y en la siguiente construcción de bases del marcador, conservando origen y auditoría. La prioridad u otras reglas de selección no se redefinen en este documento.

Esto es **diseño propuesto, no implementación existente**. No se ha creado una tabla de lotes, un endpoint de carga, una conexión nueva a `base3`, un importador a SISCOB ni un job de publicación. Tampoco se ha instalado ningún índice ni modificado el SP remoto.

## 2. Respuestas SMS de Mowa: avances locales

El flujo de carga actual guarda campañas y respuestas en `CobAuto.dbo.CRM_SMS_CAMPANA`, `CobAuto.dbo.CRM_SMS_RESPUESTA` y su bitácora `CRM_SMS_SINCRONIZACION` ([definición SQL](../tools/sql/crear_respuestas_sms.sql)). La respuesta se identifica por cuenta, campaña e ID de respuesta; el DNI y la cartera se obtienen del SMS enviado que originó la respuesta. El corte de respuestas configurado empieza el **1 de noviembre de 2026** y las campañas se revisan durante **60 días** desde su creación ([sincronizador](../app/services/respuestas_sms_sync.py)). Una respuesta tardía de una campaña ya retirada podría faltar: por ello aún no se puede afirmar cobertura universal de Mowa.

El Excel del supervisor para `COMPGRUPAL`, campaña `1112079`, del 2 de diciembre contiene **43 respuestas**: 26 marcadas por Mowa como «No Atendido» y 17 como «Atendido por automatización». Esas etiquetas del proveedor no equivalen al estado de atención del CRM. La tarjeta «Clientes sin atender» cuenta clientes activos únicos con al menos un SMS pendiente; no cuenta todas las respuestas del proveedor.

En el código local preparado:

- [La clasificación](../app/services/respuestas_mowa_service.py) vincula por DNI y cartera, conserva solo clientes activos vinculados en la vista operativa y busca la **primera gestión posterior a cada respuesta** del mismo cliente, cartera y teléfono. Antes se tomaba la última gestión general del cliente, que podía pertenecer a otro número. Si no hay hora de recepción, el móvil no se puede normalizar o hay una gestión del mismo día sin hora, el estado queda `SIN_VERIFICAR`.
- `CEF`, `CNE` y `NOC` provienen de `SISCOB.dbo.Indicador.TipoContacto`; se conserva el texto de `GESTION` y la descripción del indicador. El filtro de **primera gestión NOC** permite revisar esa conversación como oportunidad posterior, sin convertir automáticamente un NOC en contacto efectivo.
- La [vista](../frontend/views/respuestas_mowa.html) abre en «Todos» para incluir respuestas atendidas y pendientes de clientes activos. La tarjeta de pendientes sigue abriendo el trabajo sin gestión posterior. El [Excel](../app/services/respuestas_mowa_export.py) lleva tipo, indicador, gestión y filtro aplicado.
- El [diagnóstico de COMPGRUPAL](../tools/sql/diagnostico_respuestas_sms_compgrupal_20261203.sql) es de solo lectura: revisa última sincronización, campaña, respuestas guardadas, vínculo con cliente activo y clasificación agregada por primera gestión. No devuelve DNI, teléfono ni texto del SMS.

**Pruebas locales:** 33 pruebas Python de clasificación/exportación, 7 pruebas focalizadas de la tabla SMS y la prueba frontend Node pasaron. No se completó la suite de rutas asíncronas. La conexión de solo lectura `SELECT 1` desde este equipo al SQL configurado para el CRM falló con ODBC **`08001`**; esto no prueba que la instancia de búsqueda del escritorio remoto sea inaccesible. Tampoco se obtuvo prueba de integración con Mowa real. Por ello no están comprobados en producción el esquema, los tiempos de la consulta nueva ni que las 43 respuestas del Excel estén efectivamente guardadas y visibles.

## 3. Verificaciones para cerrar el trabajo

| Prioridad | Comprobación | Evidencia necesaria |
| --- | --- | --- |
| 1 | Ejecutar en SSMS el [diagnóstico COMPGRUPAL](../tools/sql/diagnostico_respuestas_sms_compgrupal_20261203.sql) y cotejar Mowa → CobAuto → cliente activo → gestión. | Resultados de los seis bloques. `43` filas guardadas y 43 IDs distintos serían una condición necesaria, **no una prueba suficiente de identidad fila por fila**. |
| 2 | Confirmar si Mowa puede entregar respuestas después de los 60 días de una campaña y si existen campañas antiguas activas. | Casos reales y política de retención del proveedor; entonces definir revisión de cola histórica sin saturar el servidor. |
| 3 | Comprobar desde el backend del CRM la conectividad a la instancia de búsqueda y el proceso exacto de importación SISCOB. | Endpoint y cuenta de servicio autorizados; contrato de carga y tablas afectadas. No registrar contraseñas en esta documentación. |
| 4 | Perfilar el SP por fuentes, índices y lecturas, y probar un lote de referencia aislado. | Tiempo, lecturas, waits, filas por fuente y comparación completa del resultado antes/después. |
| 5 | Verificar las dos salidas operativas después de una carga de prueba. | Mismo DNI + cartera + teléfono en SISCOB, `TEMP_TELEFONOS` y universo del generador, con estado de sincronización y razones de descarte. |
| 6 | Revisar el cambio SMS en el servidor antes de desplegar. | Consulta SQL real, duración con volumen de producción, seguridad por cartera y recuento contra la exportación de Mowa. |

## 4. Procedencia de los adjuntos

Los archivos originales están fuera del repositorio y no se copiaron aquí. Sus huellas permiten identificar exactamente la versión analizada:

| Archivo entregado | SHA-256 |
| --- | --- |
| `Texto pegado.txt` (`ALTER PROCEDURE master.dbo.SP_BUSQUEDA_FONO`) | `159FE247FC56C93DA1171EEC33760EE11627D6D561FD368230010C9C7DBADA85` |
| `plan.sqlplan` (plan de ejecución real) | `B3D0A7355F9046030E505A5F9EDB449E523A05EAC38752BDB64520F7A911A370` |

Las cifras del plan corresponden a **esa ejecución**, no a una medición repetida. Este documento no modifica ni instala nada en la BBDD remota.
