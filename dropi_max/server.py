"""Servidor web de DROPI MAX (panel tipo bandeja + chat). Ejecuta: python -m dropi_max.server"""
from __future__ import annotations

import os
import time
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import analytics as A
from .address import sepomex_source, verify
from .assistant import ask
from .data import load_dataset

WEB = Path(__file__).resolve().parent.parent / "web"
app = FastAPI(title="DROPI MAX", version="0.1")

_cache = {"ds": None, "t": 0.0}
REFRESH_SECONDS = int(os.environ.get("DROPI_MAX_REFRESH_MIN", "15")) * 60


def ds():
    if _cache["ds"] is None or time.time() - _cache["t"] > REFRESH_SECONDS:
        _cache["ds"], _cache["t"] = load_dataset(), time.time()
    return _cache["ds"]


@app.get("/api/resumen")
def api_summary():
    return A.summary(ds()) | {"refresh_min": REFRESH_SECONDS // 60, "duplicates": len(A.duplicates(ds()))}


@app.get("/api/semaforo")
def api_semaforo():
    return A.semaforo(ds())


@app.get("/api/radar")
def api_radar():
    return A.radar(ds())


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
def api_address(cp: str = "", colonia: str = "", municipio: str = "", pais: str = "MX", mapas: bool = True):
    return verify(cp, colonia, municipio, pais, mapas) | {"fuente": sepomex_source()}


class Ask(BaseModel):
    pregunta: str
    historial: list = []


@app.post("/api/preguntar")
def api_ask(body: Ask):
    return ask(ds(), body.pregunta, body.historial)


@app.post("/api/recargar")
def api_reload():
    _cache["ds"] = None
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
