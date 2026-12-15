from contextlib import contextmanager
from pathlib import Path

import pytest

from quote_bot.config import load
from quote_bot.models import CarrierQuote as CQ, NeptuneResult, RocketResult
from quote_bot.portals.common import AddressRejected, NeedsLogin, PortalError
from quote_bot.runner import run_once
from quote_bot.sheets import RESULTS_COLUMNS
from quote_bot.state import State
from tests.fakes import fake_store


@contextmanager
def fake_browser(cfg):
    class Session:
        page = object()
    yield Session()


def rocket_ok(page, job, rules, *, logs_dir, **kw):
    return RocketResult(app_id="RMGA000777", year_built="2000", sqft="1296", construction="Frame", stories="1",
                        foundation="Slab", quotes=[CQ("Wright NFIP", 612.0, "W1", False), CQ("Sterling", 341.0, "S1", False),
                                                   CQ("CAT Coverage", 0.0, None, True)])


def neptune_ok(page, job, rules, *, construction, logs_dir, **kw):
    neptune_ok.constructions.append(construction)
    return NeptuneResult(quote_no="FL6348000001", premium=514.36, zone="AE", year_built="2000", sqft="1296", stories="1")


neptune_ok.constructions = []


def raises(exc):
    def flow(*args, **kwargs):
        raise exc
    return flow


def setup(tmp_path):
    store, _ = fake_store()
    store.append_queue([
        {"row_id": "33584-AE-1", "zip": "33584", "county": "Hillsborough", "city": "Seffner", "bucket": "AE",
         "fema_zone": "AE", "zone_subtype": "", "bfe": 8.0, "year_built": 2000, "sqft": 1296, "priority": 1, "status": "pending"},
        {"row_id": "33584-AE-2", "zip": "33584", "county": "Hillsborough", "city": "Seffner", "bucket": "AE",
         "fema_zone": "AE", "priority": 2, "status": "backup"},
        {"row_id": "33584-X-1", "zip": "33584", "county": "Hillsborough", "city": "Seffner", "bucket": "X",
         "fema_zone": "X", "priority": 1, "status": "pending"},
    ])
    store.append_private([
        {"row_id": "33584-AE-1", "address": "20 River Rd", "city": "SEFFNER", "state": "FL", "zip": "33584"},
        {"row_id": "33584-AE-2", "address": "10 Coastal Way", "city": "SEFFNER", "state": "FL", "zip": "33584"},
        {"row_id": "33584-X-1", "address": "30 Dry St", "city": "SEFFNER", "state": "FL", "zip": "33584"},
    ])
    cfg = load({}, base_dir=tmp_path)
    state = State.load(tmp_path / "state.json")
    sent = []
    notifier = lambda cfg, text: sent.append(text) or "telegram"  # noqa: E731
    return store, cfg, state, sent, notifier


def run(store, cfg, state, notifier, *, rocket=rocket_ok, neptune=neptune_ok, today="2026-12-15"):
    return run_once(store, state, cfg, browser=fake_browser, rocket=rocket, neptune=neptune, notifier=notifier,
                    today=today, now=f"{today}T08:03:00")


def test_success_writes_a_full_row_and_marks_the_queue_used(tmp_path):
    store, cfg, state, sent, notifier = setup(tmp_path)
    outcome = run(store, cfg, state, notifier)
    assert outcome.status == "ok" and outcome.row_id == "33584-AE-1"
    row = store.list_results()[0]
    assert set(row) == set(RESULTS_COLUMNS)
    assert row["row_id"] == "33584-AE-1" and row["run_date"] == "2026-12-15"
    assert (row["county"], row["city"], row["zip"], row["fema_zone"], row["bfe"]) == ("Hillsborough", "Seffner", "33584", "AE", 8.0)
    assert row["wright_nfip"] == 612.0 and row["cheapest_private_carrier"] == "Sterling"
    assert row["neptune_premium"] == 514.36 and row["neptune_quote_no"] == "FL6348000001"
    assert row["rocket_app_id"] == "RMGA000777" and row["construction"] == "Frame" and row["status"] == "ok"
    assert row["declined_carriers"] == "CAT Coverage" and row["zone_mismatch"] == "n"
    queue = {q["row_id"]: q for q in store.list_queue()}
    assert queue["33584-AE-1"]["status"] == "used" and queue["33584-AE-1"]["used_on"] == "2026-12-15"
    assert state.fail_streak == 0 and state.last_run == "2026-12-15T08:03:00" and not sent
    assert "20 River Rd" not in str(row) and "River" not in str(row)
    second = run(store, cfg, state, notifier)
    assert second.row_id == "33584-X-1"


def test_neptune_construction_follows_rocket(tmp_path):
    store, cfg, state, sent, notifier = setup(tmp_path)
    neptune_ok.constructions.clear()
    run(store, cfg, state, notifier)
    assert neptune_ok.constructions == ["Frame"]


def test_needs_login_pauses_notifies_once_and_skips_later_runs(tmp_path):
    store, cfg, state, sent, notifier = setup(tmp_path)
    calls = []

    def rocket_login(page, job, rules, *, logs_dir):
        calls.append("rocket")
        raise NeedsLogin("rocket is showing its login page")

    outcome = run(store, cfg, state, notifier, rocket=rocket_login)
    assert outcome.status == "needs_login"
    row = store.list_results()[0]
    assert row["status"] == "needs_login" and "login" in row["notes"]
    assert store.list_queue()[0]["status"] == "pending"
    assert state.paused == "needs_login" and len(sent) == 1 and "login" in sent[0].lower()
    again = run(store, cfg, state, notifier, rocket=rocket_login)
    assert again.status == "paused" and calls == ["rocket"] and len(sent) == 1
    assert len(store.list_results()) == 1


def test_address_rejected_by_rocket_promotes_the_backup_and_skips_neptune(tmp_path):
    store, cfg, state, sent, notifier = setup(tmp_path)
    neptune_calls = []

    def neptune_spy(*a, **k):
        neptune_calls.append(1)
        return neptune_ok(*a, **k)

    outcome = run(store, cfg, state, notifier, rocket=raises(AddressRejected("no autocomplete match")), neptune=neptune_spy)
    assert outcome.status == "address_rejected" and not neptune_calls
    queue = {q["row_id"]: q for q in store.list_queue()}
    assert queue["33584-AE-1"]["status"] == "rejected"
    assert queue["33584-AE-2"]["status"] == "pending"
    assert store.list_results()[0]["status"] == "address_rejected"
    assert state.paused is None and not sent


def test_three_same_step_failures_pause_and_notify_once(tmp_path):
    store, cfg, state, sent, notifier = setup(tmp_path)
    broken = raises(PortalError("rocket.coverages", "dwelling limit stayed 205500"))
    for _ in range(3):
        outcome = run(store, cfg, state, notifier, rocket=broken)
        assert outcome.status == "portal_error"
    rows = store.list_results()
    assert len(rows) == 3 and all(r["status"] == "portal_error" and "coverages" in r["notes"] for r in rows)
    assert rows[0]["neptune_premium"] == 514.36  # Neptune still ran and its data was kept
    assert store.list_queue()[0]["status"] == "pending"
    assert state.paused == "streak:rocket.coverages" and len(sent) == 1
    assert "rocket.coverages" in sent[0]
    assert run(store, cfg, state, notifier, rocket=broken).status == "paused" and len(sent) == 1


def test_a_success_between_failures_resets_the_streak(tmp_path):
    store, cfg, state, sent, notifier = setup(tmp_path)
    broken = raises(PortalError("rocket.coverages", "x"))
    run(store, cfg, state, notifier, rocket=broken)
    run(store, cfg, state, notifier, rocket=broken)
    run(store, cfg, state, notifier)
    run(store, cfg, state, notifier, rocket=broken)
    assert state.fail_streak == 1 and state.paused is None and not sent


def test_neptune_rejecting_after_rocket_ok_keeps_the_row_as_ok_with_a_note(tmp_path):
    store, cfg, state, sent, notifier = setup(tmp_path)
    outcome = run(store, cfg, state, notifier, neptune=raises(AddressRejected("no building outline")))
    assert outcome.status == "ok"
    row = store.list_results()[0]
    assert row["wright_nfip"] == 612.0 and row["neptune_premium"] == "" and "neptune" in row["notes"].lower()
    assert store.list_queue()[0]["status"] == "used"


def test_browser_failure_is_a_portal_error_on_the_browser_step(tmp_path):
    store, cfg, state, sent, notifier = setup(tmp_path)

    @contextmanager
    def dead_browser(cfg):
        raise RuntimeError("Could not start Google Chrome")
        yield  # pragma: no cover

    outcome = run_once(store, state, cfg, browser=dead_browser, rocket=rocket_ok, neptune=neptune_ok,
                       notifier=notifier, today="2026-12-15", now="2026-12-15T08:03:00")
    assert outcome.status == "portal_error" and state.fail_step == "browser"
    assert "Chrome" in store.list_results()[0]["notes"]


def test_row_id_runs_that_queue_row_instead_of_the_first_pending_one(tmp_path):
    store, cfg, state, sent, notifier = setup(tmp_path)
    outcome = run_once(store, state, cfg, browser=fake_browser, rocket=rocket_ok, neptune=neptune_ok,
                       notifier=notifier, today="2026-12-15", now="2026-12-15T08:03:00", row_id="33584-X-1")
    assert outcome.status == "ok" and outcome.row_id == "33584-X-1"
    assert [r["row_id"] for r in store.list_results()] == ["33584-X-1"]
    statuses = {q["row_id"]: q["status"] for q in store.list_queue()}
    assert statuses["33584-X-1"] == "used" and statuses["33584-AE-1"] == "pending"


def test_row_id_refuses_backup_rows_and_names_the_pending_one(tmp_path):
    """Running a backup while its primary is still pending would quote the same ZIP and bucket twice."""
    store, cfg, state, sent, notifier = setup(tmp_path)
    outcome = run_once(store, state, cfg, browser=fake_browser, rocket=rocket_ok, neptune=neptune_ok,
                       notifier=notifier, today="2026-12-15", now="x", row_id="33584-AE-2")
    assert outcome.status == "row_not_pending" and outcome.row_id == "33584-AE-2"
    assert "33584-AE-1" in outcome.notes
    missing = run_once(store, state, cfg, browser=fake_browser, rocket=rocket_ok, neptune=neptune_ok,
                       notifier=notifier, today="2026-12-15", now="x", row_id="99999-X-1")
    assert missing.status == "row_not_found" and missing.row_id == "99999-X-1"
    assert store.list_results() == []
    assert {q["row_id"]: q["status"] for q in store.list_queue()}["33584-AE-2"] == "backup"


def test_empty_queue(tmp_path):
    store, _ = fake_store()
    cfg = load({}, base_dir=tmp_path)
    state = State.load(tmp_path / "state.json")
    outcome = run_once(store, state, cfg, browser=fake_browser, rocket=rocket_ok, neptune=neptune_ok,
                       notifier=lambda c, t: "none", today="2026-12-15", now="x")
    assert outcome.status == "queue_empty" and store.list_results() == []


def test_error_text_never_carries_the_address_or_urls_into_results(tmp_path):
    store, cfg, state, sent, notifier = setup(tmp_path)
    url = "https://neptuneflood.com/agent-hub/#/v2/map/20%2520River%2520Rd%2520SEFFNER%252C%2520FL%252033584"
    leaky_portal = raises(PortalError("neptune.open_map", f"Page.goto: net::ERR at {url} for 20 River Rd"))
    run(store, cfg, state, notifier, neptune=leaky_portal)
    leaky_browser = raises(RuntimeError(f"Target closed while loading {url} (20 River Rd, SEFFNER)"))
    run(store, cfg, state, notifier, rocket=leaky_browser)
    for row in store.list_results():
        text = str(row)
        assert "River" not in text and "http" not in text and "%2520" not in text and "SEFFNER" not in text


def test_run_timeout_is_recorded_and_stops_the_run(tmp_path):
    from quote_bot.portals.common import RunTimeout
    store, cfg, state, sent, notifier = setup(tmp_path)
    neptune_calls = []

    def neptune_spy(*a, **k):
        neptune_calls.append(1)
        return neptune_ok(*a, **k)

    outcome = run(store, cfg, state, notifier, rocket=raises(RunTimeout("run exceeded 600 s")), neptune=neptune_spy)
    assert outcome.status == "portal_error" and not neptune_calls
    assert state.fail_step == "timeout" and state.fail_streak == 1
    assert store.list_queue()[0]["status"] == "pending"
    assert "time limit" in store.list_results()[0]["notes"]


def test_three_address_rejections_in_a_row_pause_and_notify_once(tmp_path):
    store, cfg, state, sent, notifier = setup(tmp_path)
    store.append_queue([{"row_id": "33602-AE-1", "zip": "33602", "county": "Hillsborough", "city": "Tampa",
                         "bucket": "AE", "fema_zone": "AE", "priority": 1, "status": "pending"}])
    store.append_private([{"row_id": "33602-AE-1", "address": "1 Elm", "city": "TAMPA", "state": "FL", "zip": "33602"}])
    rejecting = raises(AddressRejected("RocketFlood offered no autocomplete match for this address"))
    for _ in range(3):
        run(store, cfg, state, notifier, rocket=rejecting)
    assert state.paused == "streak:address_rejected" and len(sent) == 1
    assert "address" in sent[0].lower()
    assert run(store, cfg, state, notifier, rocket=rejecting).status == "paused"


def test_result_row_carries_the_county_sqft_from_the_queue(tmp_path):
    store, cfg, state, sent, notifier = setup(tmp_path)
    run(store, cfg, state, notifier)
    row = store.list_results()[0]
    assert row["county_sqft"] == 1296 and row["sqft"] == "1296"
    assert row["sqft_source"] == "portal" and row["construction_source"] == "portal" and row["neptune_status"] == "ok"


def test_neptune_gets_the_county_default_construction_when_rocket_failed(tmp_path):
    store, cfg, state, sent, notifier = setup(tmp_path)
    neptune_ok.constructions.clear()
    run(store, cfg, state, notifier, rocket=raises(PortalError("rocket.read_results", "boom")))
    assert neptune_ok.constructions == ["Masonry"]  # Hillsborough is not Panhandle
    row = store.list_results()[0]
    assert row["construction"] == "Masonry" and row["construction_source"] == "assumed"


def test_neptune_is_asked_to_match_rockets_square_footage(tmp_path):
    seen = {}

    def rocket_1450(page, job, rules, *, logs_dir, **kw):
        r = rocket_ok(page, job, rules, logs_dir=logs_dir)
        r.sqft = "1450"
        return r

    def neptune_spy(page, job, rules, *, construction, logs_dir, sqft_target=None, **kw):
        seen["sqft_target"] = sqft_target
        return neptune_ok(page, job, rules, construction=construction, logs_dir=logs_dir)

    store, cfg, state, sent, notifier = setup(tmp_path)
    run(store, cfg, state, notifier, rocket=rocket_1450, neptune=neptune_spy)
    assert seen["sqft_target"] == 1450


def test_job_carries_the_county_sqft(tmp_path):
    store, cfg, state, sent, notifier = setup(tmp_path)
    seen = {}

    def rocket(page, job, rules, *, logs_dir):
        seen["county_sqft"] = job.county_sqft
        return rocket_ok(page, job, rules, logs_dir=logs_dir)

    run(store, cfg, state, notifier, rocket=rocket)
    assert seen["county_sqft"] == 1296
