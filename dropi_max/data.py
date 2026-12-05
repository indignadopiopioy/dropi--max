"""Fuentes de datos de DROPI MAX.

- "mcp": MCP de Dropi en vivo (DROPI_MCP_URL + DROPI_MCP_TOKEN). Lee pedidos con list_orders.
- "snapshot": pedidos reales exportados del MCP de Dropi con Claude, sin datos personales
  (data/snapshot_raw.txt). Es lo que usa la demo por defecto.
- "demo": datos sintéticos, rotulados como DEMO SIMULADA.

Ninguna fuente guarda nombres, teléfonos, direcciones ni guías. Del MCP solo se
conserva el teléfono como clave anónima (hash) para detectar duplicados.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@dataclass
class Order:
    order_id: str
    status: str
    city: str
    carrier: str
    total: float
    created_at: datetime
    buyer: str = ""          # clave anónima, nunca el teléfono
    fingerprint: dict | None = None
    fingerprint_checked: bool = False

    def public(self) -> dict:
        d = asdict(self)
        d["created_at"] = self.created_at.isoformat(timespec="minutes")
        return d


@dataclass
class Dataset:
    orders: list[Order]
    source: str               # mcp | snapshot | demo
    label: str                # texto visible en la app
    as_of: datetime           # "ahora" para calcular días parados
    notes: str = ""


def anon_key(phone: str) -> str:
    salt = os.environ.get("DROPI_MAX_SALT", "dropi-max")
    return "B" + hashlib.sha256((salt + phone).encode()).hexdigest()[:8]


def load_snapshot() -> Dataset:
    raw = (DATA_DIR / "snapshot_raw.txt").read_text(encoding="utf-8")
    fps = json.loads((DATA_DIR / "fingerprints.json").read_text(encoding="utf-8"))
    orders = []
    for line in raw.splitlines():
        if not line or line.startswith("#"):
            continue
        oid, status, city, carrier, total, created, buyer = line.split("|")
        o = Order(oid, status, city, carrier, float(total), datetime.fromisoformat(created), buyer)
        if oid in fps:
            o.fingerprint, o.fingerprint_checked = fps[oid], True
        orders.append(o)
    return Dataset(
        orders=orders,
        source="snapshot",
        label="DATOS REALES (MCP Dropi, exportados 2026-12-05, sin datos personales)",
        as_of=datetime(2026, 12, 5, 3, 30),
        notes="Muestra de 199 pedidos reales de una cuenta de México: 21–31 oct y 29 nov–4 dic 2026.",
    )


def load_demo(seed: int = 7) -> Dataset:
    rnd = random.Random(seed)
    cities = ["MONTERREY", "GUADALAJARA", "TIJUANA", "PUEBLA", "QUERÉTARO", "MORELIA", "SALTILLO",
              "CHIHUAHUA", "IZTAPALAPA", "TOLUCA", "HERMOSILLO", "MÉRIDA", "LEÓN", "TORREÓN"]
    carriers = ["QUALITY-POST", "AFIMEX", "AMPM", "COORDI", "VELOCES"]
    now = datetime(2026, 12, 5, 9, 0)
    statuses = (["ENTREGADO"] * 40 + ["DEVOLUCION"] * 18 + ["CANCELADO"] * 10 + ["PENDIENTE"] * 8 +
                ["GUIA_GENERADA"] * 6 + ["EN TRANSITO"] * 8 + ["NOVEDAD"] * 5 + ["EN TERMINAL DESTINO"] * 5)
    orders = []
    for i in range(180):
        st = rnd.choice(statuses)
        age = rnd.randint(0, 3) if st == "PENDIENTE" else rnd.randint(1, 40)
        o = Order(str(9000000 + i), st, rnd.choice(cities), rnd.choice(carriers),
                  rnd.choice([899, 1099, 1299, 1899]), now - timedelta(days=age, hours=rnd.randint(0, 20)),
                  rnd.choice(["", "", "", "", "BDEMO" + str(rnd.randint(1, 6))]))
        if st == "PENDIENTE":
            o.fingerprint_checked = True
            o.fingerprint = rnd.choice([None, {"buyer_type": "Esporádico", "risk_label": "Segura", "delivery_probability": 100, "return_probability": 0},
                                        {"buyer_type": "Esporádico", "risk_label": "Probable", "delivery_probability": 0, "return_probability": 100}])
        orders.append(o)
    return Dataset(orders, "demo", "DEMO SIMULADA (datos sintéticos)", now, "Datos inventados para enseñar la app sin conexión.")


def load_dataset() -> Dataset:
    mode = os.environ.get("DROPI_MAX_SOURCE", "snapshot").lower()
    if mode == "mcp":
        from .mcp_live import load_live  # import tardío: solo si hay MCP configurado
        try:
            return load_live()
        except Exception as exc:  # noqa: BLE001 - se informa en la app
            ds = load_demo()
            ds.notes = f"No se pudo leer el MCP de Dropi ({exc}). Se muestra DEMO SIMULADA."
            return ds
    if mode == "demo":
        return load_demo()
    return load_snapshot()
