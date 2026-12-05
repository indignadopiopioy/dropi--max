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
        if tool not in READ_ONLY_TOOLS:
            raise PermissionError(f"{tool} no está permitido: DROPI MAX solo usa herramientas de lectura")
        from mcp import ClientSession
        from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

        headers = {"Authorization": f"Bearer {self.token}"} if self.token else None
        async with create_mcp_http_client(headers=headers) as http:
            async with streamable_http_client(self.url, http_client=http) as (read, write, *_):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    res = await session.call_tool(tool, args)
        if getattr(res, "structuredContent", None):
            return res.structuredContent
        return "\n".join(getattr(c, "text", "") for c in res.content)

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
        return orders

    orders = asyncio.run(run())
    return Dataset(orders, "mcp", f"DATOS REALES EN VIVO (MCP Dropi{' ' + c.nombre if c else ''})", datetime.now(), f"Últimos {days} días.")


async def enrich(mcp: "DropiMCP", orders: list, cuenta: str, max_calls: int = 60) -> None:
    """Guarda producto de los pedidos cerrados (get_order) y costo/stock de esos productos (list_products).

    Solo se escriben order_id, producto, cantidad y precio. Nombre, teléfono y dirección se descartan.
    Se hace poco a poco (max_calls por lectura) y queda en caché en data/.
    """
    from .data import DATA_DIR
    from .statuses import group_of
    items_file = DATA_DIR / f"productos_pedidos_live_{cuenta}.txt"
    done = set()
    if items_file.exists():
        done = {ln.split("|")[0] for ln in items_file.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")}
    todo = [o.order_id for o in orders if o.order_id not in done
            and group_of(o.status) in ("entregado", "devuelto", "devolucion_transito")][:max_calls]
    new_lines, names = [], {}
    for oid in todo:
        res = await mcp.call("get_order", {"id": oid})
        text = res if isinstance(res, str) else json.dumps(res)
        m = re.search(r"items\[\d+\]\{[^}]*\}:\n((?:  .+\n?)+)", text)
        if not m:
            continue
        for row in m.group(1).splitlines():
            vals = next(iter(__import__("csv").reader([row.strip()])))
            if len(vals) >= 4:
                pid, pname, qty, price = vals[0], vals[1], vals[2], vals[3]
                names[pid] = pname
                new_lines.append(f"{oid}|{pid}|{pname.replace('|', ' ')}|{int(float(qty))}|{float(price)}")
    if new_lines:
        with items_file.open("a", encoding="utf-8") as f:
            f.write("\n".join(new_lines) + "\n")
    cat_file = DATA_DIR / f"productos_catalogo_live_{cuenta}.json"
    cat = json.loads(cat_file.read_text(encoding="utf-8")) if cat_file.exists() else {"productos": {}}
    for pid, pname in names.items():
        if pid in cat["productos"]:
            continue
        res = await mcp.call("list_products", {"search": pname[:40], "get_stock": True, "page_size": 20})
        text = res if isinstance(res, str) else json.dumps(res)
        block = re.search(rf"- id: {pid}\n((?:    .+\n?)+)", text)
        info = {"nombre": pname, "costo": None, "precio_sugerido": None, "stock": None}
        if block:
            for k_src, k_dst in (("sale_price", "costo"), ("suggested_price", "precio_sugerido"), ("stock", "stock")):
                mm = re.search(rf"^    {k_src}: ([\d.]+)", block.group(1), re.M)
                if mm:
                    info[k_dst] = float(mm.group(1))
        cat["productos"][pid] = info
    cat_file.write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")
