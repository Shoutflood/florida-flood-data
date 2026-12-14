from quote_bot.models import GeoPoint
from quote_bot.picker.geocode import GEOCODE_URL, geocode, parse_geocode_response

CANDIDATE = {
    "address": "400 S Fort Harrison Ave, Clearwater, Florida, 33756",
    "location": {"x": -82.800622471981, "y": 27.961383083817},
    "score": 100,
    "attributes": {"Addr_type": "PointAddress", "Subregion": "Pinellas County"},
}


def response(**changes):
    candidate = {**CANDIDATE, **changes}
    return {"spatialReference": {"wkid": 4326}, "candidates": [candidate]}


class FakeResponse:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        return None

    def json(self):
        return self._data


class FakeSession:
    def __init__(self, data):
        self.data = data
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params, timeout))
        return FakeResponse(self.data)


def test_point_address_with_high_score_is_accepted():
    point = parse_geocode_response(response())
    assert point == GeoPoint(x=-82.800622471981, y=27.961383083817, county="Pinellas County", score=100,
                             addr_type="PointAddress")


def test_low_score_is_rejected():
    assert parse_geocode_response(response(score=94)) is None
    assert parse_geocode_response(response(score=95)) is not None


def test_non_point_address_is_rejected():
    attrs = {"Addr_type": "StreetAddress", "Subregion": "Pinellas County"}
    assert parse_geocode_response(response(attributes=attrs)) is None


def test_no_candidates_is_none():
    assert parse_geocode_response({"candidates": []}) is None
    assert parse_geocode_response({}) is None


def test_geocode_builds_single_line_and_params():
    session = FakeSession(response())
    point = geocode("400 S Fort Harrison Ave", "Clearwater", "33756", session=session)
    assert point is not None and point.county == "Pinellas County"
    url, params, timeout = session.calls[0]
    assert url == GEOCODE_URL
    assert params["SingleLine"] == "400 S Fort Harrison Ave, Clearwater, FL 33756"
    assert params["f"] == "json" and params["maxLocations"] == 1
    assert params["outFields"] == "Subregion,Addr_type"
    assert timeout == 20
