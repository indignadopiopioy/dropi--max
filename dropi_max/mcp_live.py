"""Conexión en vivo al MCP de Dropi (solo herramientas de lectura).

Requiere DROPI_MCP_URL (servidor MCP por HTTP) y, si aplica, DROPI_MCP_TOKEN.
Nunca llama a create_order. Descarta nombres, direcciones y guías al leer, y
convierte el teléfono en una clave anónima antes de guardar nada.

Estado: escrito contra el esquema real de las herramientas (probadas desde Claude
el 2026-12-05), pero la conexión directa desde un servidor propio está POR VERIFICAR:
depende de que Dropi entregue URL y token del MCP para uso fuera de Claude.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from datetime import datetime, timedelta

from .data import Dataset, Order, anon_key

class ConexionMCPError(RuntimeError):
    """El MCP de Dropi no respondió (red, sesión vencida o token revocado). Nunca lleva URL ni token."""


SESION_VENCIDA = re.compile(r"sesi[oó]n MCP no v[aá]lida|token has been revoked|unauthorized|token expired", re.I)

READ_ONLY_TOOLS = {
    "list_orders", "get_order", "get_customer_fingerprint_profile", "quote_shipping", "search_cities",
    "list_products", "list_statuses", "list_carriers", "list_departments", "list_categories",
}


def parse_toon(text: str) -> list[dict]:
    """Interpreta la salida de texto del MCP de Dropi (formato tipo TOON/YAML)."""
    lines = text.splitlines()
    items: list[dict] = []
    header = re.match(r"items\[\d+\]\{(.+)\}:", lines[0].strip()) if lines else None
    if header:  # formato tabular: items[n]{a,b,c}:  fila,fila
        keys = header.group(1).split(",")
        for ln in lines[1:]:
            if not ln.startswith("  ") or ln.startswith("   "):
                continue
            vals = next(iter(__import__("csv").reader([ln.strip()])))
            if len(vals) == len(keys):
                items.append(dict(zip(keys, vals)))
        return items
    cur = None
    for ln in lines:
        m = re.match(r"^  - (\w+): (.*)$", ln)
        m2 = re.match(r"^    (\w+): (.*)$", ln)
        if m:
            cur = {m.group(1): m.group(2).strip('"')}
            items.append(cur)
        elif m2 and cur is not None:
            cur[m2.group(1)] = m2.group(2).strip('"')
    return items


class DropiMCP:
    def __init__(self, url: str | None = None, token: str | None = None):
        self.url = url or os.environ["DROPI_MCP_URL"]
        self.token = token or os.environ.get("DROPI_MCP_TOKEN", "")

    async def call(self, tool: str, args: dict) -> str | dict:
        """Llama una herramienta de lectura. Si la conexión falla o la sesión vence, reintenta sola
        (DROPI_MAX_REINTENTOS veces, esperando 2, 5, 10… segundos) antes de rendirse."""
        if tool not in READ_ONLY_TOOLS:
            raise PermissionError(f"{tool} no está permitido: DROPI MAX solo usa herramientas de lectura")
        intentos = max(1, int(os.environ.get("DROPI_MAX_REINTENTOS", "4")))
        esperas = [2, 5, 10, 20, 40]
        ultimo: Exception | None = None
        for i in range(intentos):
            try:
                return await self._call_once(tool, args)
            except PermissionError:
                raise
            except Exception as exc:  # noqa: BLE001 - red caída, sesión vencida, servidor ocupado
                ultimo = exc
                if i < intentos - 1:
                    await asyncio.sleep(esperas[min(i, len(esperas) - 1)])
        raise ConexionMCPError(f"MCP de Dropi sin respuesta tras {intentos} intentos ({type(ultimo).__name__})") from ultimo

    async def _call_once(self, tool: str, args: dict) -> str | dict:
        from mcp import ClientSession
        from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

        headers = {"Authorization": f"Bearer {self.token}"} if self.token else None
        async with create_mcp_http_client(headers=headers) as http:
            async with streamable_http_client(self.url, http_client=http) as (read, write, *_):
                async with ClientSession(read, write) as session:
                    await session.initialize()  # sesión nueva en cada llamada: si la anterior venció, se abre otra
                    res = await session.call_tool(tool, args)
        text = "\n".join(getattr(c, "text", "") for c in res.content)
        if getattr(res, "isError", False) or SESION_VENCIDA.search(text or ""):
            raise ConexionMCPError("el MCP de Dropi respondió con error de sesión o de herramienta")
        if getattr(res, "structuredContent", None):
            return res.structuredContent
        return text

    async def list_orders(self, frm: str, until: str) -> list[dict]:
        out, start = [], 0
        while True:
            res = await self.call("list_orders", {"from": frm, "until": until, "result_number": 100, "start": start})
            rows = res.get("items", []) if isinstance(res, dict) else parse_toon(res)
            out.extend(rows)
            if len(rows) < 100:
                return out
            start += 100

    async def fingerprint(self, phone: str) -> dict | None:
        res = await self.call("get_customer_fingerprint_profile", {"phone": phone})
        if isinstance(res, dict):
            return res
        if "No se encontró" in res:
            return None
        return {k: (int(v) if v.isdigit() else v) for k, v in re.findall(r"(\w+): (.+)", res)}


def load_live(c=None, days: int = 60) -> Dataset:
    async def run():
        mcp = DropiMCP(c.mcp_url, c.mcp_token) if c else DropiMCP()
        until = datetime.now().date() + timedelta(days=1)
        rows = await mcp.list_orders(str(until - timedelta(days=days)), str(until))
        orders = []
        for r in rows:
            phone = str(r.get("customer_phone", ""))
            o = Order(str(r["order_id"]), r.get("status", ""), r.get("city", ""), r.get("shipping_company", ""),
                      float(r.get("total") or 0), datetime.fromisoformat(str(r["created_at"])[:19]),
                      anon_key(phone) if phone else "")
            if o.status in ("PENDIENTE", "PENDIENTE CONFIRMACION") and phone:
                o.fingerprint, o.fingerprint_checked = await mcp.fingerprint(phone), True
            orders.append(o)  # el teléfono no se guarda: solo su clave anónima

        await enrich(mcp, orders, c.id if c else "mx")
        await assign_departments(mcp, orders, c.id if c else "mx")
        return orders

    orders = asyncio.run(run())
    return Dataset(orders, "mcp", f"DATOS REALES EN VIVO (MCP Dropi{' ' + c.nombre if c else ''})", datetime.now(), f"Últimos {days} días.")


def parse_product(text: str, pid: str) -> dict | None:
    """Costo, stock y proveedor de un producto en la salida de list_products. Con variaciones, suma su stock."""
    block = re.search(rf"^  - id: {pid}\n((?:    .*\n?)+)", text, re.M)
    if not block:
        return None
    b = block.group(1)
    def num(key):
        mm = re.search(rf"^    {key}: ([\d.]+)", b, re.M)
        return float(mm.group(1)) if mm else None
    var_stock = [int(x) for x in re.findall(r"^        stock: (\d+)", b, re.M)]
    stock = sum(var_stock) if var_stock else num("stock")
    sup = num("supplier_id")
    return {"costo": num("sale_price"), "precio_sugerido": num("suggested_price"),
            "stock": int(stock) if stock is not None else None, "proveedor": int(sup) if sup else None}


async def enrich(mcp: "DropiMCP", orders: list, cuenta: str, max_calls: int = 60) -> None:
    """Producto de cada pedido (get_order) y costo/stock de cada producto (list_products), una vez al día.

    Solo se escriben order_id, producto, cantidad y precio. Nombre, teléfono y dirección se descartan.
    Primero los pedidos más recientes (para medir ventas por día), luego los cerrados (para ganancia).
    """
    from .data import DATA_DIR
    from .proveedores import _name, _read, alternos, registrar_lectura
    from .statuses import group_of
    items_file = DATA_DIR / f"productos_pedidos_live_{cuenta}.txt"
    done, names = set(), {}
    if items_file.exists():
        for ln in items_file.read_text(encoding="utf-8").splitlines():
            if ln and not ln.startswith("#"):
                parts = ln.split("|")
                done.add(parts[0])
                names[parts[1]] = parts[2]
    pending = sorted((o for o in orders if o.order_id not in done and group_of(o.status) != "cancelado"),
                     key=lambda o: o.created_at, reverse=True)
    new_lines = []
    for o in pending[:max_calls]:
        res = await mcp.call("get_order", {"id": o.order_id})
        text = res if isinstance(res, str) else json.dumps(res)
        m = re.search(r"items\[\d+\]\{[^}]*\}:\n((?:  .+\n?)+)", text)
        if not m:
            continue
        for row in m.group(1).splitlines():
            vals = next(iter(__import__("csv").reader([row.strip()])))
            if len(vals) >= 4:
                pid, pname, qty, price = vals[0], vals[1], vals[2], vals[3]
                names[pid] = pname
                new_lines.append(f"{o.order_id}|{pid}|{pname.replace('|', ' ')}|{int(float(qty))}|{float(price)}")
    if new_lines:
        with items_file.open("a", encoding="utf-8") as f:
            f.write("\n".join(new_lines) + "\n")
    # costo y stock: productos vendidos + proveedores alternos configurados, una lectura por día
    hoy = datetime.now().date().isoformat()
    want = {pid: (pname, pname[:40]) for pid, pname in names.items()}
    for main, alts in alternos(cuenta).items():
        for a in alts:
            want.setdefault(a["id"], ("", a.get("buscar") or ""))
    sh = _read(_name("stock_historial", cuenta, True), {"productos": {}}).get("productos", {})
    cat_file = DATA_DIR / f"productos_catalogo_live_{cuenta}.json"
    cat = json.loads(cat_file.read_text(encoding="utf-8")) if cat_file.exists() else {"productos": {}}
    for pid, (pname, buscar) in want.items():
        lect = (sh.get(pid) or {}).get("lecturas") or []
        if (lect and lect[-1]["fecha"] == hoy) or not buscar:
            continue
        res = await mcp.call("list_products", {"search": buscar, "get_stock": True, "page_size": 100})
        text = res if isinstance(res, str) else json.dumps(res)
        info = parse_product(text, pid)
        if info is None:  # ya no está en el catálogo: se conserva el último costo guardado
            cat["productos"].setdefault(pid, {"nombre": pname, "costo": None, "precio_sugerido": None, "stock": None})
            continue
        if not pname:
            nm = re.search(rf"^  - id: {pid}\n(?:    .*\n)*?    name: (.+)$", text, re.M)
            pname = nm.group(1).strip('"') if nm else ""
        cat["productos"][pid] = {"nombre": pname, **info}
        registrar_lectura(cuenta, True, pid, pname, info["costo"], info["stock"], hoy)
    cat_file.write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")


async def assign_departments(mcp: "DropiMCP", orders: list, cuenta: str) -> None:
    """Estado de cada pedido con el MCP: list_orders filtrando por department_id (solo para pedidos nuevos).

    Así el estado sale de Dropi y no de una tabla propia (hay municipios con el mismo nombre en varios estados).
    """
    from .data import DATA_DIR, load_departments
    from .geo import canonical_state
    cache_file = DATA_DIR / f"departamentos_pedidos_live_{cuenta}.txt"
    names_file = DATA_DIR / f"mcp_cache_{cuenta}.json"
    cache = json.loads(names_file.read_text(encoding="utf-8")) if names_file.exists() else {}
    if not cache.get("list_departments"):
        res = await mcp.call("list_departments", {})
        rows = res.get("items", []) if isinstance(res, dict) else parse_toon(res)
        cache["list_departments"] = {str(r["id"]): r["name"] for r in rows if str(r.get("id", "")).isdigit()}
        names_file.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    known = load_departments(cuenta, live=True)
    unknown = [o for o in orders if o.order_id not in known]
    if unknown:
        frm = min(o.created_at for o in unknown).date()
        until = max(o.created_at for o in unknown).date() + timedelta(days=1)
        want = {o.order_id for o in unknown}
        lines = []
        for dep in cache["list_departments"]:
            start = 0
            while True:
                res = await mcp.call("list_orders", {"from": str(frm), "until": str(until), "department_id": int(dep),
                                                     "result_number": 100, "start": start})
                rows = res.get("items", []) if isinstance(res, dict) else parse_toon(res)
                lines += [f"{r['order_id']}|{dep}" for r in rows if str(r.get("order_id")) in want]
                if len(rows) < 100:
                    break
                start += 100
        if lines:
            with cache_file.open("a", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        known = load_departments(cuenta, live=True)
    for o in orders:
        o.state = known.get(o.order_id, "")
