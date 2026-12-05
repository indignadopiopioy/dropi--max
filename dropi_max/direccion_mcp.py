"""Verificación de dirección SOLO con el MCP de Dropi.

1. search_cities(municipio): ¿Dropi tiene ese municipio? Si hay varios con el mismo nombre, se elige el
   que comparte los 2 primeros dígitos del CP (en México marcan el estado).
2. Si ningún municipio comparte el prefijo del CP, el CP no es de ese municipio.
3. quote_shipping(CP): qué paqueterías entregan en ese CP y cuánto cuesta. Si ninguna cotiza, el CP está
   fuera de cobertura o no existe.
4. Con tu historial: tasa de entrega de cada paquetería en ese estado y costo real por pedido entregado.

Solo se mandan CP, colonia y municipio. Nunca nombre, calle ni teléfono.
quote_shipping solo cotiza: no reserva ni crea nada.
"""
from __future__ import annotations

import asyncio
import json
import re

from .analytics import delivery_rate
from .data import DATA_DIR, Dataset
from .geo import order_state, norm


class CachedMCP:
    """Respuestas reales guardadas del MCP para la demo sin conexión."""

    def __init__(self, cuenta: str = "mx"):
        try:
            self.c = json.loads((DATA_DIR / f"mcp_cache_{cuenta}.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.c = {}

    async def call(self, tool: str, args: dict):
        if tool == "search_cities":
            return self.c.get("search_cities", {}).get(norm(args["name"]))
        if tool == "quote_shipping":
            return self.c.get("quote_shipping", {}).get(args.get("zip_code"))
        if tool == "list_departments":
            return self.c.get("list_departments")
        return None


def _rows(text: str) -> list[list[str]]:
    import csv
    return [next(csv.reader([ln.strip()])) for ln in (text or "").splitlines() if ln.startswith("  ") and not ln.startswith("   ")]


def _top_product(ds: Dataset) -> tuple[int, float]:
    from .negocio import load_items
    count: dict[str, list[float]] = {}
    for its in load_items(ds).values():
        for it in its:
            count.setdefault(it["id"], []).append(it["price"])
    if not count:
        return 90324, 1299.0
    pid, prices = max(count.items(), key=lambda kv: len(kv[1]))
    return int(pid), max(set(prices), key=prices.count)


async def _check(client, ds: Dataset, cp: str, colonia: str, municipio: str) -> dict:
    checks, level = [], "ok"

    def warn(new):
        nonlocal level
        order = ["ok", "revisar", "error"]
        if order.index(new) > order.index(level):
            level = new

    cp = (cp or "").strip()
    if ds.pais == "MX" and (len(cp) != 5 or not cp.isdigit()):
        return {"level": "error", "checks": ["El código postal debe tener 5 dígitos."], "opciones": []}

    city, deps = None, await client.call("list_departments", {})
    if isinstance(deps, str):
        deps = {int(r[0]): r[2] for r in _rows(deps) if r and r[0].isdigit()}
    deps = {int(k): v for k, v in (deps or {}).items()}
    if municipio:
        res = await client.call("search_cities", {"name": municipio})
        if res is None:
            return {"level": "sin_conexion", "checks": ["Esta consulta necesita el MCP de Dropi en vivo."], "opciones": []}
        cands = [{"id": int(r[0]), "dep": int(r[1]), "name": r[2], "zip": r[4]} for r in _rows(res) if len(r) >= 5 and r[0].isdigit()]
        exact = [c for c in cands if norm(c["name"]) == norm(municipio)] or cands
        if not exact:
            checks.append(f"Dropi no tiene el municipio «{municipio}»: revisa cómo está escrito.")
            warn("error")
        else:
            same = [c for c in exact if c["zip"][:2] == cp[:2]] if ds.pais == "MX" else exact
            same.sort(key=lambda c: c["zip"] != cp)  # primero el que tiene exactamente ese CP
            if same:
                city = same[0]
                checks.append(f"Municipio en Dropi: {city['name']}, {deps.get(city['dep'], 'estado ' + str(city['dep']))}.")
            else:
                zips = ", ".join(f"{c['zip'] or 'sin CP'} ({deps.get(c['dep'], c['dep'])})" for c in exact)
                checks.append(f"El CP {cp} no parece de {municipio}: en Dropi ese municipio tiene CP {zips}.")
                warn("error")
                city = exact[0]

    pid, price = _top_product(ds)
    dest = {"id": city["id"] if city else 0, "zip_code": cp}
    q = await client.call("quote_shipping", {"cash_on_delivery": True, "destination_city": dest, "zip_code": cp,
                                             "neighborhood": colonia or None,
                                             "products": [{"id": pid, "type": "SIMPLE", "quantity": 1, "price": price}]})
    if q is None:
        checks.append("La cobertura de este CP necesita el MCP de Dropi en vivo.")
        return {"level": "sin_conexion" if level == "ok" else level, "checks": checks, "opciones": []}
    text = q if isinstance(q, str) else json.dumps(q)
    opts = []
    for r in _rows(text):
        if len(r) >= 3 and r[2] not in ("null", ""):
            opts.append({"carrier": r[0], "costo": float(r[2])})
    if not opts:
        checks.append(f"Ninguna paquetería de Dropi entrega en el CP {cp}: fuera de cobertura o CP inexistente. No lo confirmes así.")
        warn("error")
    else:
        checks.append(f"Entregan en el CP {cp}: {', '.join(o['carrier'] for o in opts)}.")
        if len(opts) == 1:
            checks.append("Solo una paquetería cubre este CP: zona de cobertura limitada.")
            warn("revisar")
    # historial del vendedor en ese estado
    from .geo import canonical_state
    state = canonical_state(deps.get(city["dep"])) if city and deps.get(city["dep"]) else None
    retorno = ds.flete_retorno or (sum(o["costo"] for o in opts) / len(opts) if opts else 0)
    for o in opts:
        rel = [x for x in ds.orders if x.carrier == o["carrier"] and state and norm(order_state(x)) == norm(state)]
        rate, ok, n = delivery_rate(rel)
        base = "en ese estado"
        if not rate or n < 3:
            rate, ok, n = delivery_rate([x for x in ds.orders if x.carrier == o["carrier"]])
            base = "en toda tu cuenta"
        o.update({"tasa": rate, "cerrados": n, "base": base})
        if rate and n >= 3:
            o["costo_por_entregado"] = round((o["costo"] + (1 - rate / 100) * retorno) / (rate / 100), 2)
    ranked = sorted([o for o in opts if o.get("costo_por_entregado")], key=lambda o: o["costo_por_entregado"])
    best = ranked[0]["carrier"] if ranked else (min(opts, key=lambda o: o["costo"])["carrier"] if opts else None)
    if best and level != "error":
        why = f"menor costo por pedido entregado ({ranked[0]['costo_por_entregado']:,.0f}) con tu historial {ranked[0]['base']}" if ranked else "la más barata (sin historial tuyo en ese estado)"
        checks.append(f"Envía con {best}: {why}.")
    return {"level": level, "checks": checks, "opciones": sorted(opts, key=lambda o: o["costo"]), "mejor": best,
            "estado": state}


def verify_mcp(ds: Dataset, cp: str, colonia: str = "", municipio: str = "") -> dict:
    if ds.source == "mcp":
        from .cuentas import cuenta
        from .mcp_live import DropiMCP
        c = cuenta(ds.cuenta)
        client, fuente = DropiMCP(c.mcp_url, c.mcp_token), "MCP de Dropi en vivo"
    else:
        client, fuente = CachedMCP(ds.cuenta), "respuestas reales guardadas del MCP de Dropi (demo sin conexión)"
    out = asyncio.run(_check(client, ds, cp, colonia, municipio))
    return out | {"fuente": fuente, "privacy": "Solo se usó CP, colonia y municipio. No se envió nombre, calle ni teléfono."}


def externos_activos() -> bool:
    """SEPOMEX, agencias (Servientrega en Ecuador) y mapas apoyan al MCP. Encendidos salvo DROPI_MAX_FUENTES_EXTERNAS=0."""
    import os
    return os.environ.get("DROPI_MAX_FUENTES_EXTERNAS", "1") != "0"


def verify_completo(ds: Dataset, cp: str, colonia: str = "", municipio: str = "", pais: str | None = None,
                    mapas: bool = False) -> dict:
    """Primero el MCP de Dropi (municipio, CP y paqueterías que entregan); luego apoyo externo:
    colonia del CP con SEPOMEX (o el catálogo de cada país), agencia más cercana y ubicación aproximada."""
    from .address import sepomex_source, verify
    pais = (pais or ds.pais or "MX").upper()
    out = verify_mcp(ds, cp, colonia, municipio) if pais == "MX" else {
        "level": "sin_conexion", "checks": ["Paqueterías de este país: se confirman con el MCP de Dropi en vivo."], "opciones": [],
        "fuente": "", "privacy": "Solo se usó CP, colonia y municipio. No se envió nombre, calle ni teléfono."}
    out["checks_mcp"] = list(out["checks"])
    if not externos_activos():
        out["checks_apoyo"] = []
        return out
    ext = verify(cp, colonia, municipio, pais, mapas)
    # la cobertura la da el MCP (quote_shipping); del apoyo solo se toma colonia, ubicación y agencia
    apoyo = [c for c in ext["checks"] if not c.startswith("Cobertura") and "listado de cobertura" not in c]
    if pais == "MX" and out["level"] in ("ok", "revisar", "sin_conexion"):
        order = ["sin_conexion", "ok", "revisar", "error"]
        ext_level = "revisar" if (ext["level"] == "error" and out["level"] != "sin_conexion") else ext["level"]
        if order.index(ext_level) > order.index(out["level"]):
            out["level"] = ext_level
    elif pais != "MX":
        out["level"] = ext["level"]
    out["checks_apoyo"] = apoyo
    out["checks"] = out["checks_mcp"] + apoyo
    out["suggestion"] = ext.get("suggestion")
    out["geo"], out["nearest_agency"] = ext.get("geo"), ext.get("nearest_agency")
    out["fuente"] = (out.get("fuente") or "MCP de Dropi") + " + apoyo: " + sepomex_source() + \
        (" y agencias de la paquetería" if ext.get("nearest_agency") else "") + (f" y {ext['geo']['provider']}" if ext.get("geo") else "")
    return out
