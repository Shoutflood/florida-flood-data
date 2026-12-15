"""Pure text parsing for the portals, so a layout change can be fixed from a saved page dump."""
from __future__ import annotations

import re
from urllib.parse import quote

from quote_bot.models import CarrierQuote

# Longest names first so "Wright FocusFlood" never matches as "Wright NFIP".
KNOWN_CARRIERS = [
    "Wright FocusFlood", "Wright NFIP", "Bankers NFIP", "NAT GEN NFIP", "Beyond Floods", "CAT Coverage",
    "Flow Flood", "AON Edge", "Millennial", "Sterling", "Neptune", "Annex", "DUAL",
]
DECLINE_WORDS = ("declin", "reactivation", "ineligible", "not available", "no quote")

_MONEY = re.compile(r"\$\s*([\d,]+(?:\.\d{1,2})?)")
_QUOTE_ID_LABEL = re.compile(r"quote\s*(?:id|#|no\.?|number)?\s*[:#]?\s*([A-Za-z0-9][A-Za-z0-9-]{3,})", re.IGNORECASE)
_BARE_ID = re.compile(r"\b(?=[A-Za-z0-9-]*\d)[A-Za-z][A-Za-z0-9-]{4,}\b")
_ROCKET_APP = re.compile(r"/applications/(RMGA\d+)")
_NEPTUNE_QUOTE = re.compile(r"#/quote/([A-Za-z0-9]+)")  # FL6348..., FL6349...: the prefix is not fixed
_ERRORS_A = re.compile(r"(\d+)\s*errors?", re.IGNORECASE)
_ERRORS_B = re.compile(r"errors?\s*\(?\s*(\d+)", re.IGNORECASE)

NEPTUNE_MAP_BASE = "https://neptuneflood.com/agent-hub/#/v2/map/"


def parse_money(text: str) -> float | None:
    m = _MONEY.search(text or "")
    return float(m.group(1).replace(",", "")) if m else None


def match_carrier(text: str) -> str | None:
    lowered = (text or "").lower()
    for name in KNOWN_CARRIERS:
        if name.lower() in lowered:
            return name
    return None


def extract_quote_id(text: str, carrier: str) -> str | None:
    stripped = re.sub(re.escape(carrier), " ", text, flags=re.IGNORECASE)
    stripped = _MONEY.sub(" ", stripped)
    m = _QUOTE_ID_LABEL.search(stripped)
    if m:
        return m.group(1)
    m = _BARE_ID.search(stripped)
    return m.group(0) if m else None


def parse_rocket_rows(row_texts: list[str]) -> list[CarrierQuote]:
    """One CarrierQuote per carrier. Nested row matches repeat a carrier; the quoted entry wins."""
    by_carrier: dict[str, CarrierQuote] = {}
    for text in row_texts:
        carrier = match_carrier(text)
        if carrier is None:
            continue
        premium = parse_money(text)
        lowered = text.lower()
        declined = premium is None or premium <= 0 or any(w in lowered for w in DECLINE_WORDS)
        quote_id = None if declined else extract_quote_id(text, carrier)
        candidate = CarrierQuote(carrier, premium, quote_id, declined)
        current = by_carrier.get(carrier)
        if current is None or (current.declined and not candidate.declined):
            by_carrier[carrier] = candidate
    return list(by_carrier.values())


def split_by_carriers(page_text: str) -> list[str]:
    """Fallback when no row selector matches: cut the page text at lines that are a known carrier name."""
    names = {n.lower() for n in KNOWN_CARRIERS}
    lines = (page_text or "").splitlines()
    starts = [i for i, line in enumerate(lines) if line.strip().lower() in names]
    blocks = []
    for idx, start in enumerate(starts):
        end = starts[idx + 1] if idx + 1 < len(starts) else len(lines)
        blocks.append("\n".join(lines[start:end]).strip())
    return blocks


def parse_policy_cost(text: str) -> float | None:
    return parse_money(text)


def neptune_map_url(address: str, city: str, zip_code: str) -> str:
    single = f"{address.strip()} {city.strip()}, FL {zip_code.strip()}"
    return NEPTUNE_MAP_BASE + quote(quote(single, safe=""), safe="")


def rocket_app_id_from_url(url: str) -> str | None:
    m = _ROCKET_APP.search(url or "")
    return m.group(1) if m else None


def neptune_quote_no_from_url(url: str) -> str | None:
    m = _NEPTUNE_QUOTE.search(url or "")
    return m.group(1) if m else None


def parse_errors_count(text: str) -> int | None:
    for pattern in (_ERRORS_A, _ERRORS_B):
        m = pattern.search(text or "")
        if m:
            return int(m.group(1))
    return None
