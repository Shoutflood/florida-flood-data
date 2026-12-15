from pathlib import Path

from quote_bot.config import SampleRules
from quote_bot.models import QuoteJob
from quote_bot.portals import selectors as S
from quote_bot.portals.rocket import AFTER_DEDUCTIBLE_PAUSE_S, quote_rocket
from tests.fake_page import FakePage

R = S.ROCKET
BODY = "Results\nWright NFIP\n$612\nQuote W12345\nSterling\n$341\nQuote S77\nCAT Coverage\n$0\nAlerts\n"
JOB = QuoteJob(row_id="33770-AE-1", address="100 Main St", city="Largo", state="FL", zip="33770", county="Pinellas",
               fema_zone="AE", county_sqft=1381)


def rocket_page(*, sqft="1,048", construction="", construction_tag="select", garage=True):
    fields = {
        R["tab_residential_primary"][1]: {"tag": "button", "attrs": {"aria-selected": "true"}},
        R["address_input"][1]: {},
        R["autocomplete_row"][1]: {"tag": "li", "text": "100 Main St, Largo, FL"},
        R["address_go"][1]: {"tag": "button", "text": "→"},
        "Year Built": {"value": "1977"}, "Square Footage": {"value": sqft}, "Stories": {"value": "1"},
        "Construction Type": {"tag": construction_tag, "value": construction, "text": construction},
        "Garage": {"value": "1 car"} if garage else {"present": False},
        "Slab": {"tag": "div", "text": "Slab"},
        "Stairs leading to front door": {"present": False},
        "Dwelling limit": {"value": "205,500"}, "Contents limit": {}, "Dwelling replacement cost": {},
        "Deductible": {"value": "1,000"}, "10,000": {"tag": "div", "text": "10,000"},
        '"No" for All': {"tag": "div", "text": '"No" for All'},
        "Errors": {"tag": "div", "text": "0 Errors"},
        "Get Quotes": {"tag": "button", "text": "Get Quotes"},
        R["results_container"][1]: {"tag": "main", "text": BODY},
        R["result_rows"][1]: {"present": False},
        "Masonry": {"tag": "div", "text": "Masonry"}, "Frame": {"tag": "div", "text": "Frame"},
    }
    page = FakePage(fields, body=BODY, urls=["https://v2.agentportal.rocketmga.com/applications/RMGA000777"])
    page.on_click["10,000"] = lambda p: p.values.__setitem__("Deductible", "10,000")
    page.on_click["Masonry"] = lambda p: p.values.__setitem__("Construction Type", "Masonry")
    return page


def run(page):
    sleeps = []

    def sleep(s):
        sleeps.append(s)
        page.events.append(("sleep", s))

    result = quote_rocket(page, JOB, SampleRules(), logs_dir=Path("/tmp/qb-test-logs"), sleep=sleep)
    return result, sleeps


def test_rocket_enters_the_county_sqft_and_assumes_construction_when_the_portal_leaves_it_blank():
    page = rocket_page(sqft="1,048", construction="")
    result, _ = run(page)
    assert ("fill", "Square Footage", "1381") in page.events
    assert result.sqft == "1381" and result.sqft_prefill == "1,048" and result.sqft_source == "county"
    assert ("select", "Construction Type", "Masonry") in page.events
    assert result.construction == "Masonry" and result.construction_source == "assumed"
    assert any("assumed" in n for n in result.notes) and any("county" in n for n in result.notes)
    assert result.app_id == "RMGA000777" and {q.carrier for q in result.quotes} == {"Wright NFIP", "Sterling", "CAT Coverage"}
    assert result.foundation == "Slab" and result.year_built == "1977"


def test_rocket_accepts_an_in_band_prefill_and_the_portals_own_construction():
    page = rocket_page(sqft="1,497", construction="Frame")
    result, _ = run(page)
    assert not any(e[:2] == ("fill", "Square Footage") for e in page.events)
    assert result.sqft == "1497" and result.sqft_prefill == "1,497" and result.sqft_source == "portal"
    assert not any(e[0] == "select" for e in page.events)
    assert result.construction == "Frame" and result.construction_source == "portal"


def test_rocket_waits_a_second_after_the_deductible_before_no_for_all():
    page = rocket_page()
    _, sleeps = run(page)
    assert AFTER_DEDUCTIBLE_PAUSE_S == 1.0
    events = page.events
    i_ded = events.index(("click", "10,000"))
    i_no = events.index(("click", '"No" for All'))
    assert any(e == ("sleep", 1.0) and i_ded < events.index(e, i_ded) < i_no for e in events[i_ded:i_no])


def test_rocket_copes_with_a_home_that_has_no_garage_or_stairs_fields():
    page = rocket_page(garage=False)
    result, _ = run(page)
    assert result.foundation == "Slab" and result.app_id == "RMGA000777"
    assert all(kind in ("label", "placeholder", "role_tab", "role_button", "text", "css") for kind, _ in page.lookups)


def test_rocket_picks_construction_from_a_custom_dropdown_too():
    page = rocket_page(construction="", construction_tag="div")
    result, _ = run(page)
    i_field = page.events.index(("click", "Construction Type"))
    assert ("click", "Masonry") in page.events[i_field:]
    assert result.construction == "Masonry" and result.construction_source == "assumed"


def test_a_form_without_a_square_footage_field_still_quotes_and_says_so():
    page = rocket_page()
    page.fields["Square Footage"]["present"] = False
    result, _ = run(page)
    assert result.sqft is None and result.sqft_source == "portal"
    assert any("square footage" in n.lower() and "not found" in n.lower() for n in result.notes)
    assert result.quotes  # the run went through to the quotes
