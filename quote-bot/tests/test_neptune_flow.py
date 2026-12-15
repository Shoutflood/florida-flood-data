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


def run(page, construction="Masonry"):
    return quote_neptune(page, JOB, SampleRules(), construction=construction, logs_dir=Path("/tmp/qb-test-logs"),
                         sleep=lambda s: page.events.append(("sleep", s)))


def test_vacant_lot_is_an_address_rejection_before_any_quote_is_created():
    page = neptune_page(vacant=True)
    with pytest.raises(AddressRejected):
        run(page)
    assert ("click", "OK") not in page.events and ("click", "One Home") not in page.events


def test_a_decline_is_recorded_as_status_declined_not_an_error():
    assert "elevation certificate" in NEPTUNE_DECLINE_MARKERS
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
