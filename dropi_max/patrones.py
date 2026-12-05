"""Mejores horas y días, y clientes que repiten.

Datos: list_orders del MCP de Dropi (fecha y hora de creación, estatus, ciudad) y
get_customer_fingerprint_profile (historial del comprador en todo Dropi, sin datos personales).
El comprador se identifica con una clave anónima (hash del teléfono): nunca se guarda ni se muestra el teléfono.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta

from .data import Dataset
from .statuses import group_of

DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
FRANJAS = [("Madrugada", 0, 6), ("Mañana", 6, 12), ("Tarde", 12, 18), ("Noche", 18, 24)]
MIN_CERRADOS = 8


def _franja(h: int) -> str:
    return next(n for n, a, b in FRANJAS if a <= h < b)


def _cierre(o) -> str | None:
    g = group_of(o.status)
    if g == "entregado":
        return "e"
    if g in ("devuelto", "devolucion_transito"):
        return "d"
    return None


def _tabla(keys, key_fn, orders, total_ok):
    acc = {k: {"pedidos": 0, "entregados": 0, "devueltos": 0, "cancelados": 0} for k in keys}
    for o in orders:
        r = acc[key_fn(o)]
        r["pedidos"] += 1
        c = _cierre(o)
        if c == "e":
            r["entregados"] += 1
        elif c == "d":
            r["devueltos"] += 1
        elif group_of(o.status) == "cancelado":
            r["cancelados"] += 1
    rows = []
    for k in keys:
        r = acc[k]
        n = r["entregados"] + r["devueltos"]
        rows.append({"nombre": k, **r, "cerrados": n, "tasa": round(100 * r["entregados"] / n, 1) if n else None,
                     "confiable": n >= MIN_CERRADOS,
                     "vs_promedio": round(100 * r["entregados"] / n - total_ok, 1) if n else None})
    return rows


def horarios(ds: Dataset) -> dict:
    orders = ds.orders
    closed = [o for o in orders if _cierre(o)]
    ok = sum(_cierre(o) == "e" for o in closed)
    base = round(100 * ok / len(closed), 1) if closed else 0
    franjas = _tabla([f[0] for f in FRANJAS], lambda o: _franja(o.created_at.hour), orders, base)
    dias = _tabla(DIAS, lambda o: DIAS[o.created_at.weekday()], orders, base)
    por_hora = Counter(o.created_at.hour for o in orders)
    mapa = [[0] * 24 for _ in DIAS]
    for o in orders:
        mapa[o.created_at.weekday()][o.created_at.hour] += 1
    pico = sorted(por_hora.items(), key=lambda x: -x[1])[:3]

    def mejor(rows):
        c = [r for r in rows if r["confiable"]]
        return (max(c, key=lambda r: r["tasa"]), min(c, key=lambda r: r["tasa"])) if len(c) >= 2 else (None, None)

    bf, wf = mejor(franjas)
    bd, wd = mejor(dias)
    consejos = []
    if bf and wf and bf["tasa"] - wf["tasa"] >= 10:
        consejos.append(f"Los pedidos de la {bf['nombre'].lower()} se entregan {bf['tasa']} % y los de la {wf['nombre'].lower()} "
                        f"{wf['tasa']} %. Sube la pauta en la {bf['nombre'].lower()} y confirma con más cuidado los de la {wf['nombre'].lower()}.")
    if bd and wd and bd["tasa"] - wd["tasa"] >= 10:
        consejos.append(f"Mejor día: {bd['nombre']} ({bd['tasa']} % de {bd['cerrados']} cerrados). "
                        f"Peor: {wd['nombre']} ({wd['tasa']} % de {wd['cerrados']}). Ahí conviene confirmar por WhatsApp antes de mandar.")
    if pico:
        horas = ", ".join(f"{h}:00" for h, _ in pico)
        consejos.append(f"Te entran más pedidos a las {horas}. Ten a alguien confirmando en la hora siguiente: "
                        "un pedido confirmado rápido se cancela menos.")
    return {"base": base, "cerrados": len(closed), "franjas": franjas, "dias": dias, "mapa": mapa,
            "por_hora": [por_hora.get(h, 0) for h in range(24)], "consejos": consejos, "min_cerrados": MIN_CERRADOS,
            "nota": f"Hora de creación del pedido según Dropi. Tasa = entregados ÷ (entregados + devueltos). "
                    f"Con menos de {MIN_CERRADOS} cerrados el dato se marca como poco confiable. Es una señal, no una regla."}


def clientes(ds: Dataset) -> dict:
    by = defaultdict(list)
    sin_clave = 0
    for o in ds.orders:
        if o.buyer:
            by[o.buyer].append(o)
        else:
            sin_clave += 1  # en la muestra, la clave solo se guardó cuando el comprador tenía más de un pedido
    rows = []
    tipos = Counter()
    for buyer, os_ in by.items():
        if len(os_) < 2:
            continue
        os_.sort(key=lambda o: o.created_at)
        gs = [group_of(o.status) for o in os_]
        ent, dev, can = gs.count("entregado"), sum(g in ("devuelto", "devolucion_transito") for g in gs), gs.count("cancelado")
        span = os_[-1].created_at - os_[0].created_at
        validos = [o for o, g in zip(os_, gs) if g != "cancelado"]
        lejos = len(validos) >= 2 and (validos[-1].created_at - validos[0].created_at) > timedelta(hours=48)
        if ent >= 2 or (lejos and ent >= 1):
            tipo, accion = "Recompra", "Cliente que vuelve: ofrécele otro producto o un combo."
        elif dev and not ent:
            tipo, accion = "Regresa pedidos", "Pide confirmación o anticipo antes de mandar otro pedido."
        elif can and span <= timedelta(hours=48):
            tipo = "Pidió de nuevo tras cancelar"
            accion = ("Canceló y volvió a pedir, y sí lo recibió: tenía interés real." if ent else
                      "Canceló y volvió a pedir: confirma que solo quede un pedido activo y con los datos bien.")
        elif len(validos) >= 2 and span <= timedelta(hours=48):
            tipo, accion = "Posible duplicado", "Confirma si quiere dos piezas o es un error."
        else:
            tipo, accion = "Mixto", "Revisa su historial antes de confirmar."
        tipos[tipo] += 1
        rows.append({"clave": buyer, "pedidos": len(os_), "entregados": ent, "devueltos": dev, "cancelados": can,
                     "tipo": tipo, "accion": accion, "dias_entre": round(span.total_seconds() / 86400, 1),
                     "ciudad": os_[-1].city, "pedidos_ids": [o.order_id for o in os_],
                     "estatus": [o.status for o in os_]})
    orden = {"Regresa pedidos": 0, "Pidió de nuevo tras cancelar": 1, "Posible duplicado": 2, "Mixto": 3, "Recompra": 4}
    rows.sort(key=lambda r: (orden[r["tipo"]], -r["pedidos"]))
    compradores = sin_clave + len(by)
    # historial del comprador en TODO Dropi (get_customer_fingerprint_profile), solo para pedidos por confirmar
    fp = [o.fingerprint for o in ds.orders if o.fingerprint]
    perfil = Counter(f.get("buyer_type", "—") for f in fp)
    riesgo = Counter(f.get("risk_label", "—") for f in fp)
    consejos = []
    if tipos.get("Pidió de nuevo tras cancelar", 0) >= max(2, len(rows) // 2):
        consejos.append(f"{tipos['Pidió de nuevo tras cancelar']} de {len(rows)} clientes repetidos cancelaron y volvieron a pedir en menos de 48 h. "
                        "Puede que el primero tuviera datos mal capturados: revisa CP y colonia al confirmar para no tener que cancelar.")
    if rows and not tipos.get("Recompra"):
        consejos.append("Todavía no hay recompras en este periodo: un mensaje a los entregados con un segundo producto puede abrir esa venta.")
    if tipos.get("Regresa pedidos"):
        consejos.append(f"{tipos['Regresa pedidos']} clientes ya te regresaron pedidos: pídeles confirmación o anticipo.")
    return {"compradores": compradores, "repiten": len(rows), "consejos": consejos, "recompra": tipos.get("Recompra", 0), "tipos": dict(tipos),
            "clientes": rows,
            "dropi": {"consultados": sum(o.fingerprint_checked for o in ds.orders), "con_historial": len(fp),
                      "tipo_comprador": dict(perfil), "riesgo": dict(riesgo)},
            "nota": "El comprador se reconoce con una clave anónima (hash del teléfono); el teléfono no se guarda ni se muestra. "
                    "'Historial en Dropi' viene de get_customer_fingerprint_profile: cómo se porta ese comprador con todos los vendedores."}


def resumen_horarios(ds: Dataset) -> str:
    h = horarios(ds)
    lines = [f"Entrega por franja (promedio {h['base']} %):"]
    lines += [f"• {r['nombre']}: {r['tasa'] if r['tasa'] is not None else '—'} % ({r['entregados']}/{r['cerrados']})"
              + ("" if r["confiable"] else " · pocos datos") for r in h["franjas"]]
    lines.append("Por día:")
    lines += [f"• {r['nombre']}: {r['tasa'] if r['tasa'] is not None else '—'} % ({r['entregados']}/{r['cerrados']})"
              + ("" if r["confiable"] else " · pocos datos") for r in h["dias"]]
    lines += ["", *[f"💡 {c}" for c in h["consejos"]]]
    return "\n".join(lines)


def resumen_clientes(ds: Dataset) -> str:
    c = clientes(ds)
    lines = [f"{c['compradores']} compradores · {c['repiten']} con más de un pedido · {c['recompra']} recompras reales."]
    for k, v in c["tipos"].items():
        lines.append(f"• {k}: {v}")
    for r in c["clientes"][:8]:
        lines.append(f"- {r['clave']} ({r['ciudad']}): {r['pedidos']} pedidos, {r['entregados']} entregados, "
                     f"{r['devueltos']} devueltos, {r['cancelados']} cancelados → {r['tipo']}. {r['accion']}")
    lines += [f"💡 {x}" for x in c["consejos"]]
    d = c["dropi"]
    if d["con_historial"]:
        lines.append(f"Historial en Dropi de {d['con_historial']} compradores por confirmar: "
                     + ", ".join(f"{k} {v}" for k, v in d["tipo_comprador"].items()))
    return "\n".join(lines)
