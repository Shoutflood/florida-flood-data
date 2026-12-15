from quote_bot.models import CarrierQuote as CQ, NeptuneResult, RocketResult
from quote_bot.results import derive, format_premium, zone_bucket


def rocket(*quotes, app_id="RMGA000001", construction="Masonry"):
    return RocketResult(app_id=app_id, year_built="1996", sqft="1497", construction=construction, stories="1",
                        foundation="Slab", quotes=list(quotes))


def test_zone_bucket_groups_the_a_family():
    assert zone_bucket("AE") == "AE" and zone_bucket("A") == "AE" and zone_bucket("AH") == "AE"
    assert zone_bucket("X") == "X" and zone_bucket("x") == "X"
    assert zone_bucket("VE") == "V"
    assert zone_bucket(None) is None and zone_bucket("") is None


def test_format_premium_drops_trailing_zero_cents():
    assert format_premium(341.0) == "341" and format_premium(520.5) == "520.5" and format_premium(5474.49) == "5474.49"


def test_pinellas_x_seed_row():
    r = rocket(CQ("Wright NFIP", 689.0, "W1", False), CQ("Sterling", 184.0, "S1", False),
               CQ("CAT Coverage", 0.0, None, True), CQ("DUAL", None, None, True))
    out = derive(r, NeptuneResult(quote_no="FL6348000001", premium=469.95, zone="X"), fema_zone="X")
    assert out["rocket_app_id"] == "RMGA000001" and out["neptune_quote_no"] == "FL6348000001"
    assert out["wright_nfip"] == 689.0 and out["bankers_nfip"] == "" and out["natgen_nfip"] == ""
    assert out["cheapest_private_carrier"] == "Sterling" and out["cheapest_private_premium"] == 184.0
    assert out["all_private"] == "Sterling:184"
    assert out["declined_carriers"] == "CAT Coverage;DUAL"
    assert out["neptune_premium"] == 469.95 and out["neptune_zone"] == "X"
    assert out["cheapest_overall_carrier"] == "Sterling" and out["cheapest_overall_premium"] == 184.0
    assert out["private_beats_nfip"] == "y" and out["zone_mismatch"] == "n"
    assert out["year_built"] == "1996" and out["sqft"] == "1497" and out["construction"] == "Masonry"
    assert out["stories"] == "1" and out["foundation"] == "Slab"


def test_pinellas_ae_seed_row_nfip_is_cheapest():
    r = rocket(CQ("Wright NFIP", 3231.0, "W1", False), CQ("Sterling", 4931.0, "S1", False))
    out = derive(r, NeptuneResult(premium=5474.49, zone="AE"), fema_zone="AE")
    assert out["cheapest_overall_carrier"] == "Wright NFIP" and out["cheapest_overall_premium"] == 3231.0
    assert out["private_beats_nfip"] == "n"


def test_neptune_can_be_cheapest_overall_but_is_not_cheapest_private():
    r = rocket(CQ("Wright NFIP", 768.0, "W1", False), CQ("Sterling", 2410.0, "S1", False))
    out = derive(r, NeptuneResult(premium=500.0, zone="AE"), fema_zone="X")
    assert out["cheapest_private_carrier"] == "Sterling" and out["cheapest_private_premium"] == 2410.0
    assert out["cheapest_overall_carrier"] == "Neptune" and out["cheapest_overall_premium"] == 500.0
    assert out["private_beats_nfip"] == "y"
    assert out["zone_mismatch"] == "y"


def test_zone_mismatch_compares_buckets_not_strings():
    r = rocket(CQ("Wright NFIP", 612.0, "W1", False))
    assert derive(r, NeptuneResult(premium=514.36, zone="A"), fema_zone="AE")["zone_mismatch"] == "n"
    assert derive(r, NeptuneResult(premium=514.36, zone="AE"), fema_zone="AH")["zone_mismatch"] == "n"
    assert derive(r, NeptuneResult(premium=514.36, zone="AE"), fema_zone="X")["zone_mismatch"] == "y"
    assert derive(r, NeptuneResult(premium=514.36, zone=None), fema_zone="X")["zone_mismatch"] == ""


def test_missing_neptune_leaves_its_columns_blank():
    r = rocket(CQ("Wright NFIP", 612.0, "W1", False), CQ("Sterling", 341.0, "S1", False))
    out = derive(r, None, fema_zone="AE")
    assert out["neptune_premium"] == "" and out["neptune_quote_no"] == "" and out["neptune_zone"] == ""
    assert out["zone_mismatch"] == ""
    assert out["cheapest_overall_carrier"] == "Sterling"


def test_missing_rocket_still_reports_neptune():
    out = derive(None, NeptuneResult(quote_no="FL1", premium=514.36, zone="AE"), fema_zone="AE")
    assert out["wright_nfip"] == "" and out["cheapest_private_carrier"] == "" and out["all_private"] == ""
    assert out["cheapest_overall_carrier"] == "Neptune" and out["cheapest_overall_premium"] == 514.36
    assert out["private_beats_nfip"] == ""


def test_all_three_nfip_carriers_and_private_list_sorted_by_premium():
    r = rocket(CQ("Bankers NFIP", 700.0, "B", False), CQ("NAT GEN NFIP", 710.0, "N", False),
               CQ("Wright NFIP", 689.0, "W", False), CQ("AON Edge", 520.5, "A", False),
               CQ("Sterling", 341.0, "S", False), CQ("Wright FocusFlood", 0.0, None, True))
    out = derive(r, None, fema_zone="AE")
    assert (out["wright_nfip"], out["bankers_nfip"], out["natgen_nfip"]) == (689.0, 700.0, 710.0)
    assert out["all_private"] == "Sterling:341;AON Edge:520.5"
    assert out["declined_carriers"] == "Wright FocusFlood"


def test_derive_records_prefill_sqft_sources_and_neptune_status():
    r = RocketResult(app_id="RMGA1", sqft="1381", sqft_prefill="1,048", sqft_source="county",
                     construction="Masonry", construction_source="assumed",
                     quotes=[CQ("Wright NFIP", 500.0, "W", False)])
    n = NeptuneResult(quote_no="FL6349000002", premium=None, zone="AE", sqft="1381", sqft_prefill="1048", status="declined")
    out = derive(r, n, fema_zone="AE")
    assert out["sqft"] == "1381" and out["rocket_sqft_prefill"] == "1,048" and out["sqft_source"] == "county"
    assert out["construction"] == "Masonry" and out["construction_source"] == "assumed"
    assert out["neptune_sqft_prefill"] == "1048" and out["neptune_status"] == "declined"
    assert out["neptune_premium"] == "" and out["neptune_quote_no"] == "FL6349000002"


def test_derive_defaults_sources_to_portal_and_status_to_ok():
    out = derive(rocket(CQ("Wright NFIP", 500.0, "W", False)), NeptuneResult(premium=400.0, zone="AE"), fema_zone="AE")
    assert out["sqft_source"] == "portal" and out["construction_source"] == "portal" and out["neptune_status"] == "ok"
