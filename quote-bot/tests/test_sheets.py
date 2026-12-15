from quote_bot import sheets
from quote_bot.sheets import PRIVATE_COLUMNS, QUEUE_COLUMNS, RESULTS_COLUMNS, SUMMARY_COLUMNS, row_to_values, values_to_rows
from tests.fakes import fake_store


def test_column_lists_match_the_brief():
    assert len(RESULTS_COLUMNS) == 36 and RESULTS_COLUMNS[0] == "row_id" and RESULTS_COLUMNS[1] == "run_date"
    assert RESULTS_COLUMNS[-2:] == ["status", "notes"]
    assert len(QUEUE_COLUMNS) == 16 and QUEUE_COLUMNS[-1] == "note"
    assert len(PRIVATE_COLUMNS) == 7 and "address" in PRIVATE_COLUMNS
    assert len(SUMMARY_COLUMNS) == 12 and SUMMARY_COLUMNS[-1] == "updated"


def test_row_to_values_orders_and_blanks_missing_and_none():
    values = row_to_values({"b": 2, "a": None, "ignored": 9}, ["a", "b", "c"])
    assert values == ["", 2, ""]


def test_values_to_rows_pads_short_rows():
    rows = values_to_rows([["1", "x"], ["2"]], ["id", "name", "extra"])
    assert rows == [{"id": "1", "name": "x", "extra": ""}, {"id": "2", "name": "", "extra": ""}]


def test_queue_round_trip_and_update():
    store, client = fake_store()
    store.append_queue([{"row_id": "33565-AE-1", "zip": "33565", "bucket": "AE", "status": "pending"}])
    store.append_queue([{"row_id": "33565-X-1", "zip": "33565", "bucket": "X", "status": "pending"}])
    assert [q["row_id"] for q in store.list_queue()] == ["33565-AE-1", "33565-X-1"]
    store.update_queue("33565-X-1", status="used", used_on="2026-12-15")
    rows = store.list_queue()
    assert rows[1]["status"] == "used" and rows[1]["used_on"] == "2026-12-15"
    assert rows[0]["status"] == "pending"
    assert client.tabs[("R", "queue")][2][QUEUE_COLUMNS.index("status")] == "used"


def test_private_rows_are_keyed_by_row_id():
    store, _ = fake_store()
    store.append_private([{"row_id": "33565-AE-1", "address": "1 Oak St", "city": "Seffner", "state": "FL", "zip": "33584"}])
    assert store.get_private("33565-AE-1")["address"] == "1 Oak St"
    assert store.get_private("nope") is None
    assert store.existing_private_addresses() == {"1 oak st, seffner, fl 33584"}


def test_results_append_and_list():
    store, _ = fake_store()
    store.append_result({"row_id": "33565-AE-1", "status": "ok", "wright_nfip": 612})
    rows = store.list_results()
    assert rows[0]["row_id"] == "33565-AE-1" and rows[0]["wright_nfip"] == 612 and rows[0]["notes"] == ""


def test_replace_summary_clears_old_rows():
    store, client = fake_store()
    store.replace_summary([{"level": "county", "key": "Pinellas", "n": 2}])
    store.replace_summary([{"level": "zip", "key": "33565", "n": 1}])
    grid = client.tabs[("R", "summary")]
    assert len(grid) == 2 and grid[1][0] == "zip"


def test_check_headers_names_the_broken_tab():
    good, _ = fake_store()
    assert good.check_headers() == []
    bad, _ = fake_store(headers={"results": list(RESULTS_COLUMNS), "queue": ["row_id", "WRONG"],
                                 "private": list(PRIVATE_COLUMNS), "summary": list(SUMMARY_COLUMNS)})
    problems = bad.check_headers()
    assert len(problems) == 1 and "queue" in problems[0]


def test_read_mls_values_uses_the_lead_tracker_tab():
    store, client = fake_store()
    client.tabs[("M", "📋 Lead Tracker")] = [["title"], ["#", "Contract Date"], ["1", "12/14/2026"]]
    assert store.read_mls_values()[2] == ["1", "12/14/2026"]


def test_results_columns_include_the_pilot_lesson_fields_in_order():
    cols = sheets.RESULTS_COLUMNS
    i = cols.index
    assert i("sqft") < i("rocket_sqft_prefill") < i("neptune_sqft_prefill") < i("county_sqft") < i("sqft_source") < i("stories")
    assert i("construction") < i("construction_source") < i("foundation")
    assert i("neptune_premium") < i("neptune_status") < i("cheapest_overall_carrier")
    assert len(cols) == 36
