# Pendientes para Codex · Formatos de descarga del generador de bases · 30/11/2026

Escrito por Claude el 30/11/2026 a pedido de Hardy.
**Reglas:** las de la sección 0 de `docs/PENDIENTES_CODEX_ZONAS_Y_ALERTAS.md` (no inventar datos, columnas ni tablas; no leer `.env`; CRLF; `?v=` por SHA-1; SQL autocontenido que corre Hardy; pruebas; permisos en el backend).
Haz **solo** la tarea que Hardy te pida, en orden. Anota todo en "Notas de Codex" al final.

---

## 1. Qué existe hoy

- `app/services/generador_bases_service.py`:
  - `exportar_base(id_base, formato)` arma **el mismo Excel para todos los canales**, con las columnas `COLUMNAS_ARCHIVO`: CODIGO_BASE, IDCARTERA, POSICION, DNI, IDCLIENTE, TELEFONO, ORDEN_CLIENTE, SCORE, TRAMO;
  - el CSV (`COLUMNAS_CSV`) ya es IDCLIENTE, TELEFONO (24/11). **No cambia.**
- Canales: `CANALES` en `app/services/generador_bases_reglas.py` (PRED, PREVIEW, IVR, SMS, OTRO); el canal de cada base está en `score.Base.Canal`.
- Orden de la base: `Posicion = ROW_NUMBER() OVER (ORDER BY Score DESC, DNI, rn)`; `rn` es el orden del teléfono dentro del cliente. Se guarda en `score.BaseDetalle` al generar.
- `score.BaseDetalle` guarda Posicion, IdCartera, DNI, IdCliente, Telefono, Score, Tramo y OrdenCliente. **No guarda** capital, campaña, deuda total ni nombre.

## 2. Qué pidió Hardy (30/11)

**Excel según el canal de la base:**

| Canal | Columnas, en este orden | Referencia |
|---|---|---|
| SMS | `numero`, `mensaje` (vacío: lo escribe el usuario en MOWA), `dni`, `opcional1` capital, `opcional2` deuda total, `opcional3` campaña, `opcional4` nombre | Plantilla `Plantilla-base-mowa_5.xlsx`: una hoja `Hoja1` y encabezados en minúscula. La plantilla trae `opcional1` a `opcional3`; la cuarta columna está en la decisión D1. |
| IVR / TTS | documento, teléfono, y las mismas cuatro opciones: capital, deuda total, campaña, nombre | Nombres exactos de los encabezados: decisión D2. |
| Predictivo y Preview | DOCUMENTO, IDCLIENTE, TELEFONO, CAPITAL/CAMPAÑA, SCORE, TRAMO_SCORE | Ver decisión D3. |
| Otro | Sin cambios (formato actual). | — |

- **CSV:** sigue siendo IDCLIENTE, TELEFONO, en todos los canales.
- **Nombre:** primer nombre y primer apellido.
- **Orden:** a veces, por estrategia, la base se ordena por capital/campaña de mayor a menor, para que primero caigan los montos más altos.

**De dónde sale la campaña** (Hardy):
- en general viene en la asignación, o viene el porcentaje para calcularla;
- **MiBanco (112):** es una regla de cálculo (sección 3);
- **Compartamos Vigente (126 / 128):** la campaña es el capital.

---

## 3. Regla de campaña MiBanco (dada por Hardy el 30/11)

- **Fuente:** `DESARROLLO.DBO.ACT_MIBANCO_CASTIGO`. Una fila por préstamo: NRO_DOC, COD_CLI, COD_PRE, PRIORIDAD_CAST_COBEX, MAX_MOR_CLI, SAL_PRE.
- **Fórmulas:**
  - campaña real = `CEILING(SAL_PRE × (1 − descuento))`;
  - campaña SISCOB = `CEILING(SAL_PRE × (1.20 − descuento))`.
- **Descuento** según prioridad y días de mora máxima del cliente (`MAX_MOR_CLI`):

| Mora (días) | PRIORIDAD 3 | PRIORIDAD 2 | PRIORIDAD 1 |
|---|---|---|---|
| 151–240 | 0.60 | 0.65 | 0.70 |
| 241–360 | 0.60 | 0.65 | 0.70 |
| 361–540 | 0.65 | 0.70 | 0.75 |
| 541–720 | 0.65 | 0.70 | 0.75 |
| 721–1080 | 0.70 | 0.75 | 0.80 |
| 1081–1440 | 0.70 | 0.75 | 0.80 |
| 1441–1800 | 0.75 | 0.80 | 0.85 |
| 1801–2160 | 0.75 | 0.80 | 0.85 |
| 2161–2700 | 0.80 | 0.85 | 0.90 |
| 2701–3240 | 0.85 | 0.90 | 0.95 |
| ≥ 3241 | 0.85 | 0.90 | 0.95 |

- **Sin campaña (NULL):** mora menor que 151, prioridad distinta de 1–3, o mora con decimales que caiga entre dos tramos (por ejemplo 240,5).
  - Infórmalos en el diagnóstico (G1), con conteos.
  - **No les asignes un descuento.**

---

## 4. Tareas

### G1 · Diagnóstico de fuentes (solo lectura, sin cambiar código)
Para cada cartera que hoy usa el generador (`listar_carteras`), una tabla con:
- **Capital:** qué campo usa hoy la base (`Capital` / `CapitalSac`) y de qué tabla sale.
- **Deuda total:** si existe en `score.Campo` / `score.CampoCartera` o en la asignación de la cartera; con tabla y columna exactas. Si no existe, decirlo.
- **Campaña:**
  - MiBanco: la regla de la sección 3;
  - Vigente 126/128: capital;
  - el resto: buscar la columna de campaña o el porcentaje de descuento en la asignación.
  - Si no se encuentra, dejar «SIN FUENTE». **No asumas que una columna con nombre parecido es la campaña:** anótala como candidata para que Hardy la confirme.
- **Nombre:**
  - si SISCOB (`siscob.dbo.Cliente` u otra tabla ya usada por el CRM) tiene nombres y apellidos en campos separados, o solo el nombre completo;
  - si solo hay nombre completo, muestra **sin datos de clientes reales** el patrón del campo (por ejemplo «APELLIDOS, NOMBRES» o «NOMBRES APELLIDOS»), deducido de los separadores o del conteo de palabras.
- **MiBanco:** script `tools/sql/diagnostico_campania_mibanco.sql`, solo `SELECT`, con:
  - préstamos por prioridad y tramo de mora;
  - préstamos sin campaña, por motivo;
  - clientes con más de un préstamo;
  - si `MAX_MOR_CLI` es siempre entero.

**Terminado cuando:** las tablas y el script están en las notas o en `tools/sql`, y las decisiones de la sección 5 que dependen de ese resultado quedan con la información necesaria para que Hardy las tome.

### G2 · Campaña MiBanco como vista (después de G1 y D4/D5)
- **Script:** `tools/sql/score_telefonico_fase22_campania_mibanco.sql`, autocontenido y repetible.
- **Tabla de descuentos:** la tabla de la sección 3 escrita como `VALUES` (prioridad, mora desde, mora hasta, descuento), no como 66 `WHEN`. Así un cambio de porcentajes es una sola fila.
- **Vista:** por préstamo y por cliente (según D4), con campaña real y campaña SISCOB.
- **Validación en el script:** compara la vista contra el `CASE` original de Hardy sobre toda `ACT_MIBANCO_CASTIGO`. Debe dar **0 diferencias** en ambas campañas; si hay alguna, el script lo informa y no se usa la vista.
- **Terminado cuando:** el script existe y las notas explican qué debe revisar Hardy en la validación.

### G3 · Guardar los montos de la base al generarla (después de G1)
El orden por monto se decide al generar y el archivo debe reflejar la base tal como se generó, aunque la asignación cambie después.
- **Script SQL repetible:** agrega a `score.BaseDetalle` las columnas `Capital`, `Campania` y `DeudaTotal` (decimal, aceptan NULL).
  - Las bases anteriores quedan con NULL; su descarga muestra esas columnas vacías, no las recalcula.
- **En `generar_base`:** guardar esos montos con la fuente definida en G1/D6 para cada cartera.
- **El nombre no se guarda en la base:** se lee al descargar, por IdCliente, para no duplicar datos personales.

### G4 · Orden por capital o campaña (después de G3)
- **Pantalla del generador:** un selector «Ordenar base por»:
  - «Score (mayor a menor)», que es el actual y queda por defecto;
  - «Capital (mayor a menor)»;
  - «Campaña (mayor a menor)», solo si la cartera tiene fuente de campaña.
- **Receta:** el orden elegido se guarda en `receta` (lo ve el histórico) y cambia solo la `Posicion`:
  - `ORDER BY <monto> DESC, Score DESC, DNI, rn`;
  - el monto es el del **cliente**, así que sus teléfonos quedan juntos y en el mismo orden interno.
- **Montos NULL** al final.
- **El orden no cambia** qué clientes ni qué teléfonos entran en la base.

### G5 · Formatos de descarga por canal (después de G3 y de las decisiones D1–D3, D7 y D8)
- `exportar_base` elige las columnas del Excel según `score.Base.Canal`, con las tablas de la sección 2. El CSV no cambia.
- **SMS:** igual a la plantilla MOWA: hoja `Hoja1`, encabezados en minúscula, `mensaje` vacío en todas las filas.
- **Tipos de dato:**
  - **DNI y documento como texto,** para no perder ceros a la izquierda ni romper carnés de extranjería. La plantilla MOWA trae el ejemplo como número; ver D8.
  - Teléfono como número de 9 dígitos.
  - Montos con dos decimales.
- **Montos sin fuente:** si la cartera no tiene fuente de un monto, la celda va vacía (nunca 0).
- **Pruebas:** una por canal (encabezados, orden de columnas, tipos, `mensaje` vacío, montos vacíos si no hay fuente) y una del orden por monto (G4).

**Terminado cuando:**
- las pruebas pasan;
- la suite queda igual (salvo la falla conocida de caché IA);
- Hardy descargó una base de prueba de cada canal y la subió a MOWA, a la plataforma de IVR y al marcador sin errores.

---

## 5. Decisiones de Hardy (antes de G2–G5)

| # | Pregunta |
|---|---|
| D1 | La plantilla MOWA tiene 3 opcionales y se piden 4 datos. ¿MOWA acepta `opcional4`? Si no, ¿cuál de los cuatro sale? |
| D2 | IVR/TTS: ¿cómo se llaman exactamente los encabezados que pide la plataforma? (si hay plantilla, pasarla) |
| D3 | Predictivo/preview: ¿«CAPITAL/CAMPAÑA» es **una** columna (campaña si existe, si no capital) o **dos** columnas (CAPITAL y CAMPAÑA)? |
| D4 | MiBanco: un cliente con varios préstamos, ¿campaña = suma de sus préstamos? |
| D5 | MiBanco: en SMS/IVR y en el orden, ¿se usa la campaña real (1 − desc.) o la de SISCOB (1,20 − desc.)? |
| D6 | Carteras sin campaña en la asignación (según G1): ¿columna vacía, o hay porcentaje para calcularla? |
| D7 | SMS e IVR: ¿una fila por cada teléfono de la base (como hoy) o solo el primer teléfono de cada cliente? |
| D8 | ¿MOWA acepta el DNI como texto? Si exige número, se pierden los ceros a la izquierda. |
| D9 | Nombre: si SISCOB solo tiene el nombre completo, ¿qué patrón sigue, para tomar primer nombre y primer apellido? (depende de G1) |

---

## Notas de Codex
(Anota aquí, por tarea, qué hiciste, cómo lo verificaste y qué quedó abierto.)

### G1 · Diagnóstico de fuentes (30/11/2026)

**Alcance y método.** Revisé `listar_carteras`, `sql_seleccion` y `exportar_base` del generador; las fuentes instalables en `tools/sql/score_telefonico_fase4.sql` y `score_telefonico_fase17_sac.sql`; y las consultas de asignación ya usadas por `documentos_service.py` y `cliente_crm_service.py`. No consulté CobAuto ni SISCOB. `listar_carteras` lee `score.BaseTrabajoEstado` en vivo; por eso la siguiente tabla cubre las diez carteras con nombre en el código, **no certifica cuáles están armadas hoy**. `tools/sql/diagnostico_fuentes_generador_g1.sql` enumera las carteras y combinadas instaladas y los campos relevantes del catálogo, sin mostrar datos de clientes; Hardy debe correrlo para confirmar el inventario actual. Los scripts de instalación incluyen `CAPITAL` en `score.Campo`/`score.CampoCartera` para las diez y no encontré un campo de deuda total ni de monto de campaña listo para exportar. La base usa `score.vw_BaseTrabajo.Capital` en las diez; **no usa `CapitalSac`** para generar ni ordenar, aunque este campo adicional exista para 126, 128 y 133. `score.BaseDetalle` guarda el teléfono y el score, no los montos.

| Cartera | Capital que usa hoy la base (origen de `score.BaseTrabajoCliente.Capital`) | Deuda total localizada | Campaña localizada |
|---|---|---|---|
| 112 MiBanco Castigo | `MiBanco_Cobranzas.dbo.VW_MB_CASTIGO_CLIENTE_CORTE.CAPITAL_SOLES` | `Desarrollo.dbo.ACT_MIBANCO_CASTIGO.IMP_TOT_DEU`, por préstamo; requiere decidir agregado por cliente. No está en `score.Campo`. | Regla de la sección 3 sobre `ACT_MIBANCO_CASTIGO.SAL_PRE`, `PRIORIDAD_CAST_COBEX`, `MAX_MOR_CLI`; no asignar descuento a filas fuera de matriz. D4 y D5 pendientes. |
| 117 Interbank | `Interbank_Cobranzas.dbo.TBL_IBK_CLIENTE_HISTORICO.CAPITAL_CLIENTE` | **SIN FUENTE** verificada en las rutas revisadas. | **SIN FUENTE** de monto. Candidatos de descuento, no equivalentes confirmados a campaña: `Interbank_Cobranzas.dbo.TBL_IBK_CUENTA_HISTORICO.PCT_DSCTO_CANCELACION` y `.PCT_DSCTO_FERIA`, a nivel cuenta. |
| 124 Compartamos Castigo IND | `Compartamos_Castigo_Cobranzas.dbo.CASTIGO_IND_CLIENTE_BI_HISTORICO.CAPITAL_TOTAL` | `Desarrollo.dbo.SAC_CAR_BIZNESCOB.[Deuda_Total ]`, por operación, en la consulta de Documentos; requiere cruce y agregado. | **SIN FUENTE confirmada para la base**. Candidato: `Desarrollo.dbo.COMPARTAMOS_CASTIGO.Porcent_Camp` aplicado a `.SdoCap` en Documentos; confirmar vigencia y agregado. |
| 126 Compartamos Vigente IND | `Compartamos_Vigente_Cobranzas.dbo.VW_COMPARTAMOS_VIGENTE_CLIENTE_BI_ANALITICO.CAPITAL_TOTAL` | `Desarrollo.dbo.compartamos_individual.[Saldo Total x Cliente]` en Documentos; comprobar grano y corte frente a la base. | **Capital**, por definición de Hardy en la sección 2; usar el capital de la base solo cuando G3 quede definido. |
| 128 Compartamos Vigente CCM | La misma vista que 126, filtrada por `ID_CARTERA=128`, columna `CAPITAL_TOTAL` | `Desarrollo.dbo.compartamos_ccm.[Saldo Total x Cliente]` en Documentos; comprobar grano y corte. | **Capital**, por definición de Hardy en la sección 2. |
| 132 SIP (Financiera OH) | `Financiera_OH_Cobranzas.dbo.TBL_SIP_CLIENTE_BI_HISTORICO.SLD_CAPITAL_ASIG` | `Desarrollo.dbo.actualizacionfoh.SLD_TOTAL_ASIG`, por cuenta en Documentos; requiere agregado y corte. | **SIN FUENTE confirmada**. Candidatos en `actualizacionfoh`: `LTD_PLUS`, `LTD_ESPECIAL_FERIA`, `LTD`, que Documentos prioriza para `MejorLTD`; no se ha demostrado que sean la campaña de la base. |
| 133 Compartamos Grupal Vigente | `Compartamos_Vigente_Cobranzas.dbo.VW_COMPARTAMOS_GRUPAL_INTEGRANTE_BI_ACTUAL.CAPITAL_INTEGRANTE` | `Desarrollo.dbo.SAC_CAR_BIZNESCOB.[Deuda_Total ]`, por operación en Documentos; requiere agregado. | **SIN FUENTE única confirmada**. Candidatos en `Desarrollo.dbo.compartamos_grupal`: `[Mto CancelacionCliente]`, `[% Campaña Cliente]`, `[% Campaña Cliente 100%]` y `[% Cancelación Cliente]`; el CRM maneja varias alternativas y falta elegir una regla. |
| 137 Propia Interbank | `Interbank_Propia_Cobranzas.dbo.VW_PROPIA_CLIENTE_CORTE.CAPITAL_SOLES` | En Documentos se calcula desde `Desarrollo.dbo.CARTERA_IBK_PROPIA`: `CAPITAL + INTERES_REGULAR + INTERES_COMPENSATORIO`, por cuenta; requiere validar agregado. | **SIN FUENTE confirmada**. Candidato `Desarrollo.dbo.CARTERA_IBK_PROPIA.IMPORTE_CANCELACION`, usado en Documentos; confirmar si es campaña. |
| 144 Compartamos Grupal Castigo | `Compartamos_Castigo_Cobranzas.dbo.VW_CASTIGO_GRUPAL_CLIENTE_DETALLE_CORTE.CAPITAL` | `Desarrollo.dbo.SAC_CAR_BIZNESCOB.[Deuda_Total ]`, por operación en Documentos; requiere agregado. | **SIN FUENTE confirmada para la base**. Candidato `Desarrollo.dbo.COMPARTAMOS_GRUPAL_CASTIGO.Porcent_Camp` aplicado a `.SdoCap` en Documentos; confirmar regla y agregado. |
| 148 Propia SIP | `PROPIA_COBRANZAS.dbo.VW_PROPIA_CLIENTE_CORTE.CAPITAL_SOLES` | `Desarrollo.dbo.propia_financieraoh.DEUDA_TOTAL`, por cuenta en Documentos; requiere agregado. | **SIN FUENTE** encontrada en las rutas revisadas. |

**Combinadas.** El código de `score_telefonico_fase10_combinadas.sql` configura 901 = 126 + 128, pero `listar_carteras` solo la ofrece si está activa y sus miembros están armados y permitidos. Cada fila de la base retiene su `IdCartera` real; para 901 se aplicarían las fuentes de 126 o 128 según esa fila, sujetas a la misma validación de grano/corte. La base combinada puede eliminar duplicados de DNI + teléfono por score; no hay en el código una regla de montos por cliente para ese caso. Otras combinadas activas, si existen en BD, no son enumerables sin consultar `score.CarteraCombinada`.

**Nombre y decisión D9.** El CRM consulta `siscob.dbo.Cliente.NOMBRECLIENTE` como campo completo; no encontré en esas consultas campos separados de nombres/apellidos de esa tabla. La asignación `Desarrollo.dbo.CARTERA_IBK_PROPIA` sí tiene `PRIMER_NOMBRE`, `SEGUNDO_NOMBRE`, `APELLIDO_PATERNO` y `APELLIDO_MATERNO`, pero eso no demuestra el formato de SISCOB para las demás carteras. Preparé `tools/sql/diagnostico_nombre_cliente_g1.sql`: lista solo nombres de columnas y cuenta los patrones `SIN_COMA`, `UNA_COMA` y `VARIAS_COMAS` con cantidad de palabras a cada lado, sin mostrar ningún nombre ni documento. **Patrón observado: pendiente de ejecución por Hardy.** Una coma puede sugerir `APELLIDOS, NOMBRES`; las palabras sin coma no prueban su orden. D9 queda abierta hasta ver conteos y confirmar la convención.

**MiBanco y decisiones D4/D5.** Preparé `tools/sql/diagnostico_campania_mibanco.sql` con solo `SELECT`: cuenta préstamos por prioridad y los 11 tramos exactos de la sección 3; separa los no calculables por motivo principal (mora nula/no numérica, menor que 151, prioridad fuera de 1–3, mora decimal entre tramos y `SAL_PRE` no numérico/nulo); cuenta clientes con más de un préstamo por `COD_CLI` sin mostrar ese código; y cuenta moras enteras frente a decimales. No calcula ni asigna descuentos. Hardy debe ejecutar el script en CobAuto y revisar especialmente los conteos fuera de matriz, los `COD_CLI` nulos/no numéricos y los clientes con múltiples préstamos antes de decidir D4; D5 requiere elegir campaña real o SISCOB. No hay conteos reales aún.

**Verificación y abierto para D6/G3.** Cotejé las columnas de los diagnósticos con las consultas y los scripts existentes; la búsqueda de sentencias DML/DDL al inicio de línea no encontró ninguna en los tres scripts. Los cuatro archivos de G1 tienen CRLF y `git diff --check` no informó errores de los archivos seguidos. No ejecuté SQL ni cambié código de producción. Para 117 y 148 no hay campaña identificada; para 124, 132, 133, 137 y 144 solo hay candidatos que requieren confirmación de Hardy. Para deuda total de 117 no hay fuente verificada. Los demás campos de deuda citados necesitan validar unión, fecha de corte y agregado cliente frente a la base antes de guardarlos; ningún monto se debe rellenar con cero. Estas conclusiones son de lectura de código, no validación SQL. Hardy debe correr los tres scripts para cerrar conteos y fuentes instaladas; no hay prueba de ejecución SQL aún.
