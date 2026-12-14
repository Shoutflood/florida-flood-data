# Quote Bot design (2026-12-14)

The brief in `../brief.md` is the spec. This note records the build decisions that the brief
left open, and the alternatives considered. Written by Claude; Matt asked for the build
directly, so these are Claude's calls, stated here so they can be overturned.

## Intent

Once an hour, quote one Florida single-family home on RocketFlood and Neptune and write one
row to the `ShoutFlood Quote Data` Google Sheet. First pass: one A-zone and one X-zone home
per residential Florida ZIP. Output feeds ShoutFlood county, city and ZIP pages.

## Goals, non-goals, anti-goals

- Goals: unattended hourly loop on the Mac mini; picker that needs no LLM; selectors in one
  file; one-notification failure handling; weekly summary for page building.
- Non-goals (for now): Zillow or parcel sources (the picker is built so a second source is one
  module); a web UI; retrying a run inside the same hour.
- Anti-goals: typing or storing a portal password; clicking Bind, Submit, Email or Send;
  downloading PDFs; running portals in parallel; names or addresses in the `results` tab or
  on the website.

## Constraints

- Runs on macOS (Mac mini) against Matt's installed Google Chrome. Built in the cloud without
  portal access, so the portal flows are written from the brief and must be shaken down on the
  Mac in a visible browser before the launchd job is turned on.
- Hard rules in brief section 2 apply to every command, including debugging commands.
- ArcGIS World Geocoder is used for non-stored lookups: coordinates stay in a local cache file
  and are never written to the sheet.

## Approaches considered

### Language and runtime

1. **Python 3.11+ with Playwright for Python, gspread, requests (chosen).** The picker is CSV
   and HTTP wrangling, gspread is the simplest unattended Sheets client, and a venv plus a
   launchd plist is a well-trodden Mac setup. One toolchain for picker, runner and summary.
2. Node + Playwright + googleapis. Equivalent browser control; more boilerplate for Sheets
   auth and for the data work. Dropped for that reason only.

### Browser session (no passwords)

1. **Dedicated Chrome profile folder, `quote-bot/chrome-profile/`, opened with Playwright's
   persistent context on the installed Google Chrome (`channel="chrome"`), headed (chosen).**
   `quote-bot login` opens both portals in that profile and Matt signs in by hand once; the
   cookies persist on disk. Robust, no debugging port, and the bot never sees a password.
2. Connect over CDP to a Chrome Matt leaves open with `--remote-debugging-port`. Supported as
   an option (`QB_CDP_URL`) but not the default: recent Chrome refuses remote debugging on the
   default profile, and the everyday browser then has to stay open and untouched.
3. Copy Matt's everyday profile folder. Dropped: copying a live profile is flaky and the copy
   goes stale.

### Google Sheets auth

1. **Service account JSON key at `quote-bot/secrets/google-service-account.json`, with both
   sheets shared to the service account's email (chosen).** Unattended, no token refresh UI.
2. Matt's own OAuth consent with a stored refresh token. Works, but needs a browser consent
   step and re-consent when Google expires it. Dropped.

### 30 m buffer check for X homes

1. **FEMA NFHL query with `distance=30&units=esriSRUnit_Meter` on the point (chosen).** The
   server does the buffer; no geometry library needed. Verified from the cloud.
2. Build a buffer polygon locally with shapely. Extra dependency for the same answer. Dropped.
3. Query with Neptune's building outline. Needs the portal in the picker step. Dropped.

## Decisions

- Project lives in `quote-bot/` at the repo root, as a Python package `quote_bot` with a CLI:
  `login`, `build-queue`, `run-once`, `summarize`, `status`, `resume`.
- Output sheet `ShoutFlood Quote Data` (ID `1GdKqleo-OyqMpST7Xdp5V0QKOocykxAHdxUXzpP0Th8`),
  created 2026-12-14, tabs `results`, `queue`, `private` (hidden), `summary`. `results` gets a
  `row_id` first column so the hidden `private` tab can be keyed to it; the rest of the columns
  are the brief's list in the brief's order.
- ZIP list for the first pass: `florida-zips.csv` in this repo (825 ZIPs with 50+ NFIP
  policies), overridable with `--zips`.
- One run = pick the first `pending` queue row, Rocket then Neptune, write the row. Failures
  screenshot to `logs/`, set `status`, and bump a per-step failure streak in `state.json`;
  three in a row pauses the job and notifies once. A login page pauses the job with
  `needs_login` and notifies once. `quote-bot resume` clears the pause.
- Notifications: Telegram bot when `QB_TELEGRAM_BOT_TOKEN` and `QB_TELEGRAM_CHAT_ID` are set,
  else a macOS notification via `osascript`.
- Selectors live in `quote_bot/portals/selectors.py` only. Flows use Playwright label, role and
  placeholder locators named in the brief, so the first Mac shakedown mostly adjusts strings.
- Section 9 (weekly QA) gets a plain-code `summarize` command and a prompt file for the
  scheduled Claude task, so the weekly pass is read, flag, run one command.

## Left to the builder

- Exact Rocket result-row parsing once the DOM is seen on the Mac; the parser is written as a
  pure function over row text so it can be fixed from a saved page text dump.
- Queue ordering beyond "interleave AE and X per ZIP in `florida-zips.csv` order".
