"""In-memory stand-ins for the Sheets client so store logic is tested without Google."""
from __future__ import annotations

import re

from quote_bot import sheets

_RANGE = re.compile(r"^'?(?P<tab>[^'!]+)'?!(?P<start>[A-Z]+)(?P<row>\d+)?(?::(?P<end>[A-Z]+)(?P<erow>\d+)?)?$")


class FakeClient:
    """Implements the SheetsClient protocol over dict-of-lists. Keyed by (spreadsheet_id, tab)."""

    def __init__(self, headers: dict[str, list[str]] | None = None, results_id: str = "R", mls_id: str = "M"):
        self.results_id = results_id
        self.mls_id = mls_id
        self.tabs: dict[tuple[str, str], list[list]] = {}
        self.formatted_numbers = False  # True: plain reads return numbers the way the API formats them ("3,231")
        self.reads: list[tuple[str, bool]] = []
        headers = headers if headers is not None else {
            "results": list(sheets.RESULTS_COLUMNS),
            "queue": list(sheets.QUEUE_COLUMNS),
            "private": list(sheets.PRIVATE_COLUMNS),
            "summary": list(sheets.SUMMARY_COLUMNS),
        }
        for tab, header in headers.items():
            self.tabs[(results_id, tab)] = [list(header)]

    def _parse(self, a1: str):
        m = _RANGE.match(a1)
        assert m, a1
        return m.group("tab"), int(m.group("row") or 1), m.group("erow")

    def values(self, spreadsheet_id: str, a1: str, *, unformatted: bool = False) -> list[list]:
        tab, start_row, _ = self._parse(a1)
        self.reads.append((a1, unformatted))
        rows = self.tabs.get((spreadsheet_id, tab), [])
        out = [list(r) for r in rows[start_row - 1:]]
        if self.formatted_numbers and not unformatted:
            out = [[f"{v:,}" if isinstance(v, (int, float)) and not isinstance(v, bool) else v for v in r] for r in out]
        return out

    def append(self, spreadsheet_id: str, a1: str, rows: list[list]) -> None:
        tab, _, _ = self._parse(a1)
        self.tabs.setdefault((spreadsheet_id, tab), []).extend(list(r) for r in rows)

    def update(self, spreadsheet_id: str, a1: str, rows: list[list]) -> None:
        tab, start_row, _ = self._parse(a1)
        grid = self.tabs.setdefault((spreadsheet_id, tab), [])
        for offset, row in enumerate(rows):
            idx = start_row - 1 + offset
            while len(grid) <= idx:
                grid.append([])
            grid[idx] = list(row)

    def clear(self, spreadsheet_id: str, a1: str) -> None:
        tab, start_row, _ = self._parse(a1)
        grid = self.tabs.get((spreadsheet_id, tab), [])
        del grid[start_row - 1:]


def fake_store(headers: dict[str, list[str]] | None = None) -> tuple[sheets.SheetStore, FakeClient]:
    client = FakeClient(headers)
    store = sheets.SheetStore(client, results_sheet_id="R", mls_sheet_id="M", mls_tab="📋 Lead Tracker")
    return store, client
