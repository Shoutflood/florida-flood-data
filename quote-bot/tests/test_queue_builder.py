import pytest
import json

from quote_bot.models import Classification, GeoPoint, MlsRow
from quote_bot.picker.lookup import LookupService
from quote_bot.picker.queue_builder import build_queue, load_zip_list
from tests.fakes import fake_store

TITLE = ["BROWN INSURANCE SERVICES — MLS LEAD TRACKER"]
HEADER = ["#", "Contract Date", "Producer", "Property Style", "Flood Zone", "List Price", "Property Address",
          "City", "State", "Zip", "Year Built", "Sq Ft", "Beds"]


def mls(address, city, zip_code, year="2000", sqft="1,400", style="Single Family Residence"):
    return ["1", "12/14/2026", "Matt", style, "", "$400,000", address, city, "FL", zip_code, year, sqft, "3"]


def point(county="Hillsborough County"):
    return GeoPoint(-82.3, 27.98, county, 100, "PointAddress")


AE_RIVER_8 = Classification("AE", "AE", "", 8.0, "ok")
AE_COASTAL_6 = Classification("AE", "AE", "COASTAL FLOODPLAIN", 6.0, "ok")
AH_12 = Classification("AE", "AH", "", 12.0, "ok")
X_OK = Classification("X", "X", "AREA OF MINIMAL FLOOD HAZARD", None, "ok")
X_LINE = Classification(None, "X", "AREA OF MINIMAL FLOOD HAZARD", None, "X at point but AE within 30 m (zone line)")


class FakeLookup:
    def __init__(self, table):
        self.table = table
        self.calls = []
        self.tried = {}

    def last_tried(self, zip_code):
        return self.tried.get(zip_code)

    def mark_tried(self, zip_code, today):
        self.tried[zip_code] = today

    def classify_address(self, row: MlsRow):
        self.calls.append(row.address)
        return self.table.get(row.address, (None, None))

    def parcel_candidates(self, zip_code):
        return []  # these tests model an MLS-only world

    def classify_parcel(self, row):
        raise AssertionError("no parcels in this fake")


def seeded_store():
    store, client = fake_store()
    client.tabs[("M", "📋 Lead Tracker")] = [
        TITLE, HEADER,
        mls("10 Coastal Way", "SEFFNER", "33584"),
        mls("20 River Rd", "SEFFNER", "33584"),
        mls("30 Dry St", "SEFFNER", "33584"),
        mls("40 Edge Ln", "SEFFNER", "33584"),
        mls("50 High Ct", "SEFFNER", "33584"),
        mls("60 Hill Ave", "PLANT CITY", "33565"),
        mls("70 Condo Pl #3", "PLANT CITY", "33565"),
        mls("80 Old Rd", "PLANT CITY", "33565", year="1965"),
        mls("90 Other St", "TAMPA", "33602"),
    ]
    lookup = FakeLookup({
        "10 Coastal Way": (point(), AE_COASTAL_6),
        "20 River Rd": (point(), AE_RIVER_8),
        "30 Dry St": (point(), X_OK),
        "40 Edge Ln": (point(), X_LINE),
        "50 High Ct": (point(), X_OK),
        "60 Hill Ave": (point(), AH_12),
        "90 Other St": (None, None),
    })
    return store, client, lookup


def test_builds_one_ae_and_one_x_per_zip_with_backups():
    store, _, lookup = seeded_store()
    report = build_queue(store, lookup, ["33584", "33565"], backups=2, today="2026-12-14")
    queue = {q["row_id"]: q for q in store.list_queue()}
    assert set(queue) == {"33584-AE-1", "33584-AE-2", "33584-X-1", "33584-X-2", "33565-AE-1"}
    assert queue["33584-AE-1"]["status"] == "pending" and queue["33584-AE-2"]["status"] == "backup"
    assert queue["33584-X-1"]["status"] == "pending"
    assert queue["33584-AE-1"]["priority"] == 1 and queue["33584-AE-2"]["priority"] == 2
    assert queue["33584-AE-1"]["county"] == "Hillsborough" and queue["33584-AE-1"]["city"] == "Seffner"
    assert queue["33565-AE-1"]["fema_zone"] == "AH" and queue["33565-AE-1"]["bfe"] == 12.0
    assert report.added == 5
    assert report.zips_without_x == ["33565"] and report.zips_without_ae == []


def test_ae_candidates_prefer_inland_lower_bfe():
    store, _, _lookup = seeded_store()
    build_queue(store, _lookup, ["33584"], backups=1, today="2026-12-14")
    private = {p["row_id"]: p["address"] for p in store.list_private()}
    assert private["33584-AE-1"] == "20 River Rd"
    assert private["33584-AE-2"] == "10 Coastal Way"


def test_zone_line_x_homes_are_not_used():
    store, _, _lookup = seeded_store()
    build_queue(store, _lookup, ["33584"], backups=2, today="2026-12-14")
    addresses = {p["address"] for p in store.list_private()}
    assert "40 Edge Ln" not in addresses and "50 High Ct" in addresses


def test_addresses_stay_out_of_the_queue_tab():
    store, client, _lookup = seeded_store()
    build_queue(store, _lookup, ["33584"], backups=0, today="2026-12-14")
    flat = " ".join(str(c) for row in client.tabs[("R", "queue")] for c in row)
    assert "River Rd" not in flat and "Dry St" not in flat
    assert {p["address"] for p in store.list_private()} == {"20 River Rd", "30 Dry St"}
    private = store.get_private("33584-X-1")
    assert private["city"] == "SEFFNER" and private["state"] == "FL" and private["zip"] == "33584"


def test_rerun_adds_nothing_and_skips_known_addresses():
    store, _, lookup = seeded_store()
    build_queue(store, lookup, ["33584", "33565"], backups=2, today="2026-12-14")
    before = len(store.list_queue())
    lookup.calls.clear()
    report = build_queue(store, lookup, ["33584", "33565"], backups=2, today="2026-12-15")
    assert report.added == 0 and len(store.list_queue()) == before
    assert "20 River Rd" not in lookup.calls  # already in private, never looked up again


def test_filtered_out_rows_are_never_looked_up():
    store, _, lookup = seeded_store()
    build_queue(store, lookup, ["33565"], backups=2, today="2026-12-14")
    assert "70 Condo Pl #3" not in lookup.calls and "80 Old Rd" not in lookup.calls


def test_zip_with_no_usable_candidates_is_reported():
    store, _, lookup = seeded_store()
    report = build_queue(store, lookup, ["33602", "33999"], backups=1, today="2026-12-14")
    assert report.added == 0
    assert report.zips_without_candidates == ["33602", "33999"]


def test_limit_zips_processes_only_the_first_n():
    store, _, lookup = seeded_store()
    report = build_queue(store, lookup, ["33584", "33565"], backups=0, today="2026-12-14", limit_zips=1)
    assert {q["zip"] for q in store.list_queue()} == {"33584"}
    assert report.zips_processed == ["33584"]


def test_county_falls_back_to_zip_list_when_geocoder_has_none():
    store, _, _lookup = seeded_store()
    _lookup.table["60 Hill Ave"] = (GeoPoint(-82.1, 28.0, None, 100, "PointAddress"), AH_12)
    build_queue(store, _lookup, ["33565"], backups=0, today="2026-12-14",
                zip_counties={"33565": "Hillsborough County"})
    assert store.list_queue()[0]["county"] == "Hillsborough"


def test_load_zip_list_reads_the_repo_csv(tmp_path):
    csv_path = tmp_path / "florida-zips.csv"
    csv_path.write_text("zip,county_fips,county,nfip_policies_in_force\n32003,12019,Clay County,1271\n32008,12067,Lafayette County,152\n")
    assert load_zip_list(csv_path) == [("32003", "Clay County"), ("32008", "Lafayette County")]


# -- LookupService -------------------------------------------------------------

def test_lookup_service_caches_and_buffers_only_x(tmp_path):
    calls = {"geocode": [], "zones": []}

    def fake_geocode(address, city, zip_code, session=None):
        calls["geocode"].append(address)
        return point()

    def fake_zones(x, y, distance_m=None, session=None):
        calls["zones"].append(distance_m)
        from quote_bot.models import Zone
        if distance_m:
            return [Zone("X", "AREA OF MINIMAL FLOOD HAZARD", None), Zone("AE", "", 9.0)]
        return [Zone("X", "AREA OF MINIMAL FLOOD HAZARD", None)]

    slept = []
    svc = LookupService(tmp_path / "lookups.json", geocode_fn=fake_geocode, zones_fn=fake_zones,
                        pause_s=0.4, sleep=slept.append)
    row = MlsRow(3, "Single Family Residence", "40 Edge Ln", "SEFFNER", "FL", "33584", 2000, 1400)
    geo, cls = svc.classify_address(row)
    assert geo.county == "Hillsborough County"
    assert cls.bucket is None and "30 m" in cls.reason
    assert calls == {"geocode": ["40 Edge Ln"], "zones": [None, 30]}
    assert slept == [0.4, 0.4, 0.4]

    again = LookupService(tmp_path / "lookups.json", geocode_fn=fake_geocode, zones_fn=fake_zones, sleep=slept.append)
    geo2, cls2 = again.classify_address(row)
    assert (geo2, cls2) == (geo, cls)
    assert calls["geocode"] == ["40 Edge Ln"]  # served from cache
    cached = json.loads((tmp_path / "lookups.json").read_text())
    assert "40 edge ln, seffner, fl 33584" in cached


def test_lookup_service_caches_geocode_misses(tmp_path):
    def fake_geocode(address, city, zip_code, session=None):
        return None

    svc = LookupService(tmp_path / "lookups.json", geocode_fn=fake_geocode, zones_fn=lambda *a, **k: [], sleep=lambda s: None)
    row = MlsRow(3, "Single Family Residence", "1 Nowhere", "TAMPA", "FL", "33602", 2000, 1400)
    assert svc.classify_address(row) == (None, None)
    again = LookupService(tmp_path / "lookups.json", geocode_fn=lambda *a, **k: 1 / 0, zones_fn=lambda *a, **k: [], sleep=lambda s: None)
    assert again.classify_address(row) == (None, None)


# -- resilience to flaky public services ----------------------------------------

def test_lookup_service_retries_transient_errors(tmp_path):
    from quote_bot.models import Zone
    attempts = {"n": 0}

    def flaky_zones(x, y, distance_m=None, session=None):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise ConnectionError("Connection reset by peer")
        return [Zone("AE", "", 9.0)]

    slept = []
    svc = LookupService(tmp_path / "lookups.json", geocode_fn=lambda *a, **k: point(), zones_fn=flaky_zones,
                        pause_s=0.4, sleep=slept.append, retry_backoff_s=2.0)
    row = MlsRow(3, "Single Family Residence", "20 River Rd", "SEFFNER", "FL", "33584", 2000, 1400)
    geo, cls = svc.classify_address(row)
    assert cls.bucket == "AE" and attempts["n"] == 3
    assert 2.0 in slept and 4.0 in slept  # exponential backoff between retries


def test_lookup_service_raises_and_does_not_cache_after_repeated_failures(tmp_path):
    def dead_zones(x, y, distance_m=None, session=None):
        raise ConnectionError("down")

    svc = LookupService(tmp_path / "lookups.json", geocode_fn=lambda *a, **k: point(), zones_fn=dead_zones,
                        sleep=lambda s: None, retry_attempts=3)
    row = MlsRow(3, "Single Family Residence", "20 River Rd", "SEFFNER", "FL", "33584", 2000, 1400)
    with pytest.raises(ConnectionError):
        svc.classify_address(row)
    assert svc.cache == {}


def test_build_queue_keeps_going_when_one_lookup_fails():
    store, _, lookup = seeded_store()
    original = lookup.classify_address

    def sometimes(row):
        if row.address == "10 Coastal Way":
            raise ConnectionError("FEMA reset")
        return original(row)

    lookup.classify_address = sometimes
    report = build_queue(store, lookup, ["33584"], backups=0, today="2026-12-14")
    assert report.lookup_errors == 1
    assert {q["row_id"] for q in store.list_queue()} == {"33584-AE-1", "33584-X-1"}
    assert store.get_private("33584-AE-1")["address"] == "20 River Rd"


def test_lookup_service_classifies_a_parcel_from_its_centroid_and_bounding_box(tmp_path):
    from quote_bot.models import Zone
    from quote_bot.picker.lookup import LookupService
    from quote_bot.picker.parcels import ParcelRow

    calls = []

    def zones_fn(x, y, *, distance_m=None, session=None):
        calls.append(("point", round(x, 4), round(y, 4), distance_m))
        return [Zone("X", "AREA OF MINIMAL FLOOD HAZARD", None)]

    def envelope_fn(box, *, session=None):
        calls.append(("box", box))
        return [Zone("X", "AREA OF MINIMAL FLOOD HAZARD", None), Zone("AE", "", 9.0)]

    svc = LookupService(tmp_path / "cache.json", geocode_fn=lambda *a, **k: None, zones_fn=zones_fn,
                        envelope_fn=envelope_fn, sleep=lambda s: None)
    row = ParcelRow(address="100 MAIN ST", city="CLEARWATER", state="FL", zip="33756", year_built=1992, sqft=1314,
                    lot_sqft=7000, rings=[[[-82.8, 27.96], [-82.799, 27.96], [-82.799, 27.961], [-82.8, 27.961], [-82.8, 27.96]]],
                    x=-82.7995, y=27.9605, bbox=(-82.8, 27.96, -82.799, 27.961))
    geo, cls = svc.classify_parcel(row)
    assert geo.x == -82.7995 and geo.y == 27.9605 and geo.county is None
    assert cls.bucket is None and "AE" in cls.reason  # an AE zone touches the parcel box: not an X example
    assert calls == [("point", -82.7995, 27.9605, None), ("box", (-82.8, 27.96, -82.799, 27.961))]
    # cached: a second call makes no requests
    svc.classify_parcel(row)
    assert len(calls) == 2


def _parcel(address, zip_code="33101", x=-80.2, y=25.78):
    from quote_bot.picker.parcels import ParcelRow
    return ParcelRow(address=address, city="MIAMI", state="FL", zip=zip_code, year_built=1988, sqft=1450, lot_sqft=7200,
                     rings=[[[x, y], [x + 0.001, y], [x + 0.001, y + 0.001], [x, y + 0.001], [x, y]]],
                     x=x + 0.0005, y=y + 0.0005, bbox=(x, y, x + 0.001, y + 0.001))


class ParcelLookup:
    """Stands in for LookupService: MLS rows get nothing, parcels classify by address prefix."""

    def __init__(self, parcels_by_zip):
        self.parcels_by_zip = parcels_by_zip
        self.parcel_queries = []
        self.tried = {}

    def last_tried(self, zip_code):
        return self.tried.get(zip_code)

    def mark_tried(self, zip_code, today):
        self.tried[zip_code] = today

    def classify_address(self, row):
        return None, None

    def parcel_candidates(self, zip_code):
        self.parcel_queries.append(zip_code)
        if isinstance(self.parcels_by_zip.get(zip_code), Exception):
            raise self.parcels_by_zip[zip_code]
        return self.parcels_by_zip.get(zip_code, [])

    def classify_parcel(self, row):
        from quote_bot.models import Classification, GeoPoint
        geo = GeoPoint(x=row.x, y=row.y, county=None, score=100.0, addr_type="Parcel")
        if row.address.startswith("AE"):
            return geo, Classification("AE", "AE", "", 8.0, "ok")
        if row.address.startswith("X"):
            return geo, Classification("X", "X", "AREA OF MINIMAL FLOOD HAZARD", None, "ok")
        return geo, Classification(None, "X", "", None, "AE inside the parcel box")


def test_parcels_fill_a_zip_the_mls_sheet_cannot(tmp_path):
    store, client = fake_store()
    client.tabs[("M", "📋 Lead Tracker")] = [["h"] * 13, ["h"] * 13]  # no MLS rows at all
    lookup = ParcelLookup({"33101": [_parcel("AE 1 Bay Rd"), _parcel("X 2 Dry St"), _parcel("BAD 3 Edge Ln"), _parcel("X 4 High St")]})
    report = build_queue(store, lookup, ["33101"], backups=1, today="2026-12-15", zip_counties={"33101": "Miami-Dade County"})
    queue = store.list_queue()
    assert [(q["row_id"], q["source"], q["status"]) for q in queue] == [
        ("33101-AE-1", "parcel", "pending"), ("33101-X-1", "parcel", "pending"), ("33101-X-2", "parcel", "backup")]
    assert queue[0]["county"] == "Miami-Dade" and queue[0]["city"] == "Miami" and queue[0]["sqft"] == 1450
    private = store.list_private()
    assert [p["address"] for p in private] == ["AE 1 Bay Rd", "X 2 Dry St", "X 4 High St"]
    assert all(p["source_ref"] == "parcel" for p in private)
    assert report.added == 3 and report.parcel_queries == 1 and lookup.parcel_queries == ["33101"]


def test_parcels_are_not_queried_when_mls_already_fills_the_zip_or_when_disabled(tmp_path):
    store, client = fake_store()
    client.tabs[("M", "📋 Lead Tracker")] = [["h"] * 13, ["h"] * 13]
    lookup = ParcelLookup({"33101": [_parcel("AE 1 Bay Rd")]})
    build_queue(store, lookup, ["33101"], backups=0, today="2026-12-15", sources=("mls",))
    assert lookup.parcel_queries == [] and store.list_queue() == []


def test_a_failing_parcel_query_is_counted_and_does_not_sink_the_batch(tmp_path):
    store, client = fake_store()
    client.tabs[("M", "📋 Lead Tracker")] = [["h"] * 13, ["h"] * 13]
    lookup = ParcelLookup({"33101": RuntimeError("parcel layer error: 400"), "33102": [_parcel("X 9 Ok St", zip_code="33102")]})
    report = build_queue(store, lookup, ["33101", "33102"], backups=0, today="2026-12-15")
    assert report.lookup_errors == 1 and [q["row_id"] for q in store.list_queue()] == ["33102-X-1"]
    assert "33101" in report.zips_without_candidates


def test_lookup_service_parcel_candidates_geocodes_the_zip_once_and_retries_the_layer(tmp_path):
    from quote_bot.picker.lookup import LookupService

    calls = {"zip": 0, "parcels": 0}

    def zip_fn(zip_code, *, session=None):
        calls["zip"] += 1
        return (-80.2, 25.78, "Miami")

    def parcels_fn(x, y, zip_code, *, session=None):
        calls["parcels"] += 1
        if calls["parcels"] == 1:
            raise RuntimeError("parcel layer returned an empty body")
        row = _parcel("X 1 Dry St")
        row.city = "Unincorporated County"
        return [row]

    svc = LookupService(tmp_path / "cache.json", zip_fn=zip_fn, parcels_fn=parcels_fn, sleep=lambda s: None)
    rows = svc.parcel_candidates("33101")
    assert [r.address for r in rows] == ["X 1 Dry St"] and rows[0].city == "Miami"
    svc.parcel_candidates("33101")
    assert calls == {"zip": 1, "parcels": 3}  # ZIP centre cached; the layer itself is asked each time


def test_known_addresses_do_not_use_up_the_lookup_budget(tmp_path):
    """Regression: the first ten parcels are already queued; the fresh ones behind them must still be looked up."""
    from quote_bot.picker.queue_builder import MAX_LOOKUPS_PER_ZIP
    store, _ = fake_store()
    old = [_parcel(f"X {i} Old St") for i in range(MAX_LOOKUPS_PER_ZIP)]
    store.append_private([{"row_id": f"33101-X-{i + 10}", "address": r.address, "city": r.city, "state": r.state, "zip": r.zip}
                          for i, r in enumerate(old)])
    fresh = [_parcel("X 1 New St"), _parcel("AE 2 New St")]
    lookup = ParcelLookup({"33101": old + fresh})
    report = build_queue(store, lookup, ["33101"], backups=0, today="2026-12-15", sources=("parcels",))
    assert report.added == 2 and report.lookups == 2
    assert {q["bucket"] for q in store.list_queue()} == {"AE", "X"}


def test_limit_chunks_rotate_through_zips_least_recently_tried_first(tmp_path):
    """A ZIP that can never fill its AE slot must not block the nightly chunk from reaching the next ZIPs."""
    store, _ = fake_store()
    lookup = ParcelLookup({"33101": [_parcel("X 1 Dry St")], "33102": [_parcel("X 2 Dry St", zip_code="33102")],
                           "33103": [_parcel("X 3 Dry St", zip_code="33103")]})
    zips = ["33101", "33102", "33103"]
    first = build_queue(store, lookup, zips, backups=0, today="2026-12-15", limit_zips=1, sources=("parcels",))
    second = build_queue(store, lookup, zips, backups=0, today="2026-12-16", limit_zips=1, sources=("parcels",))
    third = build_queue(store, lookup, zips, backups=0, today="2026-12-17", limit_zips=1, sources=("parcels",))
    fourth = build_queue(store, lookup, zips, backups=0, today="2026-12-18", limit_zips=1, sources=("parcels",))
    assert (first.zips_processed, second.zips_processed, third.zips_processed) == (["33101"], ["33102"], ["33103"])
    assert fourth.zips_processed == ["33101"]  # all tried once: back to the oldest
    assert lookup.tried == {"33101": "2026-12-18", "33102": "2026-12-16", "33103": "2026-12-17"}


def test_lookup_service_remembers_when_a_zip_was_tried(tmp_path):
    from quote_bot.picker.lookup import LookupService
    svc = LookupService(tmp_path / "cache.json", sleep=lambda s: None)
    assert svc.last_tried("33101") is None
    svc.mark_tried("33101", "2026-12-15")
    again = LookupService(tmp_path / "cache.json", sleep=lambda s: None)
    assert again.last_tried("33101") == "2026-12-15" and again.last_tried("00000") is None


def test_classify_parcel_rejects_and_does_not_cache_when_the_box_query_returns_nothing(tmp_path):
    """The box always contains the X centroid just looked up, so an empty answer is a FEMA hiccup, not 'all X'."""
    from quote_bot.models import Zone
    from quote_bot.picker.lookup import LookupService

    calls = []

    def zones_fn(x, y, *, distance_m=None, session=None):
        return [Zone("X", "AREA OF MINIMAL FLOOD HAZARD", None)]

    def envelope_fn(box, *, session=None):
        calls.append(box)
        return []

    svc = LookupService(tmp_path / "cache.json", geocode_fn=lambda *a, **k: None, zones_fn=zones_fn,
                        envelope_fn=envelope_fn, sleep=lambda s: None)
    row = _parcel("X 1 Dry St")
    with pytest.raises(Exception):
        svc.classify_parcel(row)
    assert len(calls) == 3  # retried like any other flaky lookup
    with pytest.raises(Exception):
        svc.classify_parcel(row)
    assert len(calls) == 6  # nothing was cached
