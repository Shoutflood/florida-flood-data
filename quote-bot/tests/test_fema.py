from quote_bot.models import Classification, Zone
from quote_bot.picker.fema import BUFFER_METERS, NFHL_URL, ae_sort_key, classify, parse_zones, query_zones

MINIMAL = "AREA OF MINIMAL FLOOD HAZARD"
X_MIN = Zone("X", MINIMAL, None)
AE10 = Zone("AE", "", 10.0)


def test_a_family_zones_fall_in_the_ae_bucket():
    c = classify([AE10], [AE10])
    assert (c.bucket, c.fema_zone, c.bfe) == ("AE", "AE", 10.0)
    assert classify([Zone("AH", "", 6.0)], []).fema_zone == "AH"
    assert classify([Zone("AH", "", 6.0)], []).bucket == "AE"
    assert classify([Zone("A", "", None)], []).bucket == "AE"


def test_minimal_hazard_x_with_clean_buffer_is_the_x_bucket():
    c = classify([X_MIN], [X_MIN])
    assert (c.bucket, c.fema_zone, c.subtype) == ("X", "X", MINIMAL)


def test_x_with_an_a_zone_within_the_buffer_is_rejected():
    c = classify([X_MIN], [X_MIN, AE10])
    assert c.bucket is None
    assert "30 m" in c.reason and "AE" in c.reason


def test_x_with_a_v_zone_within_the_buffer_is_rejected():
    assert classify([X_MIN], [X_MIN, Zone("VE", "", 12.0)]).bucket is None


def test_shaded_x_is_not_used():
    c = classify([Zone("X", "0.2 PCT ANNUAL CHANCE FLOOD HAZARD", None)], [])
    assert c.bucket is None and "0.2 PCT" in c.reason


def test_v_zones_are_rejected():
    assert classify([Zone("VE", "", 14.0)], []).bucket is None
    assert classify([Zone("V", "", None)], []).bucket is None


def test_more_than_one_zone_at_the_point_is_rejected():
    c = classify([AE10, X_MIN], [])
    assert c.bucket is None and "more than one" in c.reason.lower()


def test_no_zone_at_the_point_is_rejected():
    c = classify([], [])
    assert c.bucket is None and c.fema_zone is None


def test_ae_sort_key_prefers_inland_then_lower_bfe():
    riverine8 = Classification("AE", "AE", "", 8.0, "ok")
    riverine12 = Classification("AE", "AE", "", 12.0, "ok")
    coastal6 = Classification("AE", "AE", "COASTAL FLOODPLAIN", 6.0, "ok")
    unknown = Classification("AE", "A", "", None, "ok")
    ordered = sorted([coastal6, unknown, riverine12, riverine8], key=ae_sort_key)
    assert ordered == [riverine8, riverine12, unknown, coastal6]


def test_parse_zones_maps_sentinel_bfe_to_none():
    data = {"features": [
        {"attributes": {"FLD_ZONE": "X", "ZONE_SUBTY": MINIMAL, "STATIC_BFE": -9999.0}},
        {"attributes": {"FLD_ZONE": "AE", "ZONE_SUBTY": None, "STATIC_BFE": 10.0}},
    ]}
    assert parse_zones(data) == [X_MIN, AE10]
    assert parse_zones({}) == []


class FakeSession:
    def __init__(self):
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params, timeout))

        class R:
            @staticmethod
            def raise_for_status():
                return None

            @staticmethod
            def json():
                return {"features": []}

        return R()


def test_query_zones_sends_point_and_optional_buffer():
    session = FakeSession()
    query_zones(-82.8, 27.96, session=session)
    url, params, timeout = session.calls[0]
    assert url == NFHL_URL and timeout == 30
    assert params["geometry"] == "-82.8,27.96"
    assert params["geometryType"] == "esriGeometryPoint" and params["inSR"] == 4326
    assert params["outFields"] == "FLD_ZONE,ZONE_SUBTY,STATIC_BFE" and params["returnGeometry"] == "false"
    assert "distance" not in params

    query_zones(-82.8, 27.96, distance_m=BUFFER_METERS, session=session)
    params = session.calls[1][1]
    assert params["distance"] == 30 and params["units"] == "esriSRUnit_Meter"


def test_query_zones_envelope_sends_a_bounding_box():
    from quote_bot.picker.fema import query_zones_envelope

    class Session:
        def __init__(self):
            self.params = None

        def get(self, url, params=None, timeout=None):
            self.params = params

            class R:
                def raise_for_status(self):
                    pass

                def json(self):
                    return {"features": [{"attributes": {"FLD_ZONE": "X", "ZONE_SUBTY": "AREA OF MINIMAL FLOOD HAZARD", "STATIC_BFE": -9999}}]}
            return R()

    s = Session()
    zones = query_zones_envelope((-82.8, 27.96, -82.79, 27.97), session=s)
    assert s.params["geometryType"] == "esriGeometryEnvelope" and s.params["geometry"] == "-82.8,27.96,-82.79,27.97"
    assert s.params["inSR"] == 4326 and s.params["returnGeometry"] == "false"
    assert [z.fld_zone for z in zones] == ["X"]


def test_strict_x_rejects_any_non_x_zone_in_the_parcel_box():
    point = [Zone("X", "AREA OF MINIMAL FLOOD HAZARD", None)]
    assert classify(point, [Zone("X", "AREA OF MINIMAL FLOOD HAZARD", None), Zone("X", "0.2 PCT ANNUAL CHANCE FLOOD HAZARD", None)],
                    strict_x=True).bucket == "X"
    rejected = classify(point, [Zone("X", "AREA OF MINIMAL FLOOD HAZARD", None), Zone("D", "", None)], strict_x=True)
    assert rejected.bucket is None and "D" in rejected.reason
    # the point rule is unchanged: only A/V in the 30 m buffer reject
    assert classify(point, [Zone("X", "AREA OF MINIMAL FLOOD HAZARD", None), Zone("D", "", None)]).bucket == "X"
