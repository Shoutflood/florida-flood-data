"""Import the hand-pilot quotes.csv into the results and private tabs (pilot update 2026-12-14, item 1).

Column names are matched leniently (case, spaces and punctuation ignored, common synonyms accepted). Rows whose
zone type carries a '?' or '*' (FEMA said X, carriers rated AE) are skipped. Addresses go only to `private`.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field

from quote_bot.models import CarrierQuote, NeptuneResult, RocketResult
from quote_bot.privacy import scrub_text
from quote_bot.results import derive
from quote_bot.sheets import RESULTS_COLUMNS

SYNONYMS: dict[str, list[str]] = {
    "county": ["county_name"],
    "city": ["town"],
    "zip": ["zipcode", "zip_code", "postal_code", "postal"],
    "zone_type": ["zone", "fema_zone", "flood_zone", "fema"],
    "zone_subtype": ["subtype", "zone_subty"],
    "bfe": ["static_bfe", "base_flood_elevation"],
    "neptune_zone": ["neptune_flood_zone"],
    "year_built": ["year", "yr_built", "built", "act_yr_blt"],
    "sqft": ["sq_ft", "square_feet", "square_footage", "living_area", "tot_lvg_ar", "sf"],
    "stories": ["story", "floors"],
    "construction": ["construction_type", "const"],
    "foundation": ["foundation_type"],
    "address": ["street", "street_address", "property_address", "addr"],
    "rocket_app_id": ["rocket_id", "rmga", "application_id", "rocket_application"],
    "wright_nfip": ["wright", "nfip", "wright_nfip_premium"],
    "bankers_nfip": ["bankers"],
    "natgen_nfip": ["natgen", "nat_gen_nfip", "nat_gen", "national_general"],
    "sterling": [],
    "aon_edge": ["aon"],
    "annex": [],
    "wright_focusflood": ["focusflood", "focus_flood"],
    "beyond_floods": ["beyond"],
    "cat_coverage": ["cat"],
    "flow_flood": ["flow"],
    "millennial": [],
    "dual": [],
    "cheapest_private_carrier": ["cheapest_other_private_carrier", "cheapest_other_carrier", "cheapest_carrier"],
    "cheapest_private_premium": ["cheapest_private", "cheapest_other_private", "cheapest_other", "cheapest_other_private_premium"],
    "neptune_premium": ["neptune", "neptune_quote", "neptune_price", "neptune_policy_cost"],
    "neptune_quote_no": ["neptune_quote_number", "neptune_quote_id", "neptune_no", "neptune_quote_num"],
    "neptune_status": [],
    "run_date": ["date", "quoted_on", "quote_date", "run"],
    "notes": ["note", "comments", "comment", "flag"],
}
ALIASES = {alias: canonical for canonical, aliases in SYNONYMS.items() for alias in aliases}
KNOWN = set(SYNONYMS)
CARRIER_COLUMNS = {
    "wright_nfip": "Wright NFIP", "bankers_nfip": "Bankers NFIP", "natgen_nfip": "NAT GEN NFIP",
    "sterling": "Sterling", "aon_edge": "AON Edge", "annex": "Annex", "wright_focusflood": "Wright FocusFlood",
    "beyond_floods": "Beyond Floods", "cat_coverage": "CAT Coverage", "flow_flood": "Flow Flood",
    "millennial": "Millennial", "dual": "DUAL",
}
REQUIRED = ("county", "zip", "zone_type")
SKIP_ZONE_CHARS = ("?", "*")
DECLINE_WORDS = ("declin", "n/a", "na", "none", "no quote", "ineligible", "-")
_MONEY = re.compile(r"-?[\d,]*\.?\d+")


class PilotImportError(Exception):
    pass


@dataclass
class PilotReport:
    read: int = 0
    skipped: int = 0
    imported: int = 0
    replaced: int = 0
    unmapped: list[str] = field(default_factory=list)
    skipped_rows: list[str] = field(default_factory=list)
    ignored_headers: list[str] = field(default_factory=list)


def _slug(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (header or "").strip().lower()).strip("_")


def normalize_header(header: str) -> str:
    return ALIASES.get(_slug(header), _slug(header))


def resolve_headers(header: list[str], report: PilotReport) -> list[str]:
    """Map every header to its column key. Two headers for one key: the exactly named one wins and the
    alias is ignored (reported); two aliases for one key is an error, since last-one-wins could hide the
    X?/AE* skip rule."""
    keys = [normalize_header(h) for h in header]
    for key in {k for k in keys if k}:
        idxs = [i for i, k in enumerate(keys) if k == key]
        if len(idxs) < 2:
            continue
        exact = [i for i in idxs if _slug(header[i]) == key]
        names = ", ".join(repr(header[i]) for i in idxs)
        if len(exact) != 1:
            raise PilotImportError(f"columns {names} all mean {key!r}; keep one of them")
        for i in idxs:
            if i != exact[0]:
                report.ignored_headers.append(f"{header[i]} (duplicate of {header[exact[0]]})")
                keys[i] = ""
    return keys


def parse_money(text: str | None) -> tuple[float | None, bool]:
    """-> (premium, declined). Blank is (None, False); 'declined' and friends are (None, True)."""
    raw = (text or "").strip()
    if not raw:
        return None, False
    lowered = raw.lower()
    if any(w == lowered or (len(w) > 2 and w in lowered) for w in DECLINE_WORDS):
        return None, True
    m = _MONEY.search(raw.replace("$", ""))
    if not m:
        return None, True
    value = float(m.group(0).replace(",", ""))
    return (value, False) if value > 0 else (None, True)


def _digits(text: str | None) -> str:
    return re.sub(r"[^\d]", "", text or "")


def parse_pilot_csv(text: str) -> tuple[list[dict], PilotReport]:
    report = PilotReport()
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration:
        raise PilotImportError("the CSV is empty")
    keys = resolve_headers(header, report)
    missing = [c for c in REQUIRED if c not in keys]
    if missing:
        raise PilotImportError(f"CSV is missing required columns {missing}; found {sorted(set(keys))}")
    report.unmapped = sorted({k for k in keys if k and k not in KNOWN})
    rows: list[dict] = []
    for line_no, cells in enumerate(reader, start=2):
        if not any(c.strip() for c in cells):
            continue
        report.read += 1
        row = {k: (cells[i].strip() if i < len(cells) else "") for i, k in enumerate(keys) if k}
        row["_line"] = line_no
        zone = row.get("zone_type", "")
        if any(ch in zone for ch in SKIP_ZONE_CHARS):
            report.skipped += 1
            report.skipped_rows.append(f"line {line_no}: zone {zone!r}")
            continue
        rows.append(row)
    return rows, report


def _quotes(row: dict) -> list[CarrierQuote]:
    quotes = []
    for col, carrier in CARRIER_COLUMNS.items():
        if col in row and row[col] != "":
            premium, declined = parse_money(row[col])
            quotes.append(CarrierQuote(carrier, premium, None, declined))
    if not any(q.carrier not in ("Wright NFIP", "Bankers NFIP", "NAT GEN NFIP") for q in quotes):
        carrier = row.get("cheapest_private_carrier", "")
        premium, declined = parse_money(row.get("cheapest_private_premium"))
        if carrier and premium:
            quotes.append(CarrierQuote(carrier, premium, None, False))
    return quotes


def to_rows(rows: list[dict], *, today: str, pilot_date: str, start: int = 1) -> tuple[list[dict], list[dict]]:
    results, private = [], []
    for offset, row in enumerate(rows):
        row_id = f"PILOT-{start + offset:03d}"
        zone = row.get("zone_type", "").strip().upper()
        rocket = RocketResult(
            app_id=row.get("rocket_app_id") or None, year_built=_digits(row.get("year_built")) or None,
            sqft=_digits(row.get("sqft")) or None, construction=row.get("construction") or None,
            stories=row.get("stories") or None, foundation=row.get("foundation") or None, quotes=_quotes(row),
        )
        premium, declined = parse_money(row.get("neptune_premium"))
        status = "declined" if declined or (row.get("neptune_status", "").lower().startswith("declin")) else "ok"
        neptune = NeptuneResult(quote_no=row.get("neptune_quote_no") or None, premium=premium,
                                zone=row.get("neptune_zone") or None, status=status)
        result = {col: "" for col in RESULTS_COLUMNS}
        result.update(
            row_id=row_id, run_date=row.get("run_date") or pilot_date, county=row.get("county", ""),
            city=row.get("city", ""), zip=_digits(row.get("zip"))[:5], fema_zone=zone,
            zone_subtype=row.get("zone_subtype", ""), bfe=row.get("bfe", ""), status="ok",
            notes="; ".join(n for n in (f"Hand pilot {pilot_date}",
                                        scrub_text(row.get("notes", ""), (row.get("address", ""), row.get("city", "")))) if n),
        )
        result.update(derive(rocket, neptune, zone))
        results.append(result)
        if row.get("address"):
            private.append({
                "row_id": row_id, "address": row["address"], "city": row.get("city", ""), "state": "FL",
                "zip": result["zip"], "source_ref": f"pilot:{pilot_date}:{row['_line']}", "added_on": today,
            })
    return results, private


def _is_seed(row_id: str) -> bool:
    return str(row_id).startswith(("seed-", "PILOT-"))


def import_pilot(store, text: str, *, today: str, pilot_date: str) -> PilotReport:
    rows, report = parse_pilot_csv(text)
    results, private = to_rows(rows, today=today, pilot_date=pilot_date)
    existing = store.list_results(unformatted=True)  # numbers stay numbers when written back
    keep = [r for r in existing if not _is_seed(r.get("row_id", ""))]
    report.replaced = len(existing) - len(keep)
    store.rewrite_results(keep + results)
    keep_private = [p for p in store.list_private(unformatted=True) if not _is_seed(p.get("row_id", ""))]
    store.rewrite_private(keep_private + private)
    report.imported = len(results)
    return report
