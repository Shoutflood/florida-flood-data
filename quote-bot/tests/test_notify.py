from pathlib import Path

from quote_bot.config import load
from quote_bot.notify import notify


class FakeSession:
    def __init__(self):
        self.posts = []

    def post(self, url, data=None, timeout=None):
        self.posts.append((url, data, timeout))

        class R:
            ok = True

            @staticmethod
            def raise_for_status():
                return None

        return R()


def test_telegram_is_used_when_configured():
    cfg = load({"QB_TELEGRAM_BOT_TOKEN": "123:abc", "QB_TELEGRAM_CHAT_ID": "777"}, base_dir=Path("/tmp/qb"))
    session = FakeSession()
    channel = notify(cfg, "Quote bot paused: needs_login", session=session, runner=lambda *a, **k: None)
    assert channel == "telegram"
    url, data, _ = session.posts[0]
    assert url == "https://api.telegram.org/bot123:abc/sendMessage"
    assert data == {"chat_id": "777", "text": "Quote bot paused: needs_login"}


def test_macos_notification_when_telegram_is_not_set():
    cfg = load({}, base_dir=Path("/tmp/qb"))
    commands = []

    def runner(cmd, **kwargs):
        commands.append(cmd)

    channel = notify(cfg, "Quote bot paused", session=FakeSession(), runner=runner)
    assert channel == "osascript"
    assert commands[0][0] == "osascript" and "display notification" in commands[0][2]
    assert "Quote bot paused" in commands[0][2]


def test_none_when_no_channel_works():
    cfg = load({}, base_dir=Path("/tmp/qb"))

    def runner(cmd, **kwargs):
        raise FileNotFoundError("osascript")

    assert notify(cfg, "x", session=FakeSession(), runner=runner) == "none"


def test_telegram_failure_falls_back_to_macos():
    cfg = load({"QB_TELEGRAM_BOT_TOKEN": "t", "QB_TELEGRAM_CHAT_ID": "c"}, base_dir=Path("/tmp/qb"))

    class Broken:
        def post(self, *a, **k):
            raise ConnectionError("offline")

    commands = []
    assert notify(cfg, "x", session=Broken(), runner=lambda cmd, **k: commands.append(cmd)) == "osascript"
    assert commands
