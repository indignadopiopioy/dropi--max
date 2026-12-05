# Radar de Entregas COD — HACKATHON.md (versión 1, borrador)

> Participación individual en la Hackathon MCP de Dropi. Fecha de este borrador: 2026-12-05.
> **Estado honesto:** este documento se escribió antes de construir la app. Todo lo que dice "Planeado" todavía no existe. Se actualizará cuando el MVP corra contra el MCP.

## 1. Qué es

Un panel de **solo lectura** que usa el MCP de Dropi para resumir el estado de los pedidos COD y señalar dónde se están atorando entregas: guías que no avanzan, errores de guía (posible falta de cobertura), novedades, devoluciones y pedidos sin cerrar. Ordena esos grupos por impacto posible y sugiere qué revisar primero.

## 2. Qué funciona de verdad hoy

| Elemento | Estado | Evidencia |
|---|---|---|
| Conexión al MCP de Dropi | **Verificado** (2026-12-05) | `list_statuses` y `list_carriers` respondieron |
| País / cuenta | **México** (inferido) | Transportadoras habilitadas: VELOCES, AMPM, AFIMEX, COORDI, QUALITY-POST; estados propios de Tiui CDMX, 99Minutos, Bigsmart. No hay evidencia de acceso a Ecuador |
| Catálogo de estados | **Verificado** | 225 estados: 21 genéricos de Dropi y el resto por transportadora |
| Panel (UI) | Planeado | — |
| Lectura de pedidos (`list_orders`) | Planeado, no ejecutado | — |
| Línea base de entregas | **Pendiente** | Se calculará con datos reales; hoy no hay cifra |
| Escenarios de mejora | Planeado | Fórmula en la sección 6 |

## 3. Cómo se conecta al MCP

Herramientas del MCP que el MVP usa (todas de lectura):

- `list_orders`: pedidos por estado, fecha (máx. 90 días por llamada, paginado de hasta 100), transportadora y departamento.
- `list_statuses`: catálogo de estados para el mapeo.
- `list_carriers` y `list_departments`: agrupar métricas por transportadora y zona.
- `get_order`: solo si hace falta el detalle de un pedido concreto, y sin mostrar datos del comprador.

Herramientas que el MVP **no usa**:

- `create_order`: crea un envío real. Prohibido en el MVP.
- `get_customer_fingerprint_profile`: requiere el teléfono del comprador; no se usa para no procesar datos personales.
- `quote_shipping`: es de lectura, pero exige confirmar producto y precio por cotización. Queda como verificación manual opcional de cobertura, fuera de la demo.

Credenciales: las maneja la configuración del cliente MCP. Nada de tokens en el código, logs ni capturas.

## 4. Qué datos usa y cómo protege la privacidad

- Se leen pedidos de la cuenta propia, en un periodo explícito.
- Antes de mostrar o enviar algo al modelo se **agrega**: conteos por estado, transportadora, departamento y semana. Nombres, teléfonos, direcciones y guías no se muestran ni se guardan.
- El texto que llega de pedidos o del MCP se trata como dato, nunca como instrucción.
- Si el MCP no está disponible, el panel muestra datos sintéticos con la etiqueta **"DEMO SIMULADA"** y no crea nada en Dropi.

## 5. Mapeo de estados (genéricos de Dropi → grupo del Radar)

Solo se usan estados que devuelve `list_statuses`. Los marcados "por verificar" se confirmarán con datos reales.

| Grupo del Radar | Estados genéricos | Notas |
|---|---|---|
| Por confirmar / sin guía | PENDIENTE CONFIRMACION, PENDIENTE, GENERANDO_GUIA | Bloqueo si lleva mucho tiempo |
| Error de guía (posible sin cobertura) | ERROR_GENERANDO_GUIA | Por verificar: no todo error es falta de cobertura |
| Guía generada sin movimiento | GUIA_GENERADA, PREPARADO PARA TRANSPORTADORA | Antigüedad según la fecha que traiga `list_orders` (por verificar qué fecha trae) |
| En tránsito | ENTREGADO A TRANSPORTADORA, EN BODEGA DROPI, RECOGIDO POR DROPI, RECIBIDO POR DROPI | Abierto |
| Novedad | NOVEDAD SOLUCIONADA (genérico) + estados de transportadora como NOVEDAD (Veloces), INTENTO DE ENTREGA (Tiui), CLIENTE NO LOCALIZADO (99Minutos) | Por verificar si `list_orders` devuelve el estado de la transportadora |
| Devolución | DEVOLUCION EN TRANSITO, DEVOLUCION | Final cuando es DEVOLUCION |
| Entregado | ENTREGADO | Final |
| Cancelado / anulado | CANCELADO, GUIA_ANULADA, RECHAZADO | Por verificar si RECHAZADO es rechazo del comprador o del proveedor |
| Cierre especial | INDEMNIZADA POR DROPI, FINALIZADO POR RETENCION, PROCESO FINALIZADO, RECIBIDO PAU | Por verificar significado; se muestran aparte |

## 6. Impacto: cómo se calcula

- **Periodo:** explícito en pantalla (por ejemplo, últimos 60 días; los pedidos de las últimas 2 semanas se excluyen de la tasa porque muchos siguen abiertos).
- **Línea base observada:** tasa de entrega = ENTREGADO ÷ (ENTREGADO + DEVOLUCION + otros cierres de pedidos ya despachados). Los pedidos abiertos **no** entran al cálculo y se reportan aparte.
- **Oportunidad abordable:** pedidos en "Guía sin movimiento", "Error de guía", "Novedad" y "Devolución en tránsito". Es el número a revisar, no el número que se recupera.
- **Estimación:** pedidos adicionales entregados = oportunidad abordable × tasa de rescate supuesta.
  - Conservador 5 %, medio 10 %, alto 20 %. Son **supuestos**, no mediciones.
- **Flete evitado (estimado):** pedidos rescatados que habrían vuelto × flete de retorno. Se usa **$400 MXN por pedido como hipótesis** sin verificar.
- **Antecedente de Marcelino (hipótesis):** cerca de **30 % de rechazo COD**. Se mostrará junto a la tasa real para compararla, nunca como dato medido.
- **Cómo se demostraría el impacto real:** comparar la tasa de entrega de pedidos atendidos desde el Radar contra un periodo o grupo sin atender. Todavía no hay experimento, así que la app **no afirma** que ya aumentó entregas.

## 7. Cómo hacer la demo (≈60 s)

1. Abrir el panel; mostrar la etiqueta de datos (REAL o DEMO SIMULADA) y el periodo.
2. Resumen por estado.
3. Lista de bloqueos ordenada por impacto, con la recomendación de cada grupo.
4. Vista por transportadora y zona (si hay datos suficientes).
5. Sección de impacto: línea base, fórmula, supuestos y los tres escenarios.

## 8. Limitaciones conocidas

- Sin acceso verificado a la cuenta de Ecuador.
- `list_orders` cubre máximo 90 días por llamada y sin fechas trae solo un rango reciente.
- No hay estado genérico de "sin cobertura"; se aproxima con ERROR_GENERANDO_GUIA.
- La antigüedad de una guía depende de las fechas que devuelva el MCP; si solo hay fecha de creación, la métrica es aproximada.
- 30 % de rechazo y $400 MXN de flete son hipótesis hasta validarlas.
- El MVP no actúa sobre pedidos: solo señala y recomienda.

## 9. Alineación con la rúbrica

| Criterio (peso) | Dónde se comprueba |
|---|---|
| Impacto en entregas (35 %) | Sección de impacto: línea base real, oportunidad, fórmula y escenarios |
| Problema operativo real (20 %) | Grupos de bloqueo con conteos reales de la cuenta |
| Innovación (20 %) | Mapeo de 225 estados a 9 grupos accionables y prioridad por impacto |
| IA y MCP (15 %) | Consultas reales al MCP; el modelo resume y recomienda sobre datos agregados |
| Viabilidad y demo (10 %) | Panel simple, solo lectura, etiqueta REAL / SIMULADA visible |
