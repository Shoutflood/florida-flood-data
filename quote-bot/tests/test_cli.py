import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
COMMANDS = ["login", "check-sheet", "build-queue", "run-once", "summarize", "status", "resume", "import-pilot"]


def cli(*args):
    return subprocess.run([sys.executable, "-m", "quote_bot", *args], cwd=PROJECT, capture_output=True, text=True)


def test_help_lists_every_command():
    proc = cli("--help")
    assert proc.returncode == 0, proc.stderr
    for command in COMMANDS:
        assert command in proc.stdout, command


def test_run_once_options():
    proc = cli("run-once", "--help")
    assert proc.returncode == 0
    assert "--jitter-minutes" in proc.stdout and "--pause-on-error" in proc.stdout
    assert "--row-id" in proc.stdout


def test_build_queue_options():
    proc = cli("build-queue", "--help")
    assert proc.returncode == 0
    for flag in ("--zips", "--backups", "--limit"):
        assert flag in proc.stdout, flag


def test_status_works_without_google_credentials(tmp_path):
    proc = subprocess.run([sys.executable, "-m", "quote_bot", "--base-dir", str(tmp_path), "status"],
                          cwd=PROJECT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "paused" in proc.stdout.lower()


def test_run_once_without_sheet_access_counts_failures_and_pauses_after_three(tmp_path):
    import json
    for _ in range(3):
        proc = subprocess.run([sys.executable, "-m", "quote_bot", "--base-dir", str(tmp_path), "run-once"],
                              cwd=PROJECT, capture_output=True, text=True)
        assert proc.returncode == 1, proc.stdout + proc.stderr
        assert "Traceback" not in proc.stderr
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["fail_step"] == "sheets" and state["fail_streak"] == 3
    assert state["paused"] == "streak:sheets"
    assert not (tmp_path / "state.lock").exists()


def test_import_pilot_options_and_missing_file_message(tmp_path):
    proc = cli("import-pilot", "--help")
    assert proc.returncode == 0 and "--csv" in proc.stdout and "--pilot-date" in proc.stdout
    proc = subprocess.run([sys.executable, "-m", "quote_bot", "--base-dir", str(tmp_path), "import-pilot",
                           "--csv", str(tmp_path / "nope.csv")], cwd=PROJECT, capture_output=True, text=True)
    assert proc.returncode == 1 and "not found" in (proc.stdout + proc.stderr).lower()
