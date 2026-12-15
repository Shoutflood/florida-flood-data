"""Fill the `queue` (and hidden `private`) tabs with one AE and one X home per ZIP, plus backups."""
from __future__ import annotations

import csv
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from quote_bot.config import SampleRules
from quote_bot.models import Classification, GeoPoint, MlsRow, PrivateRow, QueueItem
from quote_bot.picker.fema import COASTAL_SUBTYPE, ae_sort_key
from quote_bot.picker.mls import filter_rows
from quote_bot.sheets import address_key

log = logging.getLogger("quote_bot.picker")

BUCKETS = ("AE", "X")
MAX_LOOKUPS_PER_ZIP = 10
SOURCES = ("mls", "parcels")


@dataclass
class BuildReport:
    added: int = 0
    lookups: int = 0
    lookup_errors: int = 0
    parcel_queries: int = 0
    zips_processed: list[str] = field(default_factory=list)
    zips_without_ae: list[str] = field(default_factory=list)
    zips_without_x: list[str] = field(default_factory=list)
    zips_without_candidates: list[str] = field(default_factory=list)


def load_zip_list(path: Path) -> list[tuple[str, str]]:
    with open(path, newline="", encoding="utf-8") as fh:
        return [(row["zip"].strip(), row["county"].strip()) for row in csv.DictReader(fh)]


def _display_city(city: str) -> str:
    return " ".join(part.capitalize() for part in city.split())


def _county_name(geo: GeoPoint | None, zip_code: str, zip_counties: dict[str, str] | None) -> str:
    raw = (geo.county if geo and geo.county else None) or (zip_counties or {}).get(zip_code, "")
    return SampleRules.applicant_first_name(raw)


def _enough(ae: list, x: list, needed: dict[str, list[int]]) -> bool:
    if len(x) < len(needed["X"]):
        return False
    if len(ae) < len(needed["AE"]):
        return False
    if needed["AE"] and not any((c.subtype or "").upper() != COASTAL_SUBTYPE for _, _, c, _ in ae):
        return False  # keep looking for an inland AE example
    return True


def _source_ref(row) -> str:
    sheet_row = getattr(row, "sheet_row", None)
    return f"mls:{sheet_row}" if sheet_row is not None else getattr(row, "source_ref", "parcel")


def _classify_candidates(rows, classify, source, ae, x, needed, known, report, zip_code):
    """Run lookups over `rows` until both buckets are satisfied; append (row, geo, cls, source) to ae / x."""
    fresh = [r for r in rows if address_key(r.address, r.city, r.state, r.zip) not in known]
    for row in fresh[:MAX_LOOKUPS_PER_ZIP]:  # known addresses never use up the budget
        if _enough(ae, x, needed):
            break
        report.lookups += 1
        try:
            geo, cls = classify(row)
        except Exception as exc:  # one flaky lookup must not sink the batch
            report.lookup_errors += 1
            log.warning("lookup failed for a %s candidate: %s", zip_code, exc)
            continue
        if geo is None or cls is None or cls.bucket is None:
            continue
        known.add(address_key(row.address, row.city, row.state, row.zip))
        (ae if cls.bucket == "AE" else x).append((row, geo, cls, source))


def build_queue(
    store,
    lookup,
    zips: list[str],
    *,
    backups: int = 2,
    today: str,
    zip_counties: dict[str, str] | None = None,
    limit_zips: int | None = None,
    sources: tuple[str, ...] = SOURCES,
) -> BuildReport:
    """MLS rows first; when a ZIP still lacks a bucket and "parcels" is enabled, ask the statewide parcel layer."""
    report = BuildReport()
    by_zip: dict[str, list[MlsRow]] = defaultdict(list)
    if "mls" in sources:
        for row in filter_rows(store.read_mls_values()):
            by_zip[row.zip].append(row)

    have = {(str(q["zip"]), q["bucket"], int(q["priority"])) for q in store.list_queue()}
    known = store.existing_private_addresses()
    priorities = list(range(1, backups + 2))

    # Least recently tried first (never tried keeps the list order), so a ZIP that can never fill all its
    # slots does not pin a `--limit` chunk or the nightly run to the same ZIPs forever.
    ordered = sorted(zips, key=lambda z: lookup.last_tried(z) or "")
    for zip_code in ordered:
        if limit_zips is not None and len(report.zips_processed) >= limit_zips:
            break
        needed = {b: [p for p in priorities if (zip_code, b, p) not in have] for b in BUCKETS}
        if not any(needed.values()):
            continue
        report.zips_processed.append(zip_code)
        lookup.mark_tried(zip_code, today)

        ae: list[tuple] = []
        x: list[tuple] = []
        _classify_candidates(by_zip.get(zip_code, []), lookup.classify_address, "mls", ae, x, needed, known, report, zip_code)
        if "parcels" in sources and not _enough(ae, x, needed):
            report.parcel_queries += 1
            try:
                parcels = lookup.parcel_candidates(zip_code)
            except Exception as exc:  # the parcel layer is slow and flaky; move on to the next ZIP
                report.lookup_errors += 1
                log.warning("parcel query failed for %s: %s", zip_code, exc)
                parcels = []
            _classify_candidates(parcels, lookup.classify_parcel, "parcel", ae, x, needed, known, report, zip_code)

        if not ae and not x:
            report.zips_without_candidates.append(zip_code)
            continue
        if needed["AE"] and not ae:
            report.zips_without_ae.append(zip_code)
        if needed["X"] and not x:
            report.zips_without_x.append(zip_code)

        ae.sort(key=lambda t: ae_sort_key(t[2]))
        picks: list[tuple] = []
        for bucket, found in (("AE", ae), ("X", x)):
            for priority, (row, geo, cls, source) in zip(needed[bucket], found):
                picks.append((priority, bucket, row, geo, cls, source))
        picks.sort(key=lambda t: (t[0], BUCKETS.index(t[1])))

        queue_rows, private_rows = [], []
        for priority, bucket, row, geo, cls, source in picks:
            row_id = f"{zip_code}-{bucket}-{priority}"
            queue_rows.append(QueueItem(
                row_id=row_id, zip=zip_code, county=_county_name(geo, zip_code, zip_counties),
                city=_display_city(row.city), bucket=bucket, fema_zone=cls.fema_zone or "",
                zone_subtype=cls.subtype or "", bfe=cls.bfe, year_built=row.year_built, sqft=row.sqft,
                source=source, priority=priority, status="pending" if priority == 1 else "backup",
                added_on=today,
            ).to_row())
            private_rows.append(PrivateRow(
                row_id=row_id, address=row.address, city=row.city, state=row.state, zip=row.zip,
                source_ref=_source_ref(row), added_on=today,
            ).to_row())
            have.add((zip_code, bucket, priority))
        store.append_private(private_rows)
        store.append_queue(queue_rows)
        report.added += len(queue_rows)
    return report
