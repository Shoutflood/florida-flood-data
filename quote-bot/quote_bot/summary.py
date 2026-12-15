"""Weekly QA helpers (brief section 9): per-county and per-ZIP summaries, and outlier flags."""
from __future__ import annotations

from collections import Counter, defaultdict
from statistics import median

from quote_bot.results import zone_bucket

X_HIGH = 1500
AE_LOW = 300


def _num(value) -> float | None:
    if value in ("", None):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _median(values: list[float | None]):
    nums = [v for v in values if v is not None]
    return round(median(nums), 2) if nums else ""


def _summarize_group(level: str, key: str, county: str, bucket: str, rows: list[dict], updated: str) -> dict:
    beats = [r.get("private_beats_nfip") for r in rows if r.get("private_beats_nfip") in ("y", "n")]
    carriers = Counter(r.get("cheapest_overall_carrier") for r in rows if r.get("cheapest_overall_carrier"))
    top = sorted(carriers.items(), key=lambda kv: (-kv[1], kv[0]))
    return {
        "level": level,
        "key": key,
        "county": county,
        "bucket": bucket,
        "n": len(rows),
        "median_nfip": _median([_num(r.get("wright_nfip")) for r in rows]),
        "median_neptune": _median([_num(r.get("neptune_premium")) for r in rows]),
        "median_cheapest_private": _median([_num(r.get("cheapest_private_premium")) for r in rows]),
        "share_private_beats_nfip": round(beats.count("y") / len(beats), 2) if beats else "",
        "top_cheapest_carrier": top[0][0] if top else "",
        "top_cheapest_carrier_n": top[0][1] if top else "",
        "updated": updated,
    }


def summarize(results: list[dict], *, updated: str) -> list[dict]:
    ok = [r for r in results if r.get("status") == "ok" and zone_bucket(r.get("fema_zone")) in ("AE", "X")]
    by_county: dict[tuple[str, str], list[dict]] = defaultdict(list)
    by_zip: dict[tuple[str, str], list[dict]] = defaultdict(list)
    zip_county: dict[str, str] = {}
    for r in ok:
        bucket = zone_bucket(r.get("fema_zone"))
        county = str(r.get("county") or "")
        zip_code = str(r.get("zip") or "")
        by_county[(county, bucket)].append(r)
        if zip_code:
            by_zip[(zip_code, bucket)].append(r)
            zip_county.setdefault(zip_code, county)
    out = [_summarize_group("county", county, county, bucket, rows, updated)
           for (county, bucket), rows in sorted(by_county.items())]
    out += [_summarize_group("zip", zip_code, zip_county[zip_code], bucket, rows, updated)
            for (zip_code, bucket), rows in sorted(by_zip.items())]
    return out


def flag_outliers(results: list[dict]) -> list[str]:
    flags: list[str] = []
    for r in results:
        if r.get("status") != "ok":
            continue
        rid = r.get("row_id", "?")
        bucket = zone_bucket(r.get("fema_zone"))
        premiums = [p for p in (_num(r.get("wright_nfip")), _num(r.get("neptune_premium")),
                                _num(r.get("cheapest_private_premium"))) if p is not None]
        if r.get("zone_mismatch") == "y":
            flags.append(f"{rid}: zone mismatch (FEMA {r.get('fema_zone')}, Neptune {r.get('neptune_zone')})")
        if bucket == "X" and premiums and max(premiums) > X_HIGH:
            flags.append(f"{rid}: X-zone premium over ${X_HIGH} (max {max(premiums):g})")
        if bucket == "AE" and premiums and min(premiums) < AE_LOW:
            flags.append(f"{rid}: AE premium under ${AE_LOW} (min {min(premiums):g})")
        if _num(r.get("wright_nfip")) is None:
            flags.append(f"{rid}: missing wright_nfip")
        if r.get("neptune_status") == "declined":
            flags.append(f"{rid}: neptune declined")
        elif _num(r.get("neptune_premium")) is None:
            flags.append(f"{rid}: missing neptune_premium")
    return flags
