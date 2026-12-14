import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
COMMANDS = ["login", "check-sheet", "build-queue", "run-once", "summarize", "status", "resume"]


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
