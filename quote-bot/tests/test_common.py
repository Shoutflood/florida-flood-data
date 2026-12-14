import pytest

from quote_bot.portals import selectors
from quote_bot.portals.browser import FORBIDDEN_BUTTON_WORDS, ForbiddenClick, assert_safe_click
from quote_bot.portals.common import AddressRejected, NeedsLogin, PortalError, is_login_page_text, locate


def test_forbidden_clicks_cover_bind_submit_email_and_send():
    for word in ("bind", "submit", "email quote", "send"):
        assert word in FORBIDDEN_BUTTON_WORDS
    for name in ("Bind", "BIND NOW", "Submit Application", "Email Quote", "Send", "Send to client"):
        with pytest.raises(ForbiddenClick):
            assert_safe_click(name)
    for name in ("Get Quotes", "OK", "One Home", "Slab", '"No" for All', "10,000"):
        assert_safe_click(name)


def test_login_detection_by_url_or_body():
    markers = selectors.LOGIN_MARKERS["rocket"]
    assert is_login_page_text("https://v2.agentportal.rocketmga.com/login", "", markers)
    assert is_login_page_text("https://x/", "Welcome back\nEmail\nPassword\nSign In", markers)
    assert not is_login_page_text("https://v2.agentportal.rocketmga.com/applications/RMGA1", "Coverages\nGet Quotes", markers)
    neptune = selectors.LOGIN_MARKERS["neptune"]
    assert is_login_page_text("https://neptuneflood.com/agent-hub/#/login", "", neptune)
    assert not is_login_page_text("https://neptuneflood.com/agent-hub/#/quote/FL1", "Policy Cost", neptune)


def test_selector_specs_are_well_formed():
    kinds = {"placeholder", "label", "role_button", "role_tab", "text", "css", "role_radio", "role_option"}
    for table in (selectors.ROCKET, selectors.NEPTUNE):
        for name, spec in table.items():
            assert isinstance(spec, tuple) and len(spec) == 2, name
            assert spec[0] in kinds, (name, spec)
            assert isinstance(spec[1], str) and spec[1], name
    for key in ("address_input", "autocomplete_row", "address_go", "first_name", "last_name", "email", "phone",
                "foundation_slab", "dwelling_limit", "contents_limit", "replacement_cost", "deductible_dropdown",
                "deductible_10000", "no_for_all", "errors_counter", "get_quotes", "result_rows"):
        assert key in selectors.ROCKET, key
    for key in ("map_ok", "one_home", "producer_name", "construction_masonry", "construction_frame",
                "contents_coverage", "deductible_10000", "mobile_home_no", "prior_losses_no", "first_name",
                "last_name", "email", "phone", "policy_cost", "bind_button", "flood_zone"):
        assert key in selectors.NEPTUNE, key
    assert "bind" not in selectors.ROCKET and all("click" not in k for k in selectors.NEPTUNE)


class FakePage:
    def __init__(self):
        self.calls = []

    def get_by_placeholder(self, value, exact=False):
        self.calls.append(("placeholder", value)); return "L"

    def get_by_label(self, value, exact=False):
        self.calls.append(("label", value)); return "L"

    def get_by_role(self, role, name=None, exact=False):
        self.calls.append((f"role_{role}", name)); return "L"

    def get_by_text(self, value, exact=False):
        self.calls.append(("text", value)); return "L"

    def locator(self, value):
        self.calls.append(("css", value)); return "L"


def test_locate_dispatches_each_kind():
    page = FakePage()
    for spec in (("placeholder", "Enter Address"), ("label", "First Name"), ("role_button", "Get Quotes"),
                 ("role_tab", "Residential Primary"), ("role_radio", "10000"), ("role_option", "10,000"),
                 ("text", "Slab"), ("css", ".row")):
        assert locate(page, spec) == "L"
    assert page.calls == [("placeholder", "Enter Address"), ("label", "First Name"), ("role_button", "Get Quotes"),
                          ("role_tab", "Residential Primary"), ("role_radio", "10000"), ("role_option", "10,000"),
                          ("text", "Slab"), ("css", ".row")]


def test_error_types_carry_a_step():
    err = PortalError("coverages", "dwelling limit stayed 205500")
    assert err.step == "coverages" and "205500" in str(err)
    assert issubclass(NeedsLogin, Exception) and issubclass(AddressRejected, Exception)


def test_wait_for_stable_text_returns_once_text_stops_changing():
    from quote_bot.portals.common import wait_for_stable_text

    texts = iter(["Wright", "Wright\nSterling", "Wright\nSterling\nAnnex", "Wright\nSterling\nAnnex",
                  "Wright\nSterling\nAnnex"])

    class Target:
        def inner_text(self):
            return next(texts)

    slept = []
    ticks = iter(range(0, 100, 2))
    out = wait_for_stable_text(Target(), interval_s=2.0, stable_polls=2, timeout_s=60,
                               sleep=slept.append, clock=lambda: next(ticks))
    assert out == "Wright\nSterling\nAnnex"
    assert slept == [2.0, 2.0, 2.0, 2.0]


def test_wait_for_stable_text_gives_up_at_the_deadline():
    from quote_bot.portals.common import wait_for_stable_text

    n = iter(range(1000))

    class Target:
        def inner_text(self):
            return f"loading {next(n)}"

    ticks = iter(range(0, 1000, 10))
    out = wait_for_stable_text(Target(), interval_s=1.0, stable_polls=2, timeout_s=30,
                               sleep=lambda s: None, clock=lambda: next(ticks))
    assert out.startswith("loading")


def test_construction_spec_maps_rocket_wording_to_neptune_radios():
    from quote_bot.portals import selectors
    from quote_bot.portals.neptune import construction_spec
    assert construction_spec("Masonry") == selectors.NEPTUNE["construction_masonry"]
    assert construction_spec("Concrete Block / CBS") == selectors.NEPTUNE["construction_masonry"]
    assert construction_spec("Frame") == selectors.NEPTUNE["construction_frame"]
    assert construction_spec("Wood Frame") == selectors.NEPTUNE["construction_frame"]
    assert construction_spec(None) is None and construction_spec("Other") is None
