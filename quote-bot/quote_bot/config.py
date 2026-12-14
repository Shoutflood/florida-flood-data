"""Configuration: environment-driven settings and the fixed sample rules from the brief."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

PROJECT_DIR = Path(__file__).resolve().parent.parent

RESULTS_SHEET_ID = "1GdKqleo-OyqMpST7Xdp5V0QKOocykxAHdxUXzpP0Th8"
MLS_SHEET_ID = "1xd4W9neLUHBHp1Jh7jX8zP4kf4ZJSSwF33I3Z7RFe7I"
MLS_TAB = "📋 Lead Tracker"


@dataclass(frozen=True)
class SampleRules:
    """Brief section 3. Every quote uses these values."""

    email: str = "matt@browninsuranceservices.com"
    phone: str = "7274755630"
    producer_name: str = "Matthew Williams"
    dwelling_limit: int = 250000
    replacement_cost: int = 250000
    contents_limit: int = 0
    deductible: int = 10000
    foundation: str = "Slab"

    @staticmethod
    def applicant_first_name(county: str) -> str:
        county = county.strip()
        if county.lower().endswith(" county"):
            county = county[: -len(" county")]
        return county.strip()

    @staticmethod
    def applicant_last_name(zone: str) -> str:
        return f"Quote {zone.strip().upper()}"


@dataclass
class Config:
    base_dir: Path
    results_sheet_id: str
    mls_sheet_id: str
    mls_tab: str
    google_credentials: Path
    chrome_profile_dir: Path
    cdp_url: str | None
    headless: bool
    logs_dir: Path
    cache_dir: Path
    state_file: Path
    lock_file: Path
    telegram_bot_token: str | None
    telegram_chat_id: str | None
    run_timeout_s: int = 600


def _truthy(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _blank_to_none(value: str | None) -> str | None:
    if value is None or value.strip() == "":
        return None
    return value.strip()


def _path(base: Path, value: str | None, default: str) -> Path:
    raw = Path(value.strip()) if value and value.strip() else Path(default)
    return raw if raw.is_absolute() else base / raw


def load(env: Mapping[str, str] | None = None, base_dir: Path | None = None) -> Config:
    """Build a Config from `env` (default: os.environ after loading base_dir/.env)."""
    base = (base_dir or PROJECT_DIR).resolve() if base_dir is None else Path(base_dir)
    if env is None:
        try:
            from dotenv import load_dotenv

            load_dotenv(base / ".env")
        except ImportError:  # pragma: no cover - dotenv is in requirements
            pass
        env = os.environ
    return Config(
        base_dir=base,
        results_sheet_id=env.get("QB_RESULTS_SHEET_ID") or RESULTS_SHEET_ID,
        mls_sheet_id=env.get("QB_MLS_SHEET_ID") or MLS_SHEET_ID,
        mls_tab=env.get("QB_MLS_TAB") or MLS_TAB,
        google_credentials=_path(base, env.get("QB_GOOGLE_CREDENTIALS"), "secrets/google-service-account.json"),
        chrome_profile_dir=_path(base, env.get("QB_CHROME_PROFILE_DIR"), "chrome-profile"),
        cdp_url=_blank_to_none(env.get("QB_CDP_URL")),
        headless=_truthy(env.get("QB_HEADLESS"), False),
        logs_dir=_path(base, env.get("QB_LOGS_DIR"), "logs"),
        cache_dir=_path(base, env.get("QB_CACHE_DIR"), "cache"),
        state_file=_path(base, env.get("QB_STATE_FILE"), "state.json"),
        lock_file=_path(base, env.get("QB_LOCK_FILE"), "state.lock"),
        telegram_bot_token=_blank_to_none(env.get("QB_TELEGRAM_BOT_TOKEN")),
        telegram_chat_id=_blank_to_none(env.get("QB_TELEGRAM_CHAT_ID")),
        run_timeout_s=int(env.get("QB_RUN_TIMEOUT_S") or 600),
    )
