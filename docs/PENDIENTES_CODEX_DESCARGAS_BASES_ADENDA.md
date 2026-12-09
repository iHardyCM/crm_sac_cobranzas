# Adenda · Formatos de descarga del generador de bases · 30/11/2026 (12:55)

Escrita por Claude con las respuestas de Hardy del 30/11. **Complementa `docs/PENDIENTES_CODEX_DESCARGAS_BASES.md`:**
- donde haya diferencias, **manda esta adenda**;
- la sección G3 de abajo **reemplaza** a la G3 del documento principal;
- las secciones 5.1 a 5.3 responden D4, D5 y D6 y agregan D10.

Codex: no copies esta adenda al documento principal ni reescribas ninguno de los dos archivos completos. Anota tu trabajo solo en "Notas de Codex" al final de **esta** adenda.

---

### G3 · Guardar los montos por operación al generar la base (después de G1.1; rediseñado el 30/11)
El orden por monto se decide al generar, y el archivo debe reflejar la base tal como se generó, aunque la asignación cambie después. Como además existirá la descarga **con operaciones** (sección 5.2), los montos se guardan **por operación** y los del cliente se obtienen sumándolos. Así ambos archivos salen de la misma fuente y cuadran.
- **Script SQL repetible:** tabla `score.BaseOperacion`:
  - columnas: `IdBase`, `IdCartera`, `DNI`, `Operacion` (texto), `Capital`, `DeudaTotal`, `Campania`, `CampaniaAlterna` (solo MiBanco: campaña real), `FuenteCampania`;
  - `FuenteCampania` dice de dónde salió el monto: por ejemplo `MAXIMO`, `OPTIMO`, `CAPITAL`, `REGLA_SISCOB`, `PORCENT_CAMP`, `LTD_PLUS`;
  - PK `(IdBase, IdCartera, DNI, Operacion)`.
  Una fila por operación de cada cliente que entró en la base.
- **En `generar_base`:** llenar `score.BaseOperacion` con las reglas de la sección 5.1, solo para los DNI de la base. Montos del cliente = suma de sus operaciones.
- **Bases anteriores:** sin filas en `score.BaseOperacion`. Su descarga muestra los montos vacíos y no los recalcula.
- **El nombre no se guarda en la base:** se lee al descargar, por IdCliente, para no duplicar datos personales.
- **Validación en las notas:** para una base de prueba por cartera, la suma del capital en `score.BaseOperacion` frente al capital que hoy muestra el generador para esos mismos clientes. Si no cuadran (por ejemplo, porque la asignación de `Desarrollo` tiene otra fecha que la vista de corte), **no lo corrijas**: informa la diferencia.

### 5.1 Decisiones de Hardy (30/11): montos por cartera
Responden D4, D5 y D6 y reemplazan el supuesto sobre 144.

**Reglas comunes**
- **Sin campaña, se usa el capital** (de esa misma operación), en todas las carteras.
- **La campaña del cliente es la suma de sus operaciones**, en todas las carteras (D4 = sí, también en MiBanco).
- **Deuda total sin dato:** celda vacía; nunca 0.

| Cartera | Fuente (por operación o cuenta) | Campaña | Deuda total |
|---|---|---|---|
| 112 MiBanco | `Desarrollo.dbo.ACT_MIBANCO_CASTIGO`, operación `COD_PRE` | **Campaña SISCOB** = `CEILING(SAL_PRE × (1.20 − desc.))` (D5). La **campaña real** `CEILING(SAL_PRE × (1 − desc.))` va **además**, como opción extra del Excel (`CampaniaAlterna`). Préstamo fuera de la matriz → capital del préstamo. | `IMP_TOT_DEU` |
| 124 Castigo IND | `Desarrollo.dbo.COMPARTAMOS_CASTIGO` | `(1 − Porcent_Camp) × SdoCap`. `Porcent_Camp` es fracción: la muestra de Hardy trae 0,40 a 0,85. | La que ubicó G1 (`SAC_CAR_BIZNESCOB.[Deuda_Total ]`); confirmar el cruce en G1.1. |
| 144 Castigo Grupal | `Desarrollo.dbo.COMPARTAMOS_GRUPAL_CASTIGO` | **Misma fórmula que 124** (confirmado por Hardy) | Igual que 124 |
| 126, 128 y 133 Vigentes | Capital de la base | **Solo capital** | La que ubicó G1; confirmar el cruce |
| 132 SIP | `Desarrollo.dbo.actualizacionfoh`, por cuenta | El **más bajo** entre `LTD_PLUS`, `LTD_ESPECIAL_FERIA` y `LTD` (los vacíos no cuentan). Si no tiene ninguno → capital. | `SLD_TOTAL_ASIG` |
| 137 Propia IBK | `Desarrollo.dbo.CARTERA_IBK_PROPIA`, por cuenta | `IMPORTE_CANCELACION`; sin dato → capital | La que ubicó G1 (`CAPITAL + INTERES_REGULAR + INTERES_COMPENSATORIO`); **confirmar con Hardy** |
| 117 Interbank | `Desarrollo.dbo.Actualizacion_Interbank`, una fila por cuenta `CJ`, documento `NRO_DOCUMENTO` (texto con ceros a la izquierda) | En cascada: `IMPORTE_CANCELACION_MAXIMO` → si está vacío, `IMPORTE_CANCELACION_OPTIMO` → si está vacío, `CAPITAL` | `DEUDA_TOTAL` |
| 148 Propia SIP | Capital de la base | **50 % del capital** | La que ubicó G1 (`propia_financieraoh.DEUDA_TOTAL`) |

**Observaciones de Claude sobre la muestra de Interbank** (10 filas de `Actualizacion_Interbank`; no son reglas):
- en monto, `MAXIMO` < `OPTIMO` < `MINIMO`: «máximo» es el **descuento** máximo, o sea el monto más bajo, como dijo Hardy («el mejor»);
- `IMPORTE_CANCELACION` coincide con `OPTIMO` salvo decimales;
- la cascada es la de Hardy (máximo → óptimo → capital); **no** se usa `MINIMO`.

### 5.2 Nueva opción: «Descargar con operaciones» (SMS, pedido de Hardy el 30/11)
- **Cuándo:** en bases SMS, junto a la descarga normal (por cliente), un botón «Descargar con operaciones».
- **Qué trae:**
  - una fila por **teléfono × operación** del cliente;
  - capital, deuda total y campaña **de esa operación**, no del cliente;
  - mismas columnas que el SMS normal (plantilla MOWA). El nombre sigue siendo el del cliente.
- **Fuente:** `score.BaseOperacion` (G3); no se recalcula al descargar.
- **Orden:** el de la base, y dentro del cliente las operaciones de mayor a menor campaña.
- **Ver D10:** si se agrega el número de operación como opción.

### 5.3 Lo que sigue abierto
| # | Pregunta |
|---|---|
| D1 | ¿Cuántas columnas opcionales acepta MOWA? Ahora serían 4 (capital, deuda total, campaña, nombre), más la campaña real en MiBanco y, si se aprueba D10, el número de operación. |
| D2 | Encabezados exactos de la plataforma IVR/TTS. |
| D3 | Predictivo/preview: ¿«CAPITAL/CAMPAÑA» es una columna o dos? |
| D7 | SMS/IVR: ¿todos los teléfonos de la base o solo el primero de cada cliente? Con operaciones, las filas se multiplican: 3 teléfonos × 2 operaciones = 6 SMS. |
| D8 | ¿MOWA acepta el DNI como texto? |
| D9 | Patrón del nombre: pendiente de que Hardy pase el resultado de `diagnostico_nombre_cliente_g1.sql`. |
| D10 | En la descarga con operaciones, ¿va el número de operación como opción? (Recomendado: sin él, el mensaje no puede decir de qué crédito se trata.) |

### G1.1 · Llaves de operación y cobertura de los montos (solo lectura; antes de G3)
- **Script:** `tools/sql/diagnostico_campania_g1_1.sql`, solo `SELECT` y sin datos de clientes (solo conteos y rangos).
- **Para cada cartera de la tabla 5.1:**
  - cuál es la llave de operación o cuenta en la tabla de montos;
  - cómo cruza con la base: cuántos DNI de `score.vw_BaseTrabajo` de esa cartera la encuentran y cuántos no;
  - operaciones por cliente (promedio y máximo).
- **117:** cuentas con `MAXIMO`; sin `MAXIMO` pero con `OPTIMO`; sin ninguno (van a capital). Diferencia entre la suma de `CAPITAL` de `Actualizacion_Interbank` y el capital de la base para los mismos DNI (para ver si son del mismo corte).
- **132:** cuentas con cada `LTD` y sin ninguno.
- **124 y 144:** `Porcent_Camp` nulos, mínimo y máximo (confirmar que todo es fracción entre 0 y 1). Llave que une `COMPARTAMOS_CASTIGO` / `COMPARTAMOS_GRUPAL_CASTIGO` con la deuda total de `SAC_CAR_BIZNESCOB`.
- **No decidas reglas:** si algo no cuadra, anótalo para Hardy.
- **Terminado cuando:** el script existe y las notas dicen qué revisar en el resultado.


### 5.4 Resultados de los diagnósticos de G1 (corridos por Hardy el 30/11; leídos por Claude)
Salidas en `tools/salidas/resultados_diagnostico_*.txt` (fuera de git).

**Inventario (`diagnostico_fuentes_generador_g1.sql`)**
- Las 10 carteras están armadas, con corte del 28/11 y armado del 30/11.
- Combinada activa: 901 = 126 + 128.
- El catálogo solo tiene `CAPITAL` (y `CAPITAL_SAC` en 126, 128 y 133), además de:
  - `PCT_DSCTO_CANCELACION` y `PCT_DSCTO_FERIA` de 117, por cuenta;
  - `DSCTO_PREFIERA` y `DSCTO_SUMAQ` de MiBanco (112, 135 y 143), por cliente, en `score.SegmentoCliente` («Campaña Prefiera», «Campaña Sumaq»). **Ver D11.**

**MiBanco (`diagnostico_campania_mibanco.sql`)**
- 13.104 préstamos, todos con campaña calculable: ninguno fuera de la matriz, ninguna prioridad distinta de 1–3 y la mora siempre entera.
- 2.426 clientes tienen más de un préstamo (5.485 préstamos; máximo 6 por cliente).
- No hay `COD_CLI` nulos.
- **D4 y D5 están resueltas** (suma por cliente; campaña SISCOB como principal y real como alterna): **G2 puede empezar.**

**Nombre (`diagnostico_nombre_cliente_g1.sql`)**
- `siscob.dbo.Cliente` solo tiene `NombreCliente` (nvarchar): no hay campos separados.
- Sin coma: 2.256.272 nombres; con 4 palabras 1.541.417, con 3 palabras 540.815, con 5 o más 169.048, y el resto con 1 o 2.
- Con una coma: unos 3.000. Vacíos: 7.
- El orden de las palabras no se puede deducir de los conteos. **D9 sigue abierta:** Hardy debe indicar la convención de SISCOB. Mientras tanto no se separa el nombre.

**D11 (nueva):** en MiBanco, ¿los clientes con campaña Preferia o Sumaq cargada en `score.SegmentoCliente` usan ese monto en vez de la regla de SISCOB? ¿Y qué significa el valor guardado: un porcentaje o un monto?

### 5.4 Respuestas de Hardy (09/12/2026)
- **D1 (cerrada):** las columnas opcionales del SMS **no se suben a MOWA**: sirven para armar el texto del mensaje (campaña, deuda, operación, nombre…, según el criterio del supervisor). Por eso van con su nombre real.
- **D2 (cerrada):** IVR/TTS: cabeceras principales `documento|telefono|var[x]`. Las variables deben ir con su **cabecera original** (capital, campaña…), porque el supervisor decide qué lanza. Es lo que sale hoy.
- **D3 (cerrada):** CAPITAL y CAMPAÑA en dos columnas. El rango de campaña no es necesario (hoy se mantiene; se puede quitar).
- **D7 (cerrada):** se mantiene el criterio del generador: la descarga sale con las filas de la base (por teléfono o un teléfono por cliente, según se generó). Solo «SMS con operaciones» abre una fila por operación.
- **D8 (cerrada):** MOWA acepta el DNI como texto.
- **D9 (abierta):** el resultado del diagnóstico está en `tools/salidas/resultados_diagnostico_nombre_cliente_g1.txt` (resumen arriba). Falta que Hardy confirme el orden de las palabras en `NombreCliente` (apellidos primero o nombres primero).
- **D10 (aclarada):** no se refiere a la cantidad de operaciones (eso lo filtra el generador), sino a la columna `nro_operacion`, que solo sale en «SMS con operaciones». Se mantiene.

---

## Notas de Codex
(Anota aquí, por tarea, qué hiciste, cómo lo verificaste y qué quedó abierto.)
### G1.1 · Llaves de operación y cobertura de montos (30/11/2026)

- **Hecho:** preparé `tools/sql/diagnostico_campania_g1_1.sql` para Hardy. Su primer resultado cruza los DNI distintos de `score.vw_BaseTrabajo` con las diez fuentes de la sección 5.1; muestra la columna de documento y la llave de operación/cuenta usada, DNI con y sin fuente y operaciones distintas por cliente (promedio y máximo). La llave `NUM_CUENTA_CASTIGADO` de 148 queda como candidata, no validada en SQL. El cruce convierte los documentos a texto y solo recorta espacios: conserva ceros a la izquierda.
- **117 Interbank:** el segundo resultado cuenta cuentas `CJ` con `IMPORTE_CANCELACION_MAXIMO`, sin máximo pero con `IMPORTE_CANCELACION_OPTIMO`, y sin ambos. Compara las sumas de `Actualizacion_Interbank.CAPITAL` y `vw_BaseTrabajo.Capital` sobre el mismo conjunto de DNI con ambos importes; muestra la diferencia, cuentas `CJ` repetidas, llaves vacías y montos no numéricos. Si hay duplicados o diferencia, no se infiere una corrección de corte ni una regla nueva.
- **132 SIP:** el tercer resultado cuenta cuentas `NUM_CUENTA_ORI` con cada `LTD`, sin ninguno, con llaves repetidas o vacías y con valores no numéricos; incluye rangos mínimo/máximo. Una cuenta con varios `LTD` figura en varios conteos de presencia.
- **124 y 144 Castigo:** el cuarto resultado cuenta `Porcent_Camp` nulos/vacíos, no numéricos y fuera de 0–1, con mínimo y máximo. Prueba como hipótesis el mismo cruce de Documentos entre `Operacion` convertida a entero y rellenada a 20 dígitos y `SAC_CAR_BIZNESCOB.[Cod Operación]`; informa filas sin cruce, con deuda y con cruce ambiguo. No devuelve números de operación ni deuda individual.
- **Verificación y abierto:** inspección estática del SQL: `USE CobAuto; GO`, cuatro bloques de consulta, ninguna sentencia DML/DDL al inicio de línea, paréntesis balanceados y CRLF. No ejecuté el script ni consulté bases; por tanto no hay conteos reales ni equivalencia de cortes demostrada. Hardy debe revisar primero la cobertura por cartera; después los duplicados y la diferencia de capital de 117, los vacíos/no numéricos de 132, y los porcentajes y cruces SAC de 124/144. Cualquier desajuste, especialmente la llave candidata de 148, queda para su revisión antes de G3. No cambié reglas ni código de producción.


### Verificación previa al commit G1 + G1.1 (30/11/2026)

- La suite `python -m pytest -q`, ejecutada antes de ambos commits locales, dio **545 aprobadas, 1 fallida y 146 subpruebas aprobadas** en 52,92 s. El único fallo es el conocido de `_REPORTERIA_CACHE` en `tests/test_ia_reporteria_cache.py`; no está causado por estos diagnósticos SQL de solo lectura. Sigue pendiente de una decisión aparte.
