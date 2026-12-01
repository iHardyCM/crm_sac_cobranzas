# Pendientes para Codex · CRM SAC Cobranzas · 29/11/2026

Escrito por Claude el 29/11/2026 tras revisar el código y los documentos del proyecto. Consolida lo que sigue abierto de:
- `../Auditoría técnica — CRM SAC Cobranzas.md` (29/09, carpeta `My Web Sites`);
- `../Fase 6 — Análisis de módulos que modifican datos.md` (30/09, carpeta `My Web Sites`);
- `docs/PENDIENTES_CODEX_ZONAS_Y_ALERTAS.md` y `docs/PENDIENTES_CODEX_GIT_Y_PRUEBAS.md` (27/11).

**Reglas:** las de la sección 0 de `docs/PENDIENTES_CODEX_ZONAS_Y_ALERTAS.md` (no inventar, no leer `.env`, CRLF, `?v=` por SHA-1, SQL autocontenido que corre Hardy, pruebas, permisos en el backend, versión para probar vs. producción).
Haz **solo** la tarea que Hardy te pida, una por vez. Al terminar, escribe en "Notas de Codex" qué hiciste, cómo lo verificaste y qué quedó abierto. No hagas `push`.

---

## 1. Estado verificado al 29/11 (no rehacer)

- Login con JWT + Argon2 y `requiere_clave_definitiva` (rama `hardening/security-phase1`, fusionada en `main` el 10/10).
- Todos los routers exigen sesión: por `dependencies=SESION_API` en `app/main.py` o con `Depends(requiere_clave_definitiva)` en el propio router.
- `/admin-supervisores` ya usa `requiere_administrador`.
- Datos de clientes fuera del índice de git (T6, commit del 27/11).
- Zonas restringidas y burbuja de alertas: T1 a T4.2 terminadas. Suite al 27/11: 538 aprobadas, 2 fallidas (las de IA de T7).

---

## 2. Tareas listas para Codex (en este orden)

### C1 · Revisar y guardar el trabajo posterior al último commit
El último commit es del 27/11 17:47. Hay archivos con fecha posterior, por ejemplo `app/services/generador_bases_reglas.py` (28/11 08:34), `app/api/routes_generador_bases.py` y `app/services/generador_rendimiento_service.py` (27/11 17:57).
- **Qué hacer:** `git status` y `git diff --stat`; resume en las notas qué cambió en cada archivo. Corre `python -m pytest -q`. Si la suite queda igual (solo los 2 fallos de IA conocidos), haz un commit con esos archivos y un mensaje descriptivo en español. Si algo nuevo falla, no commitees: anota el fallo.
- **No incluyas** nada de las rutas del `.gitignore` (datos de clientes).
- **Terminado cuando:** `git status` queda limpio salvo lo ignorado, o las notas explican por qué no se commiteó.

### C2 · Confirmar que la suite se ejecuta desde la raíz
El 27/11 `python -m pytest -q` se detenía al recolectar `app/api/test_openia.py`, que llamaba a OpenAI al importarse. Hoy ese archivo ya no aparece en `app/api/` (solo queda su `.pyc`).
- **Qué hacer:** ejecutar `python -m pytest -q` desde la raíz y confirmar que recolecta y corre toda la suite sin red. Si algo vuelve a llamar a servicios externos al importarse, anótalo; no lo borres.
- **Terminado cuando:** las notas tienen el resultado exacto (aprobadas / fallidas / errores).

### C3 · Actualizar el análisis de Fase 6 al código actual (solo diagnóstico)
El documento de Fase 6 es del 30/09. Desde entonces se agregó sesión a todos los routers, pero en 12 routers no encontré ningún control de perfil ni de cartera: `admin_metas_agentes`, `admin_pautas_evaluacion`, `canales`, `control_horario`, `corporativo`, `documentos`, `importacion`, `susurro_ia`, `pagos`, `planes_mejora`, `metas`, `score_telefonico`. Es decir, **cualquier usuario con sesión** (también un agente) puede llamar, por ejemplo, a `POST /importacion/confirmar`, que vacía o reescribe la tabla destino.
- **Qué hacer:** una tabla por router con: endpoint, método, lectura/escritura, qué perfil ve hoy la pantalla (según `app_layout.js`), qué dato se toma del navegador (`usuario`, `perfil`, `usuario_actualizacion`, `?agente=`), control de cartera actual y la regla propuesta según Fase 6. Marca **REQUIERE DEFINICIÓN** lo que el código no permita afirmar. No modifiques código.
- **Terminado cuando:** la tabla está en las notas y separa (a) lo que se puede aplicar sin decisión de Hardy y (b) lo que necesita su definición.

### C4 · Usar el usuario de la sesión para la auditoría (después de C3)
Varios endpoints reciben del navegador quién es el usuario:
- `routes_importacion.py`: `Form(usuario)` en `POST /saldos/reemplazar`, `POST /confirmar` y `POST /cierre/ejecutar`;
- `usuario_actualizacion` en `routes_admin_metas_agentes.py` y `routes_admin_pautas_evaluacion.py`;
- `Form(usuario)` en `routes_metas.py`;
- `usuario`, `nombre_usuario` y `perfil_usuario` en `routes_documentos.py`;
- `usuario` y `perfil` por query en `routes_score_telefonico.py`.
- **Qué hacer:** cuando el dato sirve para la **traza** (quién hizo el cambio) o para **decidir permisos** (`perfil`), el backend lo toma de la sesión (`requiere_clave_definitiva`) e ignora el del navegador. Cuando `usuario` es el **filtro** de una consulta (por ejemplo `GET /admin-metas-agentes/resumen-agente?usuario=`), no lo toques: va con las definiciones de C3. **No agregues todavía restricciones de perfil.**
- **Terminado cuando:** hay pruebas que muestran que, aunque el navegador mande otro `usuario`, se guarda el de la sesión; la suite pasa salvo los 2 fallos conocidos.

### C5 · No devolver errores internos al navegador (por lotes)
Hay 72 `detail=f"...{exc}"` en `app/api/`: devuelven al navegador textos de excepción con nombres de tablas o SQL.
- **Qué hacer:** reemplazarlos por un mensaje genérico en español con un código corto, y registrar el detalle con `logger.exception`. Un router por commit, empezando por `importacion`, `documentos` y `pagos`. No cambies los códigos HTTP ni la lógica.
- **Terminado cuando:** `grep -n 'detail=f' app/api` ya no muestra textos de excepción en los routers tratados, y las pruebas existentes de esos routers pasan.

### C6 · Diagnóstico de solo lectura: departamento en 126 y 128
Viene de la sección 3 de `PENDIENTES_CODEX_ZONAS_Y_ALERTAS.md`: Vigente IND (126, 2,7 %) y CCM (128, 3 %) casi no cruzan su departamento con la base de trabajo.
- **Qué hacer:** `tools/sql/diagnostico_zonas_126_128.sql`, solo `SELECT`, que muestre con qué llave se une `score.CampoCartera` a `Compartamos_Vigente_Cobranzas.dbo.VW_COMPARTAMOS_VIGENTE_CLIENTE_BI_ANALITICO` y cuántos DNI cruzan con cada llave candidata. No corrijas nada.
- **Terminado cuando:** el script existe y las notas dicen qué debe correr Hardy y qué resultado esperar.

### C3.1 · Cerrar `GET /planes-mejora` sin sesión (revisión de Claude, 30/11; urgente)
Hallazgo de C3, confirmado por Claude en `app/core/auth_dependencies.py`: `requiere_sesion_api` deja pasar sin token todo GET cuya URL tiene un solo segmento (`_es_vista_html`), porque supone que es una página HTML. `GET /planes-mejora` devuelve **datos** (planes de mejora con agente y acciones), así que hoy se puede leer sin iniciar sesión.
- **Qué hacer:** que `GET /planes-mejora` exija sesión (`requiere_clave_definitiva`) además del permiso de vista `ia_feedback`, que ya existe (`tiene_vista`). No cambies el filtro por agente ni por cartera (eso queda en las definiciones de C3). Revisa si algún otro router registrado con `SESION_API` tiene un GET de un solo segmento que devuelva datos y no HTML; si lo hay, anótalo y no lo cambies.
- **Prueba:** sin token → 401; con sesión sin la vista → 403; con la vista → 200. Comprueba también que `ia_feedback.html` sigue cargando los planes, porque ahora debe enviar el Bearer.
- **Terminado cuando:** las pruebas pasan, la suite queda igual (salvo la falla conocida de caché IA) y el `?v=` está actualizado si tocaste un JS.

### C1.1 · Ruta de `tools/probar_openia.py` (revisión de Claude, 30/11; menor)
Al mover el script desde `app/api/`, `parents[2]` quedó apuntando a `My Web Sites` y no al CRM. Corrígelo para que apunte a la raíz del CRM. No lo ejecutes: llama a OpenAI.

---

## 3. Bloqueadas: necesitan una decisión de Hardy

| Tema | Qué falta decidir |
|---|---|
| Prueba IA `PECN.4` (T7) | Codex diagnosticó que la **prueba** quedó desactualizada. Propuesta: cambiar solo la aserción de evidencia. Hardy aprueba o no. |
| Caché de reportería IA (T7) | Se perdió la caché del 22/09 (17,8 s en frío vs 1,46 s con caché). Restaurarla o retirar la prueba. |
| Equivalencias de departamento (T5) | Los 2 valores no reconocidos (y los 342 de MiBanco 112). |
| Permisos de Fase 6 | Lo marcado REQUIERE DEFINICIÓN en C3. Ejemplos: quién puede confirmar una importación (¿también supervisor?); si JEFE DE COBRANZA debe entrar a Documentos; si un gestor puede ver el ritmo de otro con `?agente=`. |
| Historial de git con datos de clientes | `tools/entradas/`, `tools/salidas/`, `output/` y `Claude outputs/` aparecen en commits anteriores, y `main` sigue a `origin/main`. Confirmar dónde está ese remoto y si ya tiene esos commits, antes de decidir si se limpia la historia. |
| CORS | `app/main.py` tiene `allow_origins=["*"]`. Falta la lista de direcciones desde las que se abre el CRM. |
| Conexión SQL cifrada | `Encrypt=no` en `core/database.py` y `core/db_siscob.py`; requiere al DBA (certificado y usuario con permisos mínimos). |
| Varios procesos en producción | Las cachés de cobertura y alertas son por proceso. Saber si uvicorn corre con uno o varios workers. |
| Copias en la carpeta raíz | `crm_sac_cobranzas - copia/` y `crm_pre_endurecimiento.patch` (10 MB) siguen en `My Web Sites`. Decidir si se conservan. |

## 4. Verificaciones que hace Hardy en producción

- Burbuja de alertas: conteo SMS contra «Mis asignaciones», tiempos y vista en móvil.
- `/zonas-restringidas/cobertura` y `/excel`: duración registrada en el log con CobAuto real.

## 5. Más adelante (de la auditoría del 29/09; no empezar sin pedido)

- Migraciones versionadas y retiro de `CREATE/ALTER TABLE` en tiempo de ejecución (hallazgos 7 y 11).
- Worker aparte para el análisis IA, con cola en tabla y timeouts explícitos de OpenAI (16 y 21).
- `requirements.txt` con versiones fijas y sin `soundcard`/`sounddevice` del capturador (18).
- Catálogo de carteras en BD en lugar de IDs fijos (15).
- Dividir `ia_analysis_service.py` e `ia_feedback.js` cuando se toquen (13 y 14).
- Revisar `WITH(NOLOCK)` en reportes de montos (12); un solo `config.js` en el frontend (20); una sola capa de conexión (19).

---

## Notas de Codex
(Anota aquí, por tarea, qué hiciste, cómo lo verificaste y qué quedó abierto.)

### C1 · Revisión del trabajo posterior al commit del 27/11 (29/11/2026)

**Qué revisé.** El estado inicial mostraba 10 archivos seguidos modificados o eliminados y 5 nuevos. Tras corregir la versión del CSS en otra vista, `git diff --stat` registra 11 archivos seguidos, 281 inserciones y 55 eliminaciones. Resumen por archivo:

- `app/api/routes_generador_bases.py`: añade endpoints para consultar y guardar resultados de bases, con control de cartera y manejo de errores.
- `app/api/test_openia.py`: se eliminó de `app/api`; era un script que llamaba a OpenAI al importarse.
- `app/services/generador_bases_reglas.py`: `ENVIADO_HOY` considera solo bases con código, para que la base recién generada no se descarte a sí misma.
- `app/services/generador_rendimiento_service.py`: comparte el cálculo de rendimiento, define ventanas y espera de máquina, y consulta/guarda resultados en `score.BaseRendimiento`.
- `frontend/css/score_telefonico.css`: agrega estilos de detalle y nota para los resultados históricos.
- `frontend/js/score_telefonico.js`: agrega plantilla «Score A sin tocar», agrupa plantillas y presenta cobertura, CEF y PDP por base; inicia el cálculo de resultados pendientes.
- `frontend/views/score_rendimiento.html`: actualicé el `?v=` de `score_telefonico.css` al SHA-1 del archivo actual.
- `frontend/views/score_telefonico.html`: agrega tres columnas de resultados y la nota; actualiza los `?v=` de su JS y CSS.
- `tests/test_generador_bases_reglas.py`: comprueba el filtro de bases con código en `ENVIADO_HOY`.
- `tests/test_generador_rendimiento.py`: prueba ventana, espera por máquina y normalización de resultados.
- `tests/test_ia_feedback_stability.py`: cambia la aserción de `PECN.4` a evidencia vacía con `AUSENCIA_EN_SECUENCIA`. Hardy ya había pedido expresamente cambiar solo esa aserción; la sección 3 de este documento no recogía esa autorización previa.
- `docs/PENDIENTES_CODEX_2026-11-29.md` (nuevo): documento de tareas y estas notas; al escribirlas se normalizó el archivo a CRLF.
- `pytest.ini` (nuevo): limita el descubrimiento de pytest a `tests/`.
- `tools/probar_openia.py` (nuevo): conserva fuera de `app/api` el script manual de prueba de OpenAI.
- `tools/sql/diagnostico_compartamos_campos_1.sql` (nuevo): diagnóstico de solo lectura de campos y cruces de Compartamos Vigente.
- `tools/sql/score_telefonico_fase21_resultados_bases.sql` (nuevo): crea de forma repetible `score.BaseRendimiento` y consulta su conteo.

**Verificación.** `python -m pytest -q` desde la raíz: **544 aprobadas, 1 fallida, 145 subpruebas aprobadas**. La falla es `tests/test_ia_reporteria_cache.py::CacheReporteriaIaTests::test_recarga_reusa_respuesta_y_cambio_en_sql_la_invalida`: `ia_audio_service` no tiene `_REPORTERIA_CACHE`. La corrida previa, después del cambio de `PECN.4` autorizado por Hardy, ya tenía solo esta falla (539 aprobadas y 1 fallida); no apareció una falla nueva. La primera ejecución actual en el sandbox se detuvo tras 46 pruebas; la corrida completa fuera de él tardó 25,46 s. `git diff --check` no reportó errores. Los SHA-1 actuales de `score_telefonico.js` y `.css` son `6587712c20` y `95d055fb8c`, y coinciden con todas las vistas que los cargan. `git check-ignore` confirmó `tools/entradas/`, `tools/salidas/`, `output/` y `Claude outputs/`; no se leyó ni incluyó su contenido.

**Cierre.** Se guardó el trabajo en un commit local descriptivo; no se hizo push. Sigue pendiente la falla de caché IA, que requiere una decisión aparte. En `tools/probar_openia.py`, la ruta raíz conservada del archivo anterior (`parents[2]`) ahora apunta a `My Web Sites` y no al CRM; no ejecuté ese script ni cambié su lógica, conforme al pedido previo de Hardy de moverlo sin cambios. Falta validar el cálculo de resultados con CobAuto real.

### C3 · Fase 6 frente al código actual (29/11/2026; solo diagnóstico)

**Método y límite.** Comparé los 79 decoradores de ruta de los 12 routers de C3 con `app/main.py`, `app/core/auth_dependencies.py`, `frontend/js/app_layout.js`, `frontend/js/session.js`, los consumidores JS y el análisis «Fase 6 — Análisis de módulos que modifican datos.md». No llamé endpoints ni consulté SQL. En las tablas, **L** = lectura o respuesta calculada; **E** = escritura persistente, archivo, memoria o llamada externa; **L+E** indica que una lectura también puede ejecutar DDL/actualizar configuración. **G** = gerencial (ADMINISTRADOR y las variantes JEFE DE CARTERA/CARTERAS/COBRANZA), **S** = supervisor, **A** = gestor, **M** = monitor de calidad. «UI» describe visibilidad del navegador, no permiso backend. **N** = ninguna autorización de cartera del usuario; los filtros, catálogos y comprobaciones de integridad no son autorización. En las celdas de propuesta, «sesión» es la identidad validada por el servidor.

**Cambio transversal desde Fase 6.** `app/main.py:95-111` registra estos routers con `dependencies=SESION_API`; `requiere_sesion_api` valida token, cuenta y clave definitiva para las rutas de datos, pero no perfil ni cartera. Deja pasar sin token todo GET cuya URL tiene un solo segmento porque presume que devuelve HTML. Esto es correcto para las páginas raíz de 10 routers, pero **`GET /planes-mejora` es una lectura de datos y queda sin autenticación** (`routes_planes_mejora.py:8`); es la excepción más urgente. `GET /admin-metas-agentes/ritmo` sí exige token por tener dos segmentos, aunque sirve HTML. `app_layout.js:669-725` aplica perfiles solo en el navegador. `puedeUsarVista()` puede sobrescribir seis vistas operativas, entre ellas `ia_feedback`, pero no amplía carteras ni protege por sí mismo estos endpoints. La Fase 6 antigua decía «abiertos sin sesión» y que faltaba Bearer en casi todas las páginas: ambas afirmaciones ya no describen el estado actual; varios consumidores ya usan `fetchConSesion`.

#### `admin_metas_agentes` — UI de administración G; Ritmo G/S/A

| Endpoint | Método, L/E | UI | Dato del navegador | Cartera hoy | Regla propuesta |
| --- | --- | --- | --- | --- | --- |
| `/admin-metas-agentes` | GET L HTML | G | — | N | Página sin datos; control real en API. |
| `/admin-metas-agentes/ritmo` | GET L HTML | G/S/A | — | N | Página de Ritmo; revisar navegación con Bearer. |
| `/admin-metas-agentes/carteras` | GET L | G | — | N | Sesión + visión global. |
| `/admin-metas-agentes/agentes` | GET L | G | `idcartera` filtro | N | Sesión + visión global. |
| `/admin-metas-agentes/metas` | GET L+E (DDL posible) | G | `codmes`, `idcartera` filtros | N | Sesión + visión global. |
| `/admin-metas-agentes/metas` | POST E | G | `usuario` = agente destino; `idcartera`; `usuario_actualizacion` = traza | Solo verifica que el agente pertenezca a esa cartera; no autorización del solicitante | Sesión + autor de sesión; **REQUIERE DEFINICIÓN** si S fija metas de su cartera. |
| `/admin-metas-agentes/metas-cartera` | POST E | G | `idcartera`, `usuario_actualizacion` | N | Igual que POST `/metas`; alcance de S **REQUIERE DEFINICIÓN**. |
| `/admin-metas-agentes/resumen-agente` | GET L+E (DDL posible) | G/S/A por Compromisos | `usuario` = agente consultado, `codmes` | N | Reusar regla de `_autorizar_compromisos_de_agente`: propio A, S de su cartera o G. No aplicar regla G de administración. |
| `/admin-metas-agentes/ritmo-agente` | GET L+E (DDL posible) | G/S/A | `usuario` derivado de `?agente=` o almacenamiento local | N | Misma regla del resumen; cambiar `?agente=` no debe permitir ver otro gestor. |

#### `admin_pautas_evaluacion` — UI G; botón desde IA visible también a S/M

| Endpoint | Método, L/E | UI | Dato del navegador | Cartera hoy | Regla propuesta |
| --- | --- | --- | --- | --- | --- |
| `/admin-pautas-evaluacion` | GET L HTML | G | — | N | Página sin datos; el botón de IA no da permiso. |
| `/admin-pautas-evaluacion/pautas` | GET L+E (DDL posible) | G | — | N | Sesión + visión global. |
| `/admin-pautas-evaluacion/pautas/{id_pauta}` | GET L | G | `id_pauta` | N | Sesión + visión global; validar acceso al objeto. |
| `/admin-pautas-evaluacion/carteras` | GET L | G | — | N | Sesión + visión global. |
| `/admin-pautas-evaluacion/plantillas/general` | GET L | G | — | No aplica | Sesión + visión global. |
| `/admin-pautas-evaluacion/validar` | POST L en memoria | G | Pauta completa | No aplica | Sesión + visión global. |
| `/admin-pautas-evaluacion/pautas` | POST E | G | `idcarteras`, `aplica_todas`, `usuario_actualizacion` | N | Sesión + autor de sesión; perfil de edición G según UI. Alcance de `aplica_todas` **REQUIERE DEFINICIÓN**. |
| `/admin-pautas-evaluacion/pautas/{id_pauta}/duplicar` | POST E | G | `id_pauta`, `usuario_actualizacion` | N | Sesión + autor de sesión; G para borradores. |
| `/admin-pautas-evaluacion/pautas/{id_pauta}/publicar` | POST E | G (botón IA S/M) | `id_pauta`, `usuario_actualizacion` | N | **REQUIERE DEFINICIÓN** quién publica y si puede afectar todas las carteras; autor de sesión. |
| `/admin-pautas-evaluacion/pautas/{id_pauta}/archivar` | POST E | G (botón IA S/M) | `id_pauta`, `usuario_actualizacion` | N | Misma decisión que publicar. |
| `/admin-pautas-evaluacion/pautas/{id_pauta}/exportar` | GET L Excel | G | `id_pauta` | N | Sesión + visión global; comprobar objeto. |

#### `canales` — UI G/S

| Endpoint | Método, L/E | UI | Dato del navegador | Cartera hoy | Regla propuesta |
| --- | --- | --- | --- | --- | --- |
| `/canales` | GET L HTML | G/S | — | N | Página sin datos. |
| `/canales/carteras` | GET L | G/S | — | N | Sesión + G/S; catálogo según carteras autorizadas si se limita S. |
| `/canales/importar` | POST E | G/S | `idcartera`, nombre `cartera`, `usuario_carga`, archivo | N | Autor de sesión y cartera resuelta por ID en servidor; alcance de S **REQUIERE DEFINICIÓN**. |
| `/canales/importaciones` | GET L | G/S | `limit` | N | Sesión + G/S; filtro de carteras para S **REQUIERE DEFINICIÓN**. |
| `/canales/importaciones/{id_carga}` | GET L | G/S | `id_carga` | N | Resolver cartera de la carga en servidor; mismo alcance de S. |

#### `control_horario` — UI G/S (`control_horario.html` y `control_matriz.html`)

| Endpoint | Método, L/E | UI | Dato del navegador | Cartera hoy | Regla propuesta |
| --- | --- | --- | --- | --- | --- |
| `/control-horario` | GET L HTML | G/S | — | N | Página sin datos. |
| `/control-horario/resumen` | GET L | G/S | `idcartera`, `idusuario` filtros; `incluir_apoyo_recupero` | N | Sesión + G/S; alcance de cartera y agentes de S **REQUIERE DEFINICIÓN**. |
| `/control-horario/matriz-mensual` | GET L | G/S | Mismos filtros | N | Misma regla; `idusuario` es filtro, no identidad. |
| `/control-horario/exportar` | GET L Excel | G/S | `idcartera`, `ids` (lista), `idusuario`, `incluir_apoyo_recupero` | N | Validar todos los IDs de cartera, incluso lista o filtro omitido; alcance de S **REQUIERE DEFINICIÓN**. |

#### `corporativo` — UI G para panel; `pdp_hoy` G/S

| Endpoint | Método, L/E | UI | Dato del navegador | Cartera hoy | Regla propuesta |
| --- | --- | --- | --- | --- | --- |
| `/corporativo/resumen` | GET L | G | `idcartera`, `idcarteras`, fechas | N | Sesión + visión global. |
| `/corporativo/filtros` | GET L | G | — | N | Sesión + visión global. |
| `/corporativo/pdp-hoy` | GET L | G/S | `idcartera`, `idcarteras` | N | G o S; cartera visible a S **REQUIERE DEFINICIÓN**. |
| `/corporativo/exportar` | GET L Excel | G | `idcartera`, `idcarteras`, fechas | N | Sesión + visión global; mismo ámbito que resumen. |

#### `documentos` — UI S, ADMINISTRADOR y jefes de cartera; excluye JEFE DE COBRANZA

| Endpoint | Método, L/E | UI | Dato del navegador | Cartera hoy | Regla propuesta |
| --- | --- | --- | --- | --- | --- |
| `/documentos` | GET L HTML | S/G salvo JEFE DE COBRANZA | — | N | Página sin datos; acceso de JEFE DE COBRANZA **REQUIERE DEFINICIÓN**. |
| `/documentos/tipos` | GET L | Misma UI | — | No aplica | Sesión + perfil de Documentos. |
| `/documentos/carteras` | GET L | Misma UI | — | N | Sesión + perfil; catálogo según carteras si se decide limitar. |
| `/documentos/buscar` | GET L | Misma UI | `cartera_id`, DNI/operación/nombre y otros filtros | N | Resolver cartera en servidor; límite de S y acceso de JEFE DE COBRANZA **REQUIEREN DEFINICIÓN**. |
| `/documentos/agencias` | GET L+E (DDL posible) | Misma UI | `q`, `limit` | No aplica | Sesión + perfil de Documentos. |
| `/documentos/agencias/importar` | POST E | Misma UI; botón para quien entra | Archivo | No aplica | **REQUIERE DEFINICIÓN** quién reemplaza directorio. |
| `/documentos/generar` | POST E archivo y auditoría | Misma UI | Tipo, `usuario`, `nombre_usuario`, `perfil_usuario`, `excepcion`, datos del cliente | N; tipo fija cartera sin comparar sesión | Autor/perfil de sesión; **REQUIERE DEFINICIÓN** cartera autorizada, excepción y entrada de JEFE DE COBRANZA. |
| `/documentos/preview` | POST E archivo PDF | Misma UI | Los mismos datos y `excepcion` | N | Igual que generar; auditoría de preview **REQUIERE DEFINICIÓN**. |

#### `importacion` — UI G/S

| Endpoint | Método, L/E | UI | Dato del navegador | Cartera hoy | Regla propuesta |
| --- | --- | --- | --- | --- | --- |
| `/importacion` | GET L HTML | G/S | — | N | Página sin datos. |
| `/importacion/configuraciones` | GET L+E (actualiza configuración) | G/S | — | N | Sesión + G/S; alcance de configuraciones para S **REQUIERE DEFINICIÓN**. |
| `/importacion/analizar` | POST L+E (configuración) | G/S | `id_config`, periodo, tipo, archivo | N | Resolver `idcartera` del `id_config` en servidor; perfil/ámbito de S **REQUIERE DEFINICIÓN**. |
| `/importacion/saldos/analizar` | POST L+E (configuración) | G/S | `id_config`, archivo | N | Misma autorización que reemplazar; **REQUIERE DEFINICIÓN**. |
| `/importacion/saldos/reemplazar` | POST E (DELETE/INSERT) | G/S | `id_config`, `usuario`, archivo | N | Autor de sesión; **REQUIERE DEFINICIÓN** si S puede reemplazar y qué carteras. |
| `/importacion/lotes` | GET L+E (DDL posible) | G/S | `limit` | N | Sesión + G/S; lotes de S según cartera **REQUIERE DEFINICIÓN**. |
| `/importacion/lotes/{id_lote}/errores` | GET L+E (DDL posible) | G/S | `id_lote`, `limit` | N | Resolver cartera del lote antes de entregar errores; alcance de S **REQUIERE DEFINICIÓN**. |
| `/importacion/confirmar` | POST E (DELETE/UPDATE/INSERT) | G/S | `id_config`, tipo, periodo, `usuario`, archivo | N | Autor de sesión; **REQUIERE DEFINICIÓN** si S confirma y qué carteras/configuraciones. |
| `/importacion/cierre/validar` | POST L+E (DDL posible) | G/S | `id_config`, periodo | N | Mismo alcance que ejecutar; **REQUIERE DEFINICIÓN**. |
| `/importacion/cierre/ejecutar` | POST E (histórico) | G/S | `id_config`, periodo, modo, `usuario` | N | Autor de sesión; **REQUIERE DEFINICIÓN** si S ejecuta cierres y qué carteras. |

#### `susurro_ia` — UI G

| Endpoint | Método, L/E | UI | Dato del navegador | Cartera hoy | Regla propuesta |
| --- | --- | --- | --- | --- | --- |
| `/susurro-ia` | GET L HTML | G | — | N | Página sin datos. |
| `/susurro-ia/sesiones` | POST E memoria | G | `agente`, `cartera`, `modo` | N | Vincular dueño a sesión backend; uso por G o por A **REQUIERE DEFINICIÓN**. |
| `/susurro-ia/sesiones/{session_id}` | GET L | G | `session_id` | N ni dueño | Sesión + dueño; uso por perfil **REQUIERE DEFINICIÓN**. |
| `/susurro-ia/fragmentos` | POST E memoria + OpenAI | G | `session_id`, texto, origen | N ni dueño | Sesión + dueño; límites de tamaño/uso/costo **REQUIEREN DEFINICIÓN**. |
| `/susurro-ia/sesiones/{session_id}/limpiar` | POST E memoria | G | `session_id` | N ni dueño | Sesión + dueño; perfil **REQUIERE DEFINICIÓN**. |
| `/susurro-ia/sesiones/{session_id}/cerrar` | POST E memoria | G | `session_id` | N ni dueño | Sesión + dueño; perfil **REQUIERE DEFINICIÓN**. |

#### `pagos` — UI G/S

| Endpoint | Método, L/E | UI | Dato del navegador | Cartera hoy | Regla propuesta |
| --- | --- | --- | --- | --- | --- |
| `/pagos` | GET L HTML | G/S | — | N | Página sin datos. |
| `/pagos/validar` | POST E staging | G/S | `formato`, `usuario_carga`, archivo | N; formato determina cartera | Autor de sesión; quién carga y para qué cartera **REQUIERE DEFINICIÓN**. |
| `/pagos/confirmar/{id_importacion}` | POST E publicación | G/S | `id_importacion` | N | Resolver cartera/periodo del ID; quién publica o republica **REQUIERE DEFINICIÓN**. |
| `/pagos/importaciones` | GET L | G/S | `codmes`, `activos`, `limit` | N | Sesión + G/S; cartera visible para S **REQUIERE DEFINICIÓN**. |
| `/pagos/resumen` | GET L | G/S | — | N | Igual que importaciones. |
| `/pagos/cortes-activos` | GET L | G/S | `codmes` | N | Igual que importaciones. |

#### `planes_mejora` — UI a través de `ia_feedback`: G/S/M, con sobrescritura individual

| Endpoint | Método, L/E | UI | Dato del navegador | Cartera hoy | Regla propuesta |
| --- | --- | --- | --- | --- | --- |
| `/planes-mejora` | GET L | G/S/M o permiso individual | `estado`, `agente` filtros | N; **sin sesión por excepción HTML** | Exigir sesión de forma explícita + `tiene_vista(usuario, "ia_feedback")`; filtro por agente/cartera **REQUIERE DEFINICIÓN**. |
| `/planes-mejora` | POST E | G/S/M o permiso individual | `agente`, `responsable`, `usuario` | N | Creador de sesión; quién crea y cartera del agente **REQUIEREN DEFINICIÓN**. |
| `/planes-mejora/{id_plan}/cerrar` | POST E (incluye anular) | G/S/M o permiso individual | `id_plan`, estado, comentario, `usuario` | N | Autor de sesión; quién cierra/anula y alcance por cartera **REQUIEREN DEFINICIÓN**. |

#### `metas` — UI G

| Endpoint | Método, L/E | UI | Dato del navegador | Cartera hoy | Regla propuesta |
| --- | --- | --- | --- | --- | --- |
| `/metas` | GET L HTML | G | — | N | Página sin datos. |
| `/metas/importar/mibanco` | POST E | G | `codmes`, `usuario`, archivo | Cartera fija MiBanco; N respecto del usuario | Sesión + visión global + autor de sesión. |
| `/metas/resumen` | GET L+E (ALTER posible) | G | `codmes`, `tipo_medicion`, `grupo_cartera` filtros | N | Sesión + visión global. |
| `/metas/detalle` | GET L+E (ALTER posible) | G | Mismos filtros | N | Sesión + visión global. |

#### `score_telefonico` — API de la vista heredada `score_telefonico_v0.html`

`app_layout.js` no tiene entrada para `score_telefonico_v0.html`; su JS sí redirige a perfiles no gerenciales usando `localStorage`. La pantalla principal `score_telefonico.html` tiene clave `generador_bases` (G/S), pero consume `/generador-bases`, otro router. Por ello el perfil definitivo de la API heredada **REQUIERE DEFINICIÓN**; ningún chequeo del navegador protege la API.

| Endpoint | Método, L/E | UI | Dato del navegador | Cartera hoy | Regla propuesta |
| --- | --- | --- | --- | --- | --- |
| `/score-telefonico/contexto` | GET L (código) | v0: G por JS propio | `usuario`, `perfil` de almacenamiento local; se devuelven en respuesta | N; catálogo fijo | Tomar identidad de sesión; perfil de la API **REQUIERE DEFINICIÓN**. |
| `/score-telefonico/ultima-actualizacion` | GET L | v0: G | — | N | Sesión + perfil definido para Score. |
| `/score-telefonico/resumen` | GET L | v0: G | `idcartera` y filtros | N | Validar cartera permitida; perfil **REQUIERE DEFINICIÓN**. |
| `/score-telefonico/resultados` | GET L | v0: G | `idcartera`, búsqueda, orden y filtros | N | Igual que resumen. |
| `/score-telefonico/buscar` | GET L | Sin consumidor encontrado en v0 | `cartera` texto, DNI/teléfono y filtros | N | Resolver cartera y autorizarla; uso de ruta **REQUIERE DEFINICIÓN**. |
| `/score-telefonico/exportar` | GET L | v0: G | `idcartera`, búsqueda, orden y filtros | N | Misma regla que resultados. |
| `/score-telefonico/cliente` | GET L | Sin consumidor encontrado en v0 | `cartera` texto, DNI | N | Resolver cartera y autorizarla; uso de ruta **REQUIERE DEFINICIÓN**. |
| `/score-telefonico/catalogos` | GET L | v0: G | `idcartera` opcional | N | Catálogo según cartera permitida; perfil **REQUIERE DEFINICIÓN**. |
| `/score-telefonico/refrescar` | POST E (ejecuta SP) | Sin botón/consumidor encontrado en v0 | — | N; refresco global | **REQUIERE DEFINICIÓN** quién puede ejecutar el refresco global. |

**(a) Aplicable sin decisión de Hardy, cuando autorice la implementación.** Mantener la sesión existente y cerrar la excepción de `GET /planes-mejora`; usar identidad y perfil de la sesión para trazas y permisos, conservando `usuario` cuando sea filtro de agente; aplicar a `resumen-agente` y `ritmo-agente` la regla ya existente de Compromisos; distinguir filtros de cartera de autorización real y resolver IDs de objeto (`id_lote`, `id_carga`, `id_importacion`, `id_pauta`, `session_id`) en servidor antes de entregar o modificar datos; asegurar que `/validar` de pagos y `/preview` de documentos se traten como escrituras. Los perfiles que Fase 6 ya respalda sin excepción de negocio son G en catálogos y consultas de administración de pautas/metas, G en el panel corporativo, y G/S en las lecturas de Canales/Pagos; sus endpoints siguen sin imponerlos. C4 se ocupa de la traza y C5 de errores técnicos: no los implementé aquí.

**(b) REQUIERE DEFINICIÓN de Hardy.** Importación: alcance de S por cartera/configuración y permiso para reemplazar, confirmar y cerrar; comprobar en BD si configuraciones comparten tablas. Pautas: quién publica/archiva y quién puede usar `aplica_todas`. Metas por agente: si S puede fijarlas. Documentos: JEFE DE COBRANZA, importación del directorio, `excepcion`, auditoría de preview y alcance por cartera. Canales, Control Horario, PDP de hoy y Pagos: cartera visible y editable por S, publicación/republicación de pagos. Planes: crear/cerrar/anular por S/M y mapeo de la cartera guardada como texto. Susurro IA: G o A y límites de uso/costo. Score heredado: perfil, rutas sin consumidor y autorización del refresco global. No se dedujo ninguna de estas reglas de una pantalla oculta.

**Verificación y abierto.** Conté los 79 decoradores (`rg '^@router'`) y cotejé las 12 tablas con sus firmas y con `app_layout.js`; `git status --short` estaba limpio antes de estas notas. Esta revisión es estática: no demuestra respuestas HTTP, permisos efectivos de usuarios, contenido de configuraciones ni comportamiento SQL real. No cambié código ni ejecuté pruebas, porque C3 pide solo diagnóstico. Quedan las decisiones (b) y la implementación futura de (a) para tareas autorizadas por separado.

### C3.1 · Proteger la lectura de planes de mejora (30/11/2026)

- **Hecho:** `GET /planes-mejora` ahora exige `requiere_clave_definitiva` y `exigir_vista(usuario, "ia_feedback")` antes de consultar los planes. Dejé intactos los filtros `estado` y `agente` y las rutas de creación/cierre. Revisé los otros GET de un solo segmento de los routers registrados con `SESION_API`: los que existen devuelven archivos HTML; no encontré otra lectura de datos con la misma excepción.
- **Verificación API:** `tests/test_sesion_api.py` comprueba 401 sin token, 403 con sesión sin la vista y 200 con la vista, sin abrir BD; comprueba también que los filtros llegan a `listar_planes`. Se corrigió la clasificación de `/planes-mejora` en la prueba general que antes lo trataba como página HTML. Archivo focalizado: 8 aprobadas.
- **Verificación frontend:** `ia_feedback.html` carga `session.js`, `ia_feedback.js` y `ia_feedback_vistas.js` en ese orden. La prueba Node `planes_mejora_carga_con_bearer` ejecutó `cargarPlanesV2`, comprobó `Authorization: Bearer tok` y que el plan de la respuesta se guarda en la vista. No modifiqué JS/CSS de producción; sus `?v=` no requieren cambio.
- **Suite y abierto:** `python -m pytest -q` desde la raíz, fuera del sandbox porque este bloquea el socket interno de TestClient: **545 aprobadas, 1 fallida, 146 subpruebas aprobadas**. La única falla es la ya conocida `tests/test_ia_reporteria_cache.py::CacheReporteriaIaTests::test_recarga_reusa_respuesta_y_cambio_en_sql_la_invalida` (`ia_audio_service` no tiene `_REPORTERIA_CACHE`). La verificación de frontend fue simulada con Node, no una sesión de navegador ni datos reales. El alcance por agente/cartera de los planes sigue pendiente de las definiciones de C3.

### C1.1 · Raíz del script manual de OpenAI (30/11/2026)

- **Hecho:** cambié solo `Path(__file__).resolve().parents[2]` por `parents[1]` en `tools/probar_openia.py` para que `BASE_DIR` sea la raíz de `crm_sac_cobranzas`.
- **Verificación y abierto:** calculé la ruta con `pathlib` sin importar ni ejecutar el script: `parents[1] == Path.cwd()` dio `True` desde la raíz del CRM. No leí `.env`, no hice llamada a OpenAI y no hay prueba de la API externa. `git diff --check` no mostró errores. No hice push.

### Verificación previa al commit C3.1 + C1.1 (30/11/2026)

- `python -m pytest -q` desde la raíz, antes de preparar los commits: **545 aprobadas, 1 fallida, 146 subpruebas aprobadas** en 52,92 s. La única falla sigue siendo `tests/test_ia_reporteria_cache.py::CacheReporteriaIaTests::test_recarga_reusa_respuesta_y_cambio_en_sql_la_invalida`: falta `_REPORTERIA_CACHE` en `app.services.ia_audio_service`. No se cambió esa prueba ni el servicio; requiere decisión separada.

### C6 · Diagnostico de departamento en 126 y 128 (30/11/2026)

- **Hecho:** agregue `tools/sql/diagnostico_zonas_126_128.sql`, de solo lectura. Primero muestra `Campo`, `Nivel`, `Tabla` y `Columna` instalados en `score.CampoCartera` para DEPARTAMENTO en 126/128. El armado en `score_telefonico_fase4.sql` toma `c.DNI` de la vista, lo convierte a texto y recorta espacios para poblar `score.BaseTrabajoDato.DNI`; esa es la llave actual, no la columna DEPARTAMENTO.
- **Que debe correr Hardy:** el script completo en SSMS sobre CobAuto. El segundo resultado muestra por cartera el ultimo `FECHA_CORTE` disponible y los DNI de la base que cruzan con la vista por (1) DNI exacto recortado, (2) DNI rellenado a ocho posiciones y (3) DNI convertido a numero. Para cada candidata informa DNI de base con llave, DNI que cruzan y los que cruzan con departamento informado. El tercer resultado contrasta con los DNI que ya tienen DEPARTAMENTO guardado en `score.vw_DatoCliente`. Solo devuelve agregados, no DNI ni nombres.
- **Verificacion y abierto:** coteje las columnas y la conversion de DNI con `score_telefonico_fase4.sql`, el mapeo de 126/128 y el uso de `vw_DatoCliente` en el diagnostico anterior de zonas. El archivo tiene CRLF y no contiene DML ni DDL. No ejecute SQL ni consulte datos reales: los conteos y la causa de la cobertura baja siguen sin comprobar. Si la llave exacta cruza mucho pero los DNI con departamento son pocos, revisar la disponibilidad del valor en la fuente y lo guardado; si una llave alternativa cruza mas, investigar el formato sin cambiar aun la union. Comparar tambien `FECHA_CORTE` con el corte de la base: cortes distintos limitan la conclusion. El arreglo queda pendiente del resultado de Hardy.
