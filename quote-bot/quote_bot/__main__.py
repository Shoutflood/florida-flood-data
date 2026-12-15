"""Command line: python -m quote_bot <command>. See README.md for the Mac mini setup."""
from __future__ import annotations

import argparse
import logging
import os
import random
import signal
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from quote_bot import config
from quote_bot.state import State, acquire_lock, release_lock

log = logging.getLogger("quote_bot")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="quote-bot", description="ShoutFlood hourly flood-quote sampler.")
    p.add_argument("--base-dir", type=Path, default=None, help="project folder (default: this checkout)")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("login", help="open both portals in the bot's own Chrome so you can sign in by hand")
    sub.add_parser("check-sheet", help="confirm the service account can read both sheets and the tab headers match")
    bq = sub.add_parser("build-queue", help="pick one AE and one X home per ZIP into the queue tab")
    bq.add_argument("--zips", default="all", help="'all' (data/florida-zips.csv) or a comma list like 33565,33584")
    bq.add_argument("--backups", type=int, default=2, help="backup candidates per ZIP and bucket (default 2)")
    bq.add_argument("--limit", type=int, default=None, help="process at most this many ZIPs this run")
    bq.add_argument("--sources", default="mls,parcels",
                    help="comma list of candidate sources: mls (the Lead Tracker sheet) and/or parcels (statewide parcel layer)")
    ro = sub.add_parser("run-once", help="quote the next pending queue row on both portals and write one result row")
    ro.add_argument("--jitter-minutes", type=float, default=0.0, help="sleep a random 0..N minutes first")
    ro.add_argument("--pause-on-error", action="store_true",
                    help="on a portal problem, leave the browser open and wait for Enter (use for the first Mac runs)")
    ro.add_argument("--row-id", default=None,
                    help="quote this queue row (e.g. 33584-X-1) instead of the first pending one; for the watched first run")
    sub.add_parser("summarize", help="rebuild the summary tab and print outlier flags")
    ip = sub.add_parser("import-pilot", help="load the hand-pilot quotes.csv into results (and addresses into private)")
    ip.add_argument("--csv", type=Path, required=True, help="path to quotes.csv")
    ip.add_argument("--pilot-date", default="2026-12-14", help="run_date written on rows without one")
    sub.add_parser("status", help="show pause state, failure streak and last run")
    sub.add_parser("resume", help="clear the pause after you fixed the cause (login, selectors)")
    return p


def setup_logging(cfg) -> None:
    cfg.logs_dir.mkdir(parents=True, exist_ok=True)
    handlers = [logging.StreamHandler(sys.stdout), logging.FileHandler(cfg.logs_dir / "quote-bot.log")]
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)


def cmd_status(cfg) -> int:
    state = State.load(cfg.state_file)
    print(f"paused: {state.paused or 'none'}")
    print(f"failure streak: {state.fail_streak} ({state.fail_step or 'no step'})")
    print(f"last run: {state.last_run or 'never'} -> {state.last_status or '-'}")
    print(f"lock file present: {cfg.lock_file.exists()}")
    return 0


def cmd_resume(cfg) -> int:
    state = State.load(cfg.state_file)
    state.resume()
    state.save()
    release_lock(cfg.lock_file)
    print("resumed: pause cleared, failure streak reset")
    return 0


def cmd_login(cfg) -> int:
    from quote_bot.portals import selectors
    from quote_bot.portals.browser import open_browser

    print("Opening the bot's Chrome. Sign in to RocketFlood and Neptune by hand in that window.")
    print("The bot never types or stores a password; it reuses the signed-in session from its own profile folder.")
    cfg.headless = False
    with open_browser(cfg) as session:
        session.page.goto(selectors.ROCKET_URL)
        other = session.context.new_page()
        other.goto(selectors.NEPTUNE_HOME_URL)
        input("Press Enter here once both portals show you signed in... ")
    print("Done. Sessions are saved in", cfg.chrome_profile_dir)
    return 0


def cmd_check_sheet(cfg) -> int:
    from quote_bot.sheets import SheetStore

    store = SheetStore.from_config(cfg)
    problems = store.check_headers()
    for problem in problems:
        print("PROBLEM:", problem)
    mls = store.read_mls_values()
    print(f"MLS tab rows read: {len(mls)}")
    print(f"queue rows: {len(store.list_queue())}, results rows: {len(store.list_results())}")
    print("headers OK" if not problems else "fix the headers above")
    return 1 if problems else 0


def cmd_build_queue(cfg, args) -> int:
    from quote_bot.picker.lookup import LookupService
    from quote_bot.picker.queue_builder import build_queue, load_zip_list
    from quote_bot.sheets import SheetStore

    zip_rows = load_zip_list(cfg.base_dir / "data" / "florida-zips.csv")
    zip_counties = {z: c for z, c in zip_rows}
    zips = [z for z, _ in zip_rows] if args.zips == "all" else [z.strip() for z in args.zips.split(",") if z.strip()]
    store = SheetStore.from_config(cfg)
    lookup = LookupService(cfg.cache_dir / "lookups.json")
    sources = tuple(s.strip() for s in args.sources.split(",") if s.strip())
    report = build_queue(store, lookup, zips, backups=args.backups, today=datetime.now().strftime("%Y-%m-%d"),
                         zip_counties=zip_counties, limit_zips=args.limit, sources=sources)
    log.info("build-queue: added %d rows over %d ZIPs (%d lookups, %d parcel queries, %d lookup errors)", report.added,
             len(report.zips_processed), report.lookups, report.parcel_queries, report.lookup_errors)
    if report.zips_without_ae:
        log.info("no AE candidate: %s", ", ".join(report.zips_without_ae))
    if report.zips_without_x:
        log.info("no X candidate: %s", ", ".join(report.zips_without_x))
    if report.zips_without_candidates:
        log.info("no usable candidates from any source: %d ZIPs (first: %s)", len(report.zips_without_candidates),
                 ", ".join(report.zips_without_candidates[:15]))
    return 0


def _pausing(flow):
    from quote_bot.portals.common import AddressRejected, NeedsLogin, PortalError

    def wrapper(page, *args, **kwargs):
        try:
            return flow(page, *args, **kwargs)
        except (PortalError, AddressRejected, NeedsLogin) as exc:
            print(f"\nPORTAL PROBLEM: {exc}\nThe browser is still open on the failing page. Look, then press Enter.")
            input()
            raise
    return wrapper


def cmd_run_once(cfg, args) -> int:
    from quote_bot.notify import notify
    from quote_bot.portals.common import RunTimeout
    from quote_bot.portals.neptune import quote_neptune
    from quote_bot.portals.rocket import quote_rocket
    from quote_bot.runner import run_once
    from quote_bot.sheets import SheetStore

    if args.jitter_minutes > 0:
        delay = random.uniform(0, args.jitter_minutes * 60)
        log.info("jitter: sleeping %.0f s", delay)
        time.sleep(delay)
    if not acquire_lock(cfg.lock_file, stale_after_s=cfg.run_timeout_s * 2):
        log.warning("another run holds the lock; exiting")
        return 0

    state = State.load(cfg.state_file)
    if state.paused:
        log.info("run-once: paused (%s); run `quote-bot resume` once fixed", state.paused)
        release_lock(cfg.lock_file)
        return 0

    def on_alarm(signum, frame):
        raise RunTimeout(f"run exceeded {cfg.run_timeout_s} s")

    def hard_exit():  # last resort if Chrome or the driver hangs after the alarm
        log.error("run-once: still running %d s after the time limit; exiting hard", cfg.run_timeout_s + 90)
        release_lock(cfg.lock_file)
        os._exit(2)

    signal.signal(signal.SIGALRM, on_alarm)
    signal.alarm(cfg.run_timeout_s)
    watchdog = threading.Timer(cfg.run_timeout_s + 90, hard_exit)
    watchdog.daemon = True
    watchdog.start()
    rocket, neptune = quote_rocket, quote_neptune
    if args.pause_on_error:
        cfg.headless = False
        rocket, neptune = _pausing(quote_rocket), _pausing(quote_neptune)
    try:
        store = SheetStore.from_config(cfg)
        now = datetime.now()
        outcome = run_once(store, state, cfg, rocket=rocket, neptune=neptune,
                           today=now.strftime("%Y-%m-%d"), now=now.strftime("%Y-%m-%dT%H:%M:%S"), log=log.info,
                           row_id=args.row_id)
        log.info("run-once: %s %s %s", outcome.status, outcome.row_id or "-", outcome.notes)
        return 0
    except RunTimeout as exc:  # the alarm fired outside the portal section
        log.error("run-once: %s", exc)
        state.record_failure("timeout")
        state.last_status = "timeout"
        state.save()
        return 2
    except Exception as exc:  # Sheets, credentials, network to Google: fail loudly after three in a row
        log.error("run-once failed before the portals: %s: %s", type(exc).__name__, exc)
        log.debug("traceback", exc_info=True)
        streak = state.record_failure("sheets")
        state.last_status = "sheets_error"
        if streak >= 3:
            state.pause("streak:sheets")
            if state.should_notify("streak:sheets"):
                notify(cfg, f"ShoutFlood quote bot paused: could not reach the Google Sheet {streak} runs in a row "
                            f"({type(exc).__name__}). Check the service-account key and sharing, then: quote-bot resume")
        state.save()
        return 1
    finally:
        signal.alarm(0)
        watchdog.cancel()
        release_lock(cfg.lock_file)


def cmd_summarize(cfg) -> int:
    from quote_bot.sheets import SheetStore
    from quote_bot.summary import flag_outliers, summarize

    store = SheetStore.from_config(cfg)
    rows = store.list_results()
    summary = summarize(rows, updated=datetime.now().strftime("%Y-%m-%d"))
    store.replace_summary(summary)
    flags = flag_outliers(rows)
    print(f"results rows: {len(rows)}; summary rows written: {len(summary)}; flags: {len(flags)}")
    for line in flags:
        print(" -", line)
    return 0


def cmd_import_pilot(cfg, args) -> int:
    from quote_bot.pilot_import import PilotImportError, import_pilot
    from quote_bot.sheets import SheetStore

    if not args.csv.exists():
        print(f"CSV not found: {args.csv}")
        return 1
    text = args.csv.read_text(encoding="utf-8-sig")
    try:
        store = SheetStore.from_config(cfg)
        report = import_pilot(store, text, today=datetime.now().strftime("%Y-%m-%d"), pilot_date=args.pilot_date)
    except PilotImportError as exc:
        print(f"import-pilot refused: {exc}")
        return 1
    print(f"read {report.read} rows; skipped {report.skipped} (zone with ? or *); imported {report.imported}; "
          f"replaced {report.replaced} seed/pilot rows")
    for line in report.skipped_rows:
        print(" skipped", line)
    if report.unmapped:
        print(" columns ignored (no mapping):", ", ".join(report.unmapped))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = config.load(base_dir=args.base_dir)
    setup_logging(cfg)
    if args.command == "status":
        return cmd_status(cfg)
    if args.command == "resume":
        return cmd_resume(cfg)
    if args.command == "login":
        return cmd_login(cfg)
    if args.command == "check-sheet":
        return cmd_check_sheet(cfg)
    if args.command == "build-queue":
        return cmd_build_queue(cfg, args)
    if args.command == "run-once":
        return cmd_run_once(cfg, args)
    if args.command == "summarize":
        return cmd_summarize(cfg)
    if args.command == "import-pilot":
        return cmd_import_pilot(cfg, args)
    raise SystemExit(f"unknown command {args.command}")


if __name__ == "__main__":
    sys.exit(main())
