"""Filter rows of the MLS Lead Tracker sheet down to quotable single-family homes (brief section 4)."""
from __future__ import annotations

import re

from quote_bot.models import MlsRow

# Column indexes (0-based) in the "📋 Lead Tracker" tab: D, G, H, I, J, K, L.
COL_STYLE, COL_ADDRESS, COL_CITY, COL_STATE, COL_ZIP, COL_YEAR, COL_SQFT = 3, 6, 7, 8, 9, 10, 11
MIN_COLUMNS = COL_SQFT + 1

MIN_YEAR_BUILT = 1970
MIN_SQFT = 1200
MAX_SQFT = 1700

_UNIT_PATTERN = re.compile(r"#|\bUNIT\b|\bAPT\b", re.IGNORECASE)
_ZIP_PATTERN = re.compile(r"\d{5}")


def parse_int(text: str | None) -> int | None:
    if text is None:
        return None
    cleaned = text.replace(",", "").strip()
    return int(cleaned) if cleaned.isdigit() else None


def address_excluded(address: str) -> bool:
    return bool(_UNIT_PATTERN.search(address))


def normalize_zip(text: str) -> str:
    match = _ZIP_PATTERN.search(text or "")
    return match.group(0) if match else (text or "").strip()


def parse_mls_row(values: list[str], sheet_row: int) -> MlsRow | None:
    if len(values) < MIN_COLUMNS:
        return None
    return MlsRow(
        sheet_row=sheet_row,
        style=(values[COL_STYLE] or "").strip(),
        address=(values[COL_ADDRESS] or "").strip(),
        city=(values[COL_CITY] or "").strip(),
        state=(values[COL_STATE] or "").strip(),
        zip=normalize_zip(values[COL_ZIP]),
        year_built=parse_int(values[COL_YEAR]),
        sqft=parse_int(values[COL_SQFT]),
    )


def passes_filter(row: MlsRow) -> bool:
    if "single family" not in row.style.lower():
        return False
    if row.state.upper() != "FL":
        return False
    if row.year_built is None or row.year_built < MIN_YEAR_BUILT:
        return False
    if row.sqft is None or not MIN_SQFT <= row.sqft <= MAX_SQFT:
        return False
    if not row.address or address_excluded(row.address):
        return False
    if len(row.zip) != 5:
        return False
    return True


def filter_rows(values: list[list[str]], first_data_row: int = 3) -> list[MlsRow]:
    """`values` is the whole tab as returned by the Sheets API (row 1 first)."""
    kept: list[MlsRow] = []
    for sheet_row, cells in enumerate(values, start=1):
        if sheet_row < first_data_row:
            continue
        parsed = parse_mls_row(cells, sheet_row)
        if parsed is not None and passes_filter(parsed):
            kept.append(parsed)
    return kept
