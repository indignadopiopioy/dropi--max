"""Agrupa los 225 estados del MCP de Dropi (genéricos y de transportadora) en grupos accionables."""
from .geo import norm

GROUPS = {
    "por_confirmar": {"label": "Por confirmar", "sla_days": 1, "action": "Confirma con el cliente o cancela antes de generar guía.", "open": True},
    "error_guia": {"label": "Error de guía", "sla_days": 0, "action": "Revisa CP y cobertura; cambia de transportadora si no cubre.", "open": True},
    "preparacion": {"label": "Guía sin salir", "sla_days": 2, "action": "Guía generada sin recolección: pregunta a Dropi o al proveedor.", "open": True},
    "transito": {"label": "En tránsito", "sla_days": 6, "action": "Si pasa del plazo, reclama a la transportadora.", "open": True},
    "ultima_milla": {"label": "Última milla", "sla_days": 4, "action": "Llama al cliente: el paquete está en su ciudad o con el repartidor.", "open": True},
    "novedad": {"label": "Novedad", "sla_days": 0, "action": "Contacta al cliente hoy y reprograma la entrega.", "open": True},
    "devolucion_transito": {"label": "Volviendo", "sla_days": 0, "action": "Intenta rescatar: llama al cliente antes de que llegue a bodega.", "open": True},
    "entregado": {"label": "Entregado", "sla_days": None, "action": "", "open": False},
    "devuelto": {"label": "Devuelto", "sla_days": None, "action": "", "open": False},
    "cancelado": {"label": "Cancelado", "sla_days": None, "action": "", "open": False},
    "otro": {"label": "Otro / por revisar", "sla_days": 3, "action": "Estado poco común: revísalo en Dropi.", "open": True},
}

_RULES = [
    ("por_confirmar", ["PENDIENTE CONFIRMACION", "PENDIENTE"]),
    ("error_guia", ["ERROR GENERANDO GUIA", "ERROR_GENERANDO_GUIA"]),
    ("preparacion", ["GUIA_GENERADA", "GUIA GENERADA", "GENERANDO_GUIA", "PREPARADO PARA TRANSPORTADORA"]),
    ("devolucion_transito", ["DEVOLUCION EN TRANSITO", "PAQUETE EN DEVOLUCION", "EN DEVOLUCION"]),
    ("devuelto", ["DEVOLUCION", "DEVUELTO"]),
    ("novedad", ["NOVEDAD", "INTENTO DE ENTREGA", "CLIENTE NO LOCALIZADO", "DIRECCION INCORRECTA"]),
    ("ultima_milla", ["RECEPCION CENTRO DE ENTREGA", "EN TERMINAL DESTINO", "ASIGNADO A MENSAJERO", "LISTO PARA ENTREGAR", "EN REPARTO", "EN RUTA"]),
    ("transito", ["RECOGIDO POR DROPI", "RECIBIDO POR DROPI", "EN BODEGA DROPI", "ENTREGADO A TRANSPORTADORA", "RECIBIDO POR LA TRANSPORTADORA", "RECEPCION", "EN TERMINAL ORIGEN", "SALIDA DE CENTRO DE DISTRIBUCION", "EN TRANSITO"]),
    ("entregado", ["ENTREGADO"]),
    ("cancelado", ["CANCELADO", "GUIA_ANULADA", "GUIA ANULADA", "RECHAZADO", "ANULADO"]),
]


def group_of(status: str) -> str:
    s = norm(status).replace("_", " ")
    for group, names in _RULES:
        for n in names:
            if s == norm(n).replace("_", " "):
                return group
    if "NOVEDAD" in s:
        return "novedad"
    if "DEVOLU" in s:
        return "devolucion_transito"
    if "ENTREGADO" == s:
        return "entregado"
    return "otro"
