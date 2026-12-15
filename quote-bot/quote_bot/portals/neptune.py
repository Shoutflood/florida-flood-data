"""Neptune agent hub flow (brief section 6). The Bind button is waited for, never clicked."""
from __future__ import annotations

import re
import time
from pathlib import Path

from quote_bot.config import SampleRules
from quote_bot.models import NeptuneResult, QuoteJob
from quote_bot.portals import selectors as S
from quote_bot.portals.common import (
    AddressRejected, PortalError, choose_radio_in_group, click, click_radio_verified, dump_text, fill_and_verify,
    is_login_page, locate, read_value, require_logged_in, run_step, wait_visible,
)
from quote_bot.portals.parse import neptune_map_url, neptune_quote_no_from_url, parse_money
from quote_bot.rules import parse_sqft, sqft_override

N = S.NEPTUNE
QUOTE_URL = re.compile(r"#/quote/\w+")  # FL6348..., FL6349...: do not hardcode the prefix
# Page text that means Neptune will not quote this home (pilot: an AE home needing an elevation certificate).
# Whole phrases only: an AE quote page can carry optional "Elevation Certificate" help text, and a status
# label can say "Declined" about something else, so single words are not enough.
NEPTUNE_DECLINE_MARKERS = ("unable to offer", "cannot offer", "unable to quote", "unable to provide", "we are unable",
                           "not eligible", "ineligible", "does not qualify", "elevation certificate is required",
                           "requires an elevation certificate", "has been declined", "quote declined")
PRICE_POLL_S = 2.0
PRICE_TIMEOUT_S = 60.0
DECLINE_GRACE_S = 6.0  # give the price this long to appear before any text can count as a decline
_COST = re.compile(r"\$\s*[\d,]+(?:\.\d{1,2})?\s*Policy Cost|Policy Cost\s*\$\s*[\d,]+(?:\.\d{1,2})?", re.IGNORECASE)


def construction_spec(rocket_construction: str | None) -> tuple[str, str] | None:
    """Masonry if Rocket said masonry/CBS/block, wood frame if it said frame, else leave Neptune's default."""
    if not rocket_construction:
        return None
    lowered = rocket_construction.lower()
    if any(w in lowered for w in ("mason", "block", "cbs", "concrete", "brick")):
        return N["construction_masonry"]
    if "frame" in lowered or "wood" in lowered:
        return N["construction_frame"]
    return None


def _body(page) -> str:
    try:
        return page.inner_text("body", timeout=5_000) or ""
    except Exception:
        return ""


def _priced(body: str) -> bool:
    m = _COST.search(body or "")
    return bool(m and parse_money(m.group(0)))


def quote_neptune(page, job: QuoteJob, rules: SampleRules, *, construction: str | None, logs_dir: Path,
                  sleep=time.sleep, sqft_target: int | None = None) -> NeptuneResult:
    """sqft_target: the square footage Rocket rated (its pre-fill or the county figure), so that when Neptune's
    own pre-fill is outside 1,200-1,700 both portals end up rating the same building."""
    result = NeptuneResult()

    def open_map():
        page.goto(neptune_map_url(job.address, job.city, job.zip), wait_until="domcontentloaded")
        sleep(3)

    def login_check():
        require_logged_in(page, "neptune")

    def confirm_address():
        issue = locate(page, N["map_issue"]).first
        if issue.count() or N["map_issue"][1].lower() in _body(page).lower():
            raise AddressRejected("Neptune could not place this property (vacant lot or unknown location); no quote created")
        ok = locate(page, N["map_ok"]).first
        try:
            ok.wait_for(state="visible", timeout=30_000)
        except Exception:
            if is_login_page(page, "neptune"):
                require_logged_in(page, "neptune")
            raise AddressRejected("Neptune map did not offer OK for this address")
        click(page, N["map_ok"])

    def choose_product():
        wait_visible(page, N["one_home"], 30_000)
        click(page, N["one_home"])

    def wait_quote_url():
        page.wait_for_url(QUOTE_URL, timeout=60_000)
        result.quote_no = neptune_quote_no_from_url(page.url)
        wait_visible(page, N["producer_name"], 60_000)

    def read_prefill():
        result.zone = read_value(page, N["flood_zone"])
        result.year_built = read_value(page, N["year_built"])
        prefill = read_value(page, N["square_feet"])
        result.sqft_prefill = prefill
        if prefill is None:
            result.notes.append("square feet field not found on this form; left as the portal has it")
        override = sqft_override(prefill, sqft_target or job.county_sqft)
        if override is not None:
            if not fill_and_verify(page, N["square_feet"], str(override), sleep=sleep):
                raise PortalError("read_prefill", f"Square Feet did not keep the figure {override}")
            result.sqft = str(override)
            why = "to match Rocket" if sqft_target else "county figure"
            result.notes.append(f"sqft pre-fill {prefill or 'blank'} outside 1200-1700; entered {override} ({why})")
        else:
            shown = parse_sqft(prefill)
            result.sqft = str(shown) if shown else (prefill or None)
        result.stories = read_value(page, N["stories"])

    def set_fields():
        if not fill_and_verify(page, N["producer_name"], rules.producer_name, sleep=sleep):
            option = locate(page, ("text", rules.producer_name)).first
            if option.count():
                click(page, ("text", rules.producer_name))
            else:
                result.notes.append("producer name did not stick")
        spec = construction_spec(construction)
        if spec is not None:
            if not click_radio_verified(page, spec, sleep=sleep):
                result.notes.append(f"construction radio {spec[1]} did not read back as checked after two clicks")
        else:
            result.notes.append("construction left at Neptune default (none given)")
        if not fill_and_verify(page, N["contents_coverage"], str(rules.contents_limit), sleep=sleep):
            result.notes.append("contents coverage did not read back 0")
        click(page, N["deductible_10000"])
        choose_radio_in_group(page, N["mobile_home_question"], "No")
        choose_radio_in_group(page, N["prior_losses_question"], "No")

    def application():
        for spec, value in (
            (N["first_name"], rules.applicant_first_name(job.county)),
            (N["last_name"], rules.applicant_last_name(job.fema_zone)),
            (N["email"], rules.email),
            (N["phone"], rules.phone),
        ):
            if not fill_and_verify(page, spec, value, sleep=sleep):
                raise PortalError("application", f"{spec[1]!r} did not keep {value!r}")

    def read_price():
        # The Bind button is only a readiness signal and is never clicked. A decline shows instead of a price.
        elapsed = 0.0
        for _ in range(int(PRICE_TIMEOUT_S / PRICE_POLL_S)):
            bind = locate(page, N["bind_button"]).first
            if bind.count() and bind.is_visible():
                break
            if elapsed >= DECLINE_GRACE_S:
                body = _body(page)
                hit = next((m for m in NEPTUNE_DECLINE_MARKERS if m in body.lower()), None)
                if hit and not _priced(body):
                    result.status = "declined"
                    result.notes.append(f"Neptune declined this home ({hit})")
                    dump_text(page, logs_dir, "neptune-declined")
                    return
            sleep(PRICE_POLL_S)
            elapsed += PRICE_POLL_S
        else:
            dump_text(page, logs_dir, "neptune-no-price")
            raise PortalError("read_price", f"neither a price nor a decline appeared within {PRICE_TIMEOUT_S:.0f} s")
        sleep(1)
        premium = None
        label = locate(page, N["policy_cost"]).first
        if label.count():
            for xpath in ("xpath=.", "xpath=..", "xpath=../.."):
                try:
                    premium = parse_money(label.locator(xpath).inner_text(timeout=2_000))
                except Exception:
                    premium = None
                if premium:
                    break
        if not premium:
            m = _COST.search(page.inner_text("body"))
            premium = parse_money(m.group(0)) if m else None
        if not premium:
            dump_text(page, logs_dir, "neptune-quote")
            raise PortalError("read_price", "Policy Cost not found or zero")
        result.premium = premium

    for name, fn in [
        ("open_map", open_map), ("login_check", login_check), ("confirm_address", confirm_address),
        ("choose_product", choose_product), ("wait_quote_url", wait_quote_url), ("read_prefill", read_prefill),
        ("set_fields", set_fields), ("application", application), ("read_price", read_price),
    ]:
        run_step(f"neptune.{name}", page, logs_dir, fn)
    return result
