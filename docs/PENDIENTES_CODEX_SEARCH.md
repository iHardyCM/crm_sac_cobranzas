# Pendientes para Codex · Search en el CRM (reemplazo de Search_complementario.exe)

Escrito por Claude el 04/12/2026. Lee este documento completo antes de tocar código.
Diseño completo y decisiones de Hardy: proyecto `crm_cobranzas`, `claude/diseno_search_complementario.md`.

## 0. Reglas
Son las de la sección 0 de `docs/PENDIENTES_CODEX_ZONAS_Y_ALERTAS.md`:
- no inventar datos, columnas ni tablas;
- no leer `.env`;
- archivos con CRLF;
- `?v=` por SHA-1;
- SQL autocontenido que corre Hardy;
- pruebas que acompañan cada cambio;
- permisos validados en el backend;
- versión para probar antes que la de producción;
- textos en español.

Además:
- **No cambies las reglas de `app/services/search_complementario.py`.** Están validadas contra la salida real del exe y contra el archivo de carga IBK de diciembre. Si algo no cuadra, anótalo al final y no lo "corrijas".
- **Los Excel de Search tienen datos personales.** No los copies al repositorio, a `tests/` ni a los logs. Las pruebas usan datos inventados, como `tests/test_search_complementario.py`.

## 1. Qué existe hoy
- **`app/services/search_complementario.py`** (sin base de datos):
  - `leer_search(contenido, archivo)` → `LecturaSearch`, con una tabla normalizada por hoja: `persona`, `telefono`, `familiar`, `direccion`, `empleo`, `vehiculo`, `propiedad`, `correo`, `ruc`, `sbs`, `sbs_detalle`. Trae `avisos` y `conteos()`;
  - `resumen_compatible(lectura)` → las 27 columnas del exe (`COLUMNAS_COMPATIBLES`);
  - `resumen_ampliado(lectura)` → lo compatible más los campos nuevos;
  - `candidatos_telefono(lectura)` y `exportar_telefonos(candidatos, opcion, meses, periodo_referencia, ya_cargados, excluir_ficticios)`, con las opciones `TODO` · `RECIENTES` · `ANTIGUOS` y 24 o 36 meses;
  - `leer_formato_carga`, `combinar_carga` y `a_excel`;
  - `unir_lecturas(lecturas)`: une los archivos de una carga. Search busca hasta 20 mil DNI por vez, así que una cartera grande llega en 3 o 4 archivos;
  - `partir_archivo(df, max_filas=20000)`: parte una descarga sin separar las filas de un mismo DNI;
  - `dni_por_buscar(dni_asignacion, ultima_busqueda, meses_vigencia, periodo_referencia, max_por_archivo)`: los DNI de la asignación nueva que hay que llevar a Search.
- **`tools/sql/search_complementario_fase1.sql`:** esquema `[search]` en CobAuto. **Hardy lo corrió el 04/12/2026: 14 tablas, 1 procedimiento y 3 vistas creados.** Contiene:
  - `Carga`: lo que sube el analista de una vez;
  - `Lote`: un archivo de la carga = un lote en la cola;
  - una tabla por hoja y `Resumen`;
  - `sp_TomarLote`;
  - las vistas `vw_CargaEstado`, `vw_LoteVigenteDni` y `vw_ResumenVigente`.
- **Problema que resolvemos:** varios analistas deben poder cargar a la vez sin esperar.

## 2. Tareas (en este orden)

### T1 · Guardar un lote en las tablas
Nuevo `app/services/search_lotes_service.py`:
- **`registrar_carga(archivos, usuario, descripcion=None, id_cartera=None)`:**
  - crea `search.Carga`;
  - por cada archivo, lo guarda en `uploads/search/<IdLote>_<nombre>` y crea un `search.Lote` con `IdCarga` y estado `EN_COLA`;
  - devuelve `IdCarga` y los `IdLote` **sin leer los Excel**: la respuesta tiene que ser inmediata. Cada archivo lo procesa un worker por separado, en paralelo.
- **`procesar_lote(id_lote, worker)`:**
  - lee el archivo con `leer_search` y guarda cada tabla en su `search.<Tabla>` con `IdLote` + `Orden`;
  - guarda `resumen_ampliado` en `search.Resumen`;
  - escribe `Conteos`, `Avisos` y `DniTotal` (JSON) y deja el estado en `LISTO`.
- **Avance:** actualiza `Etapa` y `Avance` en cada hoja.
- **Error:** el estado queda en `ERROR`, con el mensaje en `Error`, y no se borra lo cargado de otros lotes.
- **Inserción por lotes:** `fast_executemany`. ESSALUD trae unas 150 mil filas en un Search de 5 mil DNI.
- **Fechas:** se convierten a `DATE` con `pd.to_datetime(..., dayfirst=True, errors="coerce")`. Las que no se pueden convertir quedan NULL.
- **Columnas:** el mapeo nombre Python → columna SQL está en el script de la fase 1 (snake_case → PascalCase).

- **`lectura_de_carga(id_carga)`:**
  - arma un `LecturaSearch` por lote leyendo las tablas `search.*`, con los nombres de columna del módulo y su `orden`;
  - los une con `unir_lecturas` en el orden de `IdLote`;
  - así las exportaciones trabajan sobre la carga completa sin volver a leer los Excel. Los ficticios se detectan en toda la carga: con los archivos por separado, en una prueba real se perdían 4 de 77.

**Terminado cuando** las pruebas con un fake de conexión comprueban:
- el orden de los estados;
- que un error deja `ERROR`;
- que no se insertan filas de otro lote.

### T2 · Worker que no bloquea
- **Al iniciar la app,** un hilo de fondo con un pool de 2 workers (configurable) llama a `search.sp_TomarLote @Worker` cada 5 s. Si recibe un lote, ejecuta `procesar_lote`.
- **Si la app se reinicia** con lotes en `PROCESANDO`, se reclaman los de más de 30 minutos: vuelven a `EN_COLA`, salvo que lleven 3 intentos; entonces pasan a `ERROR`.
- **Versión para probar:** dentro de la app. Anota al final qué haría falta para correrlo como servicio aparte.

**Terminado cuando:**
- dos lotes registrados seguidos se procesan en paralelo (prueba con fakes);
- la ruta de subida responde antes de que termine el proceso.

### T3 · API `/search`
Nuevo `app/api/routes_search.py`. Todo exige sesión (`requiere_clave_definitiva`).
- **Acceso:** por permiso de vista nueva `search` en `app/core/permisos_vistas.py`. Hardy decide quién la tiene; no lo asumas.
- **Rutas:**
  - `POST /search/cargas`: sube uno o varios Excel (multipart) y devuelve `IdCarga` y los lotes;
  - `GET /search/cargas`: las cargas del usuario (`vw_CargaEstado`). Quien tiene visión global ve todas;
  - `GET /search/cargas/{id}`: estado de cada archivo (etapa, avance, conteos y avisos);
  - `GET /search/cargas/{id}/resumen.xlsx?modo=compatible|ampliado`: el compatible reemplaza al `primero_exc.xlsx` del exe. Va en un solo archivo;
  - `GET /search/cargas/{id}/telefonos.xlsx?opcion=TODO|RECIENTES|ANTIGUOS&meses=24|36&referencia=AAAAMM&excluir_ficticios=1`:
    - hoja de carga en el formato de carga y hoja de descartes con su motivo;
    - un solo archivo. El límite de 20 mil es de Search (DNI de entrada), no de las descargas. Si la importación a SISCOB tuviera un límite, se usa `partir_archivo`, que ya existe: confirmarlo con Hardy antes de partir;
    - la referencia por defecto es el mes en curso: en enero la ventana avanza sola;
  - `POST /search/cargas/{id}/telefonos-con-bi`: recibe uno o varios Excel de BI en formato de carga y devuelve el archivo combinado BI → Search (`combinar_carga`);
  - `POST /search/dni-por-buscar`: recibe los DNI de la asignación nueva (Excel con columna DNI o DOCUMENTO) y opcionalmente `meses_vigencia`. Devuelve un .zip con archivos .txt de hasta 20 mil DNI (límite de Search), sin cabecera y con un DNI por línea (`dni_por_buscar` + `dni_a_txt`), más un Excel con el motivo de cada DNI (`SIN_BUSQUEDA` o `BUSQUEDA_ANTIGUA`). La última búsqueda de cada DNI sale de `search.vw_LoteVigenteDni`.

**Terminado cuando** hay pruebas de rutas: sin sesión → 401, sin permiso → 403, parámetros inválidos → 400.

### T4 · Pantalla "Search"
`frontend/views/search.html` + `frontend/js/search.js` + `frontend/css/search.css`:
- zona para subir uno o varios Excel de una misma carga, con una descripción (p. ej. "IBK enero 2027");
- tabla de cargas con estado, archivos listos sobre el total y hora, que se refresca cada 5 s mientras haya archivos en cola o en proceso;
- bloque "Asignación nueva": subir los DNI y descargar los que hay que buscar en Search;
- por carga:
  - "Datos complementarios" (compatible o ampliado);
  - "Teléfonos", con selector Todo, Recientes o Antiguos, 24 o 36 meses, una casilla "Quitar ficticios" marcada por defecto, y el conteo de filas y DNI;
  - "Unir con BI" (subir el Excel de BI).
- Mostrar los avisos de la lectura, por ejemplo "6 filas con el sexo corrido (vienen así de Search)".
- Agregar la vista al menú (`app_layout.js`) con el permiso `search` y actualizar los `?v=`.

### T6 · Importar datos complementarios con el formato del exe (agregada 04/12/2026, prioridad de Hardy)
Para las carteras que no tienen su tabla DATOS_COMPLEMENTARIOS en su base (112, 117, 126, 128, 137, 148) y para
completar 133. Los archivos son la salida del exe (`*primero_exc.xlsx`, 27 columnas). Lo cargado alimenta el
generador: situación laboral, entidades reportantes y la zona restringida.

**Ya existe (Claude, no cambies sus reglas):**
- `app/services/datos_complementarios_import.py`:
  - `importar(archivos, codmes, usuario, carteras=None)`: `archivos` = pares (nombre, bytes);
    `codmes` None = se toma del nombre del primer archivo; `carteras` es solo un texto informativo ("126,128,133");
  - devuelve `Codmes`, `Dni`, `Insertados`, `Reemplazados`, `Archivos` (filas por archivo), `Avisos` y
    `CrucePorCartera` (por cartera: `ClientesCartera` y `EnLaCarga`);
  - `preparar(archivos)` lee y valida sin tocar la base (para una vista previa); `codmes_de_nombre(nombre)`.
  - lanza `ValueError` con un mensaje para el usuario si el archivo no es el formato o falta el período.
- Tabla `score.DatoComplementarioImportado` (fase 23c): una fila por CODMES + DNI.
- `tools/importar_datos_complementarios.py`: la misma carga por consola.

**No se elige cartera.** Un mismo archivo puede traer DNI de varias carteras: 126, 128 y 133 a veces se buscan
juntas y a veces no. El dato es por DNI. La pantalla puede ofrecer marcar carteras como referencia, sin obligar.

**API** (en `routes_search.py`, mismo permiso `search`):
- `POST /search/complementarios`: multipart con uno o varios archivos (.xlsx, .xls, .csv), `codmes` opcional y
  `carteras` opcional. Llama a `importar` con el usuario de la sesión. `ValueError` → 400 con el mensaje.
  Versión para probar: síncrona (un archivo de 20 mil filas tarda segundos). Si en el servidor pasa de 60 s,
  anótalo y lo pasamos al worker.
- `GET /search/complementarios`: lo cargado, agrupado por `CODMES`, `Carteras` y `Archivo`: DNI, usuario y última
  fecha de carga (consulta directa a `score.DatoComplementarioImportado`).

**Pantalla** (en la vista Search, un bloque aparte "Datos complementarios (formato del exe)"):
- subir uno o varios archivos; período AAAAMM prellenado con `codmes_de_nombre` del primer archivo y editable;
- carteras de referencia opcionales (casillas);
- resultado: DNI cargados, reemplazados, filas por archivo, avisos y la tabla de cruce por cartera
  ("126: 3.120 de 3.916");
- texto fijo bajo el resultado: "El generador lo toma en el siguiente Actualizar de la cartera o en el job diario";
- tabla con lo ya cargado (`GET /search/complementarios`).

**Terminado cuando** hay pruebas de ruta (401 sin sesión, 403 sin permiso, 400 con un archivo que no es el
formato) y la pantalla carga un archivo de prueba inventado.

### T7 · Pantalla Search rediseñada: previa, confirmación y descargas (04/12/2026, prioridad de Hardy)
> **HECHA por Claude el 05/12/2026** (`search.html/js/css`, `tests/frontend/search.test.js`, tarjeta en el home).
> Además: carteras agrupadas por entidad (`carteras_detalle`), carteras sugeridas según el cruce (≥ 5 %) y
> "Corregir carteras" en el historial (`POST /search/complementarios/etiqueta`). Codex: no la rehagas; solo revisa.
**Qué pasó:** Hardy subió un `Busqueda_*.xlsx` (el archivo que entrega Search) y salía "solo se reconocieron 4
columnas". Ya se corrigió en el backend y la primera carga funcionó (19.394 DNI). Hardy pidió además:
- **una validación previa antes de guardar** (ver qué trae y confirmar);
- que el período tome el mes en curso;
- mejorar la pantalla sustancialmente.

**Backend (ya hecho por Claude; no cambies sus reglas):**
- **Paso 1 · `POST /search/complementarios/previa`** (multipart `archivos`, `codmes` opcional): lee y valida
  **sin guardar** (unos 30 s por archivo de 20 mil DNI). Acepta el archivo crudo de Search y la salida del exe. Devuelve:
  - `Token`, `Codmes` (sin `codmes`: del nombre del archivo o el **mes en curso**), `Archivos` (`Archivo`, `Formato` SEARCH|EXE, `Filas`), `Avisos`;
  - `Calidad`: `Dni`, `ConDepartamento`, `ConEntidades`, `PeriodoCobroMasReciente`, `SituacionLaboral`
    (conteo por categoría, estimado con las reglas del generador), `EnZonaRestringida` (DNI de la carga en zonas activas);
  - `CrucePorCartera`: por cartera `ClientesCartera`, `EnLaCarga`, `NuevosConDato` (clientes que hoy no tienen datos y los tendrán);
  - `YaTenianDato` (DNI que ya tenían datos de otra búsqueda) y `SeReemplazanEnElPeriodo` (ya cargados en ese mismo período);
  - `Telefonos` (`TODO`, `RECIENTES_36`, `RECIENTES_24` → `{telefonos, dni}`; null si es salida del exe), `TelefonosDescartados`, `VenceEnHoras`.
- **Paso 2 · `POST /search/complementarios/{token}/confirmar`** (form `codmes` y `carteras` opcionales): guarda
  sin volver a subir ni leer los archivos (segundos) y aplica al generador de fondo. Devuelve `Dni`, `Insertados`,
  `Reemplazados`, `CrucePorCartera`, `AplicacionGenerador` (INICIADA | EN_COLA). Se confirma una sola vez (400 si se
  repite); 404 si venció → "La previa venció; vuelve a subir los archivos".
- **Descargas** (disponibles desde la previa, aunque no se confirme; 24 h, solo de quien cargó o perfil global):
  - `GET /search/complementarios/{token}/telefonos.xlsx?opcion=TODO|RECIENTES|ANTIGUOS&meses=24|36&excluir_ficticios=true`:
    hoja "Carga" (IDCLIENTE, TELEFONO, ORIGEN, TIPOCONTACTO, PRIORIDAD) y hoja "Descartes";
  - `GET /search/complementarios/{token}/resumen.xlsx`: formato del exe (reemplaza al `primero_exc.xlsx`).
- `GET /search/complementarios/aplicacion` → `{en_curso, pendiente, inicio, fin, error}`.
- `GET /search/complementarios/cobertura` → por cartera `{IdCartera, Clientes, ConDato, SinDato, UltimaBusqueda}`.
- `GET /search/complementarios/dni-sin-dato.zip?carteras=126,128,133` → `.txt` de hasta 20 mil DNI sin datos.
- `POST /search/complementarios` (un solo paso) sigue existiendo; la pantalla nueva ya no lo usa.

**Pantalla (`search.html` / `search.js` / `search.css`), de arriba abajo:**
1. **Cobertura por cartera** (`/cobertura`): cartera, clientes, con dato (% con barra), sin dato y última búsqueda
   ("dic 2026"). Casillas y botón **"Descargar DNI para Search"** (`dni-sin-dato.zip`). Al marcar 126, 128 o 133,
   sugerir las tres (llegan juntas), sin obligar.
2. **Subir resultado de Search:**
   - zona de arrastre o botón, varios archivos; texto: "Archivos de Search (Busqueda_*.xlsx) o salida del exe";
   - período prellenado con el **mes en curso** (AAAAMM, editable); si el primer archivo trae AAAAMM en el nombre, usar ese;
   - botón **"Revisar"** → `previa`. Mientras procesa: deshabilitado, "Leyendo archivos… unos 30 s por archivo" y contador.
3. **Revisión (resultado de la previa), antes de guardar:**
   - resumen: DNI, archivos y formato, avisos (plegables si son muchos);
   - calidad: % con departamento, % con entidades, situación laboral (barras), **"N en zona restringida"** resaltado;
   - cruce por cartera: en la carga / clientes y **"nuevos con dato"**;
   - si `SeReemplazanEnElPeriodo` > 0, aviso: "N DNI ya se cargaron en este período y se reemplazarán";
   - si ningún DNI cruza con carteras, aviso destacado y confirmación explícita;
   - carteras de referencia (opcional) y período (editable aquí también);
   - botones **"Guardar y aplicar al generador"** (confirmar) y **"Cancelar"**.
   - Bloque **"Teléfonos para cargar en SISCOB"** (desde la previa): Todo / Últimos 36 meses / Últimos 24 meses con su
     conteo de teléfonos y DNI, casilla "Quitar ficticios" (marcada) y descarga; botón "Datos complementarios (formato exe)";
     nota "Disponible por 24 horas".
4. **Después de guardar:** insertados/reemplazados y estado de la aplicación al generador (consultar
   `/aplicacion` cada 10 s mientras `en_curso`): "Aplicando al generador…" → "Listo: actualiza la cartera en el
   generador para ver los datos" o el error. Refrescar la cobertura al terminar.
5. **Datos ya cargados** (como hoy), con el período en texto ("dic 2026").

**Terminado cuando:** pruebas JS de período por defecto (mes en curso y desde el nombre), de la previa con y sin
teléfonos (salida del exe), del aviso de reemplazo, de confirmar una sola vez y de la cobertura. `?v=` actualizado.

### T5 · Nota de cierre
Al final de este documento:
- qué quedó;
- los tiempos de un lote real medidos en el servidor (lectura, inserción por tabla y resumen);
- lo que falte para producción.

## 3. Fuera de alcance (no lo hagas)
- Insertar teléfonos en SISCOB o en `TEMP_TELEFONOS`.
- Conectar con la instancia del escritorio remoto (BI).
- Tocar `VW_FONOS_VALIDOS`, `FONOS_SEARCH` o `datos_complementarios` de las BBDD de cartera.
- Llevar los campos nuevos al generador o a Zonas: es otra fase, con su diseño.

## 4. Notas de Codex
### T6 · pantalla de datos complementarios (04/12/2026)
- Se añadió la pantalla inicial `search.html` y `POST/GET /search/complementarios`; usa el importador existente sin cambiar sus reglas. El permiso `search` queda denegado por defecto y se asigna individualmente desde Usuarios y accesos.
- Antes de asignar el permiso en CobAuto, Hardy debe ejecutar `tools/sql/search_permiso_vista.sql` para ampliar la restricción de `CRM_USUARIO_VISTA`. No se ejecutó SQL real desde esta laptop.
- El listado se agrupa por CODMES, carteras informativas y archivo. Las casillas salen de `score.BaseTrabajoEstado`; son opcionales y no filtran los DNI importados. El cruce usa la respuesta del importador.
- La carga web es síncrona en esta versión. Falta medir un archivo real en el servidor; si supera 60 s, trasladar la importación al worker. T2, T3 y T4 generales de Search siguen pendientes.
- Pruebas locales: 18 focalizadas de rutas/importador/permisos y la prueba JS de la pantalla pasaron. Suite completa: 621 aprobadas y 1 falla ajena a Search (`test_ia_reporteria_cache.py`, atributo `_REPORTERIA_CACHE` ausente en `ia_audio_service.py`).

## 5. Revisión de Claude
### T1 (04/12/2026): aprobada, con un ajuste de SQL
**Qué revisé:**
- **Mapeo de columnas:** las 11 tablas y el resumen, columna por columna, contra `search_complementario_fase1.sql`.
- **Tipos y fechas:** con el lote real `Busqueda_02430221`, 321.975 filas generadas por `_filas`. No hay tipos numpy ni NaN. Las fechas ISO y dd/mm/aaaa se interpretan bien.
- **Pruebas:** las 4 de T1 y las 18 del módulo pasan.
- **Resumen con sueldos `Decimal`** (como los devuelve SQL): funciona.

**Ajuste:** Hardy corre `tools/sql/search_complementario_fase1b_anchos.sql` antes de procesar lotes reales. Agranda columnas de texto que quedaron justas: el nombre de empresa más largo del lote mide 199 caracteres sobre 200, y Search trae filas corridas con direcciones dentro de SEXO o ESTADO CIVIL. Un texto más largo que la columna haría fallar el lote completo.

**Para T3:**
- `resumen.xlsx` lee `search.Resumen`, que ya está calculado. No vuelve a calcular desde `lectura_de_carga`.
- Si un DNI viene en dos archivos de la misma carga, se toma la fila del lote mayor, la misma regla que `unir_lecturas`.
- Los teléfonos sí usan `lectura_de_carga`, porque los ficticios se detectan en la carga completa.

**Suite completa colgada:** antes de T2, corre `python -m pytest -q -v -x` para ver en qué prueba se detiene. Codex ya registró el 04/12 que la conexión SQL desde esta laptop falla con ODBC `08001`. Una prueba que abre la base real esperaría el tiempo de conexión. Si es eso, anota cuáles son y sigue: no es un problema de T1.

### Aviso para T2 (04/12/2026)
- Claude agregó a `app/main.py` dos eventos para la carga automática de Respuestas SMS (`iniciar_carga_automatica_sms` y `detener_carga_automatica_sms`, en `app/services/respuestas_sms_programador.py`).
- Al agregar el worker de Search, **conserva esos dos eventos**. El de Search va aparte, con el mismo patrón: un hilo que arranca al iniciar la app.
- No toques `respuestas_sms_*`: está en revisión de Claude.

### T6 (04/12/2026): aprobada
**Qué revisé:**
- **`routes_search.py`:** exige sesión y permiso `search`; el `ValueError` del importador sale como 400 con su mensaje; usa el usuario de la sesión. Correcto.
- **`search_permiso_vista.sql`:** la restricción reconstruida coincide con `CATALOGO` de `permisos_vistas.py` (7 vistas). Se puede repetir y no concede el permiso a nadie.
- **Listado:** agrupar por CODMES, carteras y archivo está bien. Si un DNI se reimporta en otro archivo del mismo período, pasa al archivo nuevo y el conteo del anterior baja; es lo esperado.

**Ajustes menores (cuando toques el archivo, sin urgencia):**
- `.xls` necesita `xlrd`. Si no está instalado, `pd.read_excel` lanza `ImportError` y la ruta responde 500. Responder 400 con "Guarda el archivo como .xlsx" o quitar `.xls` de `EXTENSIONES`.
- Un error de base en `POST /search/complementarios` hoy sale como 500 sin mensaje. Registrar con `logger.exception` y responder 503 "No se pudo guardar la carga", como en `routes_respuestas_mowa.py`.

**Para Hardy:** `search` está denegado por defecto incluso para ADMINISTRADOR. Después de correr el SQL, asignártelo desde Usuarios y accesos.

**Falla ajena:** `test_ia_reporteria_cache.py` (`_REPORTERIA_CACHE`) no es de Search; queda anotada para revisarla aparte.
