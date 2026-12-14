import plistlib
from pathlib import Path

PLIST = Path(__file__).resolve().parent.parent / "launchd" / "com.shoutflood.quotebot.plist"


def test_plist_runs_hourly_seven_to_nine():
    with open(PLIST, "rb") as fh:
        data = plistlib.load(fh)
    assert data["Label"] == "com.shoutflood.quotebot"
    hours = sorted(entry["Hour"] for entry in data["StartCalendarInterval"])
    assert hours == list(range(7, 22))
    assert all(entry["Minute"] == 0 for entry in data["StartCalendarInterval"])
    assert data["ProgramArguments"][-1].endswith("run.sh")
    assert data["WorkingDirectory"]
    assert data["StandardOutPath"].endswith("logs/launchd.out.log")
    assert data["StandardErrorPath"].endswith("logs/launchd.err.log")


def test_run_sh_passes_the_jitter():
    text = (PLIST.parent.parent / "run.sh").read_text()
    assert "run-once" in text and "--jitter-minutes 10" in text
