"""Catálogo de Dropi por categoría y precio, con margen y el precio mínimo para no perder.

Datos: list_categories y list_products(get_stock=true) del MCP de Dropi (solo lectura).
La ganancia se estima con TU tasa de entrega y el envío cotizado (quote_shipping), porque en COD
cada devolución cuesta flete y no deja venta.

    ganancia por pedido = tasa × (precio − costo − envío) − (1 − tasa) × flete de devolución
    precio mínimo       = costo + envío + flete × (1 − tasa) ÷ tasa
"""
from __future__ import annotations

import asyncio
import json
import re

from . import data as _D
from .data import Dataset
from .statuses import group_of


def _muestra(ds: Dataset) -> list[dict]:
    name = "catalogo_muestra.json" if ds.cuenta == "mx" else f"catalogo_muestra_{ds.cuenta}.json"
    try:
        return json.loads((_D.DATA_DIR / name).read_text(encoding="utf-8"))["productos"]
    except (FileNotFoundError, ValueError, KeyError):
        return []


def _tasa(ds: Dataset) -> float | None:
    closed = [o for o in ds.orders if group_of(o.status) in ("entregado", "devuelto", "devolucion_transito")]
    if not closed:
        return None
    return sum(group_of(o.status) == "entregado" for o in closed) / len(closed)


def _mis_precios(ds: Dataset) -> dict[str, float]:
    from .negocio import load_items
    precios: dict[str, list[float]] = {}
    for its in load_items(ds).values():
        for it in its:
            precios.setdefault(it["id"], []).append(it["price"])
    return {pid: max(set(p), key=p.count) for pid, p in precios.items()}


def categorias(ds: Dataset) -> list[str]:
    if ds.source == "mcp":
        from .cuentas import cuenta
        from .mcp_live import DropiMCP, parse_toon
        c = cuenta(ds.cuenta)
        res = asyncio.run(DropiMCP(c.mcp_url, c.mcp_token).call("list_categories", {}))
        rows = res.get("items", []) if isinstance(res, dict) else parse_toon(res)
        return sorted({r.get("name", "") for r in rows if r.get("name")})
    return sorted({c for p in _muestra(ds) for c in p["categorias"]})


def _live(ds: Dataset, categoria: str, texto: str, minp, maxp) -> list[dict]:
    from .cuentas import cuenta
    from .mcp_live import DropiMCP, parse_product
    c = cuenta(ds.cuenta)
    args = {"get_stock": True, "page_size": 100, "start_data": 0}
    if categoria:
        args["category"] = categoria
    if texto:
        args["search"] = texto
    if minp is not None and maxp is not None:
        args["min_price"], args["max_price"] = max(1, minp), maxp
    res = asyncio.run(DropiMCP(c.mcp_url, c.mcp_token).call("list_products", args))
    text = res if isinstance(res, str) else json.dumps(res)
    out = []
    for pid in re.findall(r"^  - id: (\d+)", text, re.M):
        info = parse_product(text, pid) or {}
        nm = re.search(rf"^  - id: {pid}\n(?:    .*\n)*?    name: (.+)$", text, re.M)
        cats = re.search(rf"^  - id: {pid}\n(?:    .*\n)*?    categories\[\d+\]: (.+)$", text, re.M)
        out.append({"id": pid, "nombre": nm.group(1).strip('"') if nm else "", "costo": info.get("costo"),
                    "precio_sugerido": info.get("precio_sugerido"), "stock": info.get("stock"), "proveedor": info.get("proveedor"),
                    "categorias": sorted(set(cats.group(1).split(","))) if cats else []})
    return out


def buscar(ds: Dataset, categoria: str = "", texto: str = "", min_precio: float | None = None,
           max_precio: float | None = None, stock_minimo: int = 1) -> dict:
    from .negocio import flete_retorno, _envio_promedio
    if ds.source == "mcp":
        prods, fuente = _live(ds, categoria, texto, min_precio, max_precio), "MCP de Dropi en vivo"
    else:
        prods, fuente = _muestra(ds), "muestra real del MCP de Dropi (48 productos, 2026-12-05)"
        t = texto.lower().strip()
        prods = [p for p in prods if (not categoria or categoria in p["categorias"]) and (not t or t in p["nombre"].lower())
                 and (min_precio is None or p["costo"] >= min_precio) and (max_precio is None or p["costo"] <= max_precio)]
    tasa, envio, retorno = _tasa(ds), _envio_promedio(ds), flete_retorno(ds)
    mios = _mis_precios(ds)
    from .negocio import productos as _prod
    propia = {r["id"]: r for r in _prod(ds)["productos"] if r["cerrados"] >= 10}  # tasa del producto si hay datos
    rows = []
    for p in prods:
        if p.get("costo") is None or (p.get("stock") or 0) < stock_minimo:
            continue
        r = dict(p)
        r["margen_sugerido"] = round(p["precio_sugerido"] - p["costo"], 2) if p.get("precio_sugerido") else None
        r["ya_lo_vendes"] = p["id"] in mios
        r["tu_precio"] = mios.get(p["id"])
        t = tasa
        r["tasa_usada"], r["tasa_origen"] = (round(100 * t, 1) if t else None), "tu cuenta"
        if p["id"] in propia and propia[p["id"]]["tasa"]:
            t = propia[p["id"]]["tasa"] / 100
            r["tasa_usada"], r["tasa_origen"] = propia[p["id"]]["tasa"], f"este producto ({propia[p['id']]['cerrados']} cerrados)"
        if t and envio is not None and retorno is not None:
            r["precio_minimo"] = round(p["costo"] + envio + retorno * (1 - t) / t)
            if r["tu_precio"]:
                r["ganancia_tu_precio"] = round(t * (r["tu_precio"] - p["costo"] - envio) - (1 - t) * retorno, 2)
        rows.append(r)
    rows.sort(key=lambda r: (not r["ya_lo_vendes"], r.get("precio_minimo") or 1e9))
    return {"fuente": fuente, "moneda": ds.moneda, "tasa": round(100 * tasa, 1) if tasa else None, "envio": envio,
            "retorno": retorno, "productos": rows, "categorias": categorias(ds) if ds.source != "mcp" else None,
            "nota": "Costo = lo que te cobra Dropi (sale_price). Precio mínimo = a partir de ese precio de venta no pierdes, "
                    f"con la tasa de entrega del producto si tiene 10+ cerrados, si no la de tu cuenta ({round(100 * tasa, 1) if tasa else '—'} %), envío {envio} y devolución {retorno} "
                    "(envío cotizado en Dropi). Antes de publicidad: lo que pagues de anuncio por pedido va encima."}


def resumen_texto(ds: Dataset, categoria: str = "", texto: str = "") -> str:
    b = buscar(ds, categoria, texto)
    if not b["productos"]:
        return "No encontré productos con stock con ese filtro."
    lines = [f"Catálogo ({b['fuente']}). Precio mínimo para no perder (tu entrega: {b['tasa']} %):"]
    for r in b["productos"][:12]:
        tu = f" · tú lo vendes a {r['tu_precio']:g} (te deja ~{r['ganancia_tu_precio']:g}/pedido)" if r.get("ganancia_tu_precio") is not None else ""
        lines.append(f"• {r['nombre'][:38]} (ID {r['id']}): costo {r['costo']:g}, stock {r['stock']}, "
                     f"véndelo a más de {r.get('precio_minimo', '—')}{tu}")
    return "\n".join(lines)
