"""Municipio -> estado (México) y centroides aproximados de cada estado.

list_orders del MCP de Dropi trae la ciudad (municipio) pero no el estado.
Este mapeo es APROXIMADO: hay municipios con el mismo nombre en varios estados
(Juárez, Guadalupe, La Paz, Allende...). En modo MCP en vivo se puede afinar con
el filtro department_id de list_orders.
"""
import unicodedata


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return " ".join(text.upper().replace(".", " ").split())


_RAW = {
    "Aguascalientes": "AGUASCALIENTES|PABELLON DE ARTEAGA|SAN FRANCISCO DE LOS ROMO",
    "Baja California": "TIJUANA|MEXICALI|ENSENADA|TECATE",
    "Baja California Sur": "LA PAZ",
    "Chiapas": "TUXTLA GUTIERREZ|COMITAN DE DOMINGUEZ|TAPACHULA",
    "Chihuahua": "CHIHUAHUA|JUAREZ|CAMARGO|DELICIAS|CUAUHTEMOC CHIH",
    "Ciudad de México": "XOCHIMILCO|COYOACAN|LA MAGDALENA CONTRERAS|GUSTAVO A MADERO|IZTAPALAPA|TLALPAN|CUAUHTEMOC",
    "Coahuila": "RAMOS ARIZPE|SALTILLO|TORREON|MONCLOVA|PIEDRAS NEGRAS|NAVA|FRONTERA|ALLENDE COAH",
    "Durango": "SANTIAGO PAPASQUIARO|DURANGO|LERDO|POANAS",
    "Guanajuato": "SALAMANCA|CELAYA|SAN JOSE ITURBIDE|APASEO EL GRANDE",
    "Guerrero": "TAXCO DE ALARCON|ACAPULCO DE JUAREZ|EDUARDO NERI",
    "Hidalgo": "PACHUCA DE SOTO|TULANCINGO DE BRAVO|TLANALAPA",
    "Jalisco": "GUADALAJARA|PUERTO VALLARTA|ZAPOPAN|TLAJOMULCO DE ZUNIGA|SAN JUAN DE LOS LAGOS|IXTLAHUACAN DE LOS MEMBRILLOS|OJUELOS DE JALISCO|LAGOS DE MORENO",
    "México": "TULTITLAN|OTZOLOTEPEC|TLALMANALCO|JOCOTITLAN|XALATLACO|TOLUCA|COACALCO DE BERRIOZABAL|TULTEPEC|HUEHUETOCA|NICOLAS ROMERO|CHICOLOAPAN|METEPEC|OCOYOACAC|ATIZAPAN DE ZARAGOZA|ZUMPANGO|VALLE DE CHALCO SOLIDARIDAD|MELCHOR OCAMPO|CHICONCUAC",
    "Michoacán": "MORELIA|ZITACUARO|URUAPAN|APATZINGAN|LOS REYES",
    "Morelos": "JIUTEPEC|CUERNAVACA|JONACATEPEC DE LEANDRO VALLE|TEMIXCO",
    "Nayarit": "SANTIAGO IXCUINTLA|TEPIC",
    "Nuevo León": "CADEREYTA JIMENEZ|ALLENDE|SALINAS VICTORIA|GUADALUPE|MONTERREY|GARCIA|SAN NICOLAS DE LOS GARZA|SANTA CATARINA|GENERAL ESCOBEDO|EL CARMEN",
    "Puebla": "PUEBLA",
    "Querétaro": "QUERETARO|SAN JUAN DEL RIO",
    "Quintana Roo": "BENITO JUAREZ|PLAYA DEL CARMEN",
    "San Luis Potosí": "SAN LUIS POTOSI|CERRITOS",
    "Sinaloa": "AHOME|NAVOLATO|GUASAVE|CULIACAN",
    "Sonora": "NAVOJOA|CANANEA|MAGDALENA|GUAYMAS|HERMOSILLO|CAJEME|EMPALME|SAN LUIS RIO COLORADO",
    "Tabasco": "CARDENAS",
    "Tamaulipas": "CIUDAD MADERO|MATAMOROS|VICTORIA",
    "Tlaxcala": "CHIAUTEMPAN",
    "Veracruz": "VERACRUZ|PUEBLO VIEJO",
    "Zacatecas": "VILLA HIDALGO|FRESNILLO",
    "Colima": "MANZANILLO",
}

CITY_TO_STATE = {}
for _state, _cities in _RAW.items():
    for _c in _cities.split("|"):
        CITY_TO_STATE.setdefault(_c, _state)

# Centroides aproximados (lat, lon) para dibujar el mapa.
STATE_CENTROIDS = {
    "Aguascalientes": (21.88, -102.29), "Baja California": (30.84, -115.28),
    "Baja California Sur": (25.0, -111.6), "Campeche": (19.0, -90.5),
    "Chiapas": (16.75, -93.12), "Chihuahua": (28.63, -106.07),
    "Ciudad de México": (19.43, -99.13), "Coahuila": (27.06, -101.7),
    "Colima": (19.12, -103.9), "Durango": (24.56, -104.66),
    "Guanajuato": (21.02, -101.26), "Guerrero": (17.44, -99.55),
    "Hidalgo": (20.09, -98.76), "Jalisco": (20.66, -103.35),
    "México": (19.35, -99.63), "Michoacán": (19.57, -101.71),
    "Morelos": (18.68, -99.1), "Nayarit": (21.75, -104.85),
    "Nuevo León": (25.59, -99.99), "Oaxaca": (17.07, -96.72),
    "Puebla": (19.04, -98.2), "Querétaro": (20.59, -100.39),
    "Quintana Roo": (19.18, -88.48), "San Luis Potosí": (22.15, -100.98),
    "Sinaloa": (25.17, -107.48), "Sonora": (29.3, -110.33),
    "Tabasco": (17.84, -92.62), "Tamaulipas": (24.27, -98.84),
    "Tlaxcala": (19.32, -98.24), "Veracruz": (19.17, -96.13),
    "Yucatán": (20.71, -89.09), "Zacatecas": (22.77, -102.58),
}


def state_of(city: str) -> str:
    return CITY_TO_STATE.get(norm(city), "Sin estado")


def canonical_state(mcp_name: str) -> str:
    """Nombre del estado tal como lo da list_departments del MCP -> nombre corto usado en la app y el mapa."""
    n = norm(mcp_name)
    for key in STATE_CENTROIDS:
        if norm(key) == n:
            return key
    for key in STATE_CENTROIDS:  # "COAHUILA DE ZARAGOZA" -> "Coahuila", "VERACRUZ DE IGNACIO..." -> "Veracruz"
        if n.startswith(norm(key) + " "):
            return key
    return mcp_name.title()


def order_state(o) -> str:
    """Estado del pedido: el department del MCP si se conoce; si no, se deduce del municipio."""
    return getattr(o, "state", "") or state_of(o.city)
