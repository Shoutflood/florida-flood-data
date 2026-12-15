"""Google Sheets access. All gspread calls live in GspreadClient; SheetStore holds the tab logic."""
from __future__ import annotations

from pathlib import Path
from typing import Iterable, Mapping, Protocol

RESULTS_COLUMNS = [
    "row_id", "run_date", "county", "city", "zip", "fema_zone", "zone_subtype", "bfe", "neptune_zone",
    "zone_mismatch", "year_built", "sqft", "rocket_sqft_prefill", "neptune_sqft_prefill", "county_sqft",
    "sqft_source", "stories", "construction", "construction_source", "foundation", "rocket_app_id",
    "wright_nfip", "bankers_nfip", "natgen_nfip", "cheapest_private_carrier", "cheapest_private_premium",
    "all_private", "declined_carriers", "neptune_quote_no", "neptune_premium", "neptune_status",
    "cheapest_overall_carrier", "cheapest_overall_premium", "private_beats_nfip", "status", "notes",
]
QUEUE_COLUMNS = [
    "row_id", "zip", "county", "city", "bucket", "fema_zone", "zone_subtype", "bfe", "year_built", "sqft",
    "source", "priority", "status", "added_on", "used_on", "note",
]
PRIVATE_COLUMNS = ["row_id", "address", "city", "state", "zip", "source_ref", "added_on"]
SUMMARY_COLUMNS = [
    "level", "key", "county", "bucket", "n", "median_nfip", "median_neptune", "median_cheapest_private",
    "share_private_beats_nfip", "top_cheapest_carrier", "top_cheapest_carrier_n", "updated",
]
TAB_COLUMNS = {"results": RESULTS_COLUMNS, "queue": QUEUE_COLUMNS, "private": PRIVATE_COLUMNS, "summary": SUMMARY_COLUMNS}


def col_letter(n: int) -> str:
    """1 -> A, 26 -> Z, 27 -> AA."""
    letters = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def row_to_values(row: Mapping, columns: list[str]) -> list:
    out = []
    for col in columns:
        value = row.get(col)
        out.append("" if value is None else value)
    return out


def values_to_rows(values: Iterable[list], columns: list[str]) -> list[dict]:
    rows = []
    for cells in values:
        cells = list(cells)
        cells += [""] * (len(columns) - len(cells))
        rows.append({col: cells[i] for i, col in enumerate(columns)})
    return rows


def address_key(address: str, city: str, state: str, zip_code: str) -> str:
    return f"{address.strip()}, {city.strip()}, {state.strip()} {zip_code.strip()}".lower()


class SheetsClient(Protocol):
    def values(self, spreadsheet_id: str, a1: str, *, unformatted: bool = False) -> list[list]: ...
    def append(self, spreadsheet_id: str, a1: str, rows: list[list]) -> None: ...
    def update(self, spreadsheet_id: str, a1: str, rows: list[list]) -> None: ...
    def clear(self, spreadsheet_id: str, a1: str) -> None: ...


class GspreadClient:
    """Service-account gspread client. RAW input so dates and ZIPs stay as written."""

    def __init__(self, credentials_path: Path):
        import gspread

        self._gc = gspread.service_account(filename=str(credentials_path))
        self._sheets: dict[str, object] = {}

    def _sheet(self, spreadsheet_id: str):
        if spreadsheet_id not in self._sheets:
            self._sheets[spreadsheet_id] = self._gc.open_by_key(spreadsheet_id)
        return self._sheets[spreadsheet_id]

    def values(self, spreadsheet_id: str, a1: str, *, unformatted: bool = False) -> list[list]:
        params = {"valueRenderOption": "UNFORMATTED_VALUE"} if unformatted else None
        return self._sheet(spreadsheet_id).values_get(a1, params=params).get("values", [])

    def append(self, spreadsheet_id: str, a1: str, rows: list[list]) -> None:
        self._sheet(spreadsheet_id).values_append(
            a1, params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"}, body={"values": rows}
        )

    def update(self, spreadsheet_id: str, a1: str, rows: list[list]) -> None:
        self._sheet(spreadsheet_id).values_update(a1, params={"valueInputOption": "RAW"}, body={"values": rows})

    def clear(self, spreadsheet_id: str, a1: str) -> None:
        self._sheet(spreadsheet_id).values_clear(a1)


class SheetStore:
    def __init__(self, client: SheetsClient, *, results_sheet_id: str, mls_sheet_id: str, mls_tab: str):
        self.client = client
        self.results_sheet_id = results_sheet_id
        self.mls_sheet_id = mls_sheet_id
        self.mls_tab = mls_tab

    @classmethod
    def from_config(cls, cfg) -> "SheetStore":
        return cls(
            GspreadClient(cfg.google_credentials),
            results_sheet_id=cfg.results_sheet_id,
            mls_sheet_id=cfg.mls_sheet_id,
            mls_tab=cfg.mls_tab,
        )

    # -- generic tab helpers -------------------------------------------------
    def _last_col(self, tab: str) -> str:
        return col_letter(len(TAB_COLUMNS[tab]))

    def _rows(self, tab: str, *, unformatted: bool = False) -> list[dict]:
        """unformatted=True returns numbers as numbers (for rows that will be written back), not "3,231"."""
        values = self.client.values(self.results_sheet_id, f"{tab}!A2:{self._last_col(tab)}", unformatted=unformatted)
        return values_to_rows(values, TAB_COLUMNS[tab])

    def _append(self, tab: str, rows: list[Mapping]) -> None:
        if not rows:
            return
        columns = TAB_COLUMNS[tab]
        self.client.append(self.results_sheet_id, f"{tab}!A1", [row_to_values(r, columns) for r in rows])

    def _rewrite(self, tab: str, rows: list[Mapping]) -> None:
        """Replace every data row of a tab (header kept)."""
        last = self._last_col(tab)
        self.client.clear(self.results_sheet_id, f"{tab}!A2:{last}")
        if rows:
            values = [row_to_values(r, TAB_COLUMNS[tab]) for r in rows]
            self.client.update(self.results_sheet_id, f"{tab}!A2:{last}{len(rows) + 1}", values)

    def _update_row(self, tab: str, data_index: int, row: Mapping) -> None:
        sheet_row = data_index + 2  # header is row 1
        columns = TAB_COLUMNS[tab]
        a1 = f"{tab}!A{sheet_row}:{self._last_col(tab)}{sheet_row}"
        self.client.update(self.results_sheet_id, a1, [row_to_values(row, columns)])

    # -- MLS source ------------------------------------------------------------
    def read_mls_values(self) -> list[list[str]]:
        return self.client.values(self.mls_sheet_id, f"'{self.mls_tab}'!A:M")

    # -- queue -----------------------------------------------------------------
    def list_queue(self) -> list[dict]:
        return self._rows("queue")

    def append_queue(self, rows: list[Mapping]) -> None:
        self._append("queue", rows)

    def update_queue(self, row_id: str, **fields) -> None:
        rows = self.list_queue()
        for i, row in enumerate(rows):
            if row["row_id"] == row_id:
                row.update(fields)
                self._update_row("queue", i, row)
                return
        raise KeyError(f"queue row {row_id} not found")

    # -- private ---------------------------------------------------------------
    def list_private(self, *, unformatted: bool = False) -> list[dict]:
        return self._rows("private", unformatted=unformatted)

    def append_private(self, rows: list[Mapping]) -> None:
        self._append("private", rows)

    def get_private(self, row_id: str) -> dict | None:
        for row in self.list_private():
            if row["row_id"] == row_id:
                return row
        return None

    def rewrite_private(self, rows: list[Mapping]) -> None:
        self._rewrite("private", rows)

    def existing_private_addresses(self) -> set[str]:
        return {address_key(r["address"], r["city"], r["state"], str(r["zip"])) for r in self.list_private()}

    # -- results ---------------------------------------------------------------
    def list_results(self, *, unformatted: bool = False) -> list[dict]:
        return self._rows("results", unformatted=unformatted)

    def append_result(self, row: Mapping) -> None:
        self._append("results", [row])

    def rewrite_results(self, rows: list[Mapping]) -> None:
        self._rewrite("results", rows)

    # -- summary ---------------------------------------------------------------
    def replace_summary(self, rows: list[Mapping]) -> None:
        self._rewrite("summary", rows)

    # -- health ----------------------------------------------------------------
    def check_headers(self) -> list[str]:
        problems = []
        for tab, columns in TAB_COLUMNS.items():
            values = self.client.values(self.results_sheet_id, f"{tab}!A1:{col_letter(len(columns))}1")
            header = [str(c) for c in (values[0] if values else [])]
            if header != columns:
                problems.append(f"{tab}: header mismatch; expected {columns}, found {header}")
        return problems
