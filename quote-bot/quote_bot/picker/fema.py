"""FEMA NFHL flood-zone lookup and the AE / X bucket rules from brief section 4."""
from __future__ import annotations

import requests

from quote_bot.models import Classification, Zone

NFHL_URL = "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query"
BUFFER_METERS = 30
MINIMAL_SUBTYPE = "AREA OF MINIMAL FLOOD HAZARD"
COASTAL_SUBTYPE = "COASTAL FLOODPLAIN"
_BFE_SENTINEL = -9999


def parse_zones(data: dict) -> list[Zone]:
    zones: list[Zone] = []
    for feature in data.get("features") or []:
        attrs = feature.get("attributes") or {}
        bfe = attrs.get("STATIC_BFE")
        if bfe is None or float(bfe) <= _BFE_SENTINEL:
            bfe_value = None
        else:
            bfe_value = float(bfe)
        zones.append(
            Zone(
                fld_zone=str(attrs.get("FLD_ZONE") or "").strip(),
                subtype=str(attrs.get("ZONE_SUBTY") or "").strip(),
                bfe=bfe_value,
            )
        )
    return zones


def query_zones(
    x: float,
    y: float,
    *,
    distance_m: float | None = None,
    session: requests.Session | None = None,
    timeout: float = 30,
) -> list[Zone]:
    session = session or requests.Session()
    params: dict = {
        "geometry": f"{x},{y}",
        "geometryType": "esriGeometryPoint",
        "inSR": 4326,
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "FLD_ZONE,ZONE_SUBTY,STATIC_BFE",
        "returnGeometry": "false",
        "f": "json",
    }
    if distance_m:
        params["distance"] = distance_m
        params["units"] = "esriSRUnit_Meter"
    resp = session.get(NFHL_URL, params=params, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"NFHL error: {data['error']}")
    return parse_zones(data)


def _is_hazard(zone: Zone) -> bool:
    return zone.fld_zone[:1] in {"A", "V"}


def classify(point_zones: list[Zone], buffer_zones: list[Zone]) -> Classification:
    """Decide the bucket for one point. `buffer_zones` is the ~30 m query (only used for X)."""
    if not point_zones:
        return Classification(None, None, None, None, "no FEMA zone at point")
    if len(point_zones) > 1:
        names = ", ".join(z.fld_zone for z in point_zones)
        return Classification(None, None, None, None, f"more than one zone at point: {names}")
    zone = point_zones[0]
    if zone.fld_zone.startswith("V"):
        return Classification(None, zone.fld_zone, zone.subtype, zone.bfe, f"V zone ({zone.fld_zone}) not used")
    if zone.fld_zone.startswith("A"):
        return Classification("AE", zone.fld_zone, zone.subtype, zone.bfe, "ok")
    if zone.fld_zone == "X":
        if zone.subtype.upper() != MINIMAL_SUBTYPE:
            return Classification(None, "X", zone.subtype, zone.bfe, f"X but not minimal hazard: {zone.subtype}")
        nearby = sorted({z.fld_zone for z in buffer_zones if _is_hazard(z)})
        if nearby:
            return Classification(
                None, "X", zone.subtype, zone.bfe,
                f"X at point but {', '.join(nearby)} within {BUFFER_METERS} m (zone line)",
            )
        return Classification("X", "X", zone.subtype, zone.bfe, "ok")
    return Classification(None, zone.fld_zone, zone.subtype, zone.bfe, f"zone {zone.fld_zone} not used")


def ae_sort_key(c: Classification) -> tuple:
    """Inland (non-coastal) first, then lower BFE; unknown BFE after known."""
    coastal = 1 if (c.subtype or "").upper() == COASTAL_SUBTYPE else 0
    return (coastal, 0 if c.bfe is not None else 1, c.bfe or 0.0)
