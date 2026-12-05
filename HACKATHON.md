# DROPI MAX — HACKATHON.md (v0.1, 2026-12-05)

Participación individual en la Hackathon MCP de Dropi.

## Qué funciona de verdad

| Elemento | Estado | Evidencia |
|---|---|---|
| Lectura real del MCP de Dropi desde Claude | **Funciona** | `list_orders`, `get_order`, `get_customer_fingerprint_profile`, `list_statuses`, `list_carriers`, `list_departments`, `list_categories`, `search_cities`, `list_products` probadas el 2026-12-05 (cuenta de México) |
| Datos de la demo | **Reales, sin datos personales** | 199 pedidos exportados del MCP (21–31 oct y 29 nov–4 dic 2026) y 14 huellas de comprador reales |
| App web y PWA (teléfono/compu) | **Funciona** | `python -m dropi_max.server` |
| Semáforo, pedidos parados, duplicados, mapa de entregas, impacto | **Funciona** sobre los datos reales exportados | `tests/` |
| Asistente en lenguaje natural | **Funciona** en modo local; con Claude requiere credenciales de la API | `dropi_max/assistant.py` |
| DROPI MAX como servidor MCP para Claude | **Funciona** (stdio) | `python -m dropi_max.mcp_server` |
| Bot de Telegram con panel que se actualiza | **Escrito**, requiere token de @BotFather para probarlo | `dropi_max/telegram_bot.py` |
| Verificación de CP por colonia | **Funciona** con la muestra incluida; el catálogo SEPOMEX completo lo carga el usuario | `dropi_max/address.py` |
| Geolocalización Google Maps / OpenStreetMap | **Escrito**; necesita internet (y llave para Google) | `dropi_max/address.py` |
| MCP de Dropi en vivo desde un servidor propio | **Por verificar** | Falta URL y token del MCP fuera de Claude |
| Enviar WhatsApp, crear pedidos | **Siguiente fase**, fuera del MVP | La app es de solo lectura |

## Línea base observada (muestra real)

- 90 pedidos cerrados en la muestra: **61 entregados (67.8 %)** y 29 devueltos.
- 14 pedidos por confirmar: 2 en rojo (uno con huella Dropi de 100 % de devolución), 6 amarillos, 6 verdes.
- 32 pedidos fuera de plazo, algunos de octubre todavía abiertos en diciembre.
- 11 pares de pedidos del mismo comprador en menos de 48 h.

## Impacto estimado

Entregas extra = devoluciones × tasa de rescate. Con 10 / 15 / 20 % de rescate la entrega pasaría de 67.8 % a 71.0 / 72.6 / 74.2 %. Las tasas de rescate y el flete de retorno de 400 MXN son **supuestos**. Se comprobará comparando pedidos atendidos con DROPI MAX contra no atendidos.

## Limitaciones

- El MCP de Dropi no da motivo de novedad, historial de guía, cartera ni avisos automáticos.
- `list_orders` no trae estado/región ni fecha de actualización: el estado se deduce del municipio (aproximado) y los "días parados" se cuentan desde la creación.
- Muestras pequeñas por zona: se piden mínimo 5 pedidos cerrados y se avisa en pantalla.
- La transportadora TIUI aparece en pedidos pero no en `list_carriers`.
