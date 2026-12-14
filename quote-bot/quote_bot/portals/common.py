"""Helpers shared by both portal flows: locating, filling with read-back, waiting, login checks."""
from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path

from quote_bot.portals import selectors
from quote_bot.portals.browser import assert_safe_click


class PortalError(Exception):
    def __init__(self, step: str, message: str):
        self.step = step
        super().__init__(f"[{step}] {message}")


class NeedsLogin(Exception):
    """A portal showed its login page. The run stops; Matt signs in by hand."""


class AddressRejected(Exception):
    """The portal would not take this address (no autocomplete match, no building found)."""


def locate(page, spec: tuple[str, str]):
    kind, value = spec
    if kind == "placeholder":
        return page.get_by_placeholder(value)
    if kind == "label":
        return page.get_by_label(value)
    if kind.startswith("role_"):
        return page.get_by_role(kind[len("role_"):], name=value)
    if kind == "text":
        return page.get_by_text(value)
    if kind == "css":
        return page.locator(value)
    raise ValueError(f"unknown selector kind {kind!r}")


def click(page, spec: tuple[str, str], *, name: str | None = None, timeout_ms: int = 15_000) -> None:
    assert_safe_click(name or spec[1])
    locate(page, spec).first.click(timeout=timeout_ms)


def wait_visible(page, spec: tuple[str, str], timeout_ms: int = 30_000) -> None:
    locate(page, spec).first.wait_for(state="visible", timeout=timeout_ms)


def _digits(text: str) -> str:
    return re.sub(r"[^0-9a-z@.]", "", (text or "").lower())


def fill_and_verify(page, spec: tuple[str, str], value: str, *, attempts: int = 2) -> bool:
    """Fill a (React) input, read it back, retry once with slow typing. Brief section 5 step 9."""
    loc = locate(page, spec).first
    for attempt in range(attempts):
        loc.click()
        if attempt == 0:
            loc.fill("")
            loc.fill(value)
        else:
            loc.press("ControlOrMeta+a")
            loc.press("Backspace")
            loc.type(value, delay=25)
        loc.press("Tab")
        time.sleep(0.3)
        if _digits(loc.input_value()) == _digits(value):
            return True
    return False


def read_value(page, spec: tuple[str, str]) -> str | None:
    """Read an input's value or an element's text; None when the element is not there."""
    loc = locate(page, spec).first
    try:
        if loc.count() == 0:
            return None
        try:
            return loc.input_value(timeout=2_000).strip()
        except Exception:
            return loc.inner_text(timeout=2_000).strip()
    except Exception:
        return None


def wait_for_stable_text(target, *, interval_s: float = 2.0, stable_polls: int = 2, timeout_s: float = 60,
                         sleep=time.sleep, clock=time.monotonic) -> str:
    """Poll inner_text until it stops changing for `stable_polls` polls (results lists load in pieces)."""
    deadline = clock() + timeout_s
    last, same = None, 0
    while True:
        try:
            text = target.inner_text()
        except Exception:
            text = ""
        if text == last and text:
            same += 1
            if same >= stable_polls:
                return text
        else:
            same = 0
        last = text
        if clock() >= deadline:
            return text or ""
        sleep(interval_s)


def is_login_page_text(url: str, body_text: str, markers: list[str]) -> bool:
    url_l = (url or "").lower()
    body_l = (body_text or "").lower()
    for marker in markers:
        if marker.startswith(("/", "#")) and marker.lower() in url_l:
            return True
    hits = sum(1 for m in markers if not m.startswith(("/", "#")) and m.lower() in body_l)
    return hits >= 2


def is_login_page(page, portal: str) -> bool:
    try:
        body = page.inner_text("body", timeout=5_000)
    except Exception:
        body = ""
    return is_login_page_text(page.url, body, selectors.LOGIN_MARKERS[portal])


def require_logged_in(page, portal: str) -> None:
    if is_login_page(page, portal):
        raise NeedsLogin(f"{portal} is showing its login page")


def choose_radio_in_group(page, question_spec: tuple[str, str], option_text: str) -> None:
    """Click `option_text` ("No") inside the nearest ancestor of the question that contains it."""
    assert_safe_click(option_text)
    question = locate(page, question_spec).first
    container = question.locator(f"xpath=ancestor::*[.//*[normalize-space()='{option_text}']][1]")
    container.get_by_text(option_text, exact=True).first.click()


def screenshot(page, logs_dir: Path, name: str) -> Path | None:
    folder = Path(logs_dir) / "screens"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{datetime.now():%Y%m%d-%H%M%S}-{name}.png"
    try:
        page.screenshot(path=str(path), full_page=True)
        return path
    except Exception:
        return None


def dump_text(page, logs_dir: Path, name: str) -> Path | None:
    """Save the page text so a parser can be fixed offline. Stays on the Mac (logs/ is git-ignored)."""
    folder = Path(logs_dir) / "pages"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{datetime.now():%Y%m%d-%H%M%S}-{name}.txt"
    try:
        path.write_text(page.inner_text("body"))
        return path
    except Exception:
        return None


def run_step(name: str, page, logs_dir: Path, fn) -> None:
    """Run one named flow step. Login / rejection pass through; anything else becomes PortalError(step)."""
    try:
        fn()
    except (NeedsLogin, AddressRejected, PortalError):
        screenshot(page, logs_dir, f"{name}")
        raise
    except Exception as exc:
        screenshot(page, logs_dir, f"{name}-error")
        raise PortalError(name, f"{type(exc).__name__}: {str(exc).splitlines()[0] if str(exc) else ''}") from exc
