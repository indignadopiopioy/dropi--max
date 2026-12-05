"""Verificación de direcciones.

Capas:
1. Catálogo postal oficial del país cargado en local:
   - México: SEPOMEX (Correos de México). Descarga pública del catálogo de códigos
     postales en TXT (separado por "|"); guárdalo como data/sepomex.txt.
   - Ecuador u otro país: data/agencias_<pais>.csv con columnas
     ciudad,provincia,agencia,direccion,lat,lon (agencias u oficinas de la paquetería).
2. Cobertura Dropi: data/cobertura_dropi.csv (municipio,estado,transportadora) si Dropi
   entrega el listado, o quote_shipping en modo MCP en vivo.
3. Geolocalización con Google Maps (GOOGLE_MAPS_API_KEY) u OpenStreetMap (Nominatim).
   Solo se envía código postal + colonia + municipio + país. Nunca nombre, calle,
   número ni teléfono del comprador.
"""
from __future__ import annotations

import csv
import math
import os
from collections import defaultdict
from functools import lru_cache

import httpx

from .data import DATA_DIR
from .geo import norm


@lru_cache
def sepomex() -> dict[str, list[dict]]:
    path = DATA_DIR / "sepomex.txt"
    if not path.exists():
        path = DATA_DIR / "sepomex_muestra.txt"
    by_cp = defaultdict(list)
    with open(path, encoding="latin-1" if path.name == "sepomex.txt" else "utf-8") as fh:
        for line in fh:
            parts = line.rstrip("\n").split("|")
            if len(parts) < 5 or not parts[0].isdigit():
                continue
            by_cp[parts[0]].append({"colonia": parts[1], "tipo": parts[2], "municipio": parts[3], "estado": parts[4]})
    return by_cp


def sepomex_source() -> str:
    return "SEPOMEX completo" if (DATA_DIR / "sepomex.txt").exists() else "SEPOMEX (muestra incluida; carga data/sepomex.txt para el catálogo completo)"


@lru_cache
def coverage() -> dict[str, set[str]]:
    path = DATA_DIR / "cobertura_dropi.csv"
    cov = defaultdict(set)
    if path.exists():
        for row in csv.DictReader(open(path, encoding="utf-8")):
            cov[norm(row["municipio"])].add(row["transportadora"])
    return cov


def agencies(country: str) -> list[dict]:
    path = DATA_DIR / f"agencias_{country.lower()}.csv"
    if not path.exists():
        return []
    return list(csv.DictReader(open(path, encoding="utf-8")))


def _dist(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def geocode(cp: str, colonia: str, municipio: str, country: str = "México") -> dict | None:
    """Ubica la zona (no la casa). Google si hay llave; si no, OpenStreetMap."""
    query = ", ".join(x for x in (colonia, cp, municipio, country) if x)
    key = os.environ.get("GOOGLE_MAPS_API_KEY")
    try:
        if key:
            r = httpx.get("https://maps.googleapis.com/maps/api/geocode/json",
                          params={"address": query, "key": key, "language": "es"}, timeout=8)
            res = r.json().get("results") or []
            if res:
                loc = res[0]["geometry"]["location"]
                return {"lat": loc["lat"], "lon": loc["lng"], "label": res[0]["formatted_address"], "provider": "Google Maps"}
            return None
        r = httpx.get("https://nominatim.openstreetmap.org/search",
                      params={"q": query, "format": "json", "limit": 1},
                      headers={"User-Agent": "dropi-max/0.1 (hackathon demo)"}, timeout=8)
        res = r.json()
        if res:
            return {"lat": float(res[0]["lat"]), "lon": float(res[0]["lon"]), "label": res[0]["display_name"], "provider": "OpenStreetMap"}
    except Exception:  # noqa: BLE001 - sin red, la verificación sigue sin mapa
        return None
    return None


def verify(cp: str = "", colonia: str = "", municipio: str = "", country: str = "MX", use_maps: bool = True) -> dict:
    cp, checks, level = (cp or "").strip(), [], "ok"
    suggestion = None

    def warn(new):
        nonlocal level
        order = ["ok", "revisar", "error"]
        if order.index(new) > order.index(level):
            level = new

    if country.upper() == "MX":
        rows = sepomex().get(cp)
        if not cp or len(cp) != 5 or not cp.isdigit():
            checks.append("El código postal debe tener 5 dígitos.")
            warn("error")
        elif not rows and not (DATA_DIR / "sepomex.txt").exists():
            checks.append(f"Colonia sin revisar: el CP {cp} no está en la muestra de SEPOMEX incluida "
                          "(carga el catálogo completo de Correos de México como data/sepomex.txt).")
        elif not rows:
            checks.append(f"El CP {cp} no aparece en {sepomex_source()}.")
            warn("error")
        else:
            munis = sorted({r["municipio"] for r in rows})
            if municipio and norm(municipio) not in {norm(m) for m in munis}:
                checks.append(f"El CP {cp} es de {', '.join(munis)} ({rows[0]['estado']}), no de {municipio}.")
                warn("error")
            else:
                checks.append(f"CP {cp} válido: {', '.join(munis)}, {rows[0]['estado']}.")
            cols = [r["colonia"] for r in rows]
            if colonia:
                nc = norm(colonia)
                if any(nc == norm(c) or (len(nc) >= 4 and (nc in norm(c).split() or nc in norm(c))) for c in cols):
                    checks.append(f"La colonia {colonia} corresponde al CP {cp}.")
                else:
                    checks.append(f"La colonia {colonia} no está en el CP {cp}.")
                    suggestion = f"Colonias de ese CP: {', '.join(cols[:8])}{'…' if len(cols) > 8 else ''}"
                    warn("revisar")
            else:
                suggestion = f"Colonias de ese CP: {', '.join(cols[:8])}{'…' if len(cols) > 8 else ''}"
            municipio = municipio or rows[0]["municipio"]
    cov = coverage()
    if cov:
        carriers = cov.get(norm(municipio))
        if carriers:
            checks.append(f"Cobertura Dropi en {municipio}: {', '.join(sorted(carriers))}.")
        else:
            checks.append(f"{municipio} no aparece en el listado de cobertura de Dropi: posible fuera de cobertura.")
            warn("error")
    else:
        checks.append("Cobertura: sin listado local de Dropi; en modo MCP en vivo se confirma con quote_shipping.")
    geo = geocode(cp, colonia, municipio, "Ecuador" if country.upper() == "EC" else "México") if use_maps else None
    nearest = None
    ags = agencies("ec" if country.upper() == "EC" else "mx")
    if ags:
        if geo:
            nearest = min(ags, key=lambda a: _dist((geo["lat"], geo["lon"]), (float(a["lat"]), float(a["lon"]))))
            nearest = {**nearest, "km": round(_dist((geo["lat"], geo["lon"]), (float(nearest["lat"]), float(nearest["lon"]))), 1)}
        else:
            same = [a for a in ags if norm(a["ciudad"]) == norm(municipio)]
            nearest = same[0] if same else None
        if nearest:
            checks.append(f"Agencia más cercana: {nearest['agencia']} ({nearest['ciudad']}){' a ' + str(nearest['km']) + ' km' if 'km' in nearest else ''}.")
    return {"level": level, "checks": checks, "suggestion": suggestion, "geo": geo, "nearest_agency": nearest,
            "privacy": "Solo se usó CP, colonia y municipio. No se envió nombre, calle ni teléfono."}
