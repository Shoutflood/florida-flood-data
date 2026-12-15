from quote_bot.models import CarrierQuote as CQ
from quote_bot.portals.parse import (
    KNOWN_CARRIERS, neptune_map_url, neptune_quote_no_from_url, parse_errors_count, parse_money,
    parse_policy_cost, parse_rocket_rows, rocket_app_id_from_url,
)


def test_parse_money_handles_commas_cents_and_zero():
    assert parse_money("$3,231.00") == 3231.0
    assert parse_money("$3,231") == 3231.0
    assert parse_money("$5,474.49") == 5474.49
    assert parse_money("$0") == 0.0
    assert parse_money("Premium: $184 / yr") == 184.0
    assert parse_money("no price yet") is None


def test_known_carriers_cover_the_brief():
    for name in ["Wright NFIP", "Bankers NFIP", "NAT GEN NFIP", "Sterling", "AON Edge", "Wright FocusFlood",
                 "Annex", "Neptune", "CAT Coverage", "Millennial", "Flow Flood", "Beyond Floods", "DUAL"]:
        assert name in KNOWN_CARRIERS


def test_parse_rocket_rows_mixes_quotes_declines_and_alerts():
    rows = [
        "Wright NFIP\n$3,231.00\nQuote ID: WNF-1234567",
        "Sterling\n$4,931\nQuote # STR998877",
        "Wright FocusFlood\n$0\nAlerts (1)",
        "CAT Coverage\n$0\nAlerts",
        "Neptune\nReactivation in Progress",
        "Millennial\nAlerts (2)",
        "Some unrelated footer text",
    ]
    assert parse_rocket_rows(rows) == [
        CQ("Wright NFIP", 3231.0, "WNF-1234567", False),
        CQ("Sterling", 4931.0, "STR998877", False),
        CQ("Wright FocusFlood", 0.0, None, True),
        CQ("CAT Coverage", 0.0, None, True),
        CQ("Neptune", None, None, True),
        CQ("Millennial", None, None, True),
    ]


def test_parse_rocket_rows_is_case_insensitive_and_finds_bare_ids():
    rows = ["NAT GEN NFIP\n$712.00\nNGF2024-0099"]
    assert parse_rocket_rows(rows) == [CQ("NAT GEN NFIP", 712.0, "NGF2024-0099", False)]
    rows = ["aon edge\n$1,050.25\nAE-55512"]
    assert parse_rocket_rows(rows) == [CQ("AON Edge", 1050.25, "AE-55512", False)]


def test_parse_policy_cost():
    assert parse_policy_cost("$514.36 Policy Cost") == 514.36
    assert parse_policy_cost("Policy Cost\n$1,039.65") == 1039.65
    assert parse_policy_cost("-- Policy Cost") is None


def test_neptune_map_url_is_double_encoded():
    url = neptune_map_url("123 Main St", "Seffner", "33584")
    assert url == "https://neptuneflood.com/agent-hub/#/v2/map/123%2520Main%2520St%2520Seffner%252C%2520FL%252033584"
    assert " " not in url and "%20" not in url.replace("%2520", "")


def test_ids_from_urls():
    assert rocket_app_id_from_url("https://v2.agentportal.rocketmga.com/applications/RMGA123456?tab=1") == "RMGA123456"
    assert rocket_app_id_from_url("https://v2.agentportal.rocketmga.com/") is None
    assert neptune_quote_no_from_url("https://neptuneflood.com/agent-hub/#/quote/FL6348ABC12345") == "FL6348ABC12345"
    assert neptune_quote_no_from_url("https://neptuneflood.com/agent-hub/#/v2/map/x") is None


def test_parse_errors_count():
    assert parse_errors_count("Errors 0") == 0
    assert parse_errors_count("Errors (2)") == 2
    assert parse_errors_count("3 Errors") == 3
    assert parse_errors_count("Errors") is None


def test_split_by_carriers_recovers_rows_from_a_page_dump():
    from quote_bot.portals.parse import split_by_carriers
    page = ("Quotes for RMGA000001\nWright NFIP\n$3,231.00\nQuote ID: WNF-1\nSterling\n$4,931\nSTR-2\n"
            "CAT Coverage\n$0\nAlerts\nNeptune\nReactivation in Progress\nFooter © Rocket")
    blocks = split_by_carriers(page)
    assert [b.splitlines()[0] for b in blocks] == ["Wright NFIP", "Sterling", "CAT Coverage", "Neptune"]
    assert parse_rocket_rows(blocks)[1] == CQ("Sterling", 4931.0, "STR-2", False)
    assert parse_rocket_rows(blocks)[3].declined is True


def test_parse_rocket_rows_dedupes_nested_matches_keeping_the_quoted_one():
    rows = ["Sterling", "Sterling\n$4,931\nQuote # STR998877", "Sterling", "DUAL", "DUAL\nAlerts"]
    assert parse_rocket_rows(rows) == [CQ("Sterling", 4931.0, "STR998877", False), CQ("DUAL", None, None, True)]
