"""A small stand-in for a Playwright page, rich enough to drive both portal flows end to end in tests.

Every element is looked up by the string the flow used (label, placeholder, role name, text or CSS). A field's
behaviour comes from `fields[key]`: value, tag, present, visible, checked, flaky (first click does not take).
Clicks, fills and sleeps are recorded in `events` so a test can assert order and content.
"""
from __future__ import annotations

import re


class FakeLoc:
    def __init__(self, page, key):
        self.page, self.key = page, key
        self.spec = page.fields.get(key, {})

    # -- shape ---------------------------------------------------------------
    @property
    def first(self):
        return self

    def nth(self, i):
        return self

    def count(self):
        present = self.spec.get("present", True)
        if callable(present):  # e.g. a Bind button that only shows after a few polls
            present = present()
        return 1 if present else 0

    def is_visible(self):
        return self.spec.get("visible", True) and self.count() == 1

    def is_checked(self):
        return bool(self.page.checked.get(self.key, self.spec.get("checked", False)))

    def get_attribute(self, name):
        return self.spec.get("attrs", {}).get(name)

    def wait_for(self, state=None, timeout=None):
        if state == "hidden":
            return
        if not self.is_visible():
            raise TimeoutError(f"{self.key!r} not visible")

    # -- actions -------------------------------------------------------------
    def click(self, timeout=None):
        if self.count() == 0:
            raise TimeoutError(f"{self.key!r} not found")
        self.page.events.append(("click", self.key))
        clicks = self.page.click_counts[self.key] = self.page.click_counts.get(self.key, 0) + 1
        if self.spec.get("role") == "radio" or self.spec.get("radio"):
            if not (self.spec.get("flaky") and clicks == 1):
                for other in self.spec.get("group", ()):
                    self.page.checked[other] = False
                self.page.checked[self.key] = True
        hook = self.page.on_click.get(self.key)
        if hook:
            hook(self.page)

    def fill(self, value):
        self.page.values[self.key] = value
        self.page.events.append(("fill", self.key, value))

    def press(self, key):
        self.page.events.append(("press", self.key, key))
        if key == "Backspace":
            self.page.values[self.key] = ""

    def type(self, value, delay=None):
        self.page.values[self.key] = self.page.values.get(self.key, "") + value
        self.page.events.append(("type", self.key, value))

    def select_option(self, label=None, value=None):
        self.page.values[self.key] = label or value
        self.page.events.append(("select", self.key, label or value))

    # -- reading -------------------------------------------------------------
    def _value(self):
        return self.page.values.get(self.key, self.spec.get("value", ""))

    def input_value(self, timeout=None):
        if self.spec.get("tag", "input") not in ("input", "textarea", "select"):
            raise RuntimeError("not an input")
        return self._value()

    def inner_text(self, timeout=None):
        return self.spec.get("text") or self._value()

    def evaluate(self, js, arg=None):
        tag = self.spec.get("tag", "input")
        return {"tag": tag, "text": self.inner_text(), "aria": self.spec.get("aria", ""), "value": self._value(),
                "title": "", "editable": tag in ("input", "textarea"),
                "selected_text": self._value() if tag == "select" else ""}

    def locator(self, sel):
        return FakeLoc(self.page, self.spec.get("child_key", self.key))

    def get_by_text(self, text, exact=False):
        return self.page.get_by_text(text, exact=exact)


class FakePage:
    def __init__(self, fields: dict, *, body: str = "", urls: list[str] | None = None, start_url: str = "https://portal/"):
        self.fields = fields
        self.body_text = body
        self.urls = list(urls or [])
        self.url = start_url
        self.values: dict[str, str] = {}
        self.checked: dict[str, bool] = {}
        self.click_counts: dict[str, int] = {}
        self.events: list[tuple] = []
        self.on_click: dict = {}
        self.lookups: list[tuple[str, str]] = []

    # -- navigation ----------------------------------------------------------
    def goto(self, url, **kwargs):
        self.url = url
        self.events.append(("goto", url))

    def wait_for_load_state(self, *args, **kwargs):
        pass

    def wait_for_url(self, pattern, timeout=None):
        if not self.urls:
            raise TimeoutError("no next url")
        self.url = self.urls.pop(0)
        if not re.search(pattern.pattern if hasattr(pattern, "pattern") else re.escape(pattern), self.url):
            raise TimeoutError(f"url {self.url} does not match")

    def inner_text(self, selector="body", timeout=None):
        return self.body_text() if callable(self.body_text) else self.body_text

    def screenshot(self, **kwargs):
        pass

    # -- lookups -------------------------------------------------------------
    def _loc(self, kind, key):
        self.lookups.append((kind, key))
        return FakeLoc(self, key)

    def get_by_label(self, value, exact=False):
        return self._loc("label", value)

    def get_by_placeholder(self, value, exact=False):
        return self._loc("placeholder", value)

    def get_by_role(self, role, name=None, exact=False):
        return self._loc(f"role_{role}", name)

    def get_by_text(self, value, exact=False):
        if hasattr(value, "search"):  # a regex: present only if the body text matches
            key = f"re:{value.pattern}"
            self.fields.setdefault(key, {})["present"] = bool(value.search(self.inner_text()))
            return self._loc("text", key)
        if value not in self.fields:
            self.fields[value] = {"present": value in self.inner_text(), "tag": "div", "text": value}
        return self._loc("text", value)

    def locator(self, css):
        return self._loc("css", css)
