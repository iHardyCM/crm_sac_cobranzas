# Segmentos del banco y clientes nuevos SIP: hallazgos y cambios preparados

**Fecha de las consultas:** 3 de diciembre de 2026. **Documentado:** 4 de diciembre de 2026.  
**Alcance:** MiBanco 112, cargas Sumaq, Prefiera y Feria; cartera SIP 132 del gestor de bases. Las cifras son una foto de esas consultas y pueden cambiar con las asignaciones y los jobs.

## Estado de aplicación

- El usuario cargó Feria en el CRM como `Feria MiBanco`, carga **6**, período `202612`, campo **`DSCTO_FERIA`**. Se conserva ese código; no se anuló ni se volvió a cargar.
- Este trabajo modificó localmente `app/services/segmentos_service.py` y creó `tools/sql/score_segmentos_universo_vigente_20261203.sql`. **No se ejecutó la migración SQL, no se desplegó el backend y no se ejecutó ningún job** desde este trabajo; las consultas diagnósticas fueron de solo lectura.
- Los demás archivos modificados o sin seguimiento del árbol de trabajo ya existían o pertenecen a otras tareas; este documento no los presenta como cambios de esta investigación.

## 1. MiBanco: reutilización de Sumaq y Prefiera

Los Excel `Base Sumaq Nov26 Final.xlsx` y `Base Preferia Nov26 Final.xlsx` contienen, respectivamente, **6 268** y **11 872** filas con `PERIODO=202611`. El banco indicó reutilizar la misma información para la gestión de diciembre porque las cuentas rotan entre estudios. La pantalla permite elegir **Escribirlo (AAAAMM)** y registrar `202612` sin alterar el Excel. El nombre de archivo con `Nov26` permanece en el historial como evidencia de procedencia; el período original de cada fila no se guarda en un campo separado.

Para reutilizar los filtros se deben conservar los nombres de carga **Campaña Sumaq** y **Campaña Prefiera** y los códigos existentes `DSCTO_SUMAQ` y `DSCTO_PREFIERA`. La pantalla propone un filtro `FUNCIONARIO=BIZNESCOB`; hay que quitarlo si se pretende incluir todos los estudios. La vista previa de solo lectura con todos los funcionarios y período manual `202612` no mostró conflictos de valores ni errores de catálogo:

| Archivo | Códigos del banco | DNI con cruce actual | Sin cruce | En score actual |
| --- | ---: | ---: | ---: | ---: |
| Sumaq | 6 268 | 929 | 5 339 | 929 |
| Prefiera | 11 872 | 5 033 | 6 839 | 5 033 |

El cruce `CO_CLIENTE → DNI` usa `score.EntidadClaveCliente`, configurado para `Desarrollo.dbo.act_mibanco_castigo`. Por ello, quitar el filtro por funcionario no incorpora por sí solo las cuentas de otros estudios: en Sumaq cruzaron 912 Biznescob, 10 Martec, 7 IBR y 0 R&J; en Prefiera, 5 001 Biznescob, 14 Martec, 18 IBR y 0 R&J. Se requiere un cruce fiable para los demás códigos si deben poder aparecer en cargas futuras. **Este trabajo no cargó Sumaq ni Prefiera para diciembre.**

## 2. Feria MiBanco: duplicados y cobertura

`Feria_Diciembre_2026_Biznescob.xlsx` tiene **9 925** filas a nivel de préstamo y **7 182** códigos de cliente distintos. Los clientes con varios préstamos conservaron el mismo `NOM_CLI` y `DSCTO_FERIA`; no hubo conflicto de descuento por cliente. La carga 6 contiene 7 182 DNI, 0 códigos sin cruce y los cinco valores 80 %, 85 %, 90 %, 95 % y 97 %. `NOM_CLI` y `NU_PRESTAMO` no se usaron como filtros ni como clave de deduplicación.

La carga está vigente y `DSCTO_FERIA` está activo en `score.Campo` para MiBanco 112, 135 y 143. No hace falta cambiarlo a `DSCTO_FERIA_MB`. La vista `score.vw_DatoCliente` instalada todavía une los segmentos a la cartera solo si el DNI aparece en `score.BaseTrabajoCliente`. En la consulta del 3 de diciembre:

| Cartera MiBanco 112 | Clientes |
| --- | ---: |
| Activos en `siscob.dbo.Cliente` | 13 236 |
| Universo del score vigente (`score.vw_BaseTrabajo`) | 12 872 |
| En `score.BaseTrabajoCliente`, corte Analytics 02/12 | 9 961 |
| Feria cargada | 7 182 |
| Feria visible por la vista instalada | 4 960 |
| Feria con score vigente | 7 017 |
| Feria en el score pero sin segmento en la vista instalada | 2 071 |

De los 13 236 clientes activos, **361** no entraron al universo telefónico y otros **3** estuvieron en ese universo pero no en el score vigente. De los 7 182 clientes Feria, 165 no tenían score vigente. La cifra de 4 960 incluye 14 DNI que ya no estaban en el score; al usar el score vigente como condición de unión, Feria pasaría a **7 017** clientes útiles para el gestor, con **2 071 incorporaciones efectivas**. La simulación de solo lectura produjo: 80 %: 6; 85 %: 111; 90 %: 910; 95 %: 878; 97 %: 5 112.

### Modificaciones locales preparadas

1. `tools/sql/score_segmentos_universo_vigente_20261203.sql` redefine **solo la condición de unión de segmentos externos** en `score.vw_DatoCliente`: usa el último `score.TelefonoScore` de cada cartera en lugar de `score.BaseTrabajoCliente`. Mantiene intacta la rama de `score.BaseTrabajoDato`, que sigue representando los indicadores del corte de Analytics. Es una vista compartida por todas las carteras y **no se aplicó** en CobAuto.
2. `app/services/segmentos_service.py`, función `_cruce_score`, cuenta la vista previa contra el último `score.TelefonoScore` de cada cartera. Así, después de instalar la vista SQL y desplegar el backend, la vista previa y el gestor usarían el mismo universo. El cruce local con los DNI de la carga 6 devolvió **7 017** para la cartera 112. **No se desplegó** este cambio.

La simulación de todos los segmentos vigentes mostró 2 071 clientes adicionales para Feria. Los valores de otros segmentos que la condición propuesta dejaría de mostrar corresponden a DNI sin score actual; no eran seleccionables en una base del gestor. Antes de instalar, corresponde revisar la vista SQL preparada y repetir el control con los cortes vigentes. No se requiere recargar el Excel Feria para esta corrección.

**Verificación local:** `python -m pytest tests/test_segmentos_service.py -q` → 7 pruebas correctas; `python -m py_compile app/services/segmentos_service.py` → correcto. La nueva definición SQL se simuló con consultas de solo lectura; no hay prueba de instalación ni de interfaz después del cambio.

## 3. SIP 132: por qué “Cliente nuevo en el mes” mostraba 1 393

El filtro del gestor (`CLIENTE_NUEVO_MES`) usa el universo telefónico actual y el historial `score.TelefonoAtributoHist`. Se contrastó por DNI contra la asignación de noviembre `Financiera_OH_Cobranzas.dbo.MASTER_ASIGNACION_FOH`, normalizando `IDENTITY_CODE` como lo hace la regla SIP. Al 3 de diciembre:

| Medida | Clientes |
| --- | ---: |
| Activos de SIP en SISCOB | 19 704 |
| Asignación de noviembre en `MASTER_ASIGNACION_FOH` | 19 619 |
| Activos ausentes en la asignación de noviembre | **3 927** |
| Nuevos con score y marcados por el filtro | **1 393** |
| Nuevos fuera del universo telefónico local | **2 534** |

La última actualización de SIP 132 había terminado correctamente el **03/12/2026 a las 17:18**; la foto del filtro se calculó a las 17:18:51. La fuente de los datos analíticos del cliente seguía en corte **30/11/2026**, pero la diferencia entre 3 927 y 1 393 se explica por el universo telefónico, no por una actualización fallida del filtro. Al momento de la consulta no había período `202612` en `MASTER_ASIGNACION_FOH`; los 19 704 activos procedían de la asignación vigente en SISCOB y `Desarrollo.dbo.actualizacionfoh`.

### Corrección de la hipótesis inicial sobre teléfonos

La primera revisión buscó solo en la copia local `siscob.dbo.telefonos` y llevó a afirmar erróneamente que los nuevos carecían de números. Se repitió el cruce por DNI normalizado y por `IdCliente`, y se comparó con las fuentes de asignación y SISCOB de producción:

| Fuente para los 2 534 nuevos fuera del score | Resultado al 03/12 |
| --- | --- |
| `Desarrollo.dbo.actualizacionfoh.TELEFONO_CELULAR` | 2 534 con valor; 2 532 móviles de 9 dígitos en esa columna |
| SISCOB de producción, tabla `TELEFONOS` | Los 2 534 tienen al menos un móvil válido; 13 375 filas telefónicas en total |
| Copia local `siscob.dbo.telefonos` | 2 coincidencias por DNI, ninguna con móvil válido; 0 por el `IdCliente` activo |
| `Desarrollo.dbo.TEMP_TELEFONOS` para SIP 132 | 0 coincidencias |

Los `IdCliente` de esos 2 534 coinciden entre producción y la copia local. **La causa comprobada es la falta de sincronización de sus filas telefónicas en la copia local que alimenta el score; los teléfonos sí existen en producción.**

El job SQL Agent **`telefono`** inserta en `siscob.dbo.telefonos` filas de producción con `idtelefono` superior al máximo local; también procesa actualizaciones y bajas. Su última corrida observada fue el **03/12/2026 a las 11:00**, antes de la actualización del score de las 17:18. No se verificó la hora exacta en que entró la nueva asignación o sus teléfonos a producción. Las 13 375 filas de estos clientes cumplían la condición de inserción al consultarlas: máximo local 11 941 545; IDs de producción entre 11 945 501 y 11 973 387. El job **`AlineaBD`** terminó a las 17:42, pero una comprobación posterior seguía encontrando solo dos coincidencias locales; no sustituyó al job `telefono`. Además, `score.sp_AlinearAtributosTelefono`, llamado al actualizar la cartera, modifica atributos de números existentes y no inserta números ausentes.

**Paso operativo pendiente:** ejecutar de forma controlada el job `telefono`; verificar que las filas y los DNI esperados aparezcan en `siscob.dbo.telefonos`; después actualizar SIP 132 y volver a medir universo, score y `CLIENTE_NUEVO_MES`. El job no se ejecutó desde esta investigación. No se cambió la definición de “nuevo” ni se incorporaron teléfonos de la asignación directamente al score.

## 4. Límites y pendientes

- Las cifras provienen de SQL en modo lectura y de los Excel inspeccionados durante la conversación. No prueban un despliegue ni una corrida futura de los jobs.
- Falta autorizar y aplicar la vista SQL de Feria en CobAuto si se desea corregir la cobertura del filtro; después se debe desplegar el ajuste de la vista previa y validar la interfaz.
- Falta sincronizar y comprobar los teléfonos SIP antes de actualizar 132. No se debe prometer que los 3 927 nuevos quedarán en el score: las exclusiones y validaciones telefónicas siguen aplicando.
- El gestor genera bases de teléfonos. Un conteo de todos los clientes nuevos asignados, incluidos los que no tengan teléfono elegible, requiere una métrica de clientes separada y una definición aprobada.

## 5. Otros artefactos presentes en este hilo

Estos archivos ya estaban modificados o sin seguimiento cuando comenzó la revisión de MiBanco y SIP descrita arriba. Se registran para que no se confundan con las dos modificaciones locales de la sección 2; **no se ejecutaron ni se revalidaron sus resultados durante esta documentación**:

- `tools/sql/sip_entidades_reportantes_202609.sql`: script con `@Aplicar=0` por defecto para diagnosticar `CANTIDAD_EMPRESAS` de `Financiera_OH_Cobranzas.dbo.DATOS_COMPLEMENTARIOS`, período fijo `CODMES=202609`, y opción `@Aplicar=1` para instalar el campo SIP `ENTIDADES_REPORTANTES` y su carga. La modificación existente en `tools/sql/score_telefonico_fase4.sql` agrega ese mismo campo a la rama 132, al catálogo y a la relación campo/cartera. Su presencia local **no demuestra instalación en CobAuto**.
- `tools/sql/diagnostico_nuevos_segmentos_124.sql`: consultas de solo lectura sobre Castigo Individual 124, clientes nuevos de diciembre, segmentos y corte analítico.
- `tools/sql/diagnostico_nuevos_segmentos_carteras_20261203.sql`: consultas de solo lectura para comparar clientes nuevos y datos de cliente entre carteras; el comentario del archivo aclara que los conteos del gestor pueden excluir descartados y zonas.
