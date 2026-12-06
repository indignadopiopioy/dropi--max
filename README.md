# DROPI MAX

Centro de mando para vendedores de Dropi que venden contra entrega. Usa el **MCP de Dropi** y lo cruza todo para responder tres preguntas: **qué pedido confirmo, dónde y con quién envío, y qué tengo que atender ahora**.

Funciona en tres sitios con la misma lógica:

| Dónde | Cómo |
|---|---|
| **App web / app de teléfono o compu** | `python -m dropi_max.server` y abre http://127.0.0.1:8000. Se instala como app (PWA) desde el navegador. |
| **Telegram** | `python -m dropi_max.telegram_bot` con tu token de @BotFather. Panel fijado que se actualiza solo. |
| **Claude (escritorio o Claude Code)** | DROPI MAX es también un servidor MCP: `python -m dropi_max.mcp_server`. Claude usa sus herramientas junto al MCP de Dropi. |

> Proyecto para la Hackathon MCP de Dropi. No es un producto oficial de Dropi. **Solo lectura**: no crea pedidos ni envía mensajes.

## Qué hace (v0.1)

- **Semáforo antes de confirmar**: huella del comprador en Dropi (`get_customer_fingerprint_profile`) + su historial en tu cuenta + tasa de entrega de su zona + duplicados → verde / amarillo / rojo con el motivo.
- **Pedidos parados**: 225 estados de Dropi en 10 grupos con plazo y acción (novedad, última milla, guía sin salir…), ordenados por urgencia y dinero.
- **Mapa de entregas**: tasa de entrega por estado, transportadora y estado+transportadora, en mapa (Leaflet + OpenStreetMap).
- **Direcciones**: primero el MCP de Dropi (search_cities: el municipio existe y el CP es de ese municipio; quote_shipping: qué paqueterías entregan en ese CP y a qué costo, con tu tasa de entrega en ese estado). Después, como apoyo: SEPOMEX (o el catálogo de cada país) confirma la colonia, agencia más cercana (Servientrega en Ecuador) y ubicación con Google Maps u OpenStreetMap. Solo se usan CP, colonia y municipio. El apoyo se puede apagar con `DROPI_MAX_FUENTES_EXTERNAS=0`.
- **Stock y proveedores**: stock del proveedor (list_products, sumando variaciones), tus ventas por día (get_order, últimos 14 días), días de venta que te quedan, historial diario de stock y de costo (el costo se conserva aunque el producto se agote) y proveedores alternos por ID con aviso. Solo avisa: no hace pedidos.
- **Mejores horas y días**: tasa de entrega según la franja y el día en que entró el pedido, mapa de calor de pedidos por hora y consejos de pauta y confirmación.
- **Clientes que repiten**: con clave anónima (sin teléfono): recompras, pidió de nuevo tras cancelar, duplicados y quién regresa pedidos, más el historial del comprador en Dropi (get_customer_fingerprint_profile).
- **Aviso de stock en Telegram**: el bot manda un mensaje cuando un producto pasa a bajo, crítico o agotado.
- **Catálogo de Dropi**: productos con stock por categoría, palabra y rango de costo, con el precio mínimo de venta para no perder (tasa de entrega del producto o de la cuenta, envío y devolución cotizados) y cuánto te deja a tu precio.
- **Resumen diario en Telegram**: a las 8 AM (hora de México; `DROPI_MAX_RESUMEN_HORA`, `DROPI_MAX_TZ`) llega qué confirmar, qué está fuera de plazo, qué reclamar, cobro esperado, avisos de stock y un consejo. También con /hoy y en la pantalla de Inicio.
- **Estado de cada pedido**: sale del MCP (list_orders filtrando por department_id), no de una tabla propia.
- **Duplicados**: mismo comprador en menos de 48 h (clave anónima, nunca el teléfono).
- **Impacto**: línea base observada y escenarios conservador / medio / alto con la fórmula visible.
- **Asistente en lenguaje natural**: con Claude (`claude-opus-5-5`) si hay credenciales; si no, modo local por palabras clave.

## Conexión que se recupera sola

Si la sesión del MCP de Dropi vence o la red falla, DROPI MAX reintenta cada llamada (`DROPI_MAX_REINTENTOS`, 4 por defecto), sigue mostrando la última lectura buena marcada como "reconectando", vuelve a intentar cada minuto y avisa por Telegram cuando se pierde y cuando se recupera. Si Dropi revoca la llave (token) del todo, hay que generar otra: eso no lo puede hacer la app.

## Instalación

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env   # rellena lo que uses; nunca subas .env
python -m dropi_max.server
```

Fuentes de datos (`DROPI_MAX_SOURCE`):

- `snapshot` (por defecto): **199 pedidos reales** exportados del MCP de Dropi con Claude el 2026-12-05, sin nombres, teléfonos, direcciones ni guías (`data/snapshot_raw.txt`), más 14 huellas reales de compradores guardadas por número de pedido (`data/fingerprints.json`).
- `mcp`: MCP de Dropi en vivo con `DROPI_MCP_URL` y `DROPI_MCP_TOKEN`. **Por verificar**: depende de que Dropi dé URL y token para usar el MCP fuera de Claude.
- `demo`: datos sintéticos rotulados **DEMO SIMULADA**.

Claude para el asistente: `ant auth login` o `ANTHROPIC_API_KEY`.

### Conectar DROPI MAX a Claude de escritorio

En `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "dropi-max": {
      "command": "C:/ruta/a/dropi--max/.venv/Scripts/python.exe",
      "args": ["-m", "dropi_max.mcp_server"],
      "cwd": "C:/ruta/a/dropi--max"
    }
  }
}
```

### Archivos de direcciones (opcionales)

- `data/sepomex.txt`: catálogo completo de códigos postales de Correos de México (formato TXT con `|`). Sin él se usa `data/sepomex_muestra.txt`, una muestra mínima.
- `data/agencias_ec.csv`: agencias de la paquetería en Ecuador (`ciudad,provincia,agencia,direccion,lat,lon`). El archivo incluido es un ejemplo.
- `data/cobertura_dropi.csv`: cobertura por municipio (`municipio,estado,transportadora`) si Dropi entrega el listado.

## Pruebas

```bash
pip install pytest && python -m pytest -q
```

## Privacidad y seguridad

- Sin secretos en el código: todo va en variables de entorno.
- Los datos guardados no tienen nombres, teléfonos, direcciones ni guías. Los duplicados se detectan con una clave anónima.
- A Claude y a los mapas solo llegan datos agregados o CP + colonia + municipio.
- `create_order` está bloqueado en el cliente MCP de DROPI MAX.

Detalle de lo que funciona y lo que no: [HACKATHON.md](HACKATHON.md). Guion del video: [GUION_VIDEO.md](GUION_VIDEO.md).

## Pedidos reclamables (configurable)

Apartado **Reclamables** en la app, `/reclamables` en Telegram y la herramienta `dropimax_reclamables` en Claude.

- **Proveedor no despachó**: pedidos sin guía (`PENDIENTE`) o con guía que no salieron a transporte (`GUIA_GENERADA`, `PREPARADO PARA TRANSPORTADORA`…) después de N días, con opción de contar solo días hábiles. Revisa que `PENDIENTE` en tu cuenta signifique "confirmado, sin guía"; si no, quítalo de la lista.
- **Estancado antes de devolución**: más de X días en tránsito, última milla, novedad u otro estatus (días por grupo).
- La configuración se guarda en `data/reclamos_config.json` (local, no cambia nada en Dropi). Exporta la lista en CSV desde `/api/reclamables.csv` para el reclamo por CAS.
- El MCP de Dropi no da la fecha del último cambio de estatus (`updated_at` de `get_order` se actualiza solo). DROPI MAX guarda su propia bitácora en `data/estado_log.json` (solo número de pedido, estatus y fecha) y, mientras no vea un cambio, cuenta los días desde la creación del pedido y lo indica.
- Solo marca pedidos: no abre reclamos ni cambia nada en Dropi.

## Varias cuentas (México, Ecuador y más)

Claude solo deja conectar un MCP de Dropi a la vez, pero DROPI MAX puede leer varias cuentas. En `.env`:

```
DROPI_MAX_SOURCE=mcp
DROPI_CUENTAS=mx,ec
DROPI_MCP_URL_MX=...   DROPI_MCP_TOKEN_MX=...
DROPI_MCP_URL_EC=...   DROPI_MCP_TOKEN_EC=...
```

La app muestra un selector de cuenta arriba, cada cuenta usa su moneda y su propia bitácora de estatus, y en Telegram se cambia con `/cuenta ec`. Una cuenta sin conectar se muestra vacía y explicada, nunca con datos inventados. El servidor MCP para Claude usa la cuenta de `DROPI_MAX_CUENTA`.

## Dinero por cobrar, ganancia por producto y paquetería por costo y entrega

- **Dinero por cobrar** (`/api/cobro`, `/cobro`): dinero en camino × tasa de entrega histórica de su estado y paquetería = cobro esperado y dinero en riesgo.
- **Ganancia por producto** (`/api/productos`, `/productos`): con `get_order` (solo producto, cantidad y precio) y `list_products` (costo Dropi y stock). Ganancia antes de publicidad y máximo que puedes pagar de publicidad por pedido.
- **Paquetería por costo y entrega** (`/api/paqueterias`, `/paqueterias`): costo de `quote_shipping` + tasa de entrega de tus pedidos = costo real por pedido entregado.
- Flete de una devolución = envío promedio cotizado con quote_shipping (el MCP no da el flete real de retorno). Se puede fijar con `DROPI_FLETE_RETORNO_<PAIS>`.
- Muestra real en `data/productos_pedidos.txt` (90 pedidos cerrados), `data/productos_catalogo.json` y `data/cotizaciones.json` (6 destinos). En vivo se llenan solos poco a poco.
