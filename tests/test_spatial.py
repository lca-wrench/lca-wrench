"""Factors by spatial unit (spatial.py, regional.py) on a small stand-in for the universal regionalization layer.

The layer of Sonderegger, Pfister and Oberschelp (Mendeley Data, CC BY 4.0) is about 100 MB and not bundled, so the
tests write a shapefile and a description workbook of the same shape: squares in Switzerland, Germany and Greece (one
with a hole and a unit inside the hole), and a sea unit repeated for two FAO levels. The expected factors are worked
out here by hand: the unit at a point, and each country's area-weighted mean (the area of a lon/lat rectangle on the
sphere is R² Δλ (sin φ2 - sin φ1)).
"""

import io
import math
import struct
import zipfile

import bw2data as bd
import numpy as np
import openpyxl
import pytest
from fastapi.testclient import TestClient

from conftest import TEST_PROJECT
from lca_wrench import models, regional, regions, spatial
from lca_wrench import montecarlo as mc
from lca_wrench.api import app
from test_regional import BIO, bafu, independent

M_UNIT = ("zz Spatial Test", "CO2 by watershed")
MODEL_DB = "zz-spatial-model"
R = spatial.EARTH_RADIUS_KM
WATERSHED = {"100": 10.0, "200": 20.0}  # factors of fossil CO2 by watershed; 1.0 elsewhere


def rect(x0, y0, x1, y1, hole=False):
    """A ring of a rectangle: clockwise for an outer ring (shapefile convention), counter-clockwise for a hole."""
    if hole:
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return [(x0, y0), (x0, y1), (x1, y1), (x1, y0), (x0, y0)]


def rect_area(x0, y0, x1, y1):
    return R ** 2 * math.radians(x1 - x0) * (math.sin(math.radians(y1)) - math.sin(math.radians(y0)))


# unit: rings, FID_countr, NE_ID, OBJECTID_1 (WWF), FID_urban_, BAS34S_ID, FAO ID, marine ECO_CODE
UNITS = [
    ([rect(6, 46, 8, 47)], 0, "1159320885", 11, 0, "100", 0, 0),  # CH; FID 0 is a country here (it has a NE_ID)
    ([rect(8, 46, 10, 47)], 0, "1159320885", 11, 0, "200", 0, 0),  # CH
    ([rect(8, 47, 10, 48)], 1, "1159320517", 12, 7, "200", 0, 0),  # DE, urban
    ([rect(20, 38, 24, 42), rect(21, 39, 23, 41, hole=True)], 2, "1159320811", 13, 0, "0", 0, 0),  # GR, with a hole
    ([rect(21, 39, 23, 41)], 2, "1159320811", 13, 0, "300", 0, 0),  # GR, in the hole
    ([rect(0, 50, 2, 52)], 0, "", 0, 0, "0", 27, 20025),  # sea: FID 0 without NE_ID is no country
    ([rect(0, 50, 2, 52)], 0, "", 0, 0, "0", 28, 20025),  # the same polygon for the finer FAO level
]


def shapefile_zip() -> bytes:
    recs, xs, ys = [], [], []
    for i, (rings, *_a) in enumerate(UNITS, 1):
        pts = [p for r in rings for p in r]
        bx = [p[0] for p in pts]
        by = [p[1] for p in pts]
        xs += bx
        ys += by
        parts = np.cumsum([0] + [len(r) for r in rings[:-1]]).tolist()
        content = struct.pack("<i4d2i", 5, min(bx), min(by), max(bx), max(by), len(rings), len(pts))
        content += struct.pack(f"<{len(parts)}i", *parts) + b"".join(struct.pack("<2d", *p) for p in pts)
        recs.append(struct.pack(">2i", i, len(content) // 2) + content)
    body = b"".join(recs)
    shp = struct.pack(">7i", 9994, 0, 0, 0, 0, 0, (100 + len(body)) // 2)
    shp += struct.pack("<2i8d", 1000, 5, min(xs), min(ys), max(xs), max(ys), 0, 0, 0, 0) + body
    fields = [("OBJECTID", "N", 9), ("FID_countr", "N", 9), ("NE_ID", "C", 12), ("OBJECTID_1", "N", 9),
              ("FID_urban_", "N", 9), ("BAS34S_ID", "C", 10), ("ID", "N", 9), ("ECO_CODE", "N", 9)]
    rows = [(i, c, ne, wwf, urb, ws, fao, mar) for i, (_r, c, ne, wwf, urb, ws, fao, mar) in enumerate(UNITS, 1)]
    hlen, rlen = 32 + 32 * len(fields) + 1, 1 + sum(f[2] for f in fields)
    dbf = struct.pack("<BBBBIHH20x", 3, 126, 1, 1, len(rows), hlen, rlen)
    for name, typ, size in fields:
        dbf += struct.pack("<11sc4xBB14x", name.encode(), typ.encode(), size, 0)
    dbf += b"\r"
    for row in rows:
        dbf += b" " + b"".join((str(v).rjust(size) if typ == "N" else str(v).ljust(size)).encode()
                               for (_n, typ, size), v in zip(fields, row))
    dbf += b"\x1a"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("Regionalization layer/regionalization_layer.shp", shp)
        z.writestr("Regionalization layer/regionalization_layer.dbf", dbf)
        z.writestr("Regionalization layer/regionalization_layer.prj", 'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984"]]')
    return out.getvalue()


def description_xlsx() -> bytes:
    head = ["FID_ne_10m", "ADM0_A3", "GU_A3", "SU_A3", "ADMIN", "GEOUNIT", "NAME", "OBJECTID", "ECO_NAME", "eco_code",
            "BAS34S_ID", "ECO_CODE", "ECOREGION", "ID_fish", "F_CODE", "NAME_EN"]
    blank = {"FID_ne_10m": -1, "OBJECTID": 0, "ECO_CODE": 0, "ID_fish": -1}
    rows = [{"FID_ne_10m": 0, "ADM0_A3": "CHE", "GU_A3": "CHE", "SU_A3": "CHE", "ADMIN": "Switzerland", "GEOUNIT": "Switzerland"},
            {"FID_ne_10m": 1, "ADM0_A3": "DEU", "GU_A3": "DEU", "SU_A3": "DEU", "ADMIN": "Germany", "GEOUNIT": "Germany"},
            {"FID_ne_10m": 2, "ADM0_A3": "GRC", "GU_A3": "GRC", "SU_A3": "GRC", "ADMIN": "Greece", "GEOUNIT": "Greece"},
            {"OBJECTID": 11, "ECO_NAME": "Western European broadleaf forests", "eco_code": "PA0445"},
            {"OBJECTID": 12, "ECO_NAME": "Atlantic mixed forests", "eco_code": "PA0402"},
            {"OBJECTID": 13, "ECO_NAME": "Aegean and Western Turkey sclerophyllous and mixed forests", "eco_code": "PA1201"},
            {"ECO_CODE": 20025, "ECOREGION": "North Sea"},
            {"ID_fish": 27, "F_CODE": "27", "NAME_EN": "Atlantic, Northeast"},
            {"ID_fish": 28, "F_CODE": "27.4", "NAME_EN": "North Sea (Subarea 27.4)"}]
    wb = openpyxl.Workbook()
    wb.active.title = "Readme"
    ws = wb.create_sheet(spatial.SHEET)
    ws.append(["Country boundaries", None, None, None, None, None, None, "Terrestrial ecoregions"])
    ws.append(head)
    for r in rows:
        ws.append([r.get(h, blank.get(h)) for h in head])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def area_of(u):
    rings = UNITS[u][0]
    total = rect_area(*rings[0][0], *rings[0][2])
    for hole in rings[1:]:
        total -= rect_area(*hole[0], *hole[2])
    return total


@pytest.fixture
def layer():
    """The stand-in layer loaded, coordinates on; afterwards removed again."""
    spatial.load(shapefile_zip(), "Regionalization shapefile.zip")
    spatial.load(description_xlsx(), "Description shapefile layer.xlsx")
    spatial.set_points(True)
    yield spatial.layer()
    spatial.set_points(True)
    if spatial.entry():
        spatial.unload()


def test_read_and_place(layer):
    L = layer
    assert L.n == len(UNITS)
    for u in range(5):
        assert L.area[u] == pytest.approx(area_of(u), rel=1e-12)
    assert spatial.ready() and spatial.info()["shapes"]["units"] == len(UNITS)
    zurich = L.describe(L.unit_at(46.5, 7.0))
    assert zurich["country"] == "CH" and zurich["watershed"] == "100" and zurich["ecoregion"] == "PA0445"
    assert zurich["ecoregion_name"] == "Western European broadleaf forests" and not zurich["urban"]
    assert L.describe(L.unit_at(47.5, 9.0))["urban"] and L.id("country", L.unit_at(47.5, 9.0)) == "DE"
    assert L.unit_at(40.0, 22.0) == 4  # inside the hole of unit 3: the unit filling it
    assert L.unit_at(38.5, 20.5) == 3
    assert L.unit_at(0.0, 0.0) == -1  # outside every unit
    sea = L.unit_at(51.0, 1.0)
    assert L.id("country", sea) is None and L.id("marine", sea) == "20025"
    assert L.ids_at("fishing", sea) == ["27.4", "27"]  # both FAO levels of the repeated polygon, finest first
    assert spatial.level_of("Watersheds") == "watershed" and spatial.level_of("ecoregions") == "ecoregion"
    assert spatial.normal_id("watershed", 200.0) == "200" and spatial.normal_id("ecoregion", "pa0445") == "PA0445"


def test_whole_dataset_as_one_zip():
    """Mendeley's "download all": a zip holding the shapefile zip and the description workbook."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("8zxc3kzwxj-2/Regionalization shapefile.zip", shapefile_zip())
        z.writestr("8zxc3kzwxj-2/Description shapefile layer.xlsx", description_xlsx())
        z.writestr("8zxc3kzwxj-2/README.txt", "readme")
    parts = spatial.read(out.getvalue())
    assert set(parts) == {"shapes", "description"} and len(parts["shapes"]["bbox"]) == len(UNITS)
    assert parts["description"]["countries"][0][0] == "CH"
    with pytest.raises(ValueError):
        spatial.read(b"not a zip")
    other = io.BytesIO()
    openpyxl.Workbook().save(other)
    with pytest.raises(ValueError, match="Additional info for layers"):
        spatial.read(other.getvalue())  # a workbook, but not the layer's description


def test_country_means(layer):
    L = layer
    a1, a2 = area_of(0), area_of(1)
    m = L.means("watershed", WATERSHED, 1.0)
    assert m["CH"] == pytest.approx((10 * a1 + 20 * a2) / (a1 + a2), rel=1e-12)
    assert m["DE"] == pytest.approx(20.0, rel=1e-12)
    assert "GR" not in m  # no unit of Greece has a factor: the normal one applies
    assert L.means("watershed", {"300": 5.0}, 1.0)["GR"] == pytest.approx(
        (5 * area_of(4) + 1 * area_of(3)) / (area_of(3) + area_of(4)), rel=1e-12)


def test_iso_codes():
    assert spatial.iso2("FRA", "GUF") == "GF" and spatial.iso2("FRA", "FXX") == "FR"
    assert spatial.iso2("GBR", "ENG") == "GB" and spatial.iso2("NLD", "NLY") == "BQ"
    assert spatial.iso2("KOS", "KOS") == "XK" and spatial.iso2("RUS", "RUS", "RUC") == "UA"
    assert spatial.iso2("PGA", "PGA") == ""


@pytest.fixture
def unit_method(co2):
    bd.projects.set_current(TEST_PROJECT)
    m = bd.Method(M_UNIT)
    m.register(unit="kg CO2")
    m.write([(f, 1.0) for f in co2] + [(f, v, ("watersheds", int(k) if k == "200" else k)) for f in co2
                                       for k, v in WATERSHED.items()] + [(co2[0], 99.0, ("unknown collection", "x"))])
    yield M_UNIT
    bd.projects.set_current(TEST_PROJECT)
    bd.Method(M_UNIT).deregister()


@pytest.fixture
def co2():
    bd.projects.set_current(TEST_PROJECT)
    return [f.id for f in bd.Database(BIO) if f["name"] == "Carbon dioxide, fossil" and f["categories"][0] == "emissions to air"]


def test_table_from_geocollection_rows(unit_method, co2):
    T = regional.table(unit_method)
    assert T.spatial[co2[0]]["watershed"] == WATERSHED and T.skipped == 1
    assert not T.factors and T.units() == {"watershed": 2 * len(co2)}
    assert not T.means  # no layer: no country means
    assert regional.summary(unit_method)["units"] == {"watershed": 2 * len(co2)}


def test_processes_with_points(layer, unit_method, co2):
    """Each process emits 1 kg CO2: its score is the factor it gets."""
    bd.projects.set_current(TEST_PROJECT)
    if MODEL_DB in bd.databases:
        models.delete_database(MODEL_DB)
    models.create_database(MODEL_DB)
    try:
        def proc(name, loc, point=None):
            p = int(models.create_process(MODEL_DB, name, "kilogram", loc))
            models.add_exchange(p, co2[0], 1.0)
            if point:
                models.update_process(p, {"lca_wrench_lat": str(point[0]), "lca_wrench_lon": point[1]})
            return p

        a1, a2 = area_of(0), area_of(1)
        ch = (10 * a1 + 20 * a2) / (a1 + a2)
        rer = regions.members("RER")
        cases = {
            proc("in watershed 100", "DE", (46.5, 7.0)): 10.0,  # the point wins over the location code
            proc("CH, no point", "CH"): ch,
            proc("DE, no point", "DE"): 20.0,
            proc("GR, no factor in any unit", "GR"): 1.0,
            proc("FR, no unit", "FR"): 1.0,
            proc("RER", "RER"): (ch + 20.0 + (len(rer) - 2) * 1.0) / len(rer),
            proc("at sea", "GLO", (51.0, 1.0)): 1.0,
        }
        S = models.system()
        for p, want in cases.items():
            assert S.score({p: 1.0}, unit_method) == pytest.approx(want, rel=1e-9), bd.get_node(id=p)["name"]
        idx, places, how = S.column_places(unit_method)
        assert regional.UNIT in set(how.tolist()) and regional.AREA in set(how.tolist())
        assert sum(p.kind == "point" for p in places) == 2
        # Monte Carlo: no uncertainty on these exchanges, so every draw gives the factor
        first = next(iter(cases))
        draws = mc.run_chunk(TEST_PROJECT, [(first, 1.0)], [unit_method], 2, 3)
        assert np.allclose(draws[:, 0, 0], 10.0, rtol=1e-9)
        # the switch: coordinates off, the location code (DE) counts
        spatial.set_points(False)
        assert models.system().score({first: 1.0}, unit_method) == pytest.approx(20.0, rel=1e-9)
        spatial.set_points(True)
        # coordinates removed from the process: its location code again
        models.update_process(first, {"lca_wrench_lat": None, "lca_wrench_lon": ""})
        assert models.system().score({first: 1.0}, unit_method) == pytest.approx(20.0, rel=1e-9)
        with pytest.raises(ValueError):
            models.update_process(first, {"lca_wrench_lat": "91"})
        # without the layer: factors by spatial unit cannot apply, the normal factor does
        spatial.unload()
        assert models.system().score({first: 1.0}, unit_method) == pytest.approx(1.0, rel=1e-12)
    finally:
        models.delete_database(MODEL_DB)


def test_background_matches_independent_calculation(layer, unit_method, co2):
    """Background activities get their country's area mean (CH, DE) or the region's average over its countries."""
    a1, a2 = area_of(0), area_of(1)
    table = {"CH": (10 * a1 + 20 * a2) / (a1 + a2), "DE": 20.0}
    el = bafu("Electricity, low voltage, at grid", "CH")
    want, _gross, _lca = independent(el, 1.0, unit_method, co2, table)
    S = models.system()
    assert S.score({el: 1.0}, unit_method) == pytest.approx(want, rel=1e-9)


def test_api(layer, unit_method):
    spatial.unload()
    c = TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"})
    r = c.post("/api/regional/layer?name=shapes.zip", content=shapefile_zip())
    assert r.status_code == 200 and r.json()["layer"]["shapes"]["units"] == len(UNITS) and not r.json()["layer"]["ready"]
    assert c.get("/api/regional/unit?lat=46.5&lon=7").status_code == 400  # the description is missing
    r = c.post("/api/regional/layer?name=description.xlsx", content=description_xlsx())
    assert r.status_code == 200 and r.json()["layer"]["ready"]
    u = c.get("/api/regional/unit?lat=46.5&lon=7").json()["unit"]
    assert u["country"] == "CH" and u["watershed"] == "100" and u["ecoregion"] == "PA0445"
    assert c.post("/api/regional/layer?name=x.zip", content=b"not a zip").status_code == 400
    assert c.post("/api/regional/points", json={"enabled": False}).json()["layer"]["points"] is False
    assert c.post("/api/regional/points", json={"enabled": True}).json()["layer"]["points"] is True
    # the map: the land units of a view as paths per country, in pixels; the unit at a point with its outline
    m = c.get("/api/regional/map?west=0&south=36&east=24&north=48&width=480&height=240").json()
    assert m["size"] == [480, 240] and [x["code"] for x in m["countries"]] == ["CH", "DE", "GR"]
    assert all(x["d"].startswith("M") and x["d"].endswith("Z") for x in m["countries"])
    ch = next(x["d"] for x in m["countries"] if x["code"] == "CH")
    assert ch.count("M") == 2  # the two Swiss units; the sea units (no country) are not drawn
    u = c.get("/api/regional/unit?lat=40&lon=22&outline=true").json()
    assert u["unit"]["unit"] == "5" and len(u["outline"]) == 1 and u["outline"][0][0] == [21.0, 39.0]
    assert c.get("/api/regional/bounds?code=GR").json()["bounds"] == [20.0, 38.0, 24.0, 42.0]
    assert c.get("/api/regional/bounds?code=FR").json()["bounds"] is None
    rows = c.post("/api/regional/factors", json={"method": list(unit_method)}).json()["rows"]
    assert {r["location"] for r in rows} == {"watershed:100", "watershed:200"}
    assert c.post("/api/regional/layer/unload").json()["layer"]["ready"] is False


# ---------- place search (OpenStreetMap, opt-in), the location of a process, a copy's point ----------

class _Answer:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def test_place_search_is_opt_in_and_parsed(monkeypatch):
    from lca_wrench import geocode, service as s

    sent = []

    def fake_get(url, params=None, timeout=None, headers=None):
        sent.append((url, dict(params), headers["User-Agent"]))
        if url.endswith("/search"):
            return _Answer([{"display_name": "Uster, Bezirk Uster, Zürich, 8610, Schweiz", "lat": "47.3471", "lon": "8.7209",
                             "category": "boundary", "type": "administrative",
                             "address": {"town": "Uster", "postcode": "8610", "state": "Zürich", "country": "Schweiz",
                                         "country_code": "ch"}}])
        return _Answer({"display_name": "Zürich", "address": {"city": "Zürich", "postcode": "8001", "country_code": "ch"}})

    import requests

    monkeypatch.setattr(requests, "get", fake_get)
    geocode._cache.clear()
    geocode.set_allowed(False)
    with pytest.raises(ValueError):  # nothing leaves the computer before the user allows it
        s.places_search("8610 Uster")
    assert not sent
    geocode.set_allowed(True)
    try:
        r = s.places_search("8610 Uster")["results"]
        assert r == [{"name": "Uster, Bezirk Uster, Zürich, 8610, Schweiz", "lat": 47.3471, "lon": 8.7209,
                      "kind": "boundary administrative", "place": "Uster", "postcode": "8610", "county": None,
                      "state": "Zürich", "country": "Schweiz", "country_code": "CH"}]
        url, params, agent = sent[0]
        assert url == geocode.URL + "/search" and params["q"] == "8610 Uster" and agent == geocode.USER_AGENT
        a = s.places_reverse(47.37, 8.54)["address"]
        assert a["place"] == "Zürich" and a["postcode"] == "8001" and a["country_code"] == "CH"
        s.places_search("8610 Uster")
        assert len(sent) == 2  # the same search again: from the cache
    finally:
        geocode.set_allowed(False)


def test_location_info():
    from lca_wrench import models

    assert models.location_info("CH") == {"kind": "country", "name": "Schweiz", "label": "Schweiz"}
    assert models.location_info("CA-QC")["label"] == "Teil von Kanada"
    rer = models.location_info("RER")
    assert rer["kind"] == "region" and rer["label"].startswith("Region, ")
    assert models.location_info("GLO")["label"] == "weltweit" and models.location_info("XYZ")["label"] == "unbekannter Ort"


def test_reproject_point(layer):  # noqa: F811
    """A copy to another region: the original's coordinates stay behind, or the copy's processes get the new point."""
    from lca_wrench import reproject

    db = "zz-spatial-move"
    bd.projects.set_current(TEST_PROJECT)
    for name in (db, f"{db} [DE]"):
        if name in bd.databases:
            del bd.databases[name]
    models.create_database(db)
    try:
        p = int(models.create_process(db, "Gerät", "unit", "CH"))
        models.add_exchange(p, bafu("Electricity, low voltage, at grid", "CH"), 1.0)
        models.update_process(p, {"lca_wrench_lat": 46.5, "lca_wrench_lon": 7.0, "lca_wrench_freshwater": "acidic"})
        r = reproject.reproject(db, "DE")
        moved = next(iter(bd.Database(r["database"])))
        assert moved["location"] == "DE" and moved.get("lca_wrench_lat") is None and moved.get("lca_wrench_freshwater") is None
        models.delete_database(r["database"])
        r = reproject.reproject(db, "DE", point=(47.5, 9.0))
        moved = next(iter(bd.Database(r["database"])))
        assert (moved["lca_wrench_lat"], moved["lca_wrench_lon"]) == (47.5, 9.0)
        models.delete_database(r["database"])
    finally:
        if db in bd.databases:
            models.delete_database(db)


# ---------- the point in new processes, copies, the Excel round trip, a changed location ----------

def test_point_in_copies_and_excel(layer):  # noqa: F811
    """A duplicate and a copy into another model keep the point (same place); the Excel round trip keeps it too."""
    from lca_wrench import excel

    db, other = "zz-spatial-copies", "zz-spatial-copies-2"
    bd.projects.set_current(TEST_PROJECT)
    for name in (db, other):
        if name in bd.databases:
            models.delete_database(name)
    models.create_database(db)
    models.create_database(other)
    try:
        p = int(models.create_process(db, "Trocknen", "kilogram", "CH"))
        models.add_exchange(p, bafu("Electricity, low voltage, at grid", "CH"), 1.0)
        models.update_process(p, {"lca_wrench_lat": "46.5", "lca_wrench_lon": "7", "lca_wrench_freshwater": "acidic"})
        data, _name = excel.export_model(db)
        r = excel.import_model(data, "zz-spatial-copies-xlsx")
        try:
            got = [a for a in bd.Database(r["database"]) if a["name"] == "Trocknen"]
            assert len(got) == 1 and regional.point_of(got[0]._data) == (46.5, 7.0)
            assert got[0].get("lca_wrench_freshwater") == "acidic"
        finally:
            models.delete_database(r["database"])
        for target in (db, other):  # a duplicate in the same model, a copy into another
            c = bd.get_node(id=int(models.copy_process(p, target)))
            assert (c["lca_wrench_lat"], c["lca_wrench_lon"], c["lca_wrench_freshwater"]) == (46.5, 7.0, "acidic")
    finally:
        for name in (db, other):
            if name in bd.databases:
                models.delete_database(name)


def test_location_change_and_point(layer):  # noqa: F811
    """A location set by hand that contradicts the point drops the point (undo brings it back); one that contains
    the point's country keeps it."""
    db = "zz-spatial-loc"
    bd.projects.set_current(TEST_PROJECT)
    if db in bd.databases:
        models.delete_database(db)
    models.create_database(db)
    try:
        p = int(models.create_process(db, "Trocknen", "kilogram", "CH"))
        models.update_process(p, {"lca_wrench_lat": 46.5, "lca_wrench_lon": 7.0})  # in CH
        for code in ("CH", "RER", "GLO"):
            assert models.update_process(p, {"location": code}) == {}
            assert regional.point_of(bd.get_node(id=p)._data) == (46.5, 7.0)
        assert models.update_process(p, {"location": "DE"}) == {"dropped_point": "CH"}
        a = bd.get_node(id=p)
        assert a["location"] == "DE" and regional.point_of(a._data) is None
        models.undo()
        a = bd.get_node(id=p)
        assert a["location"] == "GLO" and regional.point_of(a._data) == (46.5, 7.0)
        # the map sets location and point together: kept
        assert models.update_process(p, {"location": "DE", "lca_wrench_lat": 47.5, "lca_wrench_lon": 9.0}) == {}
        assert regional.point_of(bd.get_node(id=p)._data) == (47.5, 9.0)
    finally:
        models.delete_database(db)


def test_new_process_with_point(layer):  # noqa: F811
    """The form of a new process sends the point set on the map: the process is created with it (one undo step
    removes both); without a point, none; a wrong coordinate is refused."""
    db = "zz-spatial-new"
    bd.projects.set_current(TEST_PROJECT)
    if db in bd.databases:
        models.delete_database(db)
    models.create_database(db)
    try:
        c = TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"})
        r = c.post("/api/models/process", json={"database": db, "name": "Trocknen", "unit": "kilogram", "location": "CH",
                                                 "lat": 46.5, "lon": 7.0})
        assert r.status_code == 200, r.text
        a = bd.get_node(id=int(r.json()["id"]))
        assert a["location"] == "CH" and regional.point_of(a._data) == (46.5, 7.0)
        models.undo()
        assert len(bd.Database(db)) == 0
        p = bd.get_node(id=int(models.create_process(db, "Ohne Punkt", "kilogram", "CH")))
        assert "lca_wrench_lat" not in p._data and regional.point_of(p._data) is None
        assert c.post("/api/models/process", json={"database": db, "name": "Falsch", "lat": 95, "lon": 7}).status_code == 400
        with pytest.raises(ValueError):
            models.create_process(db, "Falsch", lat="x", lon=7)
    finally:
        models.delete_database(db)


def test_point_of_a_process_with_several_products(layer, unit_method, co2):  # noqa: F811
    """A process with a co-product (stored as the Activity Browser 3 stores it): its products are the columns of the
    calculation, and each bears its share of the process's CO2 at the factor of the process's point."""
    db = "zz-spatial-several"
    bd.projects.set_current(TEST_PROJECT)
    if db in bd.databases:
        models.delete_database(db)
    models.create_database(db)
    try:
        p = int(models.create_process(db, "Pressen", "kilogram", "DE", product="Rapsöl"))
        models.add_exchange(p, co2[0], 4.0)
        cake = int(models.add_product(p, "Presskuchen", "kilogram", 1.0))
        oil = next(q.id for q in bd.get_node(id=p).products() if q.get("product") == "Rapsöl")
        models.set_allocation(p, "manual", {oil: 3.0, cake: 1.0})  # 75 % and 25 %
        assert models.system().score({oil: 1.0}, unit_method) == pytest.approx(0.75 * 4.0 * 20.0, rel=1e-9)  # DE
        models.update_process(p, {"lca_wrench_lat": 46.5, "lca_wrench_lon": 7.0})  # in watershed 100
        S = models.system()
        assert S.score({oil: 1.0}, unit_method) == pytest.approx(0.75 * 4.0 * 10.0, rel=1e-9)
        assert S.score({cake: 1.0}, unit_method) == pytest.approx(0.25 * 4.0 * 10.0, rel=1e-9)
        assert models.process_detail(cake, unit_method)["place"]["lat"] == 46.5  # a product shows its process's place
        q = int(models.create_process(db, "Mahlen", "kilogram", "DE", lat=46.5, lon=7.0))  # a new one with its point
        assert regional.point_of(bd.get_node(id=q)._data) == (46.5, 7.0)
    finally:
        models.delete_database(db)


def test_points_on_the_result_map(layer, unit_method, co2):  # noqa: F811
    """A model process with coordinates is a point on the map of its result, and counts for the country it lies in
    (CH), not for its location code (DE)."""
    from lca_wrench import analysis

    db = "zz-spatial-map"
    bd.projects.set_current(TEST_PROJECT)
    if db in bd.databases:
        models.delete_database(db)
    models.create_database(db)
    try:
        p = int(models.create_process(db, "Trocknen", "kilogram", "DE", lat=46.5, lon=7.0))
        models.add_exchange(p, co2[0], 1.0)
        m = analysis.on_map(models.system(), p, 1.0, unit_method)
        assert [(q["id"], q["lat"], q["lon"]) for q in m["points"]] == [(str(p), 46.5, 7.0)]
        assert m["points"][0]["value"] == pytest.approx(m["score"], rel=1e-12)
        assert list(m["own"]) == ["CH"] and m["own"]["CH"] == pytest.approx(m["score"], rel=1e-12)
    finally:
        models.delete_database(db)


def test_resolution_by_unit(unit_method):
    """A method with factors by watershed has the resolution of spatial units."""
    r = regional.resolution(unit_method)
    assert r["level"] == "units" and set(r["units"]) == {"watershed"}
