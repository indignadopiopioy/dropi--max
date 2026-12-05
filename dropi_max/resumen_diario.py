"""Resumen del día para Telegram (por defecto a las 8 AM, hora de México).

Junta en un solo mensaje: qué confirmar, qué está fuera de plazo, qué reclamar, cuánto esperas cobrar,
avisos de stock y el consejo de horario. Todo sale de los módulos que ya leen el MCP de Dropi.
Variables: DROPI_MAX_RESUMEN_HORA (8), DROPI_MAX_TZ (America/Mexico_City). Solo lectura: no confirma ni cancela nada.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import analytics as A
from .data import Dataset


def hora_envio() -> int:
    try:
        return max(0, min(23, int(os.environ.get("DROPI_MAX_RESUMEN_HORA", "8"))))
    except ValueError:
        return 8


def zona() -> ZoneInfo:
    return ZoneInfo(os.environ.get("DROPI_MAX_TZ", "America/Mexico_City"))


def segundos_hasta_envio(ahora: datetime | None = None) -> float:
    ahora = ahora or datetime.now(zona())
    obj = ahora.replace(hour=hora_envio(), minute=0, second=0, microsecond=0)
    if obj <= ahora:
        obj += timedelta(days=1)
    return (obj - ahora).total_seconds()


def _m(n, moneda) -> str:
    return f"${n:,.0f} {moneda}"


def texto(ds: Dataset) -> str:
    from . import negocio as N, patrones as P, proveedores as S, reclamos as R
    s = A.summary(ds)
    sem = A.semaforo(ds)
    rojos = [r for r in sem if r["level"] == "rojo"]
    radar = A.radar(ds)
    recl = R.reclamables(ds)
    c = N.cobro(ds)
    av = S.stock(ds)["avisos"]
    h = P.horarios(ds)
    fecha = datetime.now(zona()).strftime("%d/%m")
    L = [f"☀️ Buenos días. Resumen DROPI MAX · {fecha}", f"Cuenta {ds.pais} · entrega {s['delivery_rate']} % ({s['delivered']}/{s['closed']} cerrados)", ""]
    L.append(f"1) Confirmar hoy: {len(sem)} pedidos" + (f" · 🔴 {len(rojos)} de alto riesgo" if rojos else ""))
    L += [f"   • {r['order_id']} · {r['city']} · {_m(r['total'], ds.moneda)} → {r['action']}" for r in (rojos or sem)[:3]]
    L.append(f"2) Fuera de plazo: {len(radar)} pedidos · {_m(sum(r['total'] for r in radar), ds.moneda)}")
    L += [f"   • {r['order_id']} · {r['group']} · {r['age_days']} días → {r['action']}" for r in radar[:3]]
    L.append(f"3) Para reclamar: {recl['total']} pedidos · {_m(recl['monto'], ds.moneda)} "
             f"({recl['por_regla']['sin_salir']} al proveedor, {recl['por_regla']['estancado']} a la paquetería)")
    e = c["en_camino"]
    L.append(f"4) Cobro esperado: {_m(e['esperado'], ds.moneda)} de {_m(e['monto'], ds.moneda)} en camino "
             f"(en riesgo {_m(e['monto'] - e['esperado'], ds.moneda)})")
    if av:
        L.append("5) Stock:")
        L += [f"   ⚠️ {a['texto']}" for a in av[:3]]
    else:
        L.append("5) Stock: sin avisos.")
    if h["consejos"]:
        L += ["", f"💡 {h['consejos'][0]}"]
    L += ["", "Solo lectura: DROPI MAX no confirma, cancela ni reclama por ti."]
    return "\n".join(L)
