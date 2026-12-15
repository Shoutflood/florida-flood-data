# Pilot update (2026-12-14), from Matt, verbatim

Pilot update (2026-12-14): all 18 counties are done, 36 homes. Attached quotes.csv is the full log. Update the build with these lessons before finishing:

1. SEED DATA: Replace the 4 seed rows with all rows in quotes.csv. Skip rows with zone_type "X?" or "AE*" (FEMA said X, carriers rated AE). Addresses go only in the private tab.

2. PICKER, ADD A SECOND SOURCE: The MLS sheet ran out fast. Polk's "Single Family" rows were mobile homes, and Miami-Dade had none. Add the free Florida statewide parcel layer:
   https://services9.arcgis.com/Gh9awoU677aKree0/arcgis/rest/services/Florida_Statewide_Cadastral/FeatureServer/0/query
   Filter: DOR_UC='001' AND ACT_YR_BLT>=1970 AND TOT_LVG_AR between 1200 and 1700 AND NO_BULDNG=1. Fields: PHY_ADDR1, PHY_CITY, PHY_ZIPCD, ACT_YR_BLT, TOT_LVG_AR. Use returnGeometry=true, outSR=4326, and a small envelope (about 0.012 degrees) around a point.
   - These queries are slow (30-60 s) and flaky: random 400s and empty responses. Run them in the nightly queue builder with retries, never in the hourly loop. ZIP-only "where" queries timed out, so use envelopes. A point query for one address is fast.
   - Asking for LND_SQFOOT caused 400 errors. Work out lot size from the parcel geometry instead.
   - Reject lots under about 6,000 sq ft. Attached villas and townhouse rows are also coded 001 (Wellington, Royal Palm Beach, Port Charlotte).
   - X check: query FEMA with the whole parcel's bounding box. Accept only if every zone returned is X.

3. SQUARE FOOTAGE: The portals' pre-fill sometimes disagrees with the county roll (Neptune said 1,048, county 1,381). If the pre-fill is outside 1,200-1,700, enter the county figure in BOTH portals. Record both numbers.

4. CONSTRUCTION: Rocket often leaves it blank. Rule: Panhandle counties = Frame, everywhere else = Masonry. Mark these "assumed". If Rocket has a value, set Neptune to match.
   - Neptune's Masonry radio sometimes doesn't take on the first click. Read back which radio is checked, and retry once.

5. ROCKET: The form changes shape by home (no-garage homes have fewer fields), so find fields by their labels, never by position. Wait about 1 second after picking the deductible before clicking "No" for All.

6. NEPTUNE EDGE CASES:
   - Vacant lot: the map shows "We may have had issues identifying this property's location" and no outline. Reject the address. No quote is created.
   - Declines: Neptune declined one AE home that needs an elevation certificate. Record neptune_status = declined, not an error.
   - Quote numbers start with FL6348 or FL6349. Don't hardcode the prefix.

7. FIRST LIVE TEST: When the code is done, give me simple step-by-step instructions to run ONE property on the Mac mini while I watch, before the hourly schedule is turned on.

## Notes added while building (2026-12-15)

- The quotes.csv attachment did not arrive in the build container or in Drive. `import-pilot` is built against the column names
  implied above (county, city, zip, zone_type, year_built, sqft, construction, address, carrier premiums, neptune columns) with
  lenient header matching, and reports any column it cannot map. Run it once the file is available.
- Live probe of the parcel layer: with exactly the five fields above and a plain `xmin,ymin,xmax,ymax` envelope, a 0.012-degree
  box around Clearwater returned 135 parcels in 15 s. Adding extra fields or a JSON envelope produced the 400 described above.
  PHY_ZIPCD comes back as a number (33756.0). Geometry is polygon rings in WGS84 when `outSR=4326`.
- FEMA NFHL accepts `geometryType=esriGeometryEnvelope`; a 60 m box answered in under a second.
