"""Open the signed-in Chrome. No passwords here: Matt signs in by hand once with `quote-bot login`."""
from __future__ import annotations

import re
from contextlib import contextmanager
from dataclasses import dataclass

FORBIDDEN_BUTTON_WORDS = ("bind", "submit", "email quote", "email", "send", "resend")
_FORBIDDEN = [re.compile(r"\bbind"), re.compile(r"\bsubmit"), re.compile(r"\bemail"), re.compile(r"\b(re)?send\b")]


class ForbiddenClick(Exception):
    """Raised before any click whose name would bind, submit, email or send."""


def assert_safe_click(name: str) -> None:
    """Refuse any click whose visible text, label or value would bind, submit, email or send."""
    lowered = (name or "").lower()
    for pattern in _FORBIDDEN:
        if pattern.search(lowered):
            raise ForbiddenClick(f"refusing to click {name!r}: quote only, never bind/submit/email/send")


@dataclass
class BrowserSession:
    page: object
    context: object


@contextmanager
def open_browser(cfg):
    """Persistent context on the installed Google Chrome, or CDP when QB_CDP_URL is set."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        if cfg.cdp_url:
            browser = pw.chromium.connect_over_cdp(cfg.cdp_url)
            context = browser.contexts[0] if browser.contexts else browser.new_context()
            page = context.new_page()
            page.set_default_timeout(30_000)
            try:
                yield BrowserSession(page, context)
            finally:
                page.close()
            return

        cfg.chrome_profile_dir.mkdir(parents=True, exist_ok=True)
        try:
            context = pw.chromium.launch_persistent_context(
                str(cfg.chrome_profile_dir),
                channel="chrome",
                headless=cfg.headless,
                viewport={"width": 1400, "height": 1000},
                accept_downloads=False,
            )
        except Exception as exc:  # pragma: no cover - needs a Mac with Chrome
            raise RuntimeError(
                "Could not start Google Chrome. Install Chrome, or start one with --remote-debugging-port "
                "and set QB_CDP_URL. Also close any other Chrome using this profile folder."
            ) from exc
        page = context.pages[0] if context.pages else context.new_page()
        page.set_default_timeout(30_000)
        try:
            yield BrowserSession(page, context)
        finally:
            context.close()
