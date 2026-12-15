import pytest

from quote_bot.pilot_import import PilotImportError, import_pilot, normalize_header, parse_pilot_csv, to_rows
from tests.fakes import fake_store

CSV = """County,City,Zip,Zone Type,BFE,Year Built,Sq Ft,Stories,Construction,Address,Wright NFIP,Sterling,AON Edge,Neptune,Neptune Quote No,Notes
Pinellas,Largo,33770,AE,10,1977,"1,304",1,Masonry,100 Main St,"$3,231","$4,931",,5474.49,FL6348000011,
Pinellas,Largo,33770,X,,1996,1497,1,Masonry,200 Dry Rd,689,184,250,469.95,FL6349000012,
Hillsborough,Seffner,33584,X?,,2001,1400,1,Frame,300 Edge Ln,768,2410,,1039.65,FL6348000013,zone line
Polk,Lakeland,33801,AE*,,1985,1500,1,Masonry,400 Oak St,900,,,declined,,carriers rated AE
"""


def test_normalize_header_maps_common_spellings():
    assert normalize_header("Zone Type") == "zone_type"
    assert normalize_header("Sq Ft") == "sqft" and normalize_header("Square Feet") == "sqft"
    assert normalize_header("Year Built") == "year_built"
    assert normalize_header("Wright NFIP") == "wright_nfip" and normalize_header("Neptune") == "neptune_premium"
    assert normalize_header("AON Edge") == "aon_edge" and normalize_header("Neptune Quote No") == "neptune_quote_no"
    assert normalize_header("Something Odd") == "something_odd"


def test_parse_skips_questionable_zones_and_reports_them():
    rows, report = parse_pilot_csv(CSV)
    assert [r["zone_type"] for r in rows] == ["AE", "X"]
    assert report.skipped == 2 and report.unmapped == []
    assert report.read == 4


def test_parse_refuses_without_the_required_columns():
    with pytest.raises(PilotImportError) as exc:
        parse_pilot_csv("City,Address\nLargo,1 Main St\n")
    assert "county" in str(exc.value) and "zip" in str(exc.value) and "zone_type" in str(exc.value)


def test_to_rows_builds_result_and_private_rows_through_derive():
    rows, _ = parse_pilot_csv(CSV)
    results, private = to_rows(rows, today="2026-12-15", pilot_date="2026-12-14")
    assert [r["row_id"] for r in results] == ["PILOT-001", "PILOT-002"]
    ae = results[0]
    assert ae["county"] == "Pinellas" and ae["zip"] == "33770" and ae["fema_zone"] == "AE" and ae["bfe"] == "10"
    assert ae["year_built"] == "1977" and ae["sqft"] == "1304" and ae["construction"] == "Masonry"
    assert ae["wright_nfip"] == 3231.0 and ae["cheapest_private_carrier"] == "Sterling" and ae["cheapest_private_premium"] == 4931.0
    assert ae["neptune_premium"] == 5474.49 and ae["neptune_quote_no"] == "FL6348000011" and ae["neptune_status"] == "ok"
    assert ae["cheapest_overall_carrier"] == "Wright NFIP" and ae["private_beats_nfip"] == "n"
    assert ae["status"] == "ok" and ae["run_date"] == "2026-12-14" and "pilot" in ae["notes"].lower()
    x = results[1]
    assert x["all_private"] == "Sterling:184;AON Edge:250" and x["private_beats_nfip"] == "y"
    assert "address" not in ae and private[0] == {
        "row_id": "PILOT-001", "address": "100 Main St", "city": "Largo", "state": "FL", "zip": "33770",
        "source_ref": "pilot:2026-12-14:2", "added_on": "2026-12-15"}


def test_to_rows_marks_a_neptune_decline():
    rows, _ = parse_pilot_csv("County,Zip,Zone Type,Wright NFIP,Neptune\nPolk,33801,AE,900,declined\n")
    results, _ = to_rows(rows, today="2026-12-15", pilot_date="2026-12-14")
    assert results[0]["neptune_status"] == "declined" and results[0]["neptune_premium"] == ""


def test_import_replaces_seed_and_earlier_pilot_rows_but_keeps_bot_rows():
    store, _ = fake_store()
    store.append_result({"row_id": "seed-1", "status": "ok"})
    store.append_result({"row_id": "33584-AE-1", "status": "ok"})
    store.append_result({"row_id": "PILOT-001", "status": "ok", "county": "Old"})
    store.append_private([{"row_id": "33584-AE-1", "address": "20 River Rd", "city": "SEFFNER", "state": "FL", "zip": "33584"},
                          {"row_id": "PILOT-001", "address": "old", "city": "", "state": "FL", "zip": "1"}])
    report = import_pilot(store, CSV, today="2026-12-15", pilot_date="2026-12-14")
    ids = [r["row_id"] for r in store.list_results()]
    assert ids == ["33584-AE-1", "PILOT-001", "PILOT-002"]
    assert store.list_results()[1]["county"] == "Pinellas"
    assert [p["row_id"] for p in store.list_private()] == ["33584-AE-1", "PILOT-001", "PILOT-002"]
    assert report.imported == 2 and report.skipped == 2 and report.replaced == 2


def test_hand_typed_notes_are_scrubbed_of_addresses_before_they_reach_results():
    csv_text = (
        "County,City,Zip,Zone Type,Address,Wright NFIP,Neptune,Notes\n"
        "Pinellas,Largo,33770,AE,100 Main St,3231,5474.49,Owner Jane Doe at 100 Main St in Largo; neighbor 102 Main Street flooded\n"
    )
    rows, _ = parse_pilot_csv(csv_text)
    results, private = to_rows(rows, today="2026-12-15", pilot_date="2026-12-14")
    note = results[0]["notes"]
    assert "100 Main St" not in note and "102 Main Street" not in note and "Largo" not in note
    assert "<addr>" in note and "Hand pilot" in note
    assert private[0]["address"] == "100 Main St"


def test_two_headers_for_the_same_column_prefer_the_exact_name_or_refuse():
    both = "County,Zip,Zone Type,FEMA Zone,Wright NFIP\nPinellas,33770,X?,X,689\n"
    rows, report = parse_pilot_csv(both)
    assert rows == [] and report.skipped == 1  # Zone Type (the exact column) wins, so the X? skip rule fires
    assert any("FEMA Zone" in u for u in report.ignored_headers)
    neither = "County,Zip,Zone,FEMA Zone,Wright NFIP\nPinellas,33770,X,X,689\n"
    with pytest.raises(PilotImportError, match="Zone"):
        parse_pilot_csv(neither)


def test_import_keeps_the_bot_rows_numbers_as_numbers():
    store, client = fake_store()
    client.formatted_numbers = True
    store.append_result({"row_id": "33584-AE-1", "wright_nfip": 3231, "bfe": 8.5, "zip": "33584", "status": "ok"})
    import_pilot(store, CSV, today="2026-12-15", pilot_date="2026-12-14")
    header = client.tabs[("R", "results")][0]
    bot = next(r for r in client.tabs[("R", "results")][1:] if r[0] == "33584-AE-1")
    assert bot[header.index("wright_nfip")] == 3231 and bot[header.index("bfe")] == 8.5
