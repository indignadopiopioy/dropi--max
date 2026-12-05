"""Varias cuentas de Dropi (una por país) en la misma app.

Claude solo deja conectar un MCP de Dropi a la vez, pero DROPI MAX puede leer varios.
Se configura con variables de entorno (nunca en el código):

    DROPI_CUENTAS=mx,ec
    DROPI_MCP_URL_MX=...      DROPI_MCP_TOKEN_MX=...
    DROPI_MCP_URL_EC=...      DROPI_MCP_TOKEN_EC=...

Si no hay DROPI_CUENTAS se usa una sola cuenta "mx" con DROPI_MCP_URL / DROPI_MCP_TOKEN.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

PAISES = {
    "mx": {"nombre": "México", "pais": "MX", "moneda": "MXN", "flete": None, "bandera": "🇲🇽"},
    "ec": {"nombre": "Ecuador", "pais": "EC", "moneda": "USD", "flete": None, "bandera": "🇪🇨"},
    "co": {"nombre": "Colombia", "pais": "CO", "moneda": "COP", "flete": None, "bandera": "🇨🇴"},
    "gt": {"nombre": "Guatemala", "pais": "GT", "moneda": "GTQ", "flete": None, "bandera": "🇬🇹"},
    "pe": {"nombre": "Perú", "pais": "PE", "moneda": "PEN", "flete": None, "bandera": "🇵🇪"},
    "cl": {"nombre": "Chile", "pais": "CL", "moneda": "CLP", "flete": None, "bandera": "🇨🇱"},
}


@dataclass
class Cuenta:
    id: str
    nombre: str
    pais: str
    moneda: str
    bandera: str
    flete_retorno: float | None   # supuesto del vendedor; None = sin dato
    mcp_url: str
    mcp_token: str

    @property
    def conectada(self) -> bool:
        return bool(self.mcp_url)

    def public(self) -> dict:  # sin URL ni token
        return {"id": self.id, "nombre": self.nombre, "pais": self.pais, "moneda": self.moneda,
                "bandera": self.bandera, "conectada": self.conectada}


def cuentas() -> list[Cuenta]:
    ids = [c.strip().lower() for c in os.environ.get("DROPI_CUENTAS", "").split(",") if c.strip()]
    legacy = not ids
    ids = ids or ["mx"]
    out = []
    for cid in ids:
        p = PAISES.get(cid, {"nombre": cid.upper(), "pais": cid.upper(), "moneda": "", "flete": None, "bandera": "🌎"})
        up = cid.upper()
        url = os.environ.get(f"DROPI_MCP_URL_{up}") or (os.environ.get("DROPI_MCP_URL", "") if legacy else "")
        tok = os.environ.get(f"DROPI_MCP_TOKEN_{up}") or (os.environ.get("DROPI_MCP_TOKEN", "") if legacy else "")
        flete = os.environ.get(f"DROPI_FLETE_RETORNO_{up}")
        out.append(Cuenta(cid, p["nombre"], p["pais"], p["moneda"], p["bandera"],
                          float(flete) if flete else p["flete"], url, tok))
    return out


def cuenta(cid: str | None = None) -> Cuenta:
    cs = cuentas()
    cid = (cid or os.environ.get("DROPI_MAX_CUENTA") or cs[0].id).lower()
    return next((c for c in cs if c.id == cid), cs[0])
