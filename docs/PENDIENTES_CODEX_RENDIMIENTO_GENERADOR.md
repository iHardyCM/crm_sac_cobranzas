# Codex · Rendimiento del generador de bases (14/12/2026)

> **Estado (14/12/2026, 08:54): DESCARTADO por Hardy.** No se construye la foto de la cartera (T1) ni el resto por ahora.
> La lentitud del 14/12 en la 133 se atribuye a saturación del servidor (la misma copia tardó 2,5 s el 12/12).
> La entrega 1 de Codex mostró que la foto necesitaría marcas de cambio en unas diez tablas (score.TelefonoScore,
> TelefonoUniverso, Caracteristicas, BaseTrabajoCliente, GestionCliente, GestionTelefono, PdpAnteriorCliente,
> SacCartera, SacCarga, SacClienteDia) y columnas que dependen de la fecha de hoy (EstadoSeguimiento, PdpAnteriorMes,
> SeguimientoMes, DiasDesdeCompromiso, EnSac): riesgo de datos desactualizados. Se reabre solo si la lentitud se
> repite con el servidor sin carga. Se conserva la medición como referencia.

Contexto para Codex: aquí está todo lo necesario para empezar.

## 1. Problema

En carteras grandes cada clic del generador tarda de 15 a 60 s. Hardy (14/12) en la 133 (grupal vigente,
186 mil teléfonos): abrir el generador 21,7 s; filtrar 20,4 s; abrir el modal de filtros 28,5 s; cada filtro
siguiente unos 23,5 s. En la 126 (25 mil teléfonos) un clic tarda de 4 a 7 s.

## 2. Medición real (logs/app.log del servidor, líneas «Generador consulta … tiempos_ms=…»)

Mediana por clic en la 133 (11, 12 y 14/12):

| Etapa | 11/12 | 12/12 | 14/12 | Qué es |
|---|---|---|---|---|
| lectura_vista | 2,6 s | 2,5 s | **9,1 s** (máx. 23,6) | copiar `score.vw_BaseTrabajo` de la cartera a `#gb_a` (todas las columnas) |
| lectura | 3,6 s | 2,6 s | 4,8 s (máx. 33,3) | `UPDATE Fallo` (máscara de pasos) + índice sobre la copia |
| totales | 0,5 s | 0,4 s | 0,8 s | |
| pagina | 0,2 s | 0,1 s | 0,5 s (**una de 49 s**, sin filtros) | página de 50 filas |
| conteos_vista | 3,2 s | 2,8 s | 3,4 s | segmentadores sobre la vista |
| conteos_datos | 3,9 s | 1,8 s | 2,6 s | campos por cuenta (`score.vw_DatoCliente`) |
| **Clic completo** | 14,0 s | 10,3 s | **23,3 s** (máx. 61,5) | |

Sobre todos los clics de la 133: lectura_vista 35 %, lectura 26 %, conteos 25 %, página 9 %, totales 5 %,
condiciones del día 0,4 % (la caché R3 funciona).

Conclusiones:
1. **La copia por clic es el cuello y es inestable**: los mismos datos tardan 2,5 s un día y 9–23 s otro.
   Depende de la carga del servidor (SQL Server 2019 Enterprise compartido con SISCOB) y de tempdb.
   Incluso la 126 (25 mil filas) tuvo copias de 3,8–4,5 s.
2. **Abrir el modal repite la consulta completa**: en el log, cada vez que se abre el modal aparece la misma
   receta dos veces (`conteos=False` y luego `conteos=True`), con copia incluida. Ej.: 12/12 08:38:08 y 08:38:30;
   14/12 08:37:47 y 08:38:40.
3. La página de 49 s (14/12 08:15:32, sin filtros, 186.677 teléfonos) es un caso aislado: investigar.

## 3. Cómo funciona hoy (código)

- `app/services/generador_bases_service.consultar` → `reglas.sql_materializar` (`app/services/generador_bases_reglas.py`):
  1. `SELECT TOP 0 t.*, Fallo INTO #gb_a FROM score.vw_BaseTrabajo`
  2. `INSERT INTO #gb_a SELECT t.*, 0 FROM score.vw_BaseTrabajo WHERE IdCartera IN (…)` ← **lectura_vista**
  3. `UPDATE #gb_a SET Fallo = máscara de pasos` + índice `(Fallo, DNI)` ← **lectura**
  4. embudo, totales, página y conteos sobre `#gb_a`.
- Nota del 01/12 en el código: con todo en un solo INSERT (vista + pasos), la 133 pasaba de 4 s a 73–116 s con
  condiciones del día. Por eso se copia primero y se calcula la máscara después. **No repetir ese error.**
- `generar` (base que se descarga) usa la misma materialización: la base generada debe seguir siendo
  exactamente lo que muestra la pantalla.
- Ya existe un patrón de caché con candado: condiciones del día (`score.CondicionDia`, `score.CondicionDiaEstado`,
  `asegurar_condiciones`, `sp_getapplock`). Úsalo como modelo.
- Ya probado y **descartado**: índice columnstore (no aceleró los conteos; ver diseño 20/11). Ya aplicado: conteos
  en una sola pasada (CROSS APPLY VALUES).

## 4. Qué construir

### T1 · Foto de la cartera (prioridad)
Que el clic no copie `vw_BaseTrabajo` completa.
- Tabla física por cartera (p. ej. `score.BaseTrabajoFoto`) con las columnas de `vw_BaseTrabajo`, más una tabla
  de estado (cartera, momento de la foto, filas, ms) y candado por cartera (`sp_getapplock`).
- **Vigencia: lo más importante.** Antes de diseñarla, haz el inventario de qué lee `vw_BaseTrabajo` y cuándo
  cambia cada fuente durante el día. Como mínimo:
  - última actualización OK de la cartera (`score.ActualizacionCartera`: Fin, Estado = 'OK', Modo = 'REAL');
  - la carga del SAC (`score.sp_CargarSac`, columnas CapitalSac / RangoCapitalSac / EnSac);
  - columnas que dependen de la fecha de hoy (p. ej. estado de seguimiento, «del mes»). Esas no se pueden
    congelar en la foto: la foto vale solo para ese día o esas columnas se calculan al consultar.
  - cualquier otra tabla de la vista que cambie sin pasar por «Actualizar».
  La foto se rehace si es de otro día o si alguna fuente cambió después de ella. Si una fuente no se puede
  vigilar, dilo en el informe; no supongas.
- Se rehace sola después de «Actualizar» (en `_actualizar_una`, después de `_despues_de_armar` y del rango de
  campaña) y, si hace falta, en la primera consulta (con candado: el segundo usuario espera y reutiliza).
- Por clic: calcular la máscara leyendo la foto, guardando en tempdb solo lo necesario (claves + Fallo +
  lo que pida el orden), y unir con la foto para totales, página y conteos. Si al medir resulta mejor otra
  forma, elígela con números.
- Cartera combinada (`sql_unico_combinada`) y zonas restringidas (`#zr`) deben seguir funcionando igual.
- Interruptor `GENERADOR_FOTO=1` en `.env`. Sin él, o si la foto falla, se usa el camino actual (y queda en el log).
- Agrega al log de tiempos las etapas nuevas (p. ej. `foto_vigente`, `foto_rehecha`) para comparar.

### T2 · Abrir el modal no repite la consulta
Al abrir el modal solo se piden los conteos; embudo, totales y página ya están en pantalla. Si un clic nuevo llega
mientras hay otro en curso, la pantalla descarta la respuesta vieja (no se encolan).

### T3 · Página de 49 s
Reproducir la página sin filtros de la 133 (`SQL_PAGINA`, búsquedas en `score.TelefonoDia`) y ver si fue
bloqueo o plan. Proponer índice o cambio solo si se confirma.

## 5. Reglas

- **No cambia ningún resultado.** Mismo embudo, totales, conteos, página y base generada (mismos teléfonos y
  mismo orden). Entrega una herramienta (p. ej. `tools/comparar_generador_foto.py`) que corra las mismas recetas
  por el camino actual y por la foto y compare todo. Recetas mínimas: base usual «nunca CEF» de 133 y 144,
  una de 112 con 4 condiciones del día, una con zonas restringidas, una cartera combinada y una con
  «teléfonos por cliente». Si algo difiere, se para.
- Scripts SQL en `tools/sql/` (base CobAuto), re-ejecutables, con bloque de verificación. Nivel de compatibilidad
  120: nada que exija 130+ (p. ej. OPENJSON). Sin columnstore.
- Archivos en CRLF. Pruebas con el `conftest.py` que simula `engine_siscob`.
- No tocar la lógica de filtros, el catálogo ni `rango_campania_service`.
- Distingue en el informe: lo necesario para probar, lo recomendable y lo que queda para después.
- Meta (no promesa): 133 y 144 con conteos por debajo de 5 s en la mediana y de 8 s en el p90, medido con el log.

## 6. Entrega

1. Inventario de fuentes de `vw_BaseTrabajo` y regla de vigencia de la foto (antes de programar, para que Hardy la apruebe).
2. Script SQL, código, pruebas y la herramienta de comparación.
3. Pasos de instalación en el servidor (orden, `.env`, reinicio) y cómo volver atrás.
4. Comandos de commit listos para ejecutar: `git add …` y `git commit -m "…" -m "…"`.
