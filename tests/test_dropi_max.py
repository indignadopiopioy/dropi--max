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
