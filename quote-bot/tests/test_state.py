import os
import time

from quote_bot.state import State, acquire_lock, release_lock


def test_failure_streak_counts_repeats_of_the_same_step(tmp_path):
    s = State.load(tmp_path / "state.json")
    assert s.record_failure("rocket.coverages") == 1
    assert s.record_failure("rocket.coverages") == 2
    assert s.record_failure("rocket.coverages") == 3
    assert s.fail_step == "rocket.coverages" and s.fail_streak == 3


def test_a_different_step_restarts_the_streak(tmp_path):
    s = State.load(tmp_path / "state.json")
    s.record_failure("rocket.coverages")
    s.record_failure("rocket.coverages")
    assert s.record_failure("neptune.read_price") == 1


def test_success_clears_the_streak(tmp_path):
    s = State.load(tmp_path / "state.json")
    s.record_failure("rocket.coverages")
    s.record_success("2026-12-15T08:03:00")
    assert s.fail_streak == 0 and s.fail_step is None and s.last_run == "2026-12-15T08:03:00"


def test_pause_persists_and_resume_clears(tmp_path):
    path = tmp_path / "state.json"
    s = State.load(path)
    s.pause("needs_login")
    s.save()
    again = State.load(path)
    assert again.paused == "needs_login"
    again.resume()
    again.save()
    assert State.load(path).paused is None


def test_should_notify_once_per_key_until_resume(tmp_path):
    s = State.load(tmp_path / "state.json")
    assert s.should_notify("needs_login") is True
    assert s.should_notify("needs_login") is False
    assert s.should_notify("streak:rocket.coverages") is True
    s.resume()
    assert s.should_notify("needs_login") is True


def test_lock_is_exclusive_until_released(tmp_path):
    lock = tmp_path / "state.lock"
    assert acquire_lock(lock) is True
    assert acquire_lock(lock) is False
    release_lock(lock)
    assert acquire_lock(lock) is True


def test_stale_lock_is_taken_over(tmp_path):
    lock = tmp_path / "state.lock"
    assert acquire_lock(lock) is True
    old = time.time() - 3600
    os.utime(lock, (old, old))
    assert acquire_lock(lock, stale_after_s=1800) is True
