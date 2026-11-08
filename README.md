# Florida flood insurance data (NFIP)

Florida NFIP flood insurance by county and by ZIP code: policies in force, average premium paid,
share in high-risk flood zones, and flood claims over the last 10 years. Free to use with credit.

- `florida-counties.csv`: 66 counties
- `florida-zips.csv`: 825 ZIP codes (249 with the average premium left blank because FEMA counts condo units one by one there)
- `columns.md`: every column, its meaning and its source

Policy data as of July 2026. Claims window 2016-07-03 to 2026-07-04.

## Source

FEMA OpenFEMA: [FIMA NFIP Redacted Policies v2](https://www.fema.gov/openfema-data-page/fima-nfip-redacted-policies-v2)
and [FIMA NFIP Redacted Claims v2](https://www.fema.gov/openfema-data-page/fima-nfip-redacted-claims-v2).
Built by a script from FEMA's files with no hand edits. Only places with 50 or more policies are listed.
These are averages, not quotes. FEMA's data covers NFIP policies only, not private flood insurance.

## How to cite

> Source: ShoutFlood (shoutflood.com), from FEMA OpenFEMA NFIP data. https://www.shoutflood.com/data/florida-flood-insurance-data

## License

[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Use it, share it, change it; give credit as above.
FEMA's source data is public. This dataset is not a FEMA product and is not endorsed by FEMA.

Check any Florida address for its flood zone, free: https://www.shoutflood.com
