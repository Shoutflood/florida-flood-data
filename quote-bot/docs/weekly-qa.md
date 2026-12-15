# Weekly QA pass (scheduled Claude task)

Once a week, on the Mac mini or wherever the sheet is reachable:

1. Run `.venv/bin/python -m quote_bot summarize` in `quote-bot/`. It rewrites the `summary` tab
   (per county and per ZIP: n, median Wright NFIP, median Neptune, median cheapest other private,
   share where a private carrier beat NFIP, most frequent cheapest carrier) and prints outlier flags:
   - X-zone premium over $1,500
   - AE premium under $300
   - zone mismatch (FEMA point zone vs Neptune's zone)
   - `ok` rows missing Wright NFIP or Neptune (a Neptune decline is flagged as `neptune declined`, which
     is expected now and then on AE homes and needs no action)
   - rows where `sqft_source` is `county` or `construction_source` is `assumed` are normal; they only
     say the county figure or the county rule was used instead of the portal pre-fill
2. Read the new `results` rows since last week. For each flag, decide: keep (note why in `notes`),
   or mark `status` = `excluded` so page building skips it.
3. Check `status` counts: many `portal_error` or `address_rejected` rows mean a selector or the
   picker needs a fix. `needs_login` means Matt has to sign in again (`login`, then `resume`).
4. Report in two or three lines: rows added, flags, anything that needs Matt.

Suggested prompt for the scheduled task:

> In `quote-bot/`, run `summarize`, then review the `results` rows added in the last 7 days in the
> ShoutFlood Quote Data sheet. Explain each printed flag in one line, mark clearly bad rows
> `excluded`, and summarize counts by status and by county. Do not run portals and do not touch the
> `private` tab.
