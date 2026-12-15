"""Plain dataclasses shared across the picker, portals and runner."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class MlsRow:
    sheet_row: int
    style: str
    address: str
    city: str
    state: str
    zip: str
    year_built: int | None
    sqft: int | None


@dataclass
class GeoPoint:
    x: float
    y: float
    county: str | None
    score: float
    addr_type: str


@dataclass
class Zone:
    fld_zone: str
    subtype: str
    bfe: float | None


@dataclass
class Classification:
    bucket: str | None  # "AE", "X" or None (rejected)
    fema_zone: str | None
    subtype: str | None
    bfe: float | None
    reason: str


@dataclass
class QueueItem:
    row_id: str
    zip: str
    county: str
    city: str
    bucket: str
    fema_zone: str
    zone_subtype: str
    bfe: float | None
    year_built: int | None
    sqft: int | None
    source: str
    priority: int
    status: str
    added_on: str
    used_on: str = ""
    note: str = ""

    def to_row(self) -> dict:
        return asdict(self)


@dataclass
class PrivateRow:
    row_id: str
    address: str
    city: str
    state: str
    zip: str
    source_ref: str
    added_on: str

    def to_row(self) -> dict:
        return asdict(self)


@dataclass
class QuoteJob:
    row_id: str
    address: str
    city: str
    state: str
    zip: str
    county: str
    fema_zone: str
    county_sqft: int | None = None   # living area from the county roll / MLS, used when a portal pre-fill is off


@dataclass
class CarrierQuote:
    carrier: str
    premium: float | None
    quote_id: str | None
    declined: bool


@dataclass
class RocketResult:
    app_id: str | None = None
    year_built: str | None = None
    sqft: str | None = None
    construction: str | None = None
    stories: str | None = None
    foundation: str | None = None
    quotes: list[CarrierQuote] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    sqft_prefill: str | None = None       # what the portal showed before any override
    sqft_source: str = "portal"           # portal | county
    construction_source: str = "portal"   # portal | assumed


@dataclass
class NeptuneResult:
    quote_no: str | None = None
    premium: float | None = None
    zone: str | None = None
    year_built: str | None = None
    sqft: str | None = None
    stories: str | None = None
    notes: list[str] = field(default_factory=list)
    sqft_prefill: str | None = None
    status: str = "ok"                    # ok | declined


ResultRow = dict
