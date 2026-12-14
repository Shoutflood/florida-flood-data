from quote_bot.models import MlsRow
from quote_bot.picker.mls import address_excluded, filter_rows, parse_int, parse_mls_row, passes_filter

# Column layout from the brief: A # | B Contract Date | C Producer | D Property Style | E Flood Zone |
# F List Price | G Property Address | H City | I State | J Zip | K Year Built | L Sq Ft | M Beds
def sheet_row(style="Single Family Residence", address="4638 OSSABAW WAY", city="NAPLES", state="FL",
              zip_code="34119", year="2000", sqft="1,540"):
    return ["1", "12/14/2026", "Ashley", style, "", "$489,900", address, city, state, zip_code, year, sqft, "2"]


def row(**overrides) -> MlsRow:
    base = dict(sheet_row=3, style="Single Family Residence", address="4638 OSSABAW WAY", city="NAPLES",
                state="FL", zip="34119", year_built=2000, sqft=1540)
    base.update(overrides)
    return MlsRow(**base)


def test_parse_int_strips_commas_and_blanks():
    assert parse_int("1,540") == 1540
    assert parse_int(" 1540 ") == 1540
    assert parse_int("") is None
    assert parse_int("n/a") is None


def test_parse_mls_row_reads_the_brief_columns():
    parsed = parse_mls_row(sheet_row(), sheet_row=3)
    assert parsed == row()


def test_parse_mls_row_returns_none_for_short_rows():
    assert parse_mls_row(["1", "12/14/2026"], sheet_row=3) is None


def test_single_family_required():
    assert passes_filter(row(style="Single Family Residence"))
    assert passes_filter(row(style="single family"))
    assert not passes_filter(row(style="Townhouse"))
    assert not passes_filter(row(style="Condominium"))


def test_year_built_floor_is_1970():
    assert not passes_filter(row(year_built=1969))
    assert passes_filter(row(year_built=1970))
    assert not passes_filter(row(year_built=None))


def test_sqft_band_is_1200_to_1700_inclusive():
    assert not passes_filter(row(sqft=1199))
    assert passes_filter(row(sqft=1200))
    assert passes_filter(row(sqft=1700))
    assert not passes_filter(row(sqft=1701))
    assert not passes_filter(row(sqft=None))


def test_unit_style_addresses_are_excluded():
    assert address_excluded("123 Main St #4")
    assert address_excluded("123 Main St Unit 2")
    assert address_excluded("123 MAIN APT 3")
    assert not address_excluded("123 Main St")
    assert not address_excluded("45 Aptitude Way")  # "APT" only as its own word
    assert not passes_filter(row(address="123 Main St #4"))


def test_state_must_be_florida():
    assert not passes_filter(row(state="GA"))
    assert passes_filter(row(state="fl"))


def test_filter_rows_skips_title_and_header_rows():
    values = [
        ["BROWN INSURANCE SERVICES — MLS LEAD TRACKER"],
        ["#", "Contract Date", "Producer", "Property Style", "Flood Zone", "List Price", "Property Address",
         "City", "State", "Zip", "Year Built", "Sq Ft", "Beds"],
        sheet_row(),
        sheet_row(address="2702 AVENUE B", city="HOLMES BEACH", zip_code="34217", year="1969", sqft="748"),
        sheet_row(address="9 Oak Ln", sqft=""),
    ]
    kept = filter_rows(values)
    assert [r.address for r in kept] == ["4638 OSSABAW WAY"]
    assert kept[0].sheet_row == 3
