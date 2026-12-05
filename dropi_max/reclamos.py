"""Pedidos reclamables, con reglas configurables por el vendedor.

Dos reglas:
1. "Proveedor no despachó": pedidos sin guía o con guía que no salieron a transporte
   después de N días (opcionalmente días hábiles, sin sábado ni domingo).
2. "Estancado en estatus": pedidos que llevan más de X días en un estatus antes de la devolución.

Límite del MCP de Dropi: no da la fecha del último cambio de estatus (updated_at de get_order
se actualiza solo y no sirve). Por eso DROPI MAX guarda su propia bitácora: cada vez que lee
los pedidos anota cuándo vio por primera vez cada estatus. Mientras no haya visto un cambio,
cuenta los días desde la creación del pedido y lo dice en pantalla.
La bitácora solo guarda número de pedido, estatus y fecha: nada del comprador.
"""
from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta
from pathlib import Path

from .data import DATA_DIR, Dataset
from .geo import order_state, norm, state_of
from .statuses import GROUPS, group_of

CONFIG_FILE = DATA_DIR / "reclamos_config.json"
LOG_FILE = DATA_DIR / "estado_log.json"

DEFAULT_CONFIG = {
    "sin_salir": {
        "activo": True,
        "dias": 2,
        "solo_habiles": True,
        # Revisa que "PENDIENTE" en tu cuenta signifique "confirmado, sin guía".
        "estados_sin_guia": ["PENDIENTE"],
        "estados_con_guia": ["GUIA_GENERADA", "GENERANDO_GUIA", "PREPARADO PARA TRANSPORTADORA"],
    },
    "estancado": {
        "activo": True,
        "solo_habiles": False,
        "dias_por_grupo": {"transito": 5, "ultima_milla": 3, "novedad": 3, "otro": 5},
    },
}

STUCK_GROUPS = {"transito", "ultima_milla", "novedad", "otro"}  # antes de devolución


def _merge(base: dict, new: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (new or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        elif k in out:
            out[k] = v
    return out


def _clean(cfg: dict) -> dict:
    s, e = cfg["sin_salir"], cfg["estancado"]
    s["dias"] = max(0, min(60, int(s["dias"])))
    s["activo"], s["solo_habiles"] = bool(s["activo"]), bool(s["solo_habiles"])
    for k in ("estados_sin_guia", "estados_con_guia"):
        s[k] = [str(x).strip()[:60] for x in s[k] if str(x).strip()][:30]
    e["activo"], e["solo_habiles"] = bool(e["activo"]), bool(e["solo_habiles"])
    e["dias_por_grupo"] = {g: max(0, min(90, int(v))) for g, v in e["dias_por_grupo"].items() if g in STUCK_GROUPS}
    return cfg


def load_config() -> dict:
    try:
        return _clean(_merge(DEFAULT_CONFIG, json.loads(CONFIG_FILE.read_text(encoding="utf-8"))))
    except (FileNotFoundError, ValueError, TypeError, KeyError):
        return copy.deepcopy(DEFAULT_CONFIG)


def save_config(new: dict) -> dict:
    cfg = _clean(_merge(load_config(), new))
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def business_days(start: datetime, end: datetime) -> float:
    """Días entre dos fechas sin contar sábados ni domingos."""
    if end <= start:
        return 0.0
    total, cur = 0.0, start
    while cur < end:
        nxt = min(datetime(cur.year, cur.month, cur.day) + timedelta(days=1), end)
        if cur.weekday() < 5:
            total += (nxt - cur).total_seconds() / 86400
        cur = nxt
    return round(total, 1)


def _days(start: datetime, end: datetime, habiles: bool) -> float:
    return business_days(start, end) if habiles else round(max((end - start).total_seconds(), 0) / 86400, 1)


def update_log(ds: Dataset) -> dict:
    """Anota cuándo DROPI MAX vio cada estatus por primera vez. Devuelve la bitácora."""
    log_file = LOG_FILE if ds.cuenta == "mx" else LOG_FILE.with_name(f"estado_log_{ds.cuenta}.json")
    try:
        log = json.loads(log_file.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        log = {}
    now = ds.as_of.isoformat(timespec="minutes")
    changed = False
    for o in ds.orders:
        prev = log.get(o.order_id)
        if prev is None:
            log[o.order_id] = {"status": o.status, "since": now, "seen_change": False}
            changed = True
        elif prev["status"] != o.status:
            log[o.order_id] = {"status": o.status, "since": now, "seen_change": True}
            changed = True
    if changed:
        try:
            log_file.write_text(json.dumps(log, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return log


def _match(status: str, names: list[str]) -> bool:
    s = norm(status).replace("_", " ")
    return any(s == norm(n).replace("_", " ") for n in names)


def reclamables(ds: Dataset, cfg: dict | None = None, log: dict | None = None) -> dict:
    cfg = cfg or load_config()
    log = log if log is not None else update_log(ds)
    rows = []
    for o in ds.orders:
        g = group_of(o.status)
        entry = log.get(o.order_id) or {}
        known = bool(entry.get("seen_change")) and entry.get("status") == o.status
        start = datetime.fromisoformat(entry["since"]) if known else o.created_at
        base = "en este estatus" if known else "desde la creación (aún sin historial de cambios)"
        rule = None
        s = cfg["sin_salir"]
        if s["activo"] and (_match(o.status, s["estados_sin_guia"]) or _match(o.status, s["estados_con_guia"])):
            has_guide = _match(o.status, s["estados_con_guia"])
            # Sin guía: el plazo corre desde la creación. Con guía: desde que se vio con guía, si se sabe.
            st = start if has_guide else o.created_at
            d = _days(st, ds.as_of, s["solo_habiles"])
            if d > s["dias"]:
                rule = {"regla": "sin_salir", "regla_label": "Proveedor no despachó" + (" (con guía)" if has_guide else " (sin guía)"),
                        "a_quien": "Proveedor / soporte Dropi", "dias": d, "umbral": s["dias"], "habiles": s["solo_habiles"],
                        "base": base if has_guide else "desde la creación",
                        "accion": "Reclama al proveedor por Dropi; si no responde, pide cancelar y cambiar de proveedor."}
        e = cfg["estancado"]
        if rule is None and e["activo"] and g in STUCK_GROUPS and g in e["dias_por_grupo"]:
            d = _days(start, ds.as_of, e["solo_habiles"])
            lim = e["dias_por_grupo"][g]
            if d > lim:
                rule = {"regla": "estancado", "regla_label": f"Estancado: {GROUPS[g]['label']}",
                        "a_quien": "Transportadora (por CAS de Dropi)", "dias": d, "umbral": lim, "habiles": e["solo_habiles"],
                        "base": base,
                        "accion": "Abre reclamo por CAS con número de pedido y estatus; si no hay movimiento en 5+ días, pide declararlo extraviado."}
        if rule:
            rows.append({"order_id": o.order_id, "status": o.status, "group_key": g, "group": GROUPS[g]["label"],
                         "city": o.city, "state": order_state(o), "carrier": o.carrier, "total": o.total,
                         "created_at": o.created_at.isoformat(timespec="minutes"), **rule,
                         "exceso": round(rule["dias"] - rule["umbral"], 1)})
    rows.sort(key=lambda r: (-r["exceso"], -r["total"]))
    return {"config": cfg, "total": len(rows), "monto": round(sum(r["total"] for r in rows), 2),
            "por_regla": {k: sum(1 for r in rows if r["regla"] == k) for k in ("sin_salir", "estancado")},
            "con_historial": sum(1 for r in rows if r["base"] == "en este estatus"),
            "rows": rows}
