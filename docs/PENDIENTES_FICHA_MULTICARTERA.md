# Pendiente a futuro · Ficha del cliente para todas las carteras

Registrado: 10/12/2026 (Hardy). Estado: **pendiente, no iniciado**.

## Idea
Llevar la ficha del cliente del Radar Compartamos (datos del cliente, gestión, PDP, más datos con la información
complementaria) al resto de carteras, con el color de cada banco.

## Qué ya sirve para cualquier cartera
- Información complementaria de Search (situación laboral, sistema financiero, bienes, ubicación): va por DNI.
- Gestión SISCOB, PDP y la estructura visual de la ficha.

## Qué es propio de cada cartera
- Operaciones y montos: salen de su tabla de asignación (MiBanco `Desarrollo.DBO.hist_mibanco_castigo`, Interbank
  `Interbank_Cobranzas.dbo.MASTER_ASIGNACION_IBK`, SIP `Financiera_OH_Cobranzas.dbo.MASTER_ASIGNACION_FOH`, castigos de
  Compartamos, etc.).
- Alternativas de cobro / campañas de cada banco.
- Estado de cuenta: hoy solo Compartamos Vigente (usa la carga SAC).

## Propuesta de etapas
1. Ficha común (cabecera, gestión, PDP, complementario) con tema de color por banco + una cartera piloto.
2. Operaciones de cada cartera desde su asignación.
3. Lo propio de cada banco (campañas, estado de cuenta si hay fuente).

Falta definir: cartera piloto.
