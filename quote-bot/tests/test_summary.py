from quote_bot.summary import flag_outliers, summarize


def row(row_id, county, zip_code, zone, status="ok", wright="", neptune="", private="", overall_carrier="",
        overall="", beats="", mismatch="n"):
    return {"row_id": row_id, "county": county, "zip": zip_code, "fema_zone": zone, "status": status,
            "wright_nfip": wright, "neptune_premium": neptune, "cheapest_private_premium": private,
            "cheapest_overall_carrier": overall_carrier, "cheapest_overall_premium": overall,
            "private_beats_nfip": beats, "zone_mismatch": mismatch, "neptune_zone": "AE" if mismatch == "y" else zone}


ROWS = [
    row("seed-1", "Pinellas", "33756", "AE", wright=3231, neptune=5474.49, private=4931, overall_carrier="Wright NFIP", overall=3231, beats="n"),
    row("seed-2", "Pinellas", "33756", "X", wright=689, neptune=469.95, private=184, overall_carrier="Sterling", overall=184, beats="y"),
    row("seed-3", "Hillsborough", "33584", "AE", wright=612, neptune=514.36, private=341, overall_carrier="Sterling", overall=341, beats="y"),
    row("seed-4", "Hillsborough", "33584", "X", wright=768, neptune=1039.65, private=2410, overall_carrier="Wright NFIP", overall=768, beats="n", mismatch="y"),
    row("33565-AE-1", "Hillsborough", "33565", "AH", wright="", neptune=600, private="", overall_carrier="Neptune", overall=600, beats=""),
    row("33756-X-2", "Pinellas", "33756", "X", status="portal_error"),
    row("33602-AE-1", "Hillsborough", "33602", "AE", wright=250, neptune=410, private=280, overall_carrier="Wright NFIP", overall=250, beats="n"),
]


def by_key(rows):
    return {(r["level"], r["key"], r["bucket"]): r for r in rows}


def test_county_level_medians_and_shares():
    out = by_key(summarize(ROWS, updated="2026-12-15"))
    pin_x = out[("county", "Pinellas", "X")]
    assert pin_x["n"] == 1 and pin_x["median_nfip"] == 689 and pin_x["median_neptune"] == 469.95
    assert pin_x["median_cheapest_private"] == 184 and pin_x["share_private_beats_nfip"] == 1.0
    assert pin_x["top_cheapest_carrier"] == "Sterling" and pin_x["top_cheapest_carrier_n"] == 1
    assert pin_x["county"] == "Pinellas" and pin_x["updated"] == "2026-12-15"
    hil_ae = out[("county", "Hillsborough", "AE")]
    assert hil_ae["n"] == 3  # seed-3, the AH row and 33602-AE-1
    assert hil_ae["median_nfip"] == 431  # median of 612 and 250
    assert hil_ae["median_neptune"] == 514.36
    assert hil_ae["share_private_beats_nfip"] == 0.5  # y, n; the blank is left out
    assert ("county", "Pinellas", "X") in out and out[("county", "Pinellas", "X")]["n"] == 1  # error row excluded


def test_zip_level_rows_carry_the_county():
    out = by_key(summarize(ROWS, updated="2026-12-15"))
    z = out[("zip", "33584", "X")]
    assert z["n"] == 1 and z["county"] == "Hillsborough" and z["median_nfip"] == 768
    assert out[("zip", "33565", "AE")]["median_nfip"] == "" and out[("zip", "33565", "AE")]["median_neptune"] == 600


def test_rows_are_ordered_county_then_zip():
    rows = summarize(ROWS, updated="2026-12-15")
    levels = [r["level"] for r in rows]
    assert levels == sorted(levels, key=lambda l: 0 if l == "county" else 1)
    assert [r["key"] for r in rows if r["level"] == "county"][:2] == ["Hillsborough", "Hillsborough"]


def test_flag_outliers_covers_the_weekly_qa_rules():
    flags = flag_outliers(ROWS)
    assert any(f.startswith("seed-4:") and "mismatch" in f for f in flags)
    assert any(f.startswith("seed-4:") and "1500" in f for f in flags)
    assert any(f.startswith("33565-AE-1:") and "wright_nfip" in f for f in flags)
    assert any(f.startswith("33602-AE-1:") and "300" in f for f in flags)
    assert not any(f.startswith("33756-X-2:") for f in flags)
    assert not any(f.startswith("seed-2:") or f.startswith("seed-3:") for f in flags)


def test_flag_outliers_does_not_call_a_neptune_decline_a_missing_premium():
    declined = dict(row("33565-AE-2", "Hillsborough", "33565", "AE", wright=900, neptune="", private=950,
                        overall_carrier="Wright NFIP", overall=900, beats="n"), neptune_status="declined")
    flags = flag_outliers([declined])
    assert not any("missing neptune_premium" in f for f in flags)
    assert any("neptune declined" in f for f in flags)
