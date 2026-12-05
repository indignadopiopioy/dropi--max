"""Stock del proveedor, días de venta que te quedan, historial de costos y proveedores alternos.

Solo datos del MCP de Dropi:
- list_products(get_stock=true): costo (sale_price), stock y proveedor de cada producto.
  Si el producto tiene variaciones, el stock real es la suma de sus variaciones.
- get_order: qué producto y cuántas piezas lleva cada pedido (para medir tus ventas por día).

DROPI MAX guarda una lectura por día de costo y stock. Así:
- el costo de pedidos anteriores se conserva aunque el producto se agote o ya no salga en el catálogo;
- se ve cómo baja (o sube) el stock del proveedor día a día.

Proveedores alternos: el vendedor escribe el ID de otro producto de Dropi que vende lo mismo
(y una palabra del nombre, porque list_products busca por nombre, no por ID).
DROPI MAX solo AVISA cuál tiene stock: nunca crea ni cambia pedidos (create_order no se usa).
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import timedelta

from . import data as _D
from .data import Dataset
from .statuses import group_of

VENTANA_DIAS = 14
DIAS_CRITICO = 3
DIAS_BAJO = 7


# ---------------------------------------------------------------- archivos (por cuenta)
def _name(base: str, ds_or_cuenta, live: bool | None = None) -> str:
    cuenta = ds_or_cuenta if isinstance(ds_or_cuenta, str) else ds_or_cuenta.cuenta
    if live is None:
        live = (not isinstance(ds_or_cuenta, str)) and ds_or_cuenta.source == "mcp"
    if live:
        return f"{base}_live_{cuenta}.json"
    return f"{base}.json" if cuenta == "mx" else f"{base}_{cuenta}.json"


def _read(name: str, default):
    try:
        return json.loads((_D.DATA_DIR / name).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def _write(name: str, data) -> None:
    (_D.DATA_DIR / name).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def costos_historial(ds) -> dict:
    return _read(_name("costos_historial", ds), {"productos": {}}).get("productos", {})


def stock_historial(ds) -> dict:
    return _read(_name("stock_historial", ds), {"productos": {}}).get("productos", {})


def alternos(ds) -> dict[str, list[dict]]:
    # la configuración es del vendedor: la misma en muestra y en vivo
    name = "proveedores_alternos.json" if _cuenta(ds) == "mx" else f"proveedores_alternos_{_cuenta(ds)}.json"
    return _read(name, {}).get("alternos", {})


def guardar_alternos(ds, data: dict[str, list[dict]]) -> dict:
    clean: dict[str, list[dict]] = {}
    for main, alts in (data or {}).items():
        main = re.sub(r"\D", "", str(main))
        if not main:
            continue
        rows = []
        for a in alts or []:
            aid = re.sub(r"\D", "", str(a.get("id", "")))
            if aid and aid != main:
                rows.append({"id": aid, "buscar": str(a.get("buscar", ""))[:40].strip()})
        if rows:
            clean[main] = rows
    name = "proveedores_alternos.json" if _cuenta(ds) == "mx" else f"proveedores_alternos_{_cuenta(ds)}.json"
    _write(name, {"_ayuda": "Producto principal -> productos de otros proveedores que venden lo mismo. 'id' = ID del "
                            "producto en Dropi; 'buscar' = una palabra del nombre (el MCP busca por nombre, no por ID).",
                  "alternos": clean})
    return clean


def _cuenta(ds) -> str:
    return ds if isinstance(ds, str) else ds.cuenta


def registrar_lectura(cuenta: str, live: bool, pid: str, nombre: str, costo, stock, fecha: str) -> None:
    """Guarda costo y stock de hoy. Un dato por día; el costo solo se agrega si cambió."""
    cn, sn = _name("costos_historial", cuenta, live), _name("stock_historial", cuenta, live)
    ch, sh = _read(cn, {"productos": {}}), _read(sn, {"productos": {}})
    if costo is not None:
        h = ch["productos"].setdefault(pid, {"nombre": nombre, "historial": []})
        h["nombre"] = nombre or h["nombre"]
        if not h["historial"] or h["historial"][-1]["costo"] != costo:
            h["historial"].append({"fecha": fecha, "costo": costo})
    if stock is not None:
        s = sh["productos"].setdefault(pid, {"nombre": nombre, "lecturas": []})
        s["nombre"] = nombre or s["nombre"]
        s["lecturas"] = [x for x in s["lecturas"] if x["fecha"] != fecha] + [{"fecha": fecha, "stock": stock}]
        s["lecturas"].sort(key=lambda x: x["fecha"])
    _write(cn, ch)
    _write(sn, sh)


def costo_de(ds, pid: str, catalogo: dict | None = None) -> tuple[float | None, str]:
    """Costo actual del catálogo; si ya no está, el último costo guardado. Devuelve (costo, origen)."""
    info = (catalogo or {}).get(pid) or {}
    if info.get("costo") is not None:
        return float(info["costo"]), "catálogo"
    h = (costos_historial(ds).get(pid) or {}).get("historial") or []
    if h:
        return float(h[-1]["costo"]), f"guardado {h[-1]['fecha']}"
    return None, ""


# ---------------------------------------------------------------- ventas por día
def ventas_por_dia(ds: Dataset, dias: int = VENTANA_DIAS) -> dict[str, dict]:
    """Piezas vendidas por producto en los últimos `dias` (sin cancelados), según get_order."""
    from .negocio import load_items
    items = load_items(ds)
    desde = ds.as_of - timedelta(days=dias)
    out: dict[str, dict] = defaultdict(lambda: {"piezas": 0, "pedidos": 0, "nombre": ""})
    sin_producto = 0
    for o in ds.orders:
        if o.created_at < desde or group_of(o.status) == "cancelado":
            continue
        its = items.get(o.order_id)
        if not its:
            sin_producto += 1
            continue
        for it in its:
            r = out[it["id"]]
            r["piezas"] += it["qty"]
            r["pedidos"] += 1
            r["nombre"] = it["name"]
    res = {pid: {**r, "por_dia": round(r["piezas"] / dias, 2)} for pid, r in out.items()}
    res["_sin_producto"] = {"pedidos": sin_producto}
    return res


def _tendencia(lecturas: list[dict]) -> float | None:
    """Cambio de stock por día entre la primera y la última lectura (negativo = baja)."""
    if len(lecturas) < 2:
        return None
    from datetime import date
    a, b = lecturas[0], lecturas[-1]
    d = (date.fromisoformat(b["fecha"]) - date.fromisoformat(a["fecha"])).days
    return round((b["stock"] - a["stock"]) / d, 2) if d > 0 else None


def _nivel(stock, dias) -> str:
    if stock is None:
        return "sin_dato"
    if stock <= 0:
        return "agotado"
    if dias is None:
        return "ok"
    if dias < DIAS_CRITICO:
        return "critico"
    if dias < DIAS_BAJO:
        return "bajo"
    return "ok"


def _info(ds, pid: str, cat: dict, sh: dict) -> dict:
    lect = (sh.get(pid) or {}).get("lecturas") or []
    c = cat.get(pid) or {}
    stock = lect[-1]["stock"] if lect else c.get("stock")
    costo, origen = costo_de(ds, pid, cat)
    return {"id": pid, "nombre": c.get("nombre") or (sh.get(pid) or {}).get("nombre") or "",
            "stock": stock, "fecha_stock": lect[-1]["fecha"] if lect else None, "lecturas": len(lect),
            "tendencia_dia": _tendencia(lect), "costo": costo, "costo_origen": origen,
            "proveedor": c.get("proveedor"), "variaciones": c.get("stock_variaciones")}


def stock(ds: Dataset) -> dict:
    from .negocio import catalog
    cat = catalog(ds).get("productos", {})
    sh = stock_historial(ds)
    ventas = ventas_por_dia(ds)
    sin_prod = ventas.pop("_sin_producto")["pedidos"]
    alts = alternos(ds)
    ids = set(ventas) | set(alts)
    rows, avisos = [], []
    for pid in ids:
        v = ventas.get(pid, {"piezas": 0, "pedidos": 0, "por_dia": 0.0, "nombre": ""})
        r = _info(ds, pid, cat, sh)
        r["nombre"] = r["nombre"] or v["nombre"]
        r.update({"vendidas": v["piezas"], "por_dia": v["por_dia"]})
        r["dias_venta"] = round(r["stock"] / v["por_dia"], 1) if (r["stock"] is not None and v["por_dia"]) else None
        r["nivel"] = _nivel(r["stock"], r["dias_venta"])
        r["alternos"] = []
        for a in alts.get(pid, []):
            ai = _info(ds, a["id"], cat, sh)
            ai["buscar"] = a.get("buscar", "")
            ai["dias_venta"] = round(ai["stock"] / v["por_dia"], 1) if (ai["stock"] is not None and v["por_dia"]) else None
            if ai["costo"] is not None and r["costo"] is not None:
                ai["diferencia_costo"] = round(ai["costo"] - r["costo"], 2)
            r["alternos"].append(ai)
        if r["nivel"] in ("agotado", "critico", "bajo") and v["piezas"]:
            con_stock = sorted([a for a in r["alternos"] if (a["stock"] or 0) > 0], key=lambda a: -(a["stock"] or 0))
            r["aviso"] = _aviso(r, con_stock)
            avisos.append({"id": pid, "nombre": r["nombre"], "nivel": r["nivel"], "texto": r["aviso"]})
        rows.append(r)
    orden = {"agotado": 0, "critico": 1, "bajo": 2, "ok": 3, "sin_dato": 4}
    rows.sort(key=lambda r: (orden[r["nivel"]], -(r["vendidas"] or 0)))
    avisos.sort(key=lambda a: orden[a["nivel"]])
    hay_tendencia = any(r["tendencia_dia"] is not None for r in rows)
    return {"moneda": ds.moneda, "ventana_dias": VENTANA_DIAS, "productos": rows, "avisos": avisos,
            "pedidos_sin_producto": sin_prod,
            "nota": f"Ventas por día = piezas de los últimos {VENTANA_DIAS} días (sin cancelados) ÷ {VENTANA_DIAS}. "
                    "Días de venta = stock del proveedor ÷ ventas por día. Stock y costo: list_products del MCP de Dropi. "
                    + ("" if hay_tendencia else "La tendencia del stock aparece desde la segunda lectura diaria. ")
                    + "DROPI MAX solo avisa: no hace pedidos ni cambia de proveedor por ti."}


def _aviso(r: dict, con_stock: list[dict]) -> str:
    pz = f"{r['stock']} pieza" + ("" if r["stock"] == 1 else "s")
    base = {"agotado": f"{r['nombre']}: tu proveedor está SIN STOCK.",
            "critico": f"{r['nombre']}: te quedan unos {r['dias_venta']} días de venta ({pz}).",
            "bajo": f"{r['nombre']}: stock para unos {r['dias_venta']} días ({pz})."}[r["nivel"]]
    if con_stock:
        a = con_stock[0]
        dif = a.get("diferencia_costo")
        extra = "" if dif is None else (f", cuesta {abs(dif):g} más" if dif > 0 else (f", cuesta {abs(dif):g} menos" if dif < 0 else ", mismo costo"))
        return base + f" Proveedor alterno con stock: producto {a['id']} ({a['nombre'] or 'sin nombre'}), {a['stock']} piezas{extra}."
    if r["alternos"]:
        return base + " Tus proveedores alternos tampoco tienen stock (o aún no hay lectura)."
    return base + " Agrega un proveedor alterno con su ID para que te avise cuál tiene stock."


def resumen_texto(ds: Dataset) -> str:
    s = stock(ds)
    lines = [f"Stock y días de venta (últimos {s['ventana_dias']} días):"]
    for r in s["productos"][:10]:
        dias = "—" if r["dias_venta"] is None else f"{r['dias_venta']} días"
        st = "no sale en el catálogo" if r["stock"] is None else r["stock"]
        lines.append(f"- {r['nombre'][:34]} (ID {r['id']}): stock {st}, vendes {r['por_dia']}/día → {dias}")
    if s["avisos"]:
        lines.append("")
        lines.append("Avisos:")
        lines += [f"⚠️ {a['texto']}" for a in s["avisos"]]
    return "\n".join(lines)
