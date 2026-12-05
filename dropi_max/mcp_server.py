"""DROPI MAX como servidor MCP para Claude (escritorio o Claude Code).

Así se usa DROPI MAX "desde Claude": Claude llama a estas herramientas, que devuelven
los cruces de datos (semáforo, pedidos parados, mapa de entregas, direcciones).
Ejecuta: python -m dropi_max.mcp_server   (transporte stdio)
"""
import json

from mcp.server.mcpserver import MCPServer

from . import analytics as A
from .address import verify
from .data import load_dataset

server = MCPServer("DROPI MAX")
_ds = {"v": None}


def ds():
    if _ds["v"] is None:
        _ds["v"] = load_dataset()
    return _ds["v"]


def _j(x):
    return json.dumps(x, ensure_ascii=False)


@server.tool(description="Resumen de pedidos por grupo, tasa de entrega y dinero en tránsito.")
def dropimax_resumen() -> str:
    return _j(A.summary(ds()))


@server.tool(description="Semáforo verde/amarillo/rojo de los pedidos por confirmar con motivos y acción.")
def dropimax_semaforo() -> str:
    return _j(A.semaforo(ds()))


@server.tool(description="Pedidos abiertos fuera de plazo (novedad, última milla, sin salir), por urgencia.")
def dropimax_parados(limite: int = 20) -> str:
    return _j(A.radar(ds())[:limite])


@server.tool(description="Dinero por cobrar: total en camino y cobro esperado según la tasa de entrega de cada estado y paquetería, y pedidos con más dinero en riesgo.")
def dropimax_dinero_por_cobrar() -> str:
    from . import negocio as N
    return _j(N.cobro(ds()))


@server.tool(description="Ganancia por producto: tasa de entrega, ganancia neta antes de publicidad y máximo que puedes pagar de publicidad por pedido.")
def dropimax_ganancia_por_producto() -> str:
    from . import negocio as N
    return _j(N.productos(ds()))


@server.tool(description="Stock del proveedor y días de venta que te quedan por producto, con avisos y proveedores alternos (por ID) que tienen stock. Solo avisa, no hace pedidos.")
def dropimax_stock_proveedor() -> str:
    from . import proveedores as P
    return _j(P.stock(ds()))


@server.tool(description="Mejores horas y días: tasa de entrega según la franja y el día en que entró el pedido, horas pico y consejos de pauta y confirmación.")
def dropimax_mejores_horarios() -> str:
    from . import patrones as P
    return _j(P.horarios(ds()))


@server.tool(description="Clientes que repiten (clave anónima, sin teléfono): recompras, pedidos repetidos tras cancelar, duplicados y quién regresa pedidos; más el historial del comprador en Dropi.")
def dropimax_clientes_que_repiten() -> str:
    from . import patrones as P
    return _j(P.clientes(ds()))


@server.tool(description="Catálogo de Dropi con stock por categoría, palabra y rango de costo, con precio mínimo de venta para no perder según tu tasa de entrega y el envío cotizado.")
def dropimax_catalogo(categoria: str = "", texto: str = "", min_precio: float = 0, max_precio: float = 0) -> str:
    from . import catalogo as C
    b = C.buscar(ds(), categoria, texto, min_precio or None, max_precio or None)
    b["productos"] = b["productos"][:40]
    return _j(b)


@server.tool(description="Resumen del día: qué confirmar, qué está fuera de plazo, qué reclamar, cobro esperado, avisos de stock y consejo de horario.")
def dropimax_resumen_del_dia() -> str:
    from .resumen_diario import texto
    return texto(ds())


@server.tool(description="Paquetería por costo y entrega: costo cotizado por destino y costo real por pedido entregado (incluye devoluciones).")
def dropimax_paqueteria_costo_entrega() -> str:
    from . import negocio as N
    return _j(N.paqueteria(ds()))


@server.tool(description="Pedidos reclamables según reglas configurables: proveedor que no despachó en N días y pedidos estancados X días en un estatus antes de devolución.")
def dropimax_reclamables(limite: int = 30) -> str:
    from . import reclamos as R
    r = R.reclamables(ds())
    r["rows"] = r["rows"][:limite]
    return _j(r)


@server.tool(description="Tasa de entrega por estado, ciudad, transportadora y estado+transportadora.")
def dropimax_mapa_entregas(minimo_cerrados: int = 5) -> str:
    return _j(A.zone_stats(ds(), minimo_cerrados))


@server.tool(description="Transportadora que más entrega en el estado de una ciudad, según tus pedidos.")
def dropimax_mejor_transportadora(ciudad: str) -> str:
    return _j(A.best_carrier(ds(), ciudad) or {"sin_datos": True})


@server.tool(description="Pedidos duplicados: mismo comprador en menos de 48 h.")
def dropimax_duplicados() -> str:
    return _j(A.duplicates(ds()))


@server.tool(description="Línea base de entregas y escenarios de mejora con fórmula y supuestos.")
def dropimax_impacto() -> str:
    return _j(A.impact(ds()))


@server.tool(description="Verifica con el MCP de Dropi: municipio en Dropi, CP de ese municipio y paqueterías que entregan ahí (costo y tasa de entrega), con apoyo de SEPOMEX para la colonia y la agencia más cercana. Solo CP, colonia y municipio.")
def dropimax_verificar_direccion(cp: str, colonia: str = "", municipio: str = "") -> str:
    from .direccion_mcp import verify_completo
    return _j(verify_completo(ds(), cp, colonia, municipio))


if __name__ == "__main__":
    server.run("stdio")
