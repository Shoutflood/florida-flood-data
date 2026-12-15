"""Keep names and addresses out of everything but the hidden private tab (brief section 2)."""
from __future__ import annotations

import re
from typing import Iterable

_URL_RE = re.compile(r"https?://\S+")
_STREET_SUFFIX = (
    "St|Street|Ave|Avenue|Rd|Road|Dr|Drive|Ln|Lane|Ct|Court|Blvd|Boulevard|Way|Pl|Place|Ter|Terrace|Cir|Circle|"
    "Trl|Trail|Pkwy|Parkway|Hwy|Highway|Loop|Run|Path|Pass|Bend|Cv|Cove|Pt|Point"
)
# "102 Main Street", "4151 N Oak Dr.": a house number, up to four words, a street suffix
_STREET_RE = re.compile(r"\b\d{1,6}\s+(?:[NSEW]\.?\s+)?(?:[A-Za-z0-9'.-]+\s+){1,4}?(?:" + _STREET_SUFFIX + r")\b\.?",
                        re.IGNORECASE)


def scrub_text(text: str | None, secrets: Iterable[str] = ()) -> str:
    """Strip URLs, the given secrets (address, city) and anything shaped like a street address."""
    out = _URL_RE.sub("<url>", text or "")
    for secret in secrets:
        secret = (secret or "").strip()
        if len(secret) >= 3:
            out = re.sub(re.escape(secret), "<addr>", out, flags=re.IGNORECASE)
    return _STREET_RE.sub("<addr>", out)
