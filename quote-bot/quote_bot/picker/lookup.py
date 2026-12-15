"""Geocode + FEMA lookups with a local JSON cache (coordinates never leave this folder)."""
from __future__ import annotations

import json
import time
from dataclasses import asdict
from pathlib import Path
from typing import Callable

import requests

from quote_bot.models import Classification, GeoPoint, MlsRow
from quote_bot.picker.fema import BUFFER_METERS, MINIMAL_SUBTYPE, classify, query_zones, query_zones_envelope
from quote_bot.picker.geocode import geocode
from quote_bot.picker.parcels import ParcelRow, fix_city, geocode_zip, query_parcels
from quote_bot.sheets import address_key

ZIP_OFFSETS_DEG = (0.0, 0.02, -0.02)  # centre first, then a step north/south/east/west if the centre box is empty


class LookupService:
    def __init__(
        self,
        cache_path: Path,
        *,
        geocode_fn: Callable = geocode,
        zones_fn: Callable = query_zones,
        envelope_fn: Callable = query_zones_envelope,
        zip_fn: Callable = geocode_zip,
        parcels_fn: Callable = query_parcels,
        pause_s: float = 0.4,
        sleep: Callable[[float], None] = time.sleep,
        session: requests.Session | None = None,
        retry_attempts: int = 3,
        retry_backoff_s: float = 2.0,
    ):
        self.cache_path = Path(cache_path)
        self.geocode_fn = geocode_fn
        self.zones_fn = zones_fn
        self.envelope_fn = envelope_fn
        self.zip_fn = zip_fn
        self.parcels_fn = parcels_fn
        self.pause_s = pause_s
        self.sleep = sleep
        self.session = session
        self.retry_attempts = retry_attempts
        self.retry_backoff_s = retry_backoff_s
        self.cache: dict[str, dict] = {}
        if self.cache_path.exists():
            self.cache = json.loads(self.cache_path.read_text() or "{}")

    def _save(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.cache, indent=0, sort_keys=True))
        tmp.replace(self.cache_path)

    def _remember(self, key: str, geo: GeoPoint | None, cls: Classification | None):
        self.cache[key] = {
            "point": asdict(geo) if geo else None,
            "classification": asdict(cls) if cls else None,
        }
        self._save()
        return geo, cls

    def _call(self, fn: Callable, *args, **kwargs):
        """Public ArcGIS/FEMA servers drop connections now and then: retry with exponential backoff."""
        for attempt in range(1, self.retry_attempts + 1):
            try:
                return fn(*args, **kwargs)
            except Exception:
                if attempt >= self.retry_attempts:
                    raise
                self.sleep(self.retry_backoff_s * (2 ** (attempt - 1)))

    def _cached(self, key: str):
        entry = self.cache[key]
        geo = GeoPoint(**entry["point"]) if entry.get("point") else None
        cls = Classification(**entry["classification"]) if entry.get("classification") else None
        return geo, cls

    def _is_minimal_x(self, zones) -> bool:
        return len(zones) == 1 and zones[0].fld_zone == "X" and zones[0].subtype.upper() == MINIMAL_SUBTYPE

    def zip_center(self, zip_code: str) -> tuple[float, float, str] | None:
        """(x, y, postal city) for a ZIP, cached under zip:<zip>."""
        key = f"zip:{zip_code}"
        if key in self.cache:
            value = self.cache[key].get("center")
            return (value[0], value[1], self.cache[key].get("city") or "") if value else None
        found = self._call(self.zip_fn, zip_code, session=self.session)
        self.sleep(self.pause_s)
        if found is None:  # a miss is not cached; the geocoder may just have hiccupped
            return None
        x, y, city = found
        self.cache[key] = {"center": [x, y], "city": city}
        self._save()
        return (x, y, city)

    def parcel_candidates(self, zip_code: str) -> list[ParcelRow]:
        """Parcels around the ZIP centre (one slow query, retried); nearby boxes only if the centre box is empty."""
        center = self.zip_center(zip_code)
        if center is None:
            return []
        x, y, zip_city = center
        rows: list[ParcelRow] = []
        tried = set()
        for dx in ZIP_OFFSETS_DEG:
            for dy in ZIP_OFFSETS_DEG:
                if (dx and dy) or (dx, dy) in tried:
                    continue  # centre plus the four compass neighbours
                tried.add((dx, dy))
                rows.extend(self._call(self.parcels_fn, x + dx, y + dy, zip_code, session=self.session))
                self.sleep(self.pause_s)
                if rows:
                    break
            if rows:
                break
        for row in rows:
            row.city = fix_city(row.city, zip_city)
        return [row for row in rows if row.city]

    def last_tried(self, zip_code: str) -> str | None:
        return (self.cache.get("zip_tried") or {}).get(zip_code)

    def mark_tried(self, zip_code: str, today: str) -> None:
        self.cache.setdefault("zip_tried", {})[zip_code] = today
        self._save()

    def _box_zones(self, box, *, session=None):
        zones = self.envelope_fn(box, session=session)
        if not zones:  # the box holds the X centroid just looked up, so an empty answer is a FEMA hiccup
            raise RuntimeError("FEMA returned no zones for the parcel box")
        return zones

    def classify_parcel(self, row: ParcelRow) -> tuple[GeoPoint, Classification]:
        """Parcel source: zone at the centroid, then every zone in the parcel's bounding box (X must be all X)."""
        key = address_key(row.address, row.city, row.state, row.zip)
        if key in self.cache:
            return self._cached(key)
        geo = GeoPoint(x=row.x, y=row.y, county=None, score=100.0, addr_type="Parcel")
        point_zones = self._call(self.zones_fn, row.x, row.y, session=self.session)
        self.sleep(self.pause_s)
        box_zones = []
        if self._is_minimal_x(point_zones):
            box_zones = self._call(self._box_zones, tuple(row.bbox), session=self.session)
            self.sleep(self.pause_s)
        return self._remember(key, geo, classify(point_zones, box_zones, strict_x=True))

    def classify_address(self, row: MlsRow) -> tuple[GeoPoint | None, Classification | None]:
        key = address_key(row.address, row.city, row.state, row.zip)
        if key in self.cache:
            return self._cached(key)

        geo = self._call(self.geocode_fn, row.address, row.city, row.zip, session=self.session)
        self.sleep(self.pause_s)
        if geo is None:
            return self._remember(key, None, None)

        point_zones = self._call(self.zones_fn, geo.x, geo.y, session=self.session)
        self.sleep(self.pause_s)
        buffer_zones = []
        if self._is_minimal_x(point_zones):
            buffer_zones = self._call(self.zones_fn, geo.x, geo.y, distance_m=BUFFER_METERS, session=self.session)
            self.sleep(self.pause_s)
        return self._remember(key, geo, classify(point_zones, buffer_zones))
