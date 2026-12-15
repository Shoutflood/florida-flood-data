"""Rating rules learned in the hand pilot (pilot update 2026-12-14, items 3 and 4)."""
from __future__ import annotations

import re

from quote_bot.picker.mls import MAX_SQFT, MIN_SQFT

# Counties west of the Suwannee that the pilot found Rocket rates as frame homes. Everywhere else: masonry.
PANHANDLE_COUNTIES = frozenset({
    "Escambia", "Santa Rosa", "Okaloosa", "Walton", "Holmes", "Washington", "Bay", "Jackson", "Calhoun", "Gulf",
    "Gadsden", "Liberty", "Franklin", "Leon", "Wakulla", "Jefferson",
})
_PANHANDLE_LOWER = {c.lower() for c in PANHANDLE_COUNTIES}


def _county_name(county: str | None) -> str:
    name = (county or "").strip()
    if name.lower().endswith(" county"):
        name = name[: -len(" county")]
    return name.strip().lower()


def default_construction(county: str | None) -> str:
    return "Frame" if _county_name(county) in _PANHANDLE_LOWER else "Masonry"


def effective_construction(rocket_value: str | None, county: str | None) -> tuple[str, str]:
    """(construction, source). Rocket's own value wins; a blank is filled from the county rule and marked assumed."""
    value = (rocket_value or "").strip()
    if value:
        return value, "portal"
    return default_construction(county), "assumed"


def parse_sqft(text: str | None) -> int | None:
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else None


def sqft_override(prefill: str | None, county_sqft: int | None) -> int | None:
    """The county figure to type into a portal when its pre-fill is missing or outside 1,200-1,700; else None."""
    if county_sqft is None or prefill is None:  # None: the form has no such field; nothing to type into
        return None
    shown = parse_sqft(prefill)
    if shown is not None and MIN_SQFT <= shown <= MAX_SQFT:
        return None
    return int(county_sqft)
