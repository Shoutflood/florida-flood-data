"""Neptune agent hub flow (brief section 6). The Bind button is waited for, never clicked."""
from __future__ import annotations

import re
import time
from pathlib import Path

from quote_bot.config import SampleRules
from quote_bot.models import NeptuneResult, QuoteJob
from quote_bot.portals import selectors as S
from quote_bot.portals.common import (
    AddressRejected, PortalError, choose_radio_in_group, click, dump_text, fill_and_verify, is_login_page, locate,
    read_value, require_logged_in, run_step, wait_visible,
)
from quote_bot.portals.parse import neptune_map_url, neptune_quote_no_from_url, parse_money

N = S.NEPTUNE
QUOTE_URL = re.compile(r"#/quote/FL\w+")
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


def quote_neptune(page, job: QuoteJob, rules: SampleRules, *, construction: str | None, logs_dir: Path) -> NeptuneResult:
    result = NeptuneResult()

    def open_map():
        page.goto(neptune_map_url(job.address, job.city, job.zip), wait_until="domcontentloaded")
        time.sleep(3)

    def login_check():
        require_logged_in(page, "neptune")

    def confirm_address():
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
        result.sqft = read_value(page, N["square_feet"])
        result.stories = read_value(page, N["stories"])

    def set_fields():
        if not fill_and_verify(page, N["producer_name"], rules.producer_name):
            option = locate(page, ("text", rules.producer_name)).first
            if option.count():
                click(page, ("text", rules.producer_name))
            else:
                result.notes.append("producer name did not stick")
        spec = construction_spec(construction)
        if spec is not None:
            click(page, spec)
        else:
            result.notes.append("construction left at Neptune default (Rocket gave none)")
        if not fill_and_verify(page, N["contents_coverage"], str(rules.contents_limit)):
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
            if not fill_and_verify(page, spec, value):
                raise PortalError("application", f"{spec[1]!r} did not keep {value!r}")

    def read_price():
        wait_visible(page, N["bind_button"], 60_000)  # only a readiness signal; never clicked
        time.sleep(1)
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
