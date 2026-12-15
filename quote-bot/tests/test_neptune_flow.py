from pathlib import Path

import pytest

from quote_bot.config import SampleRules
from quote_bot.models import QuoteJob
from quote_bot.portals import selectors as S
from quote_bot.portals.common import AddressRejected
from quote_bot.portals.neptune import NEPTUNE_DECLINE_MARKERS, quote_neptune
from tests.fake_page import FakePage

N = S.NEPTUNE
JOB = QuoteJob(row_id="33770-AE-1", address="100 Main St", city="Largo", state="FL", zip="33770", county="Pinellas",
               fema_zone="AE", county_sqft=1381)
PRICE_BODY = "Quote FL6349000777\nOne Home\nNo\n$514.36 Policy Cost\nBind"
DECLINE_BODY = "Quote FL6349000777\nOne Home\nNo\nWe are unable to offer coverage: an elevation certificate is required."


def neptune_page(*, body=PRICE_BODY, sqft="1,048", bind=True, flaky_masonry=False, vacant=False):
    fields = {
        "OK": {"tag": "button", "text": "OK"},
        "One Home": {"tag": "div", "text": "One Home"},
        "Flood Zone": {"value": "AE"}, "Year Built": {"value": "1998"}, "Square Feet": {"value": sqft}, "Stories": {"value": "1"},
        "Producer Name": {},
        "Masonry": {"radio": True, "group": ("Masonry", "Wood Frame"), "flaky": flaky_masonry},
        "Wood Frame": {"radio": True, "group": ("Masonry", "Wood Frame"), "checked": True},
        "Contents Coverage": {"value": "25,000"},
        "10000": {"radio": True},
        "Mobile home": {"tag": "div", "text": "Mobile home"}, "Prior losses": {"tag": "div", "text": "Prior losses"},
        "No": {"tag": "div", "text": "No"},
        "First Name": {}, "Last Name": {}, "Email": {}, "Phone": {},
        "Policy Cost": {"tag": "div", "text": "$514.36 Policy Cost"},
        "Bind": {"tag": "button", "text": "Bind", "present": bind},
    }
    if vacant:
        body = "We may have had issues identifying this property's location"
    page = FakePage(fields, body=body, urls=["https://neptuneflood.com/agent-hub/#/quote/FL6349000777"])
    return page


def run(page, construction="Masonry", **kw):
    return quote_neptune(page, JOB, SampleRules(), construction=construction, logs_dir=Path("/tmp/qb-test-logs"),
                         sleep=lambda s: page.events.append(("sleep", s)), **kw)


def test_vacant_lot_is_an_address_rejection_before_any_quote_is_created():
    page = neptune_page(vacant=True)
    with pytest.raises(AddressRejected):
        run(page)
    assert ("click", "OK") not in page.events and ("click", "One Home") not in page.events


def test_a_decline_is_recorded_as_status_declined_not_an_error():
    assert "elevation certificate is required" in NEPTUNE_DECLINE_MARKERS
    assert "elevation certificate" not in NEPTUNE_DECLINE_MARKERS and "declined" not in NEPTUNE_DECLINE_MARKERS
    page = neptune_page(body=DECLINE_BODY, bind=False)
    result = run(page)
    assert result.status == "declined" and result.premium is None
    assert result.quote_no == "FL6349000777"  # FL6349 prefix accepted: the prefix is not hardcoded
    assert any("declin" in n.lower() for n in result.notes)
    assert ("click", "Bind") not in page.events


def test_masonry_radio_is_read_back_and_clicked_again_when_it_did_not_take():
    page = neptune_page(flaky_masonry=True)
    result = run(page, construction="Masonry")
    assert page.click_counts["Masonry"] == 2 and page.checked["Masonry"] is True
    assert result.premium == 514.36


def test_neptune_enters_the_county_sqft_when_its_prefill_is_off_the_band():
    page = neptune_page(sqft="1,048")
    result = run(page)
    assert ("fill", "Square Feet", "1381") in page.events
    assert result.sqft_prefill == "1,048" and result.sqft == "1381"
    page2 = neptune_page(sqft="1,381")
    result2 = run(page2)
    assert not any(e[:2] == ("fill", "Square Feet") for e in page2.events) and result2.sqft == "1381"


def test_price_is_read_once_the_bind_button_shows_and_bind_is_never_clicked():
    page = neptune_page()
    result = run(page)
    assert result.premium == 514.36 and result.status == "ok" and result.zone == "AE"
    assert ("click", "Bind") not in page.events and ("click", "OK") in page.events and ("click", "One Home") in page.events


def test_optional_elevation_certificate_text_while_the_price_loads_is_not_a_decline():
    """An AE quote page can carry 'Elevation Certificate (optional)' help text before the price settles."""
    polls = {"n": 0}

    def bind_present():
        polls["n"] += 1
        return polls["n"] > 3

    body = ("Quote FL6349000777\nOne Home\nNo\nElevation Certificate (optional)\n"
            "Upload an elevation certificate if you have one. Quotes declined by underwriting show here.\n"
            "$514.36 Policy Cost\nBind")
    page = neptune_page(body=body)
    page.fields["Bind"]["present"] = bind_present
    result = run(page)
    assert result.status == "ok" and result.premium == 514.36


def test_a_real_decline_only_counts_once_the_page_has_had_time_to_price():
    from quote_bot.portals.neptune import DECLINE_GRACE_S, PRICE_POLL_S
    page = neptune_page(body=DECLINE_BODY, bind=False)
    result = run(page)
    assert result.status == "declined"
    polls = [e for e in page.events if e == ("sleep", PRICE_POLL_S)]
    assert len(polls) >= DECLINE_GRACE_S / PRICE_POLL_S


def test_neptune_matches_rockets_square_footage_when_its_own_prefill_is_off_the_band():
    page = neptune_page(sqft="1,048")
    result = run(page, sqft_target=1450)
    assert ("fill", "Square Feet", "1450") in page.events and result.sqft == "1450"
    assert any("1450" in n and "Rocket" in n for n in result.notes)
    # in band: Neptune keeps its own pre-fill even if Rocket's differs
    page = neptune_page(sqft="1,381")
    result = run(page, sqft_target=1450)
    assert not [e for e in page.events if e[0] == "fill" and e[1] == "Square Feet"] and result.sqft == "1381"
