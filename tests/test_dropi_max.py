import re

from dropi_max import analytics as A
from dropi_max.address import verify
from dropi_max.data import DATA_DIR, load_demo, load_snapshot
from dropi_max.mcp_live import DropiMCP, parse_toon
from dropi_max.statuses import group_of


def test_snapshot_has_no_personal_data():
    raw = (DATA_DIR / "snapshot_raw.txt").read_text(encoding="utf-8")
    assert not re.search(r"\b\d{10}\b", raw), "no debe haber teléfonos"
    assert "DPI" not in raw, "no debe haber guías"
    assert len([l for l in raw.splitlines() if l and not l.startswith("#")]) == 199


def test_status_groups():
    assert group_of("PENDIENTE CONFIRMACION") == "por_confirmar"
    assert group_of("EN TERMINAL DESTINO") == "ultima_milla"
    assert group_of("PAQUETE EN DEVOLUCION") == "devolucion_transito"
    assert group_of("DEVOLUCION") == "devuelto"
    assert group_of("NOVEDAD SOLUCIONADA") == "novedad"


def test_summary_and_semaforo():
    ds = load_snapshot()
    s = A.summary(ds)
    assert s["closed"] == s["delivered"] + sum(1 for o in A.closed(ds.orders) if group_of(o.status) != "entregado")
    sem = {r["order_id"]: r for r in A.semaforo(ds)}
    assert sem["6837550"]["level"] == "rojo"  # huella Dropi: 100 % devolución
    assert all(r["level"] in ("verde", "amarillo", "rojo") for r in sem.values())


def test_duplicates_found():
    pairs = [tuple(d["orders"]) for d in A.duplicates(load_snapshot())]
    assert ("6818229", "6818357") in pairs


def test_demo_runs():
    assert A.summary(load_demo())["source"] == "demo"


def test_address_sample():
    assert verify("64000", "Monterrey Centro", "Monterrey", use_maps=False)["level"] == "ok"
    assert verify("64000", "", "Guadalajara", use_maps=False)["level"] == "error"
    assert verify("123", use_maps=False)["level"] == "error"


def test_parse_toon_tabular_and_list():
    t = 'items[2]{id,name}:\n  6,VELOCES\n  8,AMPM\ncount: 2'
    assert parse_toon(t) == [{"id": "6", "name": "VELOCES"}, {"id": "8", "name": "AMPM"}]
    t2 = 'items[1]:\n  - order_id: "1"\n    status: ENTREGADO\ncount: 1'
    assert parse_toon(t2) == [{"order_id": "1", "status": "ENTREGADO"}]


def test_write_tools_blocked():
    import asyncio

    import pytest

    with pytest.raises(PermissionError):
        asyncio.run(DropiMCP(url="http://x").call("create_order", {}))


def test_reclamables_reglas_configurables(tmp_path, monkeypatch):
    from datetime import datetime
    from dropi_max import reclamos as R
    from dropi_max.data import Dataset, Order
    monkeypatch.setattr(R, "CONFIG_FILE", tmp_path / "cfg.json")
    now = datetime(2026, 12, 7, 12, 0)  # lunes
    ds = Dataset(orders=[
        Order("1", "GUIA_GENERADA", "MONTERREY", "AMPM", 1000, datetime(2026, 12, 4, 12, 0)),   # viernes: 1 día hábil
        Order("2", "PENDIENTE", "MONTERREY", "AMPM", 1000, datetime(2026, 12, 1, 12, 0)),       # 4 días hábiles
        Order("3", "EN TRANSITO", "MONTERREY", "AMPM", 1000, datetime(2026, 11, 30, 12, 0)),    # 7 días
        Order("4", "PAQUETE EN DEVOLUCION", "MONTERREY", "AMPM", 1000, datetime(2026, 11, 1)),  # devolución: no
    ], source="demo", label="DEMO SIMULADA", as_of=now)
    r = R.reclamables(ds, log={})
    assert {x["order_id"] for x in r["rows"]} == {"2", "3"}
    assert R.business_days(datetime(2026, 12, 4, 12), now) == 1.0
    cfg = R.save_config({"estancado": {"dias_por_grupo": {"transito": 10}}, "sin_salir": {"solo_habiles": False}})
    r = R.reclamables(ds, cfg, log={})
    assert {x["order_id"] for x in r["rows"]} == {"1", "2"}


def test_varias_cuentas(monkeypatch):
    from dropi_max.cuentas import cuenta, cuentas
    from dropi_max.data import load_dataset
    monkeypatch.setenv("DROPI_CUENTAS", "mx,ec")
    monkeypatch.setenv("DROPI_MAX_SOURCE", "snapshot")
    monkeypatch.delenv("DROPI_MCP_URL_EC", raising=False)
    assert [c.id for c in cuentas()] == ["mx", "ec"]
    assert cuenta("ec").moneda == "USD" and not cuenta("ec").conectada
    assert "token" not in str(cuenta("ec").public()).lower()
    ec = load_dataset("ec")
    assert ec.orders == [] and ec.source == "sin_conexion" and ec.moneda == "USD"
    assert len(load_dataset("mx").orders) == 199


def test_enrich_guarda_solo_producto(tmp_path, monkeypatch):
    import asyncio
    from datetime import datetime
    from dropi_max import data as D, mcp_live
    from dropi_max.data import Order
    monkeypatch.setattr(D, "DATA_DIR", tmp_path)
    ORDER = ('order_id: "1"\nstatus: ENTREGADO\ncustomer:\n  name: Persona Inventada\n  phone: "5500000000"\n'
             '  address: Calle Falsa 123\n  city: MONTERREY\nitems[1]{product_id,product_name,qty,unit_price,subtotal}:\n'
             '  60450,Lavadora Portátil Plegable TurboWash,1,1099,1099\ntotal: 1099\n')
    PRODS = ('items[1]:\n  - id: 60450\n    sku: LAV\n    name: Lavadora Portátil Plegable TurboWash\n    sale_price: 389\n'
             '    suggested_price: 649\n    stock: 18\ncount: 1\n')

    class Fake:
        async def call(self, tool, args):
            assert tool in mcp_live.READ_ONLY_TOOLS
            return ORDER if tool == "get_order" else PRODS

    asyncio.run(mcp_live.enrich(Fake(), [Order("1", "ENTREGADO", "MONTERREY", "AMPM", 1099, datetime(2026, 12, 1))], "mx"))
    txt = (tmp_path / "productos_pedidos_live_mx.txt").read_text(encoding="utf-8")
    assert txt.strip() == "1|60450|Lavadora Portátil Plegable TurboWash|1|1099.0"
    assert "Persona" not in txt and "5500000000" not in txt and "Falsa" not in txt
    import json
    cat = json.loads((tmp_path / "productos_catalogo_live_mx.json").read_text(encoding="utf-8"))
    assert cat["productos"]["60450"]["costo"] == 389.0 and cat["productos"]["60450"]["stock"] == 18.0


def test_negocio_muestra_real():
    from dropi_max import negocio as N
    from dropi_max.data import load_dataset
    d = load_dataset("mx")
    c = N.cobro(d)
    assert 0 < c["en_camino"]["esperado"] < c["en_camino"]["monto"]
    p = N.productos(d)
    lav = next(r for r in p["productos"] if r["id"] == "60450")
    assert lav["cerrados"] == 41 and lav["ganancia_neta"] is not None
    q = N.paqueteria(d)
    assert all(x["opciones"] for x in q["destinos"])


def test_stock_dias_de_venta_y_alterno(tmp_path, monkeypatch):
    """Stock con variaciones, historial de costo que sobrevive al producto y aviso de proveedor alterno."""
    import asyncio, json
    from datetime import datetime
    from dropi_max import data as D, mcp_live, proveedores as P
    from dropi_max.data import Dataset, Order
    monkeypatch.setattr(D, "DATA_DIR", tmp_path)
    (tmp_path / "proveedores_alternos.json").write_text(json.dumps({"alternos": {"17774": [{"id": "60450", "buscar": "Lavadora"}]}}))
    ORDER = ('order_id: "{oid}"\nstatus: EN TRANSITO\ncustomer:\n  name: Persona Inventada\n  phone: "5500000000"\n'
             'items[1]{{product_id,product_name,qty,unit_price,subtotal}}:\n  17774,Lavadora Portatil con Centrifugado,1,1099,1099\n')
    PRODS = ('items[2]:\n  - id: 17774\n    name: Lavadora Portatil con Centrifugado\n    sale_price: 329\n    stock: 0\n'
             '    supplier_id: 10602\n    variations[2]:\n      - id: 1\n        stock: 0\n      - id: 2\n        stock: 1\n'
             '  - id: 60450\n    name: Lavadora TurboWash\n    sale_price: 389\n    stock: 18\n    supplier_id: 103184\ncount: 2\n')
    calls = []

    class Fake:
        async def call(self, tool, args):
            assert tool in mcp_live.READ_ONLY_TOOLS
            calls.append(tool)
            return ORDER.format(oid=args.get("id")) if tool == "get_order" else PRODS

    now = datetime.now()
    orders = [Order(str(i), "EN TRANSITO", "MONTERREY", "AMPM", 1099, now) for i in range(7)]
    asyncio.run(mcp_live.enrich(Fake(), orders, "mx"))
    ds = Dataset(orders, "mcp", "prueba", now, cuenta="mx")
    s = P.stock(ds)
    lav = next(r for r in s["productos"] if r["id"] == "17774")
    assert lav["stock"] == 1 and lav["vendidas"] == 7 and lav["dias_venta"] == 2.0 and lav["nivel"] == "critico"
    assert lav["alternos"][0]["stock"] == 18 and lav["alternos"][0]["diferencia_costo"] == 60
    assert "60450" in s["avisos"][0]["texto"]
    # el producto desaparece del catálogo: el costo guardado se sigue usando
    cat = json.loads((tmp_path / "productos_catalogo_live_mx.json").read_text())
    cat["productos"]["17774"]["costo"] = None
    (tmp_path / "productos_catalogo_live_mx.json").write_text(json.dumps(cat))
    assert P.costo_de(ds, "17774", cat["productos"])[0] == 329
    # misma fecha: no vuelve a consultar list_products
    n = calls.count("list_products")
    asyncio.run(mcp_live.enrich(Fake(), orders, "mx"))
    assert calls.count("list_products") == n
    assert "create_order" not in calls
    txt = (tmp_path / "productos_pedidos_live_mx.txt").read_text() + (tmp_path / "stock_historial_live_mx.json").read_text()
    assert "Persona" not in txt and "5500000000" not in txt


def test_direccion_solo_mcp():
    from dropi_max.data import load_dataset
    from dropi_max.direccion_mcp import verify_mcp
    d = load_dataset("mx")
    assert verify_mcp(d, "64000", "", "Monterrey")["level"] == "ok"
    assert verify_mcp(d, "64000", "", "Guadalajara")["level"] == "error"
    assert verify_mcp(d, "99999", "", "Monterrey")["level"] == "error"


def test_estado_sale_del_mcp():
    from dropi_max.data import load_dataset
    d = load_dataset("mx")
    assert all(o.state for o in d.orders)


def test_horarios_y_clientes():
    from dropi_max.data import load_dataset
    from dropi_max import patrones as P
    d = load_dataset("mx")
    h = P.horarios(d)
    assert sum(r["cerrados"] for r in h["franjas"]) == h["cerrados"] == sum(r["cerrados"] for r in h["dias"])
    assert sum(map(sum, h["mapa"])) == len(d.orders)
    c = P.clientes(d)
    assert c["repiten"] == 10 and c["tipos"]["Pidió de nuevo tras cancelar"] == 9
    texto = str(c)
    assert not any(ch.isdigit() and len(ch) == 10 for ch in texto.split())  # sin teléfonos


def test_catalogo_y_resumen_diario():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from dropi_max.data import load_dataset
    from dropi_max import catalogo as C, resumen_diario as RD
    d = load_dataset("mx")
    b = C.buscar(d, "Vehículos")
    assert b["productos"] and all("Vehículos" in r["categorias"] and r["stock"] >= 1 for r in b["productos"])
    r = next(x for x in C.buscar(d, texto="TurboWash")["productos"])
    t = r["tasa_usada"] / 100  # a precio mínimo la ganancia esperada es ~0
    assert abs(t * (r["precio_minimo"] - r["costo"] - b["envio"]) - (1 - t) * b["retorno"]) < 2
    txt = RD.texto(d)
    assert "Confirmar hoy" in txt and "Cobro esperado" in txt
    tz = ZoneInfo("America/Mexico_City")
    assert RD.segundos_hasta_envio(datetime(2026, 12, 5, 7, 0, tzinfo=tz)) == 3600
    assert RD.segundos_hasta_envio(datetime(2026, 12, 5, 9, 0, tzinfo=tz)) == 23 * 3600


def test_reconexion_sola(monkeypatch):
    """Si la sesión del MCP vence, reintenta solo y mientras tanto sigue con la última lectura buena."""
    import asyncio
    from datetime import datetime
    from dropi_max import data as D, mcp_live
    from dropi_max.cuentas import cuenta
    monkeypatch.setenv("DROPI_MAX_REINTENTOS", "3")
    real_sleep = asyncio.sleep
    monkeypatch.setattr(mcp_live.asyncio, "sleep", lambda s: real_sleep(0))
    n = {"i": 0}

    async def flaky(self, tool, args):
        n["i"] += 1
        if n["i"] < 3:
            raise mcp_live.ConexionMCPError("sesión MCP no válida")
        return "ok"
    monkeypatch.setattr(mcp_live.DropiMCP, "_call_once", flaky)
    assert asyncio.run(mcp_live.DropiMCP("http://x", "t").call("list_categories", {})) == "ok" and n["i"] == 3
    # cae la conexión: se devuelve la última lectura buena, marcada como reconectando
    monkeypatch.setenv("DROPI_MAX_SOURCE", "mcp")
    c = cuenta("mx")
    monkeypatch.setattr(type(c), "conectada", property(lambda self: True), raising=False)
    buena = D.Dataset([D.Order("1", "ENTREGADO", "MONTERREY", "AMPM", 100, datetime(2026, 12, 5))], "mcp", "En vivo", datetime(2026, 12, 5, 9))
    D.ULTIMA_BUENA["mx"] = buena
    monkeypatch.setattr(mcp_live, "load_live", lambda c: (_ for _ in ()).throw(mcp_live.ConexionMCPError("caído")))
    d = D.load_dataset("mx")
    assert len(d.orders) == 1 and "reconectando" in d.label and D.ESTADO_CONEXION["mx"]["ok"] is False
    D.ULTIMA_BUENA.clear(); D.ESTADO_CONEXION.clear()
