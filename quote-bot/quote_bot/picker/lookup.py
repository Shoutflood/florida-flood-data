"""Geocode + FEMA lookups with a local JSON cache (coordinates never leave this folder)."""
from __future__ import annotations

import json
import time
from dataclasses import asdict
from pathlib import Path
from typing import Callable

import requests

from quote_bot.models import Classification, GeoPoint, MlsRow
from quote_bot.picker.fema import BUFFER_METERS, MINIMAL_SUBTYPE, classify, query_zones
from quote_bot.picker.geocode import geocode
from quote_bot.sheets import address_key


class LookupService:
    def __init__(
        self,
        cache_path: Path,
        *,
        geocode_fn: Callable = geocode,
        zones_fn: Callable = query_zones,
        pause_s: float = 0.4,
        sleep: Callable[[float], None] = time.sleep,
        session: requests.Session | None = None,
    ):
        self.cache_path = Path(cache_path)
        self.geocode_fn = geocode_fn
        self.zones_fn = zones_fn
        self.pause_s = pause_s
        self.sleep = sleep
        self.session = session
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

    def classify_address(self, row: MlsRow) -> tuple[GeoPoint | None, Classification | None]:
        key = address_key(row.address, row.city, row.state, row.zip)
        if key in self.cache:
            entry = self.cache[key]
            geo = GeoPoint(**entry["point"]) if entry.get("point") else None
            cls = Classification(**entry["classification"]) if entry.get("classification") else None
            return geo, cls

        geo = self.geocode_fn(row.address, row.city, row.zip, session=self.session)
        self.sleep(self.pause_s)
        if geo is None:
            return self._remember(key, None, None)

        point_zones = self.zones_fn(geo.x, geo.y, session=self.session)
        self.sleep(self.pause_s)
        buffer_zones = []
        only = point_zones[0] if len(point_zones) == 1 else None
        if only is not None and only.fld_zone == "X" and only.subtype.upper() == MINIMAL_SUBTYPE:
            buffer_zones = self.zones_fn(geo.x, geo.y, distance_m=BUFFER_METERS, session=self.session)
            self.sleep(self.pause_s)
        return self._remember(key, geo, classify(point_zones, buffer_zones))
