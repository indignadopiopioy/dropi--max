"""Cruces de datos de DROPI MAX. Todo trabaja sobre pedidos sin datos personales."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta

from .data import Dataset, Order
from .geo import STATE_CENTROIDS, state_of
from .statuses import GROUPS, group_of

RETURN_FREIGHT_MXN = 400  # hipótesis de Marcelino, sin verificar (México)


def _age_days(o: Order, ds: Dataset) -> float:
    return round((ds.as_of - o.created_at).total_seconds() / 86400, 1)


def closed(orders):
    return [o for o in orders if group_of(o.status) in ("entregado", "devuelto", "devolucion_transito")]


def delivery_rate(orders) -> tuple[float | None, int, int]:
    c = closed(orders)
    if not c:
        return None, 0, 0
    ok = sum(1 for o in c if group_of(o.status) == "entregado")
    return round(100 * ok / len(c), 1), ok, len(c)


def summary(ds: Dataset) -> dict:
    groups = Counter(group_of(o.status) for o in ds.orders)
    money = defaultdict(float)
    for o in ds.orders:
        money[group_of(o.status)] += o.total
    rate, ok, n = delivery_rate(ds.orders)
    open_orders = [o for o in ds.orders if GROUPS[group_of(o.status)]["open"]]
    today = [o for o in ds.orders if o.created_at.date() == (ds.as_of - timedelta(hours=8)).date()]
    return {"cuenta": ds.cuenta, "moneda": ds.moneda, "pais": ds.pais,
        "source": ds.source, "label": ds.label, "as_of": ds.as_of.isoformat(timespec="minutes"), "notes": ds.notes,
        "total": len(ds.orders),
        "groups": [{"key": k, "label": GROUPS[k]["label"], "count": groups.get(k, 0), "money": round(money.get(k, 0))}
                   for k in GROUPS if groups.get(k)],
        "delivery_rate": rate, "delivered": ok, "closed": n,
        "open": len(open_orders), "open_money": round(sum(o.total for o in open_orders)),
        "today": len(today),
        "carriers": sorted({o.carrier for o in ds.orders}),
    }


def duplicates(ds: Dataset) -> list[dict]:
    by_buyer = defaultdict(list)
    for o in ds.orders:
        if o.buyer:
            by_buyer[o.buyer].append(o)
    out = []
    for buyer, os_ in by_buyer.items():
        os_.sort(key=lambda o: o.created_at)
        for a, b in zip(os_, os_[1:]):
            if b.created_at - a.created_at <= timedelta(hours=48):
                out.append({"buyer": buyer, "orders": [a.order_id, b.order_id],
                            "statuses": [a.status, b.status], "hours_apart": round((b.created_at - a.created_at).total_seconds() / 3600, 1)})
    return out


def radar(ds: Dataset) -> list[dict]:
    """Pedidos abiertos que pasaron su plazo, ordenados por urgencia y dinero."""
    rows = []
    for o in ds.orders:
        g = group_of(o.status)
        info = GROUPS[g]
        if not info["open"]:
            continue
        age = _age_days(o, ds)
        late = age - (info["sla_days"] or 0)
        if late < 0 and g not in ("novedad", "devolucion_transito", "error_guia"):
            continue
        prio = {"novedad": 3, "devolucion_transito": 3, "error_guia": 3, "ultima_milla": 2}.get(g, 1)
        rows.append({"order_id": o.order_id, "status": o.status, "group": info["label"], "group_key": g,
                     "city": o.city, "state": state_of(o.city), "carrier": o.carrier, "total": o.total,
                     "age_days": age, "late_days": round(max(late, 0), 1), "action": info["action"],
                     "score": prio * 10 + late + o.total / 1000})
    rows.sort(key=lambda r: -r["score"])
    return rows


def zone_stats(ds: Dataset, min_closed: int = 5) -> dict:
    def table(key):
        buckets = defaultdict(list)
        for o in ds.orders:
            buckets[key(o)].append(o)
        out = []
        for k, os_ in buckets.items():
            rate, ok, n = delivery_rate(os_)
            if n >= min_closed:
                out.append({"name": k, "rate": rate, "delivered": ok, "closed": n, "orders": len(os_)})
        return sorted(out, key=lambda r: -r["rate"])

    states = table(lambda o: state_of(o.city))
    for s in states:
        s["latlon"] = STATE_CENTROIDS.get(s["name"])
    return {
        "min_closed": min_closed,
        "states": states,
        "cities": table(lambda o: o.city),
        "carriers": table(lambda o: o.carrier),
        "state_carrier": table(lambda o: f"{state_of(o.city)} · {o.carrier}"),
        "note": "El estado se deduce del municipio (aproximado). Tasas con pocos pedidos cerrados: tómalas como señal, no como verdad.",
    }


def best_carrier(ds: Dataset, city: str, min_closed: int = 3) -> dict | None:
    st = state_of(city)
    per = defaultdict(list)
    for o in ds.orders:
        if state_of(o.city) == st:
            per[o.carrier].append(o)
    ranked = []
    for carrier, os_ in per.items():
        rate, ok, n = delivery_rate(os_)
        if n >= min_closed:
            ranked.append((rate, carrier, n))
    if not ranked:
        return None
    ranked.sort(reverse=True)
    return {"state": st, "carrier": ranked[0][1], "rate": ranked[0][0], "closed": ranked[0][2],
            "ranking": [{"carrier": c, "rate": r, "closed": n} for r, c, n in ranked]}


def semaforo(ds: Dataset) -> list[dict]:
    """Semáforo para pedidos por confirmar: huella Dropi + historial propio + zona + duplicados."""
    zones = {z["name"]: z for z in zone_stats(ds, min_closed=4)["states"]}
    dup_ids = {oid for d in duplicates(ds) for oid in d["orders"]}
    history = defaultdict(list)
    for o in ds.orders:
        if o.buyer:
            history[o.buyer].append(o)
    out = []
    for o in ds.orders:
        if group_of(o.status) != "por_confirmar":
            continue
        reasons, level = [], "verde"

        def bump(new):
            nonlocal level
            order = ["verde", "amarillo", "rojo"]
            if order.index(new) > order.index(level):
                level = new

        fp = o.fingerprint
        if not o.fingerprint_checked:
            reasons.append("Huella Dropi sin consultar")
            bump("amarillo")
        elif fp is None or fp.get("risk_label") == "Sin Registro":
            reasons.append("Comprador sin historial en Dropi (sin datos, no es mal comprador)")
            bump("amarillo")
        else:
            reasons.append(f"Huella Dropi: {fp['risk_label']}, entrega {fp['delivery_probability']} %, devolución {fp['return_probability']} %")
            if fp["return_probability"] >= 50 or fp["risk_label"] not in ("Segura",):
                bump("rojo")
        past = [p for p in history.get(o.buyer, []) if p.order_id != o.order_id and p.created_at < o.created_at]
        if any(group_of(p.status) in ("devuelto", "devolucion_transito") for p in past):
            reasons.append("Ya te devolvió un pedido antes")
            bump("rojo")
        if o.order_id in dup_ids:
            reasons.append("Posible duplicado: mismo comprador con otro pedido en 48 h")
            bump("rojo")
        st = state_of(o.city)
        z = zones.get(st)
        if z:
            reasons.append(f"{st}: {z['rate']} % de entrega en tus pedidos ({z['closed']} cerrados)")
            if z["rate"] < 55:
                bump("rojo")
            elif z["rate"] < 70:
                bump("amarillo")
        bc = best_carrier(ds, o.city)
        tip = None
        current = next((r for r in (bc or {}).get("ranking", []) if r["carrier"] == o.carrier), None)
        if bc and bc["carrier"] != o.carrier and bc["rate"] >= 70 and (current is None or bc["rate"] - current["rate"] >= 10):
            tip = f"En {bc['state']} entrega mejor {bc['carrier']} ({bc['rate']} % de {bc['closed']} cerrados)"
        action = {"verde": "Confirmar y despachar", "amarillo": "Llamar antes de confirmar",
                  "rojo": "Revisar: pedir confirmación fuerte o anticipo"}[level]
        out.append({"order_id": o.order_id, "status": o.status, "city": o.city, "state": st, "carrier": o.carrier,
                    "total": o.total, "level": level, "reasons": reasons, "action": action, "carrier_tip": tip,
                    "age_days": _age_days(o, ds)})
    rank = {"rojo": 0, "amarillo": 1, "verde": 2}
    out.sort(key=lambda r: (rank[r["level"]], -r["total"]))
    return out


def impact(ds: Dataset) -> dict:
    rate, ok, n = delivery_rate(ds.orders)
    if rate is None:
        return {"available": False}
    returns = n - ok
    FLETE = ds.flete_retorno or 0
    per100 = round(100 * returns / n, 1)
    scenarios = []
    for name, pct in (("Conservador", 10), ("Medio", 15), ("Alto", 20)):
        saved = per100 * pct / 100
        scenarios.append({"name": name, "rescue_pct": pct, "extra_per_100": round(saved, 1),
                          "new_rate": round(rate + saved, 1), "freight_saved_per_100": round(saved * FLETE)})
    return {"available": True, "rate": rate, "delivered": ok, "closed": n, "returns": returns,
            "returns_per_100": per100, "freight_per_100": round(per100 * FLETE),
            "freight_assumption": FLETE, "scenarios": scenarios,
            "moneda": ds.moneda,
            "formula": "Entregas extra = devoluciones × tasa de rescate. Las tasas de rescate y el flete de retorno "
                       + (f"de {FLETE:g} {ds.moneda} son supuestos." if FLETE else "son supuestos (pon tu flete en DROPI_FLETE_RETORNO_" + ds.cuenta.upper() + ").")}
