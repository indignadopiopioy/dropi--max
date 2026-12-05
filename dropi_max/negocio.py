"""Dinero por cobrar, ganancia por producto y paquetería por costo y entrega.

Todo sale de herramientas de LECTURA del MCP de Dropi:
- list_orders: estatus, ciudad, paquetería y total de cada pedido.
- get_order: producto de cada pedido (DROPI MAX guarda solo producto, cantidad y precio).
- list_products: lo que cobra Dropi por el producto (costo) y el stock.
- quote_shipping: costo del envío por paquetería y destino (solo cotiza, no reserva nada).

Supuestos que el vendedor puede cambiar por variables de entorno (se muestran siempre en pantalla):
- Flete de una devolución: por defecto, el envío promedio cotizado con quote_shipping (el MCP no da el flete real).
- Costo del producto: el de hoy en list_products o, si ya no está, el último guardado (proveedores.py).
"""
from __future__ import annotations

import json
import os
from collections import defaultdict
from statistics import mean

from .analytics import delivery_rate
from . import data as _D
from .data import Dataset
from .geo import order_state, state_of
from .proveedores import costo_de
from .statuses import GROUPS, group_of

MIN_CLOSED = 5


def _load(name: str, default):
    try:
        return json.loads((_D.DATA_DIR / name).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def load_items(ds: Dataset) -> dict[str, list[dict]]:
    """order_id -> productos. Archivo exportado (muestra) o caché del modo en vivo."""
    if ds.source == "mcp":
        name = f"productos_pedidos_live_{ds.cuenta}.txt"
    else:
        name = "productos_pedidos.txt" if ds.cuenta == "mx" else f"productos_pedidos_{ds.cuenta}.txt"
    out: dict[str, list[dict]] = defaultdict(list)
    try:
        lines = (_D.DATA_DIR / name).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return {}
    for ln in lines:
        if not ln.strip() or ln.startswith("#"):
            continue
        oid, pid, pname, qty, price = ln.split("|")
        out[oid].append({"id": pid, "name": pname, "qty": int(qty), "price": float(price)})
    return dict(out)


def catalog(ds: Dataset) -> dict:
    if ds.source == "mcp":
        return _load(f"productos_catalogo_live_{ds.cuenta}.json", {"productos": {}})
    return _load("productos_catalogo.json" if ds.cuenta == "mx" else f"productos_catalogo_{ds.cuenta}.json", {"productos": {}})


def quotes(ds: Dataset) -> dict:
    return _load("cotizaciones.json" if ds.cuenta == "mx" else f"cotizaciones_{ds.cuenta}.json", {"destinos": []})


def _envio_promedio(ds: Dataset) -> float | None:
    env = os.environ.get(f"DROPI_FLETE_ENVIO_{ds.cuenta.upper()}")
    if env:
        return float(env)
    vals = [v for d in quotes(ds)["destinos"] for v in d["costos"].values() if v]
    return round(mean(vals), 2) if vals else None


def flete_retorno(ds: Dataset) -> float | None:
    """El MCP no da el costo de una devolución: se toma igual al envío promedio que cotiza Dropi (quote_shipping).
    El vendedor puede poner el suyo con DROPI_FLETE_RETORNO_<PAIS>."""
    return ds.flete_retorno or _envio_promedio(ds)


RETORNO_NOTA = "El MCP no da el costo de una devolución: se toma igual al envío promedio cotizado en Dropi."


# ---------------------------------------------------------------- 1. dinero por cobrar
def _rates(ds: Dataset):
    def table(key):
        b = defaultdict(list)
        for o in ds.orders:
            b[key(o)].append(o)
        return {k: delivery_rate(v) for k, v in b.items()}
    return (table(lambda o: (order_state(o), o.carrier)), table(lambda o: order_state(o)),
            table(lambda o: o.carrier), delivery_rate(ds.orders))


def prob_entrega(o, rates) -> tuple[float, str]:
    sc, st, ca, glob = rates
    for table, key, label in ((sc, (order_state(o), o.carrier), "estado + paquetería"),
                              (st, order_state(o), "estado"), (ca, o.carrier, "paquetería")):
        r = table.get(key)
        if r and r[0] is not None and r[2] >= MIN_CLOSED:
            return r[0] / 100, f"{label} ({r[1]}/{r[2]})"
    if glob[0] is None:
        return 0.0, "sin historial"
    return glob[0] / 100, f"promedio de la cuenta ({glob[1]}/{glob[2]})"


COBRO_GROUPS = ["ultima_milla", "transito", "novedad", "preparacion", "error_guia", "otro", "devolucion_transito", "por_confirmar"]


def cobro(ds: Dataset) -> dict:
    rates = _rates(ds)
    by_group = {g: {"key": g, "label": GROUPS[g]["label"], "pedidos": 0, "monto": 0.0, "esperado": 0.0} for g in COBRO_GROUPS}
    by_carrier: dict[str, dict] = {}
    rows = []
    for o in ds.orders:
        g = group_of(o.status)
        if g not in by_group:
            continue
        p, base = prob_entrega(o, rates)
        if g == "devolucion_transito":
            p, base = 0.0, "ya viene de regreso"
        exp = o.total * p
        for agg in (by_group[g], by_carrier.setdefault(o.carrier, {"name": o.carrier, "pedidos": 0, "monto": 0.0, "esperado": 0.0})):
            agg["pedidos"] += 1
            agg["monto"] += o.total
            agg["esperado"] += exp
        rows.append({"order_id": o.order_id, "group": GROUPS[g]["label"], "group_key": g, "city": o.city, "state": order_state(o),
                     "carrier": o.carrier, "total": o.total, "prob": round(p * 100, 1), "esperado": round(exp, 2), "base": base})
    shipped = [r for r in rows if r["group_key"] != "por_confirmar"]
    tot = lambda rs, k: round(sum(r[k] for r in rs), 2)  # noqa: E731
    groups = [dict(v, monto=round(v["monto"], 2), esperado=round(v["esperado"], 2)) for v in by_group.values() if v["pedidos"]]
    carriers = sorted((dict(v, monto=round(v["monto"], 2), esperado=round(v["esperado"], 2)) for v in by_carrier.values()),
                      key=lambda x: -x["monto"])
    # pedidos con más dinero en riesgo: mucho monto y baja probabilidad
    riesgo = sorted(shipped, key=lambda r: -(r["total"] - r["esperado"]))[:12]
    return {"moneda": ds.moneda,
            "en_camino": {"pedidos": len(shipped), "monto": tot(shipped, "total"), "esperado": tot(shipped, "esperado")},
            "por_confirmar": {"pedidos": len(rows) - len(shipped), "monto": round(tot(rows, "total") - tot(shipped, "total"), 2),
                              "esperado": round(tot(rows, "esperado") - tot(shipped, "esperado"), 2)},
            "grupos": groups, "paqueterias": carriers, "riesgo": riesgo,
            "nota": "Cobro esperado = total del pedido × tasa de entrega histórica de su estado y paquetería "
                    f"(mínimo {MIN_CLOSED} pedidos cerrados; si no hay, se usa el estado, la paquetería o el promedio). "
                    "Es el dinero que pagará el cliente, no tu ganancia."}


# ---------------------------------------------------------------- 2. ganancia por producto
def productos(ds: Dataset) -> dict:
    items = load_items(ds)
    cat = catalog(ds).get("productos", {})
    envio = _envio_promedio(ds)
    retorno = flete_retorno(ds)
    per: dict[str, dict] = {}
    sin_dato = 0
    for o in ds.orders:
        its = items.get(o.order_id)
        g = group_of(o.status)
        if not its:
            if g in ("entregado", "devuelto", "devolucion_transito"):
                sin_dato += 1
            continue
        main = max(its, key=lambda i: i["qty"] * i["price"])  # el pedido cuenta para su producto principal
        p = per.setdefault(main["id"], {"id": main["id"], "nombre": main["name"], "pedidos": 0, "entregados": 0, "devueltos": 0,
                                        "venta_entregada": 0.0, "costo_producto": 0.0, "costo_desconocido": False})
        p["pedidos"] += 1
        if g == "entregado":
            p["entregados"] += 1
            p["venta_entregada"] += o.total
            for it in its:
                c, _ = costo_de(ds, it["id"], cat)  # si el producto ya no está, usa el último costo guardado
                if c is None:
                    p["costo_desconocido"] = True
                else:
                    p["costo_producto"] += c * it["qty"]
        elif g in ("devuelto", "devolucion_transito"):
            p["devueltos"] += 1
    rows = []
    for p in per.values():
        n = p["entregados"] + p["devueltos"]
        if not n:
            continue
        rate = round(100 * p["entregados"] / n, 1)
        info = cat.get(p["id"]) or {}
        cu, cu_origen = costo_de(ds, p["id"], cat)
        row = {**p, "cerrados": n, "tasa": rate, "stock": info.get("stock"), "costo_unitario": cu, "costo_origen": cu_origen,
               "venta_entregada": round(p["venta_entregada"], 2), "costo_producto": round(p["costo_producto"], 2)}
        if not p["costo_desconocido"] and envio is not None and retorno is not None and p["entregados"]:
            ganancia_entregados = p["venta_entregada"] - p["costo_producto"] - envio * p["entregados"]
            perdida_devueltos = retorno * p["devueltos"]
            neto = ganancia_entregados - perdida_devueltos
            row.update({"ganancia_neta": round(neto, 2), "por_pedido": round(neto / n, 2),
                        "por_entregado": round(ganancia_entregados / p["entregados"], 2),
                        "max_publicidad": round(max(neto / n, 0), 2)})
        rows.append(row)
    rows.sort(key=lambda r: (r.get("ganancia_neta") is None, -(r.get("ganancia_neta") or 0), -r["cerrados"]))
    for r in rows:
        r["veredicto"] = _veredicto(r)
    return {"moneda": ds.moneda, "envio_supuesto": envio, "retorno_supuesto": retorno, "pedidos_sin_producto": sin_dato,
            "productos": rows,
            "nota": "Ganancia antes de publicidad = venta de los entregados − costo del producto en Dropi − envío "
                    f"({envio} {ds.moneda} promedio cotizado) − devoluciones × {retorno} {ds.moneda}. " + RETORNO_NOTA + " "
                    "'Máximo en publicidad' = lo que puedes pagar por pedido sin perder."}


def _veredicto(r: dict) -> str:
    if r["cerrados"] < MIN_CLOSED:
        return "Pocos datos"
    if r.get("ganancia_neta") is None:
        return "Falta el costo"
    if r["por_pedido"] <= 0:
        return "Pierde dinero: apágalo o sube el precio"
    if r["tasa"] < 60:
        return "Gana, pero devuelve mucho: confirma más fuerte"
    return "Gana: escálalo"


# ---------------------------------------------------------------- 3. paquetería por costo y entrega
def paqueteria(ds: Dataset) -> dict:
    q = quotes(ds)
    retorno = flete_retorno(ds) or 0
    sc, _, ca, glob = _rates(ds)
    out = []
    for d in q.get("destinos", []):
        st = d.get("estado") or state_of(d["ciudad"])
        opts = []
        for carrier, cost in d["costos"].items():
            if cost is None:
                continue
            r = sc.get((st, carrier))
            base = "estado"
            if not r or r[2] < 3:
                r, base = ca.get(carrier), "toda la cuenta"
            if not r or r[0] is None or r[2] < 3:
                opts.append({"carrier": carrier, "costo": cost, "tasa": None, "cerrados": 0, "base": "sin historial", "costo_por_entregado": None})
                continue
            rate = r[0] / 100
            cpe = (cost + (1 - rate) * retorno) / rate if rate else None
            opts.append({"carrier": carrier, "costo": cost, "tasa": r[0], "cerrados": r[2], "base": base,
                         "costo_por_entregado": round(cpe, 2) if cpe else None})
        ranked = [o for o in opts if o["costo_por_entregado"] is not None]
        ranked.sort(key=lambda o: o["costo_por_entregado"])
        cheapest = min(opts, key=lambda o: o["costo"]) if opts else None
        tip = ""
        if ranked:
            best = ranked[0]
            tip = f"Te conviene {best['carrier']}: {best['costo_por_entregado']:,.0f} {ds.moneda} por pedido entregado"
            if cheapest and cheapest["carrier"] != best["carrier"]:
                diff = best["costo"] - cheapest["costo"]
                tip += f". Cuesta {diff:,.0f} más que {cheapest['carrier']}, pero entrega más y pierdes menos en devoluciones"
            tip += "."
        elif len(opts) == 1:
            tip = f"Solo {opts[0]['carrier']} cotiza este destino."
        out.append({"ciudad": d["ciudad"], "cp": d["cp"], "estado": st, "opciones": sorted(opts, key=lambda o: o["costo"]),
                    "mejor": ranked[0]["carrier"] if ranked else None, "consejo": tip})
    return {"moneda": ds.moneda, "retorno_supuesto": retorno, "destinos": out,
            "nota": "Costo real por pedido entregado = (envío + probabilidad de devolución × flete de retorno) ÷ tasa de entrega. "
                    "La tasa es la de tus pedidos en ese estado con esa paquetería (mínimo 3 cerrados; si no, la de toda tu cuenta). "
                    "Los costos vienen de quote_shipping, que solo cotiza. " + RETORNO_NOTA}
