# Pilot Lessons Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Fold the seven lessons of the 2026-12-14 hand pilot into quote-bot: pilot data import, a statewide parcel source for the picker, square-footage and construction rules, Rocket timing, Neptune edge cases, and a watched first-run guide.

**Architecture:** Pure functions carry each rule (`rules.py`, `picker/parcels.py`, `pilot_import.py`); Playwright flows call them through the existing step runner; sheet schema gains six columns and the real sheet header is rewritten once.

**Tech Stack:** Python 3.11, requests, Playwright, gspread, pytest. Spec: `docs/specs/2026-12-15-pilot-update.md` (and `docs/brief.md`).

## Global Constraints
- Hard rules of the brief stand: no passwords, no Bind/Submit/Email/Send, no PDFs, one property per hour, addresses only in `private`.
- Parcel-layer calls run only in `build-queue` (nightly), never in `run-once`.
- Parcel query: exactly `outFields=PHY_ADDR1,PHY_CITY,PHY_ZIPCD,ACT_YR_BLT,TOT_LVG_AR`, `returnGeometry=true`, `outSR=4326`, envelope 0.012 deg, where `DOR_UC='001' AND ACT_YR_BLT>=1970 AND TOT_LVG_AR BETWEEN 1200 AND 1700 AND NO_BULDNG=1`.
- Lot size from geometry; reject under 6,000 sq ft. X accepted only if every zone in the parcel bbox is X.
- Sqft rule: pre-fill outside 1,200-1,700 -> enter county figure in both portals; record both.
- Construction: Rocket value wins; blank -> Panhandle counties Frame, else Masonry, marked "assumed"; Neptune radio read back, retry once.
- Neptune: vacant-lot text -> address rejected; decline -> neptune_status=declined (not an error); quote number prefix not hardcoded.

## Review Focus
- Parcel ring with a hole (two rings) must not double-count area; lot filter must use net area.
- A parcel whose PHY_ZIPCD differs from the ZIP being built must be skipped (envelope crosses ZIP lines).
- Rocket sqft pre-fill like "1,048" (comma) must parse and trigger the county override; blank pre-fill must not.
- Neptune decline text appearing while the price is still blank must yield status declined with no PortalError.
- Pilot CSV header variants (`Zone Type`, `zone_type`, `Sq Ft`) must map; an unmapped required column must stop the import with a clear message.

## Tasks
1. Results schema: new columns (`rocket_sqft_prefill`, `neptune_sqft_prefill`, `county_sqft`, `sqft_source`, `construction_source`, `neptune_status`); models gain the fields; `derive` fills them; `flag_outliers` ignores missing Neptune premium when declined. Rewrite the real sheet header and re-seed the 4 rows under it (MCP, outside tests).
2. `pilot_import.py` + CLI `import-pilot --csv PATH [--replace-seeds]`: lenient header map, skip zone_type with `?` or `*`, results + private rows with ids `PILOT-n`, refuse on missing required columns.
3. `picker/parcels.py`: `envelope`, `polygon_area_sqft`, `bbox`, `centroid`, `parse_parcel_features`, `query_parcels` (fixed params), `ParcelRow`; `geocode_zip` for a ZIP centroid.
4. `fema.query_zones_envelope`; `classify(..., strict_x=)`; `LookupService.classify_parcel` (cached by address key, retries).
5. `build_queue(..., sources=)`: MLS first, parcels when a bucket is still short; `source` column `parcel`; CLI `--sources`; nightly launchd plist `com.shoutflood.quotebot.queue.plist` + install.sh.
6. `rules.py`: `PANHANDLE_COUNTIES`, `default_construction(county)`, `sqft_override(prefill, county_sqft)`; `QuoteJob.county_sqft`; runner passes effective construction and sources to both flows and records sources.
7. Rocket flow: sqft override, construction entry via `choose_option`, `AFTER_DEDUCTIBLE_PAUSE_S = 1.0` with injectable sleep, optional garage/stairs by label.
8. Neptune flow: vacant-lot marker -> AddressRejected; decline markers -> status declined; `click_radio_verified`; sqft override; quote-number regex `#/quote/(\w+)`.
9. Docs: README sections, `docs/first-live-test.md`, `run-once --row-id`, `.env.example` unchanged, PR body refresh.
