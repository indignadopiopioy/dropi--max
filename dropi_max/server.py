"""Servidor web de DROPI MAX (panel tipo bandeja + chat). Ejecuta: python -m dropi_max.server"""
from __future__ import annotations

import os
from contextvars import ContextVar
import time
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import analytics as A
from . import reclamos as R
from . import negocio as N
from .address import sepomex_source, verify
from .assistant import ask
from .cuentas import cuenta, cuentas
from .data import load_dataset

WEB = Path(__file__).resolve().parent.parent / "web"
app = FastAPI(title="DROPI MAX", version="0.1")

_cache: dict[str, tuple] = {}
REFRESH_SECONDS = int(os.environ.get("DROPI_MAX_REFRESH_MIN", "15")) * 60


_current: ContextVar[str | None] = ContextVar("cuenta", default=None)


def ds():
    cid = cuenta(_current.get()).id
    hit = _cache.get(cid)
    from .data import ESTADO_CONEXION
    caido = ESTADO_CONEXION.get(cid, {}).get("ok") is False
    if hit is None or time.time() - hit[1] > (60 if caido else REFRESH_SECONDS):  # sin conexión: reintenta cada minuto
        hit = _cache[cid] = (load_dataset(cid), time.time())
        R.update_log(hit[0])  # bitácora propia de cambios de estatus en cada lectura
    return hit[0]


@app.middleware("http")
async def pick_account(request, call_next):
    """Cada petición puede elegir cuenta con ?cuenta=mx|ec."""
    _current.set(request.query_params.get("cuenta") or None)
    return await call_next(request)


@app.get("/api/cuentas")
def api_cuentas():
    mode = os.environ.get("DROPI_MAX_SOURCE", "snapshot").lower()
    out = []
    for c in cuentas():
        live = mode == "mcp" and c.conectada
        out.append(c.public() | {"estado": "en vivo" if live else ("muestra real" if c.id == "mx" and mode != "demo" else
                                                                    "demo" if c.id == "mx" else "sin conectar")})
    return out


@app.get("/api/resumen")
def api_summary():
    return A.summary(ds()) | {"refresh_min": REFRESH_SECONDS // 60, "duplicates": len(A.duplicates(ds()))}


@app.get("/api/semaforo")
def api_semaforo():
    return A.semaforo(ds())


@app.get("/api/radar")
def api_radar():
    return A.radar(ds())


@app.get("/api/cobro")
def api_cobro():
    return N.cobro(ds())


@app.get("/api/productos")
def api_productos():
    return N.productos(ds())


@app.get("/api/stock")
def api_stock():
    from . import proveedores as P
    return P.stock(ds())


@app.get("/api/stock/alternos")
def api_alternos():
    from . import proveedores as P
    return P.alternos(ds())


@app.put("/api/stock/alternos")
def api_alternos_save(body: dict):
    """Guarda en DROPI MAX qué productos de otros proveedores venden lo mismo. No cambia nada en Dropi."""
    from . import proveedores as P
    return P.guardar_alternos(ds(), body)


@app.get("/api/horarios")
def api_horarios():
    from . import patrones as P
    return P.horarios(ds())


@app.get("/api/clientes")
def api_clientes():
    from . import patrones as P
    return P.clientes(ds())


@app.get("/api/catalogo")
def api_catalogo(categoria: str = "", texto: str = "", min_precio: float | None = None, max_precio: float | None = None):
    from . import catalogo as C
    return C.buscar(ds(), categoria, texto, min_precio, max_precio)


@app.get("/api/resumen_diario")
def api_resumen_diario():
    from . import resumen_diario as RD
    return {"texto": RD.texto(ds()), "hora": RD.hora_envio(), "zona": str(RD.zona())}


@app.get("/api/paqueterias")
def api_paqueterias():
    return N.paqueteria(ds())


@app.get("/api/reclamables")
def api_reclamables():
    return R.reclamables(ds())


@app.get("/api/reclamables/config")
def api_reclamos_cfg():
    return R.load_config()


@app.put("/api/reclamables/config")
def api_reclamos_cfg_save(body: dict):
    """Guarda la configuración local de DROPI MAX. No cambia nada en Dropi."""
    return R.save_config(body)


@app.get("/api/reclamables.csv")
def api_reclamables_csv():
    import csv, io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["pedido", "estatus", "regla", "a_quien", "dias", "umbral", "dias_habiles", "base", "ciudad", "estado", "transportadora", "total_mxn", "creado"])
    for r in R.reclamables(ds())["rows"]:
        w.writerow([r["order_id"], r["status"], r["regla_label"], r["a_quien"], r["dias"], r["umbral"], "sí" if r["habiles"] else "no",
                    r["base"], r["city"], r["state"], r["carrier"], r["total"], r["created_at"]])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=reclamables_dropi_max.csv"})


@app.get("/api/mapa")
def api_mapa(minimo: int = 5):
    return A.zone_stats(ds(), minimo)


@app.get("/api/duplicados")
def api_dups():
    return A.duplicates(ds())


@app.get("/api/impacto")
def api_impact():
    return A.impact(ds())


@app.get("/api/direccion")
def api_address(cp: str = "", colonia: str = "", municipio: str = "", pais: str = "MX", mapas: bool = False):
    """MCP de Dropi primero (search_cities + quote_shipping) y, como apoyo, SEPOMEX / agencias / mapas.
    El apoyo se apaga con DROPI_MAX_FUENTES_EXTERNAS=0."""
    from .direccion_mcp import verify_completo
    return verify_completo(ds(), cp, colonia, municipio, pais if pais != "MX" else None, mapas)


class Ask(BaseModel):
    pregunta: str
    historial: list = []


@app.post("/api/preguntar")
def api_ask(body: Ask):
    return ask(ds(), body.pregunta, body.historial)


@app.post("/api/recargar")
def api_reload():
    _cache.pop(cuenta(_current.get()).id, None)
    return {"ok": True}


app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(WEB / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
def sw():
    return FileResponse(WEB / "sw.js", media_type="text/javascript")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")))
