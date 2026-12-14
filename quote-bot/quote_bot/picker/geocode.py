"""ArcGIS World Geocoder lookup (non-stored use). Coordinates stay local; they never reach the sheet."""
from __future__ import annotations

import requests

from quote_bot.models import GeoPoint

GEOCODE_URL = "https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates"
MIN_SCORE = 95
REQUIRED_ADDR_TYPE = "PointAddress"


def parse_geocode_response(data: dict) -> GeoPoint | None:
    candidates = data.get("candidates") or []
    if not candidates:
        return None
    best = candidates[0]
    attrs = best.get("attributes") or {}
    score = float(best.get("score") or 0)
    addr_type = attrs.get("Addr_type") or ""
    if score < MIN_SCORE or addr_type != REQUIRED_ADDR_TYPE:
        return None
    location = best.get("location") or {}
    if "x" not in location or "y" not in location:
        return None
    return GeoPoint(
        x=float(location["x"]),
        y=float(location["y"]),
        county=(attrs.get("Subregion") or None),
        score=score,
        addr_type=addr_type,
    )


def geocode(
    address: str,
    city: str,
    zip_code: str,
    *,
    session: requests.Session | None = None,
    timeout: float = 20,
) -> GeoPoint | None:
    session = session or requests.Session()
    params = {
        "f": "json",
        "maxLocations": 1,
        "outFields": "Subregion,Addr_type",
        "SingleLine": f"{address.strip()}, {city.strip()}, FL {zip_code.strip()}",
    }
    resp = session.get(GEOCODE_URL, params=params, timeout=timeout)
    resp.raise_for_status()
    return parse_geocode_response(resp.json())
