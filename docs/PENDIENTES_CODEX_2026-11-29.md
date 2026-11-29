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
