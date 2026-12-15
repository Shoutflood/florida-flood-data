from quote_bot.rules import (
    MAX_SQFT, MIN_SQFT, PANHANDLE_COUNTIES, default_construction, effective_construction, parse_sqft, sqft_override,
)


def test_panhandle_counties_default_to_frame_everything_else_to_masonry():
    assert "Escambia" in PANHANDLE_COUNTIES and "Bay" in PANHANDLE_COUNTIES and "Leon" in PANHANDLE_COUNTIES
    assert default_construction("Escambia") == "Frame" and default_construction("Santa Rosa County") == "Frame"
    assert default_construction("Pinellas") == "Masonry" and default_construction("miami-dade") == "Masonry"
    assert default_construction("") == "Masonry"


def test_effective_construction_prefers_rocket_and_marks_assumptions():
    assert effective_construction("Masonry", "Escambia") == ("Masonry", "portal")
    assert effective_construction("  ", "Escambia") == ("Frame", "assumed")
    assert effective_construction(None, "Pinellas") == ("Masonry", "assumed")


def test_parse_sqft_handles_commas_and_blanks():
    assert parse_sqft("1,048") == 1048 and parse_sqft("1381 sq ft") == 1381 and parse_sqft("") is None and parse_sqft(None) is None


def test_sqft_override_only_when_the_prefill_is_outside_the_band():
    assert (MIN_SQFT, MAX_SQFT) == (1200, 1700)
    assert sqft_override("1,048", 1381) == 1381          # Neptune said 1,048, county 1,381 (pilot)
    assert sqft_override("1750", 1600) == 1600
    assert sqft_override("1,497", 1497) is None          # in band: accept the portal
    assert sqft_override("1450", 1300) is None           # in band even though it differs from the county
    assert sqft_override("", 1381) == 1381               # blank pre-fill: enter the county figure (the portal needs one)
    assert sqft_override(None, 1381) is None             # field not found on this form: nothing to type into
    assert sqft_override("1048", None) is None           # nothing to enter without a county figure
