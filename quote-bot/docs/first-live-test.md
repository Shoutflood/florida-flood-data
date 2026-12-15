# First live test: one property on the Mac mini, while you watch

Do this once before the hourly schedule is turned on. It takes about 20 minutes the first time.
Everything runs in Terminal from the `quote-bot` folder. Nothing is bound, submitted or emailed; the bot
refuses those buttons by design.

## Before you start (one time)

1. **Install.** In Terminal:
   ```bash
   cd ~/path/to/florida-flood-data/quote-bot
   ./install.sh
   ```
   This makes the Python environment, writes `.env`, and copies the two launchd jobs to
   `~/Library/LaunchAgents` without starting them.
2. **Google Sheets key.** Put the service-account JSON at `secrets/google-service-account.json`.
   Share `ShoutFlood Quote Data` (Editor) and the MLS Lead Tracker (Viewer) with the key's `client_email`.
   Then:
   ```bash
   .venv/bin/python -m quote_bot check-sheet
   ```
   It must end with `headers OK`. If it lists a PROBLEM, fix the sheet header it names and run it again.
3. **Sign in once, by hand.**
   ```bash
   .venv/bin/python -m quote_bot login
   ```
   A Chrome window opens with RocketFlood and Neptune in two tabs. Sign in to both the way you normally do
   (Neptune: then "An Agent"). The bot never sees or types the password. When both show you signed in, go
   back to Terminal and press Enter. The session is saved in the `chrome-profile` folder.

## The test run

4. **Build a tiny queue.** Pick one ZIP you know, for example Seffner:
   ```bash
   .venv/bin/python -m quote_bot build-queue --zips 33584 --backups 1
   ```
   This talks only to the free ArcGIS, FEMA and Florida parcel services (no portals). It can take a few
   minutes if the MLS sheet has nothing for that ZIP and the parcel layer is slow. The last log line says
   how many AE and X rows it added. Open the sheet: the `queue` tab should show rows like `33584-AE-1`
   and `33584-X-1` with status `pending`; the hidden `private` tab holds their addresses.

5. **Run one property and watch.** Pick the X row first (cheapest, least likely to be declined):
   ```bash
   .venv/bin/python -m quote_bot run-once --pause-on-error --row-id 33584-X-1
   ```
   What you should see, in order:
   - Chrome opens on RocketFlood, types the address, picks the autocomplete row, waits for
     "Pulling property data", fills the client fields, clicks Slab, sets 250,000 / 0 / 250,000 and the
     10,000 deductible, waits a second, clicks "No" for All, then Get Quotes.
   - The results list fills over 20 to 40 seconds. The bot reads it; it clicks nothing on this screen.
   - Chrome moves to the Neptune map for the same address, clicks OK, then One Home, sets Producer
     Name, construction, contents, deductible, Mobile home No, Prior losses No, and the applicant fields.
   - The price at the top right settles. The bot reads it and stops. It does not click Bind.
   - Terminal prints `run-once: ok 33584-X-1 ...` and Chrome closes.

   If a step fails, Terminal prints `PORTAL PROBLEM: ...` naming the step, and Chrome stays open on the
   failing page so you can see what the portal shows. Press Enter to let the run finish. A screenshot is
   in `logs/screens/` and a page dump in `logs/pages/`. Most first-run problems are a label that differs
   from the brief; the fix is one string in `quote_bot/portals/selectors.py`. Then run step 5 again. After
   a portal error the queue row stays `pending`, so the same address is reused. If a portal rejected the
   address itself, the row becomes `rejected` and its backup is promoted: run that one instead
   (`--row-id 33584-X-2`). `--row-id` only runs `pending` rows; if it refuses, Terminal names the row to use.

6. **Check the row.** In the `results` tab the new row should have:
   - `status` = `ok`
   - `rocket_app_id` like `RMGA123456` and `neptune_quote_no` like `FL6348...`
   - `wright_nfip`, `neptune_premium`, `cheapest_private_carrier` and `cheapest_private_premium` filled
   - `sqft`, `rocket_sqft_prefill`, `neptune_sqft_prefill`, `county_sqft` and `sqft_source`
     (`portal` normally, `county` if a pre-fill was outside 1,200 to 1,700 and the county figure was typed)
   - `construction` and `construction_source` (`portal`, or `assumed` when Rocket left it blank)
   - `neptune_zone` and `zone_mismatch` = `n`
   - `notes` without any address text
   Compare the premiums with the numbers on screen while Chrome was open. If anything is off, say which
   column and I will fix the parser.

7. **Run the AE row the same way.**
   ```bash
   .venv/bin/python -m quote_bot run-once --pause-on-error --row-id 33584-AE-1
   ```
   An AE home can come back `neptune_status` = `declined` (for example, Neptune wants an elevation
   certificate). That is a valid result, not an error: the row still says `status` = `ok` with the
   Rocket carriers filled.

8. **Check state.**
   ```bash
   .venv/bin/python -m quote_bot status
   ```
   It should say `paused: none` and a failure streak of 0. If a failed attempt left a pause, run
   `.venv/bin/python -m quote_bot resume`.

9. **Load the pilot rows.** Put the hand-pilot log at `~/Downloads/quotes.csv` and run:
   ```bash
   .venv/bin/python -m quote_bot import-pilot --csv ~/Downloads/quotes.csv
   ```
   It replaces the four seed rows in `results` with every CSV row except the `X?` and `AE*` ones, puts the
   addresses in the hidden `private` tab, and prints how many rows it read, skipped and imported. If it
   says a required column is missing, tell me the header names and I will map them. Do this before the
   schedule is on.

## Turning the schedule on (only after both rows look right)

10. Build the real queue. All 825 ZIPs take a while (the parcel layer is slow), so start with a chunk:
   ```bash
   .venv/bin/python -m quote_bot build-queue --limit 40
   ```
   The nightly job (2:15am) keeps topping it up from here on.
11. Start the two launchd jobs:
    ```bash
    launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.shoutflood.quotebot.plist
    ```
    ```bash
    launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.shoutflood.quotebot.queue.plist
    ```
    The hourly job runs 7am to 9pm with a random 0 to 10 minute delay. Keep the Mac awake and logged in.
    To stop either one: `launchctl bootout gui/$(id -u)/com.shoutflood.quotebot` (add `.queue` for the
    nightly job).

## If something goes wrong later

- A login page on either portal pauses the job and sends you one notification. Run `login`, then `resume`.
- Three failures in a row on the same step pause the job and notify you once; that usually means a
  portal changed its layout. Look at `logs/quote-bot.log`, `logs/screens/`, fix `selectors.py`, `resume`.
- `logs/` can contain addresses (screenshots of the portal page). It stays on the Mac and is git-ignored.
