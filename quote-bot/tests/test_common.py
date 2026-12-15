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


# -- element-aware guard, input-only filling, select reading -------------------

class El:
    def __init__(self, tag, text="", aria="", value="", label="", selected_text="", fill_raises=False):
        self.tag, self.text, self.aria, self.value, self.label = tag, text, aria, value, label
        self.selected_text = selected_text
        self.fill_raises = fill_raises

    def describe(self):
        return {"tag": self.tag, "text": self.text, "aria": self.aria, "value": self.value, "title": "",
                "editable": self.tag in ("input", "textarea"), "selected_text": self.selected_text}


class Loc:
    def __init__(self, elements, log):
        self.elements, self.log = elements, log

    @property
    def first(self):
        return Loc(self.elements[:1], self.log)

    def nth(self, i):
        return Loc(self.elements[i:i + 1], self.log)

    def count(self):
        return len(self.elements)

    def _one(self):
        return self.elements[0]

    def evaluate(self, js, arg=None):
        return self._one().describe()

    def click(self, timeout=None):
        self.log.append(("click", self._one()))

    def fill(self, value):
        if self._one().fill_raises:
            raise RuntimeError("Element is not an <input>")
        self._one().value = value
        self.log.append(("fill", value))

    def press(self, key):
        self.log.append(("press", key))

    def type(self, value, delay=None):
        self._one().value = value

    def input_value(self, timeout=None):
        if self._one().tag not in ("input", "textarea", "select"):
            raise RuntimeError("not an input")
        return self._one().value

    def inner_text(self, timeout=None):
        return self._one().text

    def wait_for(self, state=None, timeout=None):
        return None

    def locator(self, sel):
        if sel == "option:checked":
            return Loc([El("option", text=self._one().selected_text)], self.log)
        return self


class Page:
    def __init__(self, by_label=None, by_css=None, by_text=None):
        self.log = []
        self.by_label, self.by_css, self.by_text = by_label or {}, by_css or {}, by_text or {}

    def get_by_label(self, value, exact=False):
        hits = [e for key, els in self.by_label.items() if value.lower() in key.lower() for e in els]
        return Loc(hits, self.log)

    def locator(self, css):
        return Loc(self.by_css.get(css, []), self.log)

    def get_by_text(self, value, exact=False):
        return Loc(self.by_text.get(value, []), self.log)

    def get_by_placeholder(self, value, exact=False):
        return Loc([], self.log)

    def get_by_role(self, role, name=None, exact=False):
        return Loc(self.by_text.get(name, []), self.log)


def test_click_checks_the_real_element_not_the_selector_string():
    from quote_bot.portals.common import click
    page = Page(by_css={"button.go": [El("button", text="Email Quote")]})
    with pytest.raises(ForbiddenClick):
        click(page, ("css", "button.go"), name="address arrow")
    assert page.log == []


def test_click_checks_aria_label_and_value_too():
    from quote_bot.portals.common import click
    page = Page(by_css={"a": [El("button", text="", aria="Bind this policy")], "b": [El("input", value="Send")]})
    with pytest.raises(ForbiddenClick):
        click(page, ("css", "a"), name="icon")
    with pytest.raises(ForbiddenClick):
        click(page, ("css", "b"), name="icon")
    page2 = Page(by_css={"ok": [El("button", text="Get Quotes")]})
    click(page2, ("css", "ok"), name="go")
    assert page2.log == [("click", page2.by_css["ok"][0])]


def test_fill_and_verify_skips_non_inputs_and_fills_the_first_real_input():
    from quote_bot.portals.common import fill_and_verify
    button = El("button", aria="Email Quote")
    box = El("input", label="Email")
    page = Page(by_label={"Email Quote": [button], "Email": [box]})
    assert fill_and_verify(page, ("label", "Email"), "matt@browninsuranceservices.com") is True
    assert ("click", button) not in page.log
    assert box.value == "matt@browninsuranceservices.com"


def test_fill_and_verify_returns_false_without_an_input_match():
    from quote_bot.portals.common import fill_and_verify
    page = Page(by_label={"Email Quote": [El("button", aria="Email Quote")]})
    assert fill_and_verify(page, ("label", "Email"), "x@y.z") is False
    assert page.log == []


def test_fill_and_verify_returns_false_when_fill_raises():
    from quote_bot.portals.common import fill_and_verify
    page = Page(by_label={"Producer Name": [El("input", fill_raises=True)]})
    assert fill_and_verify(page, ("label", "Producer Name"), "Matthew Williams") is False


def test_read_value_returns_selected_option_text_for_selects():
    from quote_bot.portals.common import read_value
    page = Page(by_label={"Construction Type": [El("select", value="2", selected_text="Masonry")]})
    assert read_value(page, ("label", "Construction Type")) == "Masonry"
    page = Page(by_label={"Year Built": [El("input", value="1996")]})
    assert read_value(page, ("label", "Year Built")) == "1996"


def test_run_step_lets_the_run_timeout_through_untouched(tmp_path):
    from quote_bot.portals.common import RunTimeout, run_step

    class P:
        url = "x"

        def screenshot(self, **k):
            return None

    def fn():
        raise RunTimeout("run exceeded 600 s")

    with pytest.raises(RunTimeout):
        run_step("rocket.coverages", P(), tmp_path, fn)


def test_run_step_prefixes_bare_step_names(tmp_path):
    from quote_bot.portals.common import run_step

    class P:
        url = "x"

        def screenshot(self, **k):
            return None

    def fn():
        raise PortalError("coverages", "dwelling limit stayed 205500")

    with pytest.raises(PortalError) as info:
        run_step("rocket.coverages", P(), tmp_path, fn)
    assert info.value.step == "rocket.coverages"


def test_run_step_strips_urls_and_long_text_from_error_messages(tmp_path):
    from quote_bot.portals.common import run_step

    class P:
        url = "x"

        def screenshot(self, **k):
            return None

    def fn():
        raise RuntimeError("Page.goto: net::ERR_NAME_NOT_RESOLVED at https://neptuneflood.com/agent-hub/#/v2/map/"
                           "4638%2520Ossabaw%2520Way%2520Naples%252C%2520FL%252034119\nCall log:\n  - navigating")

    with pytest.raises(PortalError) as info:
        run_step("neptune.open_map", P(), tmp_path, fn)
    message = str(info.value)
    assert "http" not in message and "Ossabaw" not in message and "RuntimeError" in message


def test_wait_for_stable_text_can_require_content():
    from quote_bot.portals.common import wait_for_stable_text

    texts = iter(["Fetching quotes...", "Fetching quotes...", "Fetching quotes...", "Wright NFIP $3,231",
                  "Wright NFIP $3,231\nSterling $4,931", "Wright NFIP $3,231\nSterling $4,931",
                  "Wright NFIP $3,231\nSterling $4,931"])

    class Target:
        def inner_text(self):
            return next(texts)

    ticks = iter(range(0, 200, 2))
    out = wait_for_stable_text(Target(), interval_s=2.0, stable_polls=2, timeout_s=90, sleep=lambda s: None,
                               clock=lambda: next(ticks), require=lambda t: "Sterling" in t)
    assert out == "Wright NFIP $3,231\nSterling $4,931"


def test_guard_words_include_resend_and_email():
    for name in ("Resend", "Email", "email to client"):
        with pytest.raises(ForbiddenClick):
            assert_safe_click(name)
    assert_safe_click("Ascend")  # not a send
