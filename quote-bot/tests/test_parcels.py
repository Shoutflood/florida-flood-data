import math

import pytest

from quote_bot.picker.parcels import (
    ENVELOPE_DEG, MIN_LOT_SQFT, PARCEL_OUT_FIELDS, PARCEL_URL, PARCEL_WHERE, ParcelRow, bbox, centroid, envelope,
    geocode_zip, parse_parcel_features, polygon_area_sqft, query_parcels,
)

LAT = 27.96


def square(x, y, side_m, reverse=False):
    dlat = side_m / 111_320
    dlon = side_m / (111_320 * math.cos(math.radians(y)))
    ring = [[x, y], [x + dlon, y], [x + dlon, y + dlat], [x, y + dlat], [x, y]]
    return ring[::-1] if reverse else ring


def test_envelope_is_a_plain_comma_box_of_the_brief_size():
    assert ENVELOPE_DEG == 0.012
    assert envelope(-82.8, 27.96) == "-82.812,27.948,-82.788,27.972"


def test_polygon_area_in_square_feet_handles_holes():
    outer = square(-82.8, LAT, 30)  # 900 m2
    assert polygon_area_sqft([outer]) == pytest.approx(900 * 10.7639, rel=0.02)
    hole = square(-82.79995, LAT + 0.00005, 10, reverse=True)  # 100 m2 cut out
    assert polygon_area_sqft([outer, hole]) == pytest.approx(800 * 10.7639, rel=0.03)


def test_bbox_and_centroid():
    ring = square(-82.8, LAT, 30)
    xmin, ymin, xmax, ymax = bbox([ring])
    assert (xmin, ymin) == (-82.8, LAT) and xmax > -82.8 and ymax > LAT
    cx, cy = centroid([ring])
    assert xmin < cx < xmax and ymin < cy < ymax


def feature(addr, city="CLEARWATER", zipc=33756.0, year=1992.0, sqft=1314.0, side_m=30):
    return {"attributes": {"PHY_ADDR1": addr, "PHY_CITY": city, "PHY_ZIPCD": zipc, "ACT_YR_BLT": year, "TOT_LVG_AR": sqft},
            "geometry": {"rings": [square(-82.8, LAT, side_m)]}}


def test_parse_keeps_only_quotable_single_family_lots_in_the_zip():
    data = {"features": [
        feature("100 MAIN ST"),
        feature("200 OTHER ZIP RD", zipc=33755.0),
        feature("300 SMALL LOT CT", side_m=20),  # 400 m2 = 4,306 sq ft: villa / townhouse size
        feature("400 UNIT RD APT 2"),
        feature("", city="CLEARWATER"),
        feature("500 NO YEAR LN", year=None),
    ]}
    rows = parse_parcel_features(data, "33756")
    assert [r.address for r in rows] == ["100 MAIN ST"]
    r = rows[0]
    assert isinstance(r, ParcelRow) and r.zip == "33756" and r.city == "CLEARWATER" and r.state == "FL"
    assert r.year_built == 1992 and r.sqft == 1314 and r.lot_sqft > MIN_LOT_SQFT
    assert r.source_ref == "parcel" and len(r.rings) == 1 and r.bbox[0] == -82.8


class FakeSession:
    def __init__(self, payload, status=200, text=None):
        self.payload, self.status, self.text_override, self.calls = payload, status, text, []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {}), timeout))
        sess = self

        class Resp:
            status_code = sess.status
            text = sess.text_override if sess.text_override is not None else "{}"

            def raise_for_status(self):
                if sess.status >= 400:
                    raise RuntimeError(f"HTTP {sess.status}")

            def json(self):
                if sess.text_override is not None:
                    import json
                    return json.loads(sess.text_override)
                return sess.payload
        return Resp()


def test_query_parcels_sends_exactly_the_brief_parameters():
    session = FakeSession({"features": [feature("100 MAIN ST")]})
    rows = query_parcels(-82.8, 27.96, "33756", session=session)
    url, params, timeout = session.calls[0]
    assert url == PARCEL_URL
    assert params["where"] == PARCEL_WHERE == "DOR_UC='001' AND ACT_YR_BLT>=1970 AND TOT_LVG_AR BETWEEN 1200 AND 1700 AND NO_BULDNG=1"
    assert params["outFields"] == PARCEL_OUT_FIELDS == "PHY_ADDR1,PHY_CITY,PHY_ZIPCD,ACT_YR_BLT,TOT_LVG_AR"
    assert params["returnGeometry"] == "true" and params["outSR"] == 4326 and params["inSR"] == 4326
    assert params["geometryType"] == "esriGeometryEnvelope" and params["geometry"] == envelope(-82.8, 27.96)
    assert params["f"] == "json" and timeout >= 90
    assert "LND_SQFOOT" not in params["outFields"] and "resultRecordCount" not in params
    assert [r.address for r in rows] == ["100 MAIN ST"]


def test_query_parcels_raises_on_error_or_empty_body_so_the_caller_retries():
    with pytest.raises(RuntimeError):
        query_parcels(-82.8, 27.96, "33756", session=FakeSession({"error": {"code": 400, "message": "Invalid query parameters."}}))
    with pytest.raises(RuntimeError):
        query_parcels(-82.8, 27.96, "33756", session=FakeSession(None, text=""))
    with pytest.raises(RuntimeError):
        query_parcels(-82.8, 27.96, "33756", session=FakeSession({}))
    assert query_parcels(-82.8, 27.96, "33756", session=FakeSession({"features": []})) == []


def test_geocode_zip_returns_the_postal_centroid_and_city():
    session = FakeSession({"candidates": [{"address": "33756, Clearwater, Florida", "score": 100,
                                            "location": {"x": -82.79, "y": 27.95}, "attributes": {"Addr_type": "Postal"}}]})
    assert geocode_zip("33756", session=session) == (-82.79, 27.95, "Clearwater")
    assert session.calls[0][1]["SingleLine"] == "33756, FL"
    assert geocode_zip("00000", session=FakeSession({"candidates": []})) is None


def test_fix_city_replaces_unincorporated_or_blank_parcel_cities_with_the_zip_city():
    from quote_bot.picker.parcels import fix_city
    assert fix_city("Unincorporated County", "Miami") == "Miami"
    assert fix_city("UNINCORPORATED", "Miami") == "Miami"
    assert fix_city("", "Miami") == "Miami"
    assert fix_city("CLEARWATER", "Largo") == "CLEARWATER"
    assert fix_city("Unincorporated County", None) == ""
