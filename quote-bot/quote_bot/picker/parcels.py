"""Second picker source: the free Florida statewide parcel layer (pilot update 2026-12-14, item 2).

Only `build-queue` (nightly) calls this. Queries are slow and flaky, so the caller retries. Parameters are kept
exactly as the pilot found them to work: five fields, a plain envelope, geometry returned in WGS84.
Lot size comes from the parcel polygon because asking for LND_SQFOOT caused 400 errors.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import requests

from quote_bot.picker.geocode import GEOCODE_URL
from quote_bot.picker.mls import MAX_SQFT, MIN_SQFT, MIN_YEAR_BUILT, address_excluded

PARCEL_URL = ("https://services9.arcgis.com/Gh9awoU677aKree0/arcgis/rest/services/"
              "Florida_Statewide_Cadastral/FeatureServer/0/query")
PARCEL_WHERE = "DOR_UC='001' AND ACT_YR_BLT>=1970 AND TOT_LVG_AR BETWEEN 1200 AND 1700 AND NO_BULDNG=1"
PARCEL_OUT_FIELDS = "PHY_ADDR1,PHY_CITY,PHY_ZIPCD,ACT_YR_BLT,TOT_LVG_AR"
ENVELOPE_DEG = 0.012
MIN_LOT_SQFT = 6000
SQFT_PER_M2 = 10.7639
_M_PER_DEG_LAT = 111_320.0


@dataclass
class ParcelRow:
    address: str
    city: str
    state: str
    zip: str
    year_built: int | None
    sqft: int | None
    lot_sqft: float
    rings: list = field(default_factory=list, repr=False)
    x: float = 0.0
    y: float = 0.0
    bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    source_ref: str = "parcel"


def envelope(x: float, y: float, d: float = ENVELOPE_DEG) -> str:
    return f"{round(x - d, 6):g},{round(y - d, 6):g},{round(x + d, 6):g},{round(y + d, 6):g}"


def _points(rings: list) -> list[list[float]]:
    return [pt for ring in rings for pt in ring]


def bbox(rings: list) -> tuple[float, float, float, float]:
    pts = _points(rings)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def centroid(rings: list) -> tuple[float, float]:
    xmin, ymin, xmax, ymax = bbox(rings)
    return ((xmin + xmax) / 2, (ymin + ymax) / 2)


def _ring_area_m2(ring: list, lat0: float) -> float:
    """Signed shoelace area after a local equirectangular projection (fine for lot-sized shapes)."""
    k = _M_PER_DEG_LAT * math.cos(math.radians(lat0))
    total = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        total += (x1 * k) * (y2 * _M_PER_DEG_LAT) - (x2 * k) * (y1 * _M_PER_DEG_LAT)
    return total / 2.0


def polygon_area_sqft(rings: list) -> float:
    """Outer rings and holes have opposite orientation, so the signed sum nets holes out."""
    if not rings:
        return 0.0
    lat0 = centroid(rings)[1]
    return abs(sum(_ring_area_m2(r, lat0) for r in rings if len(r) >= 4)) * SQFT_PER_M2


def _int(value) -> int | None:
    try:
        return int(float(value)) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _zip(value) -> str:
    digits = re.sub(r"[^\d]", "", str(_int(value) or ""))
    return digits.zfill(5)[:5] if digits else ""


def parse_parcel_features(data: dict, zip_code: str) -> list[ParcelRow]:
    rows: list[ParcelRow] = []
    for feat in data.get("features") or []:
        attrs = feat.get("attributes") or {}
        rings = (feat.get("geometry") or {}).get("rings") or []
        address = str(attrs.get("PHY_ADDR1") or "").strip()
        if not address or address_excluded(address) or not rings:
            continue
        if _zip(attrs.get("PHY_ZIPCD")) != zip_code:
            continue
        year, sqft = _int(attrs.get("ACT_YR_BLT")), _int(attrs.get("TOT_LVG_AR"))
        if year is None or year < MIN_YEAR_BUILT or sqft is None or not MIN_SQFT <= sqft <= MAX_SQFT:
            continue
        lot = polygon_area_sqft(rings)
        if lot < MIN_LOT_SQFT:
            continue
        cx, cy = centroid(rings)
        rows.append(ParcelRow(address=address, city=str(attrs.get("PHY_CITY") or "").strip(), state="FL",
                              zip=zip_code, year_built=year, sqft=sqft, lot_sqft=round(lot), rings=rings,
                              x=cx, y=cy, bbox=bbox(rings)))
    return rows


def query_parcels(x: float, y: float, zip_code: str, *, session: requests.Session | None = None,
                  timeout: float = 120, d: float = ENVELOPE_DEG) -> list[ParcelRow]:
    """One envelope query. Raises on an error payload or an empty body so the caller's retry can kick in."""
    session = session or requests.Session()
    params = {
        "where": PARCEL_WHERE,
        "geometry": envelope(x, y, d),
        "geometryType": "esriGeometryEnvelope",
        "inSR": 4326,
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": PARCEL_OUT_FIELDS,
        "returnGeometry": "true",
        "outSR": 4326,
        "f": "json",
    }
    resp = session.get(PARCEL_URL, params=params, timeout=timeout)
    resp.raise_for_status()
    if not (resp.text or "").strip():
        raise RuntimeError("parcel layer returned an empty body")
    data = resp.json()
    if not isinstance(data, dict) or "error" in data:
        raise RuntimeError(f"parcel layer error: {data.get('error') if isinstance(data, dict) else data}")
    if "features" not in data:
        raise RuntimeError("parcel layer returned no features key")
    return parse_parcel_features(data, zip_code)


UNINCORPORATED = "unincorporated"


def fix_city(parcel_city: str | None, zip_city: str | None) -> str:
    """The county roll writes 'Unincorporated County' (or nothing) for homes outside city limits.
    The portals need the postal city, so fall back to the ZIP's city from the geocoder."""
    city = (parcel_city or "").strip()
    if not city or city.lower().startswith(UNINCORPORATED):
        return (zip_city or "").strip()
    return city


def geocode_zip(zip_code: str, *, session: requests.Session | None = None, timeout: float = 20) -> tuple[float, float, str] | None:
    """Centre and postal city of a ZIP code from the ArcGIS World Geocoder (postal locator). Local use only.
    Returns (x, y, city); the city is parsed from the candidate address '33756, Clearwater, Florida'."""
    session = session or requests.Session()
    params = {"f": "json", "maxLocations": 1, "outFields": "Addr_type,City", "SingleLine": f"{zip_code}, FL"}
    resp = session.get(GEOCODE_URL, params=params, timeout=timeout)
    resp.raise_for_status()
    candidates = (resp.json() or {}).get("candidates") or []
    if not candidates:
        return None
    loc = candidates[0].get("location") or {}
    if float(candidates[0].get("score") or 0) < 90 or "x" not in loc:
        return None
    attrs = candidates[0].get("attributes") or {}
    city = (attrs.get("City") or "").strip()
    if not city:
        parts = [p.strip() for p in str(candidates[0].get("address") or "").split(",")]
        city = parts[1] if len(parts) >= 2 else ""
    return (float(loc["x"]), float(loc["y"]), city)
