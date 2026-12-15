# ShoutFlood Quote Bot

Once an hour, on Matt's Mac mini: pick one Florida single-family home, quote it on RocketFlood and
Neptune in the bot's own signed-in Chrome, and write one row to the Google Sheet
**ShoutFlood Quote Data**. No LLM in the loop. Spec: `docs/brief.md` plus the pilot lessons in
`docs/specs/2026-12-15-pilot-update.md`. Decisions: `docs/specs/`.

**First time on the Mac? Follow `docs/first-live-test.md`**: one watched property before the schedule goes on.

## Hard rules (built in, do not relax)

- No portal password is ever typed, stored or logged. You sign in by hand once (`login`); the bot reuses
  that session from its own Chrome profile folder. A login page stops the run, marks the row
  `needs_login`, pauses the job and notifies you once.
- Nothing is ever bound, submitted, emailed or sent. Before any click the bot reads the real element and
  refuses it if its text, label, value or title says Bind, Submit, Email or Send
  (`quote_bot/portals/browser.py`, `common.py`); typing only ever goes into input fields. No PDFs are
  downloaded.
- One property per run, Rocket then Neptune, never in parallel. Hard timeout 10 minutes.
- Names and addresses live only in the hidden `private` tab. `results`, `queue`, `summary`, logs and
  notifications carry ZIP, county, city, zone and home description only. (Failure screenshots and page
  dumps in `logs/` do show the portal page, so `logs/` stays on the Mac and is git-ignored.)

## What was and was not tested

Built in the cloud on 2026-12-14 and updated with the hand-pilot lessons on 2026-12-15, without portal
access, so:

- Tested here: the picker (MLS filter, statewide parcel layer, ArcGIS geocode, FEMA zone, 30 m buffer and
  parcel-box checks, queue building), the sheet layer, result derivation, the parsers for portal text,
  the portal flows against a fake page, state, notifications, the runner, the summary, the CLI and the
  launchd plists. `pytest` runs the whole suite. The parcel and FEMA calls were also run live from the cloud.
- Not tested here: the live RocketFlood and Neptune clicks. They are written from the labels in the brief
  and the pilot notes. Expect to adjust strings in `quote_bot/portals/selectors.py` during the first
  watched runs on the Mac. That file is the only place selectors live.

## Rules learned in the hand pilot (built in)

- **Square footage.** If a portal pre-fills a figure outside 1,200 to 1,700, the county roll figure is
  typed into both portals. The row records `rocket_sqft_prefill`, `neptune_sqft_prefill`, `county_sqft`
  and `sqft_source` (`portal` or `county`).
- **Construction.** If Rocket leaves it blank: Panhandle counties get Frame, everywhere else Masonry, and
  `construction_source` says `assumed`. Neptune is always set to match Rocket. Neptune's radio is read
  back and clicked again once if it did not take.
- **Rocket.** Fields are found by label, never by position (no-garage homes have fewer fields). The bot
  waits one second after picking the deductible before "No" for All.
- **Neptune.** A map page saying it had issues identifying the property (vacant lot) rejects the address
  and no quote is created. A decline (for example, elevation certificate required) is recorded as
  `neptune_status` = `declined`, not an error. The quote number is read from the URL whatever its prefix.
- **Parcels.** Attached villas and townhouses are also use code 001, so lots under 6,000 sq ft are
  skipped (this also drops small urban lots). An X example is accepted only if every FEMA zone in the
  parcel's bounding box is X. Parcels outside city limits come back as "Unincorporated County"; the ZIP's
  postal city is used instead.

## Setup on the Mac mini

1. Install Python 3.11+ (`brew install python`) and make sure Google Chrome is installed.
2. Clone or copy this repo, `cd quote-bot`, run `./install.sh`. It creates `.venv`, installs the
   requirements, writes `.env` from `.env.example`, and writes the launchd plist to
   `~/Library/LaunchAgents` (not loaded yet).
3. Google Sheets access (a service account, no passwords involved):
   - In Google Cloud Console create a project, enable the **Google Sheets API** and **Google Drive API**,
     create a **service account**, and download a JSON key.
   - Save it as `secrets/google-service-account.json`.
   - Share both sheets with the service account's `client_email`: the MLS tracker
     (`Brown_Insurance_MLS Lead_Tracker`) as Viewer, and `ShoutFlood Quote Data` as Editor.
   - `.venv/bin/python -m quote_bot check-sheet` must print `headers OK`.
4. Sign in once: `.venv/bin/python -m quote_bot login`. Chrome opens with the bot's profile and both portals.
   Sign in to RocketFlood (agent login) and Neptune (then "An Agent") by hand, press Enter in the terminal.
5. Build a small queue: `.venv/bin/python -m quote_bot build-queue --zips 33584 --backups 1`.
   Then look at the `queue` tab (and the hidden `private` tab) in the sheet. Candidates come from the MLS
   sheet first, then from the statewide parcel layer when a ZIP's bucket is short (`--sources mls` or
   `--sources parcels` to use one only). Parcel queries are slow (15 to 60 s each) and sometimes fail;
   they are retried and never run in the hourly loop.
6. Watch a run: `.venv/bin/python -m quote_bot run-once --pause-on-error --row-id 33584-X-1`
   (`--row-id` picks that queue row; without it the first pending row is used). On any portal problem the
   browser stays open on the failing page and the terminal says which step failed. Fix the selector in
   `quote_bot/portals/selectors.py`, then run again. Repeat until an AE and an X row land in `results`.
   The step-by-step version with what to check is `docs/first-live-test.md`.
7. Build the full queue: `.venv/bin/python -m quote_bot build-queue` (all 825 ZIPs in
   `data/florida-zips.csv`; thousands of free ArcGIS, FEMA and parcel calls, so run it in chunks with
   `--limit 40`; it is resumable and cached in `cache/`). The nightly launchd job does the same at 2:15am.
8. Load the hand-pilot rows once: `.venv/bin/python -m quote_bot import-pilot --csv ~/Downloads/quotes.csv`.
   It replaces the seed rows in `results` (and their addresses in `private`) with every row of the CSV,
   skipping zone types marked `X?` or `AE*`. Running it again replaces the pilot rows, not the bot's own.
   Do this before the hourly job is on: it rewrites the `results` tab, and a bot row appended during the
   rewrite would be lost.
9. Turn on the hourly job (7am to 9pm, random 0 to 10 minute delay inside each run) and the nightly
   queue builder:
   ```bash
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.shoutflood.quotebot.plist
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.shoutflood.quotebot.queue.plist
   ```
   Stop them with `launchctl bootout gui/$(id -u)/com.shoutflood.quotebot` and
   `launchctl bootout gui/$(id -u)/com.shoutflood.quotebot.queue`.

Optional Telegram notifications: create a bot with @BotFather, get your chat ID, and set
`QB_TELEGRAM_BOT_TOKEN` and `QB_TELEGRAM_CHAT_ID` in `.env`. Without them the bot posts a macOS
notification instead.

## Day to day

| Command | What it does |
|---|---|
| `status` | pause state, failure streak, last run |
| `resume` | clears a pause after you fixed the cause (signed in again, or fixed a selector) |
| `run-once` | one property, both portals, one results row (`--row-id` to choose the row) |
| `build-queue` | tops the queue up to one AE and one X home (plus backups) per ZIP, from the MLS sheet then the parcel layer |
| `import-pilot` | loads the hand-pilot `quotes.csv` into `results` and `private` |
| `summarize` | rewrites the `summary` tab and prints outlier flags (weekly QA, `docs/weekly-qa.md`) |
| `check-sheet` | verifies sheet access and headers |

Run them as `.venv/bin/python -m quote_bot <command>` from this folder.

The Mac must stay awake and logged into its desktop session for the hourly job to open a visible Chrome
(System Settings > Energy: prevent sleep; or `caffeinate`). The first macOS notification may ask you to
allow notifications from Script Editor / osascript.

When the same step fails three runs in a row the job pauses itself and notifies you once; that usually
means a portal changed its layout. Look at `logs/quote-bot.log`, the screenshot in `logs/screens/` and
any page dump in `logs/pages/`, fix `selectors.py`, then `resume`.

## How the pieces fit

```
quote_bot/
  config.py          env settings + the fixed sample rules (section 3 of the brief)
  picker/            mls.py filter, parcels.py (statewide parcel layer) -> geocode.py (ArcGIS)
                     -> fema.py (NFHL point, buffer and parcel-box checks) -> lookup.py -> queue_builder.py
  rules.py           pilot rules: county default construction, square-footage override
  pilot_import.py    quotes.csv -> results and private rows
  sheets.py          Google Sheets tabs: results, queue, private (hidden), summary
  portals/           selectors.py (all selectors), browser.py (Chrome + click guard), common.py,
                     rocket.py, neptune.py, parse.py (pure text parsing)
  results.py         cheapest private / overall, private_beats_nfip, zone_mismatch, sqft and construction sources
  runner.py          one run: pick -> Rocket -> Neptune -> row; pause / streak / backup promotion
  state.py           state.json + lock file        notify.py  Telegram or macOS notification
  summary.py         per-county and per-ZIP medians, outlier flags
```

Queue rows are `ZIP-BUCKET-PRIORITY` (e.g. `33565-AE-1`). Priority 1 rows are `pending`; backups are
`backup` and get promoted to `pending` only when the primary address is rejected by a portal.

## Before scaling past the pilot (from the brief, section 10)

- Check the RocketFlood and Neptune agent agreements and portal terms on automated or bulk quoting.
  Ask the reps directly. This is a business risk to check, not a known violation.
- On the website, label every figure as a sample quote for the described home, coverage and date,
  not an offer or a rate guarantee.
