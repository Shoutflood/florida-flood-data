# Columns

Policy data as of July 2026. Claims window 2016-07-03 to 2026-07-04 (10 years, by date of loss).
Source for every column: FEMA OpenFEMA, FIMA NFIP Redacted Policies v2 and FIMA NFIP Redacted Claims v2.

## florida-counties.csv

| Column | Meaning |
|---|---|
| `county_fips` | Five-digit county FIPS code (Florida is 12). |
| `county` | County name. |
| `nfip_policies_in_force` | NFIP flood policies in force on the as-of date. Condo master policies count each unit they cover. |
| `avg_premium_paid` | Average NFIP premium paid per policy, whole dollars a year, all policy types. Condo units covered by one master policy pull this down. |
| `single_family_policies` | NFIP policies in force on single-family homes. |
| `avg_premium_paid_single_family` | Average NFIP premium paid on single-family homes, whole dollars a year. Blank when fewer than 50 single-family policies. |
| `high_risk_zone_share` | Share of policies rated in a high-risk flood zone (zones starting with A or V), 0 to 1. |
| `nfip_claims_10yr` | NFIP flood claims with a date of loss in the 10-year window. |
| `nfip_claims_paid_10yr_usd` | Dollars paid on those claims: building plus contents plus increased cost of compliance. |
| `nfip_claims_all_time` | Every NFIP flood claim on record for the county. |
| `as_of` | Policy data date. |
| `claims_window_start` | First day of the 10-year claims window. |
| `claims_window_end` | Last day of the 10-year claims window. |

## florida-zips.csv

| Column | Meaning |
|---|---|
| `zip` | Five-digit ZIP code as FEMA reports it on the policy. |
| `county_fips` | The county with the most policies in this ZIP code. |
| `county` | That county's name. |
| `nfip_policies_in_force` | NFIP flood policies in force on the as-of date. Condo master policies count each unit they cover. |
| `avg_premium_paid` | Average NFIP premium paid per policy, whole dollars a year. Blank where FEMA counts condo units one by one (policies more than 1.25 times policy records), because that average would describe condo units, not homes. |
| `single_family_policies` | NFIP policies in force on single-family homes. |
| `avg_premium_paid_single_family` | Average NFIP premium paid on single-family homes, whole dollars a year. Blank when fewer than 50 single-family policies. |
| `high_risk_zone_share` | Share of policies rated in a high-risk flood zone (zones starting with A or V), 0 to 1. |
| `nfip_claims_10yr` | NFIP flood claims with a date of loss in the 10-year window. |
| `nfip_claims_paid_10yr_usd` | Dollars paid on those claims: building plus contents plus increased cost of compliance. |
| `nfip_claims_all_time` | Every NFIP flood claim on record for the ZIP code. |
| `as_of` | Policy data date. |
| `claims_window_start` | First day of the 10-year claims window. |
| `claims_window_end` | Last day of the 10-year claims window. |

## Rules

- Only places with 50 or more NFIP policies in force are listed.
- These are averages of what NFIP policyholders paid. They are not quotes. Under FEMA's current rating, each building is priced on its own.
- Private flood insurance is not in FEMA's data, so these files cover NFIP policies only.
- A ZIP code is listed under the county with the most policies in it.
