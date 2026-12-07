# Pendientes para Codex · Botón "Clientes fuera de la base" (05/12/2026)

Escrito por Claude. Lee todo antes de tocar código. Reglas de trabajo: las de la sección 0 de
`docs/PENDIENTES_CODEX_ZONAS_Y_ALERTAS.md` (CRLF, `?v=` con `python tools/version_assets.py`, pruebas con cada
cambio, textos en español, no inventar columnas: verificarlas contra el SQL instalado o los scripts del repo).

## 1. Problema
En el generador de bases, la cartera tiene más clientes activos que los que aparecen. Por ejemplo, MiBanco tiene
13.188 clientes y el generador muestra 12.495. Hardy quiere descargar esos clientes "fuera de la base" con el motivo
y datos útiles para decidir qué hacer: buscar teléfonos, revisar la lista negra o actualizar la cartera.

## 2. Regla (ya validada con `tools/sql/diagnostico_clientes_fuera_generador_20261204.sql`; no la cambies)
**Universo:** clientes activos de SISCOB (`SISCOB.dbo.CLIENTE`, `Estado` A o N) de la cartera.
Cada cliente queda con el **primer** motivo que lo deja fuera, en este orden:

| Orden | Motivo | Condición | Qué hacer (texto para la columna "Acción sugerida") |
|---|---|---|---|
| 1 | Sin celular en SISCOB | no está en `score.TelefonoUniverso` (sin teléfonos o solo fijos) | Buscar en Search |
| 2 | Todos sus celulares en lista negra | en `TelefonoUniverso`, pero ninguno con `ExcluidoListaNegra = 0` | Buscar en Search / revisar lista negra |
| 3 | Sin score | sin filas en `score.TelefonoScore` del último `FechaCorte` de la cartera | Actualizar la cartera en el generador |
| 4 | Todos sus celulares descartados | con score, pero todos con `Descartado = 1` | Buscar en Search |
| 5 | Zona restringida | está en `score.vw_ClienteZonaRestringida` | No gestionar (zona restringida) |
| — | En el generador | ninguno de los anteriores | (no sale en la descarga) |

## 3. Backend
- Servicio nuevo `app/services/generador_fuera_base.py`. Solo lectura y sin DNI en los logs.
  - `clientes_fuera(idcartera) -> pandas.DataFrame`: una fila por cliente fuera de la base, con:
    - `DNI`, `IdCliente` y `Nombre` (de `SISCOB.dbo.CLIENTE`; verifica los nombres de columna);
    - `Motivo`, `Accion sugerida`;
    - `Condicion SISCOB` (Estado del cliente);
    - `Celulares`, `Celulares en lista negra`, `Celulares descartados` (de `TelefonoUniverso` y del último `TelefonoScore`);
    - `Capital`, `Fecha corte datos` (de `score.BaseTrabajoCliente`);
    - de `score.vw_DatoCliente`, **solo si la cartera los tiene** (mira `score.Campo` y `score.CampoCartera`, igual que
      `generador_bases_service._leer_catalogo`): `RANGO_CAPITAL`, `CUENTAS`, `DEPARTAMENTO`, `MEJOR_CONTACTO`,
      `FECHA_ULTIMO_CEF`, `ESTADO_PDP`, `SITUACION_LABORAL`. Un campo que la cartera no tiene no se agrega como
      columna vacía.
  - `resumen(df, total_activos)`: motivo, clientes y % sobre los activos de la cartera, más la fila "En el generador".
  - `excel(idcartera) -> (nombre, bytes)`: hojas "Resumen" y "Clientes", con nombre de archivo por
    `app/services/nombres_descarga.py`, si sirve.
  - `dni_para_search(idcartera) -> lista`: DNI con motivo 1, 2 o 4.
- **Rutas en `app/api/routes_generador_bases.py`**, con el mismo permiso que Rendimiento:
  - `GET /generador-bases/{idcartera}/fuera-base.xlsx`;
  - `GET /generador-bases/{idcartera}/fuera-base-search.zip`: `.txt` de hasta 20 mil DNI, sin cabecera, CRLF. Reutiliza
    `datos_complementarios_import.zip_dni_para_search`. Responde 400 si no hay DNI.
- **Rendimiento:** la consulta para 13 mil a 50 mil clientes debe tardar segundos. Usa tablas temporales indexadas como
  el diagnóstico y no traigas `TelefonoScore` completo: solo el último corte de la cartera.

## 4. Pantalla (generador de bases)
- Junto al botón **Rendimiento**, un botón **"Fuera de la base"** que abre un panel pequeño con:
  - el resumen por motivo (clientes y %) desde un `GET /generador-bases/{idcartera}/fuera-base` que devuelve el
    resumen en JSON. Agrega esa ruta;
  - botones "Descargar Excel" y "DNI para Search (.zip)". Si no hay DNI para Search, ese botón queda deshabilitado
    con un texto que lo explique.
- Si el motivo 3 (sin score) tiene clientes, mostrar "Hay N clientes nuevos sin score: actualiza la cartera".

## 5. Pruebas (terminado cuando)
- Servicio: clasificación con datos inventados (un cliente por motivo, incluido el orden de prioridad: lista negra
  gana a sin score, etc.), columnas opcionales según `CampoCartera` y DNI para Search solo de los motivos 1, 2 y 4.
- Rutas: 401 sin sesión, 403 sin permiso de generador, 400 en el zip sin DNI, encabezados del Excel.
- JS: panel con resumen, botones y aviso de "sin score".
- Suite completa en verde (la falla ajena `test_ia_reporteria_cache.py` se anota, no se arregla aquí).

## 6. Notas de Codex

- **Secciones 3 y 4 implementadas (05/12/2026):** `generador_fuera_base.py` consulta solo datos de las carteras autorizadas, clasifica en el orden de la sección 2 y devuelve una fila por DNI. Usa `#act`, `#uni`, `#ult`, `#sco`, `#zona` y `#fuera` con índices temporales; `TelefonoScore` se limita al último `FechaCorte` de cada cartera. En carteras combinadas, un DNI que entra al generador por alguna cartera miembro no aparece como fuera de la base. No se registran DNI de clientes en los logs de este flujo.
- **Fuentes y columnas:** verifiqué `SISCOB.dbo.CLIENTE.IdCliente`, `Dni`, `NOMBRECLIENTE`, `Estado`; `score.BaseTrabajoCliente.Capital` y `FechaCorteFuente`; `score.TelefonoUniverso` y `score.TelefonoScore` en los scripts del repo. Las columnas opcionales salen solo si `score.Campo`/`score.CampoCartera` indican disponibilidad. `DEPARTAMENTO`, `MEJOR_CONTACTO` y `SITUACION_LABORAL` se leen de `score.vw_DatoCliente`. `RANGO_CAPITAL`, `CUENTAS` y `FECHA_ULTIMO_CEF` son campos `TRABAJO` y se leen de `score.BaseTrabajoCliente`; `ESTADO_PDP` se lee de `score.GestionCliente`. Esos cuatro no están en `vw_DatoCliente`, según las definiciones vigentes del repo.
- **API y pantalla:** el resumen JSON, el Excel de dos hojas y el ZIP para Search usan el mismo permiso del generador. El ZIP reutiliza `zip_dni_para_search` (20.000 DNI por TXT, CRLF) y responde 400 cuando no hay DNI aptos. El panel muestra motivos, clientes, porcentaje, aviso de sin score y deshabilita el ZIP sin DNI. Se actualizaron los `?v=` de `score_telefonico.js` y `score_telefonico.css` en las vistas que los cargan.
- **Pruebas:** 8 pruebas nuevas de Python (clasificación, prioridad SQL, catálogo, Excel, sesión/permisos, resumen, ZIP vacío y encabezados) y prueba JS del panel aprobadas. `python tools/version_assets.py --check` sin pendientes. La suite completa: **651 passed, 1 failed**, 146 subtests; la falla ajena prevista es `tests/test_ia_reporteria_cache.py::CacheReporteriaIaTests::test_recarga_reusa_respuesta_y_cambio_en_sql_la_invalida`, porque `app.services.ia_audio_service` no tiene `_REPORTERIA_CACHE`. No se modificó IA.
- **Pendiente de validación operativa:** no hubo conexión real a CobAuto en esta tarea. Falta contrastar los conteos con `tools/sql/diagnostico_clientes_fuera_generador_20261204.sql`, revisar el Excel de una cartera real y medir el tiempo para 13 mil a 50 mil clientes. La meta de segundos no se puede afirmar con pruebas simuladas.
- No se hizo commit ni push.

## 7. Revisión de Claude (05/12/2026)

**Aprobado en código**, pendiente de validar con datos reales.

**Lo que revisé:**
- `generador_fuera_base.py`: el `CASE` sigue el orden validado del diagnóstico (1 → 5).
- Columnas contra los scripts de creación:
  - `score.BaseTrabajoCliente` (fase 4) tiene `RangoCapital`, `Cuentas`, `FechaUltimoCef`, `Capital` y `FechaCorteFuente`,
    con PK (IdCartera, DNI);
  - `score.GestionCliente` (fase 7) tiene `EstadoPdp`, con PK (IdCartera, DNI).

  Los `LEFT JOIN` no duplican filas.
- **Carteras combinadas:** un DNI que entra por cualquier miembro no sale como fuera de la base.

**Validación pendiente con datos reales (la hace Hardy, en el servidor):**
1. Correr `tools/sql/diagnostico_clientes_fuera_generador_20261204.sql` y abrir el panel "Fuera de la base" de la misma
   cartera (por ejemplo, MiBanco) en el mismo momento.
2. Para cada motivo, los clientes del panel deben ser iguales a los del diagnóstico. Si hay diferencia, revisar
   primero los DNI duplicados en `SISCOB.dbo.CLIENTE`: el servicio deja uno por DNI y el diagnóstico usa `DISTINCT`.
3. Anotar el tiempo del panel para la cartera más grande (meta: segundos).
4. Abrir el Excel y comprobar que el DNI quede como texto, con sus ceros a la izquierda.

