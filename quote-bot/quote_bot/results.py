"""Turn the two portal results into the premium columns of a `results` row (brief section 7)."""
from __future__ import annotations

from quote_bot.models import CarrierQuote, NeptuneResult, RocketResult

NFIP_CARRIERS = {"Wright NFIP": "wright_nfip", "Bankers NFIP": "bankers_nfip", "NAT GEN NFIP": "natgen_nfip"}
NEPTUNE = "Neptune"

DERIVED_COLUMNS = [
    "neptune_zone", "zone_mismatch", "year_built", "sqft", "rocket_sqft_prefill", "neptune_sqft_prefill",
    "sqft_source", "stories", "construction", "construction_source", "foundation", "rocket_app_id",
    "wright_nfip", "bankers_nfip", "natgen_nfip", "cheapest_private_carrier", "cheapest_private_premium",
    "all_private", "declined_carriers", "neptune_quote_no", "neptune_premium", "neptune_status",
    "cheapest_overall_carrier", "cheapest_overall_premium", "private_beats_nfip",
]


def zone_bucket(zone: str | None) -> str | None:
    z = (zone or "").strip().upper()
    if not z:
        return None
    if z[0] == "A":
        return "AE"
    if z[0] == "V":
        return "V"
    if z[0] == "X":
        return "X"
    return None


def format_premium(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _quoted(quotes: list[CarrierQuote]) -> list[CarrierQuote]:
    return [q for q in quotes if not q.declined and q.premium is not None and q.premium > 0]


def derive(rocket: RocketResult | None, neptune: NeptuneResult | None, fema_zone: str) -> dict:
    out: dict = {col: "" for col in DERIVED_COLUMNS}
    overall: list[tuple[str, float]] = []
    privates: list[CarrierQuote] = []
    nfip_premiums: list[float] = []

    if rocket is not None:
        out.update(
            rocket_app_id=rocket.app_id or "",
            year_built=rocket.year_built or "",
            sqft=rocket.sqft or "",
            construction=rocket.construction or "",
            stories=rocket.stories or "",
            foundation=rocket.foundation or "",
            rocket_sqft_prefill=rocket.sqft_prefill or "",
            sqft_source=rocket.sqft_source or "portal",
            construction_source=rocket.construction_source or "portal",
        )
        quoted = _quoted(rocket.quotes)
        out["declined_carriers"] = ";".join(q.carrier for q in rocket.quotes if q not in quoted)
        for q in quoted:
            overall.append((q.carrier, q.premium))
            if q.carrier in NFIP_CARRIERS:
                out[NFIP_CARRIERS[q.carrier]] = q.premium
                nfip_premiums.append(q.premium)
            elif q.carrier != NEPTUNE:
                privates.append(q)
        privates.sort(key=lambda q: q.premium)
        if privates:
            out["cheapest_private_carrier"] = privates[0].carrier
            out["cheapest_private_premium"] = privates[0].premium
            out["all_private"] = ";".join(f"{q.carrier}:{format_premium(q.premium)}" for q in privates)

    if neptune is not None:
        out["neptune_quote_no"] = neptune.quote_no or ""
        out["neptune_zone"] = neptune.zone or ""
        out["neptune_sqft_prefill"] = neptune.sqft_prefill or ""
        out["neptune_status"] = neptune.status or "ok"
        if neptune.premium is not None and neptune.premium > 0:
            out["neptune_premium"] = neptune.premium
            overall.append((NEPTUNE, neptune.premium))
        if neptune.zone and fema_zone:
            out["zone_mismatch"] = "n" if zone_bucket(neptune.zone) == zone_bucket(fema_zone) else "y"

    if overall:
        carrier, premium = min(overall, key=lambda t: t[1])
        out["cheapest_overall_carrier"] = carrier
        out["cheapest_overall_premium"] = premium

    if nfip_premiums:
        nfip = min(nfip_premiums)
        competitors = [q.premium for q in privates]
        if neptune is not None and neptune.premium:
            competitors.append(neptune.premium)
        out["private_beats_nfip"] = "y" if any(p < nfip for p in competitors) else "n"
    return out
