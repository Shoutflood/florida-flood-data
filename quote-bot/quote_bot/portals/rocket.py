"""RocketFlood agent portal flow (brief section 5). Quote only: no Bind, Submit, Email or Send."""
from __future__ import annotations

import re
import time
from pathlib import Path

from quote_bot.config import SampleRules
from quote_bot.models import QuoteJob, RocketResult
from quote_bot.portals import selectors as S
from quote_bot.portals.common import (
    AddressRejected, PortalError, assert_safe_click, choose_option, click, dump_text, fill_and_verify, locate,
    read_value, require_logged_in, run_step, wait_for_stable_text, wait_visible,
)
from quote_bot.portals.parse import (
    KNOWN_CARRIERS, parse_errors_count, parse_rocket_rows, rocket_app_id_from_url, split_by_carriers,
)
from quote_bot.rules import effective_construction, parse_sqft, sqft_override

R = S.ROCKET
APP_URL = re.compile(r"/applications/RMGA\d+")
CARRIER_RE = re.compile("|".join(re.escape(c) for c in KNOWN_CARRIERS), re.IGNORECASE)
AFTER_DEDUCTIBLE_PAUSE_S = 1.0  # pilot: "No" for All right after the deductible pick did not always register


def _fill_required(page, spec, value: str, step: str, sleep=time.sleep) -> None:
    if not fill_and_verify(page, spec, str(value), sleep=sleep):
        raise PortalError(step, f"{spec[1]!r} did not keep the value {value!r} after two tries")


def _counter_text(page) -> str:
    loc = locate(page, R["errors_counter"]).first
    if loc.count() == 0:
        return ""
    for xpath in ("xpath=.", "xpath=..", "xpath=../.."):
        try:
            text = loc.locator(xpath).inner_text(timeout=2_000)
        except Exception:
            continue
        if parse_errors_count(text) is not None:
            return text
    return ""


def quote_rocket(page, job: QuoteJob, rules: SampleRules, *, logs_dir: Path, sleep=time.sleep) -> RocketResult:
    """Every field is found by its label (the form changes shape by home), never by position."""
    result = RocketResult()

    def open_dashboard():
        page.goto(S.ROCKET_URL, wait_until="domcontentloaded")
        try:
            page.wait_for_load_state("networkidle", timeout=30_000)
        except Exception:
            pass

    def login_check():
        require_logged_in(page, "rocket")

    def enter_address():
        tab = locate(page, R["tab_residential_primary"]).first
        if tab.count() and tab.is_visible() and tab.get_attribute("aria-selected") != "true":
            click(page, R["tab_residential_primary"])
        box = locate(page, R["address_input"]).first
        box.wait_for(state="visible", timeout=30_000)
        box.click()
        box.fill("")
        box.type(f"{job.address}, {job.city}, {job.state} {job.zip}", delay=30)
        rows = locate(page, R["autocomplete_row"])
        try:
            rows.first.wait_for(state="visible", timeout=15_000)
        except Exception:
            raise AddressRejected("RocketFlood offered no autocomplete match for this address")
        assert_safe_click("autocomplete row")
        rows.first.click()
        click(page, R["address_go"], name="address arrow")

    def wait_property_data():
        page.wait_for_url(APP_URL, timeout=90_000)
        result.app_id = rocket_app_id_from_url(page.url)
        loading = locate(page, R["property_loading"]).first
        try:
            loading.wait_for(state="hidden", timeout=90_000)
        except Exception:
            pass
        wait_visible(page, R["first_name"], 60_000)

    def client_info():
        _fill_required(page, R["first_name"], rules.applicant_first_name(job.county), "client_info", sleep)
        _fill_required(page, R["last_name"], rules.applicant_last_name(job.fema_zone), "client_info", sleep)
        _fill_required(page, R["email"], rules.email, "client_info", sleep)
        _fill_required(page, R["phone"], rules.phone, "client_info", sleep)

    def property_info():
        result.year_built = read_value(page, R["year_built"])
        prefill = read_value(page, R["square_footage"])
        result.sqft_prefill = prefill
        if prefill is None:
            result.notes.append("square footage field not found on this form; left as the portal has it")
        override = sqft_override(prefill, job.county_sqft)
        if override is not None:
            _fill_required(page, R["square_footage"], str(override), "property_info", sleep)
            result.sqft, result.sqft_source = str(override), "county"
            result.notes.append(f"sqft pre-fill {prefill or 'blank'} outside 1200-1700; entered county figure {override}")
        else:
            shown = parse_sqft(prefill)
            result.sqft = str(shown) if shown else (prefill or None)
        raw = read_value(page, R["construction_type"])
        value, source = effective_construction(raw, job.county)
        if source == "assumed":
            if not choose_option(page, R["construction_type"], value, sleep=sleep):
                result.notes.append(f"construction {value} could not be confirmed on Rocket; check the field")
            result.notes.append(f"construction assumed {value} (Rocket left it blank; {job.county} rule)")
        result.construction, result.construction_source = value, source
        result.stories = read_value(page, R["stories"])
        click(page, R["foundation_slab"])
        result.foundation = rules.foundation
        stairs = read_value(page, R["stairs"])  # only exists after Slab, and not on every home
        if stairs not in (None, "", "0"):
            fill_and_verify(page, R["stairs"], "0", sleep=sleep)

    def coverages():
        _fill_required(page, R["dwelling_limit"], str(rules.dwelling_limit), "coverages", sleep)
        _fill_required(page, R["contents_limit"], str(rules.contents_limit), "coverages", sleep)
        _fill_required(page, R["replacement_cost"], str(rules.replacement_cost), "coverages", sleep)
        for _ in range(2):
            click(page, R["deductible_dropdown"])
            click(page, R["deductible_10000"])
            sleep(0.5)
            shown = read_value(page, R["deductible_dropdown"]) or ""
            if "10000" in shown.replace(",", "").replace("$", ""):
                break
        else:
            result.notes.append("deductible read-back did not show 10,000")

    def underwriting():
        sleep(AFTER_DEDUCTIBLE_PAUSE_S)
        click(page, R["no_for_all"])

    def errors_zero():
        sleep(1)
        count = parse_errors_count(_counter_text(page))
        if count is None:
            result.notes.append("errors counter not found")
        elif count > 0:
            raise PortalError("errors_zero", f"Errors counter reads {count}")

    def get_quotes():
        click(page, R["get_quotes"])

    def read_results():
        try:
            page.get_by_text(CARRIER_RE).first.wait_for(state="visible", timeout=90_000)
        except Exception:
            dump_text(page, logs_dir, "rocket-results-empty")
            raise PortalError("read_results", "no carrier name appeared within 90 s of Get Quotes")
        sleep(3)
        container = locate(page, R["results_container"]).first
        target = container if container.count() else page.locator("body")
        stable = wait_for_stable_text(target, interval_s=3.0, stable_polls=2, timeout_s=90, sleep=sleep,
                                      require=lambda t: CARRIER_RE.search(t) is not None)
        rows = locate(page, R["result_rows"])
        texts = []
        try:
            n = min(rows.count(), 40)
            texts = [rows.nth(i).inner_text(timeout=2_000) for i in range(n)]
        except Exception:
            texts = []
        quotes = parse_rocket_rows(texts) if texts else []
        if not quotes:
            quotes = parse_rocket_rows(split_by_carriers(stable or page.inner_text("body")))
        if not quotes:
            dump_text(page, logs_dir, "rocket-results")
            raise PortalError("read_results", "no carrier rows recognized on the results page")
        result.quotes = quotes

    for name, fn in [
        ("open_dashboard", open_dashboard), ("login_check", login_check), ("enter_address", enter_address),
        ("wait_property_data", wait_property_data), ("client_info", client_info), ("property_info", property_info),
        ("coverages", coverages), ("underwriting", underwriting), ("errors_zero", errors_zero),
        ("get_quotes", get_quotes), ("read_results", read_results),
    ]:
        run_step(f"rocket.{name}", page, logs_dir, fn)
    return result
