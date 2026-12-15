"""One run: first pending queue row -> Rocket -> Neptune -> one `results` row. Brief sections 1, 2 and 8."""
from __future__ import annotations

from dataclasses import dataclass

from quote_bot.config import SampleRules
from quote_bot.models import NeptuneResult, QuoteJob, RocketResult
from quote_bot.notify import notify
from quote_bot.portals.browser import open_browser
from quote_bot.portals.common import AddressRejected, NeedsLogin, PortalError, RunTimeout, safe_error_text
from quote_bot.portals.neptune import quote_neptune
from quote_bot.portals.rocket import quote_rocket
from quote_bot.privacy import scrub_text
from quote_bot.results import derive
from quote_bot.rules import effective_construction, parse_sqft
from quote_bot.sheets import RESULTS_COLUMNS

STREAK_LIMIT = 3


@dataclass
class RunOutcome:
    status: str  # ok | needs_login | portal_error | address_rejected | paused | queue_empty
    row_id: str | None
    notes: str


def scrub_note(text: str, job: QuoteJob) -> str:
    """Notes go to the results tab: strip URLs and anything that spells the address or its city."""
    return scrub_text(text, (job.address, job.city))


def build_result_row(item: dict, rocket: RocketResult | None, neptune: NeptuneResult | None, status: str,
                     notes: list[str], today: str) -> dict:
    row = {col: "" for col in RESULTS_COLUMNS}
    row.update(
        row_id=item["row_id"], run_date=today, county=item.get("county", ""), city=item.get("city", ""),
        zip=item.get("zip", ""), fema_zone=item.get("fema_zone", ""), zone_subtype=item.get("zone_subtype", ""),
        bfe=item.get("bfe", ""), county_sqft=item.get("sqft", ""), status=status,
        notes="; ".join(n for n in notes if n),
    )
    row.update(derive(rocket, neptune, item.get("fema_zone", "")))
    if row["year_built"] in ("", None):
        row["year_built"] = item.get("year_built", "")
    if row["sqft"] in ("", None):
        row["sqft"] = item.get("sqft", "")
    return row


def promote_backup(store, zip_code: str, bucket: str, today: str) -> str | None:
    backups = [q for q in store.list_queue()
               if str(q["zip"]) == str(zip_code) and q["bucket"] == bucket and q["status"] == "backup"]
    if not backups:
        return None
    nxt = min(backups, key=lambda q: int(q["priority"] or 99))
    store.update_queue(nxt["row_id"], status="pending", note=f"promoted {today}")
    return nxt["row_id"]


def run_once(store, state, cfg, *, browser=open_browser, rocket=quote_rocket, neptune=quote_neptune,
             notifier=notify, today: str, now: str, rules: SampleRules = SampleRules(), log=print,
             row_id: str | None = None) -> RunOutcome:
    """One property, both portals, one results row. With row_id, that queue row (pending or backup) is
    quoted instead of the first pending one; used for the watched first run on the Mac."""
    if state.paused:
        return RunOutcome("paused", None, f"paused: {state.paused}; run `quote-bot resume` after fixing")

    queue = store.list_queue()
    if row_id:
        chosen = [q for q in queue if q["row_id"] == row_id]
        if not chosen:
            return RunOutcome("row_not_found", row_id, f"queue row {row_id} not found")
        item = chosen[0]
        if item["status"] != "pending":  # a backup run beside its pending primary would quote the bucket twice
            sibling = next((q["row_id"] for q in queue if str(q["zip"]) == str(item["zip"])
                            and q["bucket"] == item["bucket"] and q["status"] == "pending"), None)
            hint = f"; the pending row for {item['zip']} {item['bucket']} is {sibling}" if sibling else ""
            return RunOutcome("row_not_pending", row_id, f"queue row {row_id} is {item['status']}, not pending{hint}")
    else:
        pending = [q for q in queue if q["status"] == "pending"]
        if not pending:
            return RunOutcome("queue_empty", None, "no pending queue rows; run build-queue")
        item = pending[0]
    row_id = item["row_id"]
    private = store.get_private(row_id)
    if private is None:
        store.update_queue(row_id, status="rejected", note="no private row")
        return RunOutcome("address_rejected", row_id, "queue row has no private address row")

    store.update_queue(row_id, status="in_progress", note=f"started {now}")
    job = QuoteJob(row_id=row_id, address=str(private["address"]), city=str(private["city"]),
                   state=str(private["state"] or "FL"), zip=str(private["zip"]), county=str(item.get("county", "")),
                   fema_zone=str(item.get("fema_zone", "")), county_sqft=parse_sqft(str(item.get("sqft", ""))))
    log(f"run {row_id}: {job.county} {job.zip} {job.fema_zone}")

    rocket_result: RocketResult | None = None
    neptune_result: NeptuneResult | None = None
    notes: list[str] = []
    status = "ok"
    failed_step: str | None = None

    try:
        with browser(cfg) as session:
            page = session.page
            try:
                rocket_result = rocket(page, job, rules, logs_dir=cfg.logs_dir)
                notes.extend(f"rocket: {n}" for n in rocket_result.notes)
            except PortalError as exc:
                status, failed_step = "portal_error", exc.step
                notes.append(f"rocket error [{exc.step}] {safe_error_text(exc.message)}")
            construction, construction_source = effective_construction(
                rocket_result.construction if rocket_result else None, job.county)
            if rocket_result is None:
                notes.append(f"construction assumed {construction} (Rocket gave none)")
            try:
                neptune_result = neptune(page, job, rules, construction=construction, logs_dir=cfg.logs_dir,
                                         sqft_target=parse_sqft(rocket_result.sqft) if rocket_result else None)
                notes.extend(f"neptune: {n}" for n in neptune_result.notes)
            except AddressRejected as exc:
                if rocket_result is None:
                    raise
                notes.append(f"neptune address rejected: {exc}")
            except PortalError as exc:
                status = "portal_error"
                failed_step = failed_step or exc.step
                notes.append(f"neptune error [{exc.step}] {safe_error_text(exc.message)}")
    except RunTimeout:
        status, failed_step = "portal_error", "timeout"
        notes.append("run exceeded the time limit and was stopped")
    except NeedsLogin as exc:
        status = "needs_login"
        notes.append(str(exc))
    except AddressRejected as exc:
        status = "address_rejected"
        notes.append(str(exc))
    except Exception as exc:  # browser could not open, etc.
        status, failed_step = "portal_error", "browser"
        notes.append(f"browser: {type(exc).__name__}: {safe_error_text(exc)}")

    notes = [scrub_note(n, job) for n in notes]
    row = build_result_row(item, rocket_result, neptune_result, status, notes, today)
    if rocket_result is None and neptune_result is not None:
        row["construction"], row["construction_source"] = construction, construction_source
    store.append_result(row)

    if status == "ok":
        store.update_queue(row_id, status="used", used_on=today, note="")
        state.record_success(now)
    elif status == "needs_login":
        store.update_queue(row_id, status="pending", note=f"needs_login {today}")
        state.pause("needs_login")
        if state.should_notify("needs_login"):
            notifier(cfg, "ShoutFlood quote bot paused: a portal asked for login. Sign in by hand in the bot's "
                          "Chrome (quote-bot login), then run: quote-bot resume")
    elif status == "address_rejected":
        store.update_queue(row_id, status="rejected", note=f"address_rejected {today}: {notes[-1][:80]}")
        promote_backup(store, str(item["zip"]), str(item["bucket"]), today)
        streak = state.record_failure("address_rejected")
        if streak >= STREAK_LIMIT:
            state.pause("streak:address_rejected")
            if state.should_notify("streak:address_rejected"):
                notifier(cfg, f"ShoutFlood quote bot paused: {streak} addresses in a row were rejected by a portal. "
                              f"That usually means the address box or autocomplete selector changed. "
                              f"Check portals/selectors.py, then: quote-bot resume")
    else:  # portal_error
        store.update_queue(row_id, status="pending", note=f"portal_error {failed_step} {today}")
        streak = state.record_failure(failed_step or "unknown")
        if streak >= STREAK_LIMIT:
            state.pause(f"streak:{failed_step}")
            if state.should_notify(f"streak:{failed_step}"):
                notifier(cfg, f"ShoutFlood quote bot paused: step {failed_step} failed {streak} runs in a row. "
                              f"The portal layout may have changed. Fix portals/selectors.py, then: quote-bot resume")
    state.last_status = status
    state.save()
    return RunOutcome(status, row_id, "; ".join(notes))
