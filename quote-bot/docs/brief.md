# ShoutFlood Quote Bot: build brief for Claude Code

Owner: Matt Williams (ShoutFlood). Host: Matt's office Mac mini (always on, already logged into Chrome).
Written 2026-12-14 from a hand-run pilot on both portals. Everything below was tested by hand in that pilot.

## 1. Goal

Every hour, automatically:
1. Pick one Florida single-family home that fits the sample rules (section 3).
2. Quote it on RocketFlood (returns Wright NFIP plus several private carriers) and on Neptune.
3. Write one row of results to a Google Sheet.

Target pace: 12 to 24 properties a day. First full pass: one A/AE home and one X home for every residential Florida ZIP code (about 2,000 properties).
The data feeds ShoutFlood county, city and ZIP pages ("in ZIP 33565, an AE-zone 1-story frame home quoted $X NFIP, $Y Neptune, $Z cheapest other private").

No Claude/LLM calls in the hourly loop. The loop is plain code (Python or Node + Playwright). Claude is used only to build it, to fix it when a portal changes, and for a weekly QA pass (section 9).

## 2. Hard rules

- Never type, store or log a portal password. Use the Chrome profile Matt is already signed into (Playwright `launchPersistentContext` pointed at a dedicated copy of his Chrome profile, or connect over CDP to a Chrome he leaves open). If a portal shows a login page, stop that run, mark the row `needs_login`, and send Matt one notification (Telegram/Hermes is fine). Do not retry until he logs back in.
- Never click Bind, Submit Application, Email Quote, Send, or anything that sends or binds. Quote only.
- Never download PDFs. Not needed. Record the portal quote number instead.
- One property at a time, about 1 per hour, with a random delay of a few minutes. Do not run portals in parallel at high speed.
- No names or addresses ever leave the sheet. Pages get ZIP, county, city, zone and home description only.

## 3. Sample rules (every quote)

| Field | Value |
|---|---|
| Applicant first name | County name, e.g. `Pinellas` |
| Applicant last name | `Quote AE` or `Quote X` (use `Quote A`, `Quote AH`, etc. if that is the FEMA zone) |
| Email | matt@browninsuranceservices.com |
| Phone | 7274755630 |
| Producer name (Neptune) | Matthew Williams |
| Building type / use | Single family, primary home, owner occupied |
| Dwelling / building limit | 250,000 |
| Dwelling replacement cost (Rocket) | 250,000 |
| Contents | 0 |
| Deductible | 10,000 |
| Prior flood loss, CBRA, non-participating community, mobile home, over water, under construction | All No |
| Foundation | Slab (non-elevated) unless the portal's own data says otherwise |
| Year built, sq ft, stories, construction | Accept what the portal pre-fills. Neptune defaults construction to Wood Frame, so set Neptune's construction to match what RocketFlood pre-filled (Masonry vs Frame) so both portals rate the same building |

## 4. Property picker (free, no LLM)

Inputs:
- Matt's MLS tracker Google Sheet `Brown_Insurance_MLS Lead_Tracker`, ID `1xd4W9neLUHBHp1Jh7jX8zP4kf4ZJSSwF33I3Z7RFe7I`, tab `📋 Lead Tracker`. Header row 2. Columns: D Property Style, G Address, H City, I State, J Zip, K Year Built, L Sq Ft. The Flood Zone column E is empty, so do not rely on it.
- Later add other sources (Zillow export, county parcel data) for ZIPs the MLS sheet does not cover. In the pilot, Miami-Dade had zero qualifying MLS rows. Manatee, Brevard and Santa Rosa had no X-zone rows.

Filter: Property Style contains "Single Family"; year built 1970 or newer; 1,200 to 1,700 sq ft; skip addresses with `#`, `UNIT`, `APT`.

Zone lookup per address:
1. Geocode with ArcGIS World Geocoder (free for non-stored use):
   `https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates?f=json&maxLocations=1&outFields=Subregion,Addr_type&SingleLine=<address, city, FL zip>`
   Keep only `score >= 95` and `Addr_type == "PointAddress"`. `Subregion` gives the county (e.g. "Pasco County"), so use it to confirm the county.
2. FEMA NFHL flood zone at that point:
   `https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query?geometry=<x>,<y>&geometryType=esriGeometryPoint&inSR=4326&spatialRel=esriSpatialRelIntersects&outFields=FLD_ZONE,ZONE_SUBTY,STATIC_BFE&returnGeometry=false&f=json`
3. Classify:
   - AE bucket: FLD_ZONE starts with A (A, AE, AH, AO). Prefer ZONE_SUBTY not "COASTAL FLOODPLAIN" and lower STATIC_BFE, because Matt wants inland, lower-cost examples.
   - X bucket: FLD_ZONE = X and ZONE_SUBTY = "AREA OF MINIMAL FLOOD HAZARD".
   - Reject: any V zone, or a point returning more than one zone.
4. Extra X check (learned in the pilot): build a ~30 m buffer around the point (or query with the building polygon Neptune returns). If any A or V zone touches it, do not use it as an X example. The pilot's Seffner "X" home sat on a zone line. FEMA said X at the point, Neptune rated it AE, and private carriers priced it at $2,400.

Queue: a `queue` tab in the results sheet with one AE and one X candidate per ZIP. Each candidate is used once, and backups are kept for when a portal rejects the address.

## 5. RocketFlood flow (tested)

Portal: `https://v2.agentportal.rocketmga.com/` (agent login link on rocketmga.com). Dashboard shows "Start Creating a New Quote".
1. Tab `Residential Primary` is selected by default. Type the address into `Enter Address, City, State, Zip`. Wait for the autocomplete row and click it (required). Click the round arrow button.
2. Loading screen ("Pulling property data…", about 10 to 20 s). The URL becomes `/applications/RMGA######`. Save that ID.
3. Client Information: `First Name`, `Last Name`, `Email` (pre-filled with tbd@gmail.com, so clear it first), `Phone` (pre-filled placeholder, so clear it first).
4. Property Information pre-fills year built, square footage, construction type, stories, garage. Read and record those values. Foundation type has no default: click `Slab`. A "Stairs leading to front door" field then appears; leave it at 0.
5. Coverages: `Dwelling limit` 250000, `Contents limit` 0, `Dwelling replacement cost` 250000. `Deductible` is a custom dropdown: click it, then the `10,000` option.
6. Underwriting: click `"No" for All`.
7. The `Errors` counter in the top bar must read 0. Click `Get Quotes`.
8. Results load over 20 to 40 s. Wait until the list stops changing. Each row has carrier, `$` premium and quote ID. Carriers seen: Wright NFIP, Bankers NFIP, NAT GEN NFIP, Sterling, AON Edge, Wright FocusFlood, Annex. Rows with $0 and "Alerts" (CAT Coverage, Millennial, Flow Flood, Beyond Floods, DUAL) are declines or no-quotes; record them as declined. The Neptune tile shows "Reactivation in Progress", so Neptune does not come through Rocket.
9. Field changes do not always register on the first try (React inputs). After filling, read each value back and retry once if it is wrong. In the pilot, the dwelling limit once stayed at the pre-filled 205,500.

## 6. Neptune flow (tested)

Portal: `https://neptuneflood.com/agent-hub/#/home` (Neptune login, then "An Agent").
1. Shortcut: go straight to `https://neptuneflood.com/agent-hub/#/v2/map/<address>`, where `<address>` is `123 Main St City, FL 33333` URL-encoded twice (spaces become `%2520`, commas `%252C`). The page shows the address and outlines the building. Click `OK`.
2. Product page: click `One Home` (Primary Flood Insurance). This creates the quote. The URL becomes `#/quote/FL6348XXXXXXXX`. Save that quote number.
3. The quote page pre-fills year built, flood zone, square feet, stories and occupancy. Record Neptune's flood zone. If it differs from the FEMA bucket, flag the row (see the pilot Seffner example).
4. Set: `Producer Name` = Matthew Williams; Construction radio to match Rocket (masonry / wood); `Contents Coverage` 0; Deductible radio `10000`; Mobile home = No; Prior losses = No.
5. Application: First Name, Last Name, Email, Phone (Tab moves between them).
6. The price at the top right ("$X Policy Cost") updates live. Read it once the error count is gone (the `Bind` button appears). Do not click Bind.

## 7. Output: Google Sheet `ShoutFlood Quote Data`

One row per property:
run_date, county, city, zip, fema_zone, zone_subtype, bfe, neptune_zone, zone_mismatch (y/n), year_built, sqft, stories, construction, foundation, rocket_app_id, wright_nfip, bankers_nfip, natgen_nfip, cheapest_private_carrier, cheapest_private_premium, all_private (carrier:premium list), declined_carriers, neptune_quote_no, neptune_premium, cheapest_overall_carrier, cheapest_overall_premium, private_beats_nfip (y/n), status (ok / needs_login / portal_error / address_rejected), notes.

The address lives only in a hidden `private` tab keyed by row ID, and never goes to the site.

Seed rows already collected by hand (2026-12-14):
| County | Zone | Home | Wright NFIP | Cheapest other private | Neptune |
|---|---|---|---|---|---|
| Pinellas | AE (BFE 10) | 1977 masonry 1-story, 1,304 sf, slab | 3,231 | Sterling 4,931 | 5,474.49 |
| Pinellas | X | 1996 masonry 1-story, 1,497 sf, slab | 689 | Sterling 184 | 469.95 |
| Hillsborough | AE (riverine) | 2000 frame 1-story, 1,296 sf, slab | 612 | Sterling 341 | 514.36 |
| Hillsborough | flagged | FEMA point X, Neptune AE (zone line) | 768 | Sterling 2,410 | 1,039.65 |

## 8. Scheduling and resilience

- macOS `launchd` job, hourly, roughly 7am to 9pm, with a random 0 to 10 minute offset.
- One run = 1 property, both portals. Hard timeout 10 minutes.
- Log every run to `logs/` plus the sheet `status` column. Take a screenshot on any failure.
- If the same step fails 3 runs in a row, stop and notify Matt. That usually means a portal changed its layout and needs a fix.
- Keep selectors in one config file so a layout change is a one-file fix.

## 9. Weekly Claude QA (scheduled task, light)

Once a week: read new rows, flag outliers (X-zone premium over $1,500, AE under $300, zone mismatches, missing carriers), and refresh per-county and per-ZIP summaries (median premium by zone, share where private beat NFIP, cheapest carrier counts) in a `summary` tab for page building.

## 10. Before scaling past the pilot: Matt to check

- RocketFlood and Neptune agent agreements / portal terms on automated or bulk quoting. This is a business risk to check, not a known violation. Ask the reps directly.
- On the website, label every figure as a sample quote for the described home, coverage and date, not an offer or a rate guarantee.
