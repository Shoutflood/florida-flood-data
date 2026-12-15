"""Helpers shared by both portal flows: locating, filling with read-back, waiting, login checks."""
from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path

from quote_bot.portals import selectors
from quote_bot.portals.browser import ForbiddenClick, assert_safe_click


class PortalError(Exception):
    def __init__(self, step: str, message: str):
        self.step = step
        self.message = message
        super().__init__(message)

    def __str__(self) -> str:
        return f"[{self.step}] {self.message}"


class RunTimeout(BaseException):
    """Raised by the run's alarm. A BaseException so no step handler can swallow it."""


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


_DESCRIBE_JS = """e => ({
  tag: (e.tagName || '').toLowerCase(),
  text: ((e.innerText !== undefined ? e.innerText : e.textContent) || '').trim().slice(0, 200),
  aria: e.getAttribute ? (e.getAttribute('aria-label') || '') : '',
  value: (e.value !== undefined && e.value !== null) ? String(e.value).slice(0, 200) : '',
  title: e.getAttribute ? (e.getAttribute('title') || '') : '',
  editable: ['input', 'textarea'].includes((e.tagName || '').toLowerCase()) || e.isContentEditable === true,
  selected_text: ((e.tagName || '').toLowerCase() === 'select' && e.selectedOptions && e.selectedOptions.length)
    ? (e.selectedOptions[0].text || '') : ''
})"""


def describe(locator) -> dict:
    """Tag, text, aria-label, value and title of the first matching element (empty dict on failure)."""
    try:
        return locator.evaluate(_DESCRIBE_JS) or {}
    except Exception:
        return {}


def click(page, spec: tuple[str, str], *, name: str | None = None, timeout_ms: int = 15_000) -> None:
    """Click after checking the real element: its text, aria-label, value and title must all be safe."""
    assert_safe_click(name or spec[1])
    target = locate(page, spec).first
    info = describe(target)
    for field in ("text", "aria", "value", "title"):
        assert_safe_click(str(info.get(field) or ""))
    target.click(timeout=timeout_ms)


def wait_visible(page, spec: tuple[str, str], timeout_ms: int = 30_000) -> None:
    locate(page, spec).first.wait_for(state="visible", timeout=timeout_ms)


def _digits(text: str) -> str:
    return re.sub(r"[^0-9a-z@.]", "", (text or "").lower())


def _first_input(locator, limit: int = 6):
    """The first match that is really an input/textarea/contenteditable; labels match by substring."""
    try:
        n = min(locator.count(), limit)
    except Exception:
        return None
    for i in range(n):
        candidate = locator.nth(i)
        if describe(candidate).get("editable"):
            return candidate
    return None


def fill_and_verify(page, spec: tuple[str, str], value: str, *, attempts: int = 2, sleep=time.sleep) -> bool:
    """Fill a (React) input, read it back, retry once with slow typing. Brief section 5 step 9.

    Only ever touches a real input: a button that happens to match the label is skipped, never clicked.
    Returns False (instead of raising) when nothing editable matches or the field will not take the value.
    """
    loc = _first_input(locate(page, spec))
    if loc is None:
        return False
    try:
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
            sleep(0.3)
            if _digits(loc.input_value()) == _digits(value):
                return True
    except Exception:
        return False
    return False


def choose_option(page, field_spec: tuple[str, str], option_text: str, *, sleep=time.sleep) -> bool:
    """Set a dropdown: a <select> through select_option, anything else by opening it and clicking the option text.

    Reads the field back and returns whether it now shows the option. Both clicks go through the guard.
    """
    field = locate(page, field_spec).first
    try:
        if field.count() == 0:
            return False
        assert_safe_click(option_text)
        if describe(field).get("tag") == "select":
            field.select_option(label=option_text)
        else:
            click(page, field_spec)
            click(page, ("text", option_text))
        sleep(0.3)
        shown = read_value(page, field_spec) or ""
        return option_text.lower() in shown.lower()
    except ForbiddenClick:
        raise
    except Exception:
        return False


def click_radio_verified(page, spec: tuple[str, str], *, attempts: int = 2, sleep=time.sleep) -> bool:
    """Click a radio, read back that it is checked, and click once more if it is not (Neptune's Masonry radio)."""
    for _ in range(attempts):
        click(page, spec)
        sleep(0.3)
        try:
            if locate(page, spec).first.is_checked():
                return True
        except Exception:
            return True  # cannot read it back; trust the click
    return False


def read_value(page, spec: tuple[str, str]) -> str | None:
    """Read an input's value, a select's chosen option text, or an element's text; None when absent."""
    loc = locate(page, spec).first
    try:
        if loc.count() == 0:
            return None
        info = describe(loc)
        if info.get("tag") == "select":
            text = str(info.get("selected_text") or "")
            if not text:
                try:
                    text = loc.locator("option:checked").inner_text(timeout=2_000)
                except Exception:
                    text = ""
            return (text or str(info.get("value") or "")).strip()
        try:
            return loc.input_value(timeout=2_000).strip()
        except Exception:
            return loc.inner_text(timeout=2_000).strip()
    except Exception:
        return None


def wait_for_stable_text(target, *, interval_s: float = 2.0, stable_polls: int = 2, timeout_s: float = 60,
                         sleep=time.sleep, clock=time.monotonic, require=None) -> str:
    """Poll inner_text until it stops changing for `stable_polls` polls (results lists load in pieces).

    With `require`, a static text that does not satisfy it (a loading message) never counts as stable.
    """
    deadline = clock() + timeout_s
    last, same = None, 0
    while True:
        try:
            text = target.inner_text()
        except Exception:
            text = ""
        if text == last and text and (require is None or require(text)):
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


_URL_RE = re.compile(r"https?://\S+")
STEP_PREFIXES = ("rocket.", "neptune.")


def safe_error_text(exc: BaseException, limit: int = 160) -> str:
    """First line of an error with URLs removed (portal URLs can embed the address)."""
    first = (str(exc).splitlines() or [""])[0]
    return _URL_RE.sub("<url>", first)[:limit]


def run_step(name: str, page, logs_dir: Path, fn) -> None:
    """Run one named flow step. Login / rejection / timeout pass through; anything else -> PortalError(step)."""
    try:
        fn()
    except RunTimeout:
        raise
    except PortalError as exc:
        screenshot(page, logs_dir, name)
        if not exc.step.startswith(STEP_PREFIXES):
            exc.step = name
        raise
    except (NeedsLogin, AddressRejected):
        screenshot(page, logs_dir, name)
        raise
    except Exception as exc:
        screenshot(page, logs_dir, f"{name}-error")
        raise PortalError(name, f"{type(exc).__name__}: {safe_error_text(exc)}") from exc
