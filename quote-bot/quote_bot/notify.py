"""One-line notifications to Matt: Telegram when configured, else a macOS notification. Never an address."""
from __future__ import annotations

import subprocess

import requests

TELEGRAM_URL = "https://api.telegram.org/bot{token}/sendMessage"


def notify(cfg, text: str, *, session=None, runner=subprocess.run) -> str:
    """Returns the channel used: 'telegram', 'osascript' or 'none'."""
    if cfg.telegram_bot_token and cfg.telegram_chat_id:
        try:
            http = session or requests.Session()
            resp = http.post(
                TELEGRAM_URL.format(token=cfg.telegram_bot_token),
                data={"chat_id": cfg.telegram_chat_id, "text": text},
                timeout=15,
            )
            resp.raise_for_status()
            return "telegram"
        except Exception:
            pass
    try:
        safe = text.replace("\\", "\\\\").replace('"', '\\"')
        runner(
            ["osascript", "-e", f'display notification "{safe}" with title "ShoutFlood Quote Bot"'],
            check=False, capture_output=True, timeout=10,
        )
        return "osascript"
    except Exception:
        return "none"
