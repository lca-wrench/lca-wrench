"""Tables of factors by spatial unit (unit_tables.py) on the stand-in layer of test_spatial.py.

A PM table of the form of Oberschelp et al. (2020), "6_CFs_LCI-LCIA_universal_matching_polygons.csv", with made-up
numbers for the stand-in's units, and a generic table per watershed. The expected factors are worked out here: the
unit's factor at a point, a country's area-weighted mean, and the method's normal factor as the area-weighted mean
over all units with a factor.
"""

import bw2calc as bc
import bw2data as bd
import numpy as np
import pytest
from fastapi.testclient import TestClient

from conftest import TEST_PROJECT
from lca_wrench import completion, models, regional, regions, unit_tables
from lca_wrench.api import app
from test_regional import BIO, jrc_workbook
from test_spatial import UNITS, area_of, layer  # noqa: F401 - the fixture

MODEL_DB = "zz-units-model"
# PM2.5 (and SO2) at ground level, average effect model, by OBJECTID 1..7; the sea units have none
GROUND = [1.0, 2.0, 3.0, 4.0, 5.0, None, None]


def pm_csv(tmp_path):
    """The stand-in in Oberschelp's layout: 6 rows of column descriptions, then one row per unit."""
    cols = [(s, h, m, t, e) for s in ("PM2.5", "SO2") for h in ("Ground_level", "High_stack")
            for e in ("Average", "Marginal", "Linear") for m, t in (("Annual_average", "Day_night_average"),)]
    cols.append(("PM2.5", "Ground_level", "January", "Day", "Average"))  # monthly columns are left out
    ids = ["OBJECTID", "FID_countr", "NE_ID", "FID_terrec", "OBJECTID_1", "FID_urban_", "FID_waters", "BAS34S_ID",
           "ID", "FID_fish", "ECO_CODE", "FID_mecos", "Shape_Leng", "Shape_Area"]
    lines = [";".join(["Value", *ids, *(f"Characterization_factor_{k + 1}" for k in range(len(cols)))])]
    for i, label in enumerate(("Substance", "Height_class", "Month", "Time_of_day", "Effect_model")):
        lines.append(";".join([label, *["N/A"] * len(ids), *(c[[0, 1, 2, 3, 4][i]] for c in cols)]))
    lines.append(";".join(["Unit", *["N/A"] * len(ids), *["DALY per kg"] * len(cols)]))
    scale = {"Average": 1.0, "Marginal": 1.5, "Linear": 2.0}
    for oid, (unit, g) in enumerate(zip(UNITS, GROUND), 1):
        ws = unit[5] if unit[5] != "0" else "N/A"
        vals = []
        for s, h, m, _t, e in cols:
            if g is None:
                vals.append("N/A")
            else:
                v = g * scale[e] * (0.5 if h == "High_stack" else 1.0) * (10.0 if s == "SO2" else 1.0)
                vals.append(repr(v * (99.0 if m == "January" else 1.0)))
        lines.append(";".join([f"Region{oid}", str(oid), "0", unit[2] or "0", "0", str(unit[3]), "0", "0", ws, "0", "0",
                               "0", "0", "1", "1", *vals]))
    path = tmp_path / "6_CFs_LCI-LCIA_universal_matching_polygons.csv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def area_mean(units, values):
    a = np.array([area_of(u) for u in units])
    return float((a * np.array(values)).sum() / a.sum())


@pytest.fixture
def cleanup():
    yield
    bd.projects.set_current(TEST_PROJECT)
    for e in unit_tables.files():
        unit_tables.unload(e["id"])
    for m in [m for m in bd.methods if (bd.methods.get(m) or {}).get("lca_wrench_units")]:
        bd.Method(m).deregister()
    if MODEL_DB in bd.databases:
        models.delete_database(MODEL_DB)


def test_heights():
    assert unit_tables.height(("air", "high. pop.")) == "Ground_level"
    assert unit_tables.height(("air", "low. pop.")) == "High_stack"
    assert unit_tables.height(("air",)) == "Ground_level"  # without a height: ground level
    assert unit_tables.height(("air", "non-urban air or from high stacks")) == "High_stack"
    assert unit_tables.height(("Emissions", "Emissions to air", "Emissions to urban air very high stack")) == "Very_high_stack"
    assert unit_tables.height(("Emissions", "Emissions to air", "Emissions to non-urban air low stack")) == "Low_stack"
    assert unit_tables.height(("Emissions", "Emissions to air", "Emissions to air, unspecified")) == "Ground_level"
    assert unit_tables.height(("air", "lower stratosphere + upper troposphere")) is None
    assert unit_tables.height(("air", "low population density, long-term")) is None
    assert unit_tables.height(("water", "surface water")) is None


def test_pm_table(layer, tmp_path, cleanup):  # noqa: F811
    bd.projects.set_current(TEST_PROJECT)
    t = unit_tables.read(pm_csv(tmp_path))
    assert t["kind"] == "pm" and len(t["columns"]) == 12 and t["values"].shape == (7, 12)
    entry = unit_tables.store(t, "6_CFs_LCI-LCIA_universal_matching_polygons.csv")
    w = unit_tables.write_methods(entry["id"])
    assert [m[2] for m in w["methods"]] == ["Average", "Marginal", "Linear"]
    method = (unit_tables.PM_FAMILY, unit_tables.PM_CATEGORY, "Average")
    flows = {i: (name, cats) for i, name, cats in unit_tables._air_flows()}
    rows = dict((r[0], r[1]) for r in bd.Method(method).load())
    glob = area_mean(range(5), GROUND[:5])
    ground = [i for i, (n, c) in flows.items() if n.startswith("Particulates") and unit_tables.height(c) == "Ground_level"]
    high = [i for i, (n, c) in flows.items() if n.startswith("Particulates") and unit_tables.height(c) == "High_stack"]
    assert ground and high
    for i in ground:
        assert rows[i] == pytest.approx(glob, rel=1e-12)  # the normal factor: the area-weighted global mean
    for i in high:
        assert rows[i] == pytest.approx(glob / 2, rel=1e-12)
    T = regional.table(method)
    assert T.units() == {"unit": 5 * len([i for i in rows if i in T.spatial])}
    assert completion.candidates(method) == {}  # the stratosphere keeps no factor: no completion from ('air',)

    models.create_database(MODEL_DB)

    def proc(name, loc, flow, point=None):
        p = int(models.create_process(MODEL_DB, name, "kilogram", loc))
        models.add_exchange(p, flow, 1.0)
        if point:
            models.update_process(p, {"lca_wrench_lat": point[0], "lca_wrench_lon": point[1]})
        return p

    g, h = ground[0], high[0]
    rer = regions.members("RER")
    ch, gr = area_mean([0, 1], [1.0, 2.0]), area_mean([3, 4], [4.0, 5.0])
    cases = {proc("point in unit 1", "DE", g, (46.5, 7.0)): 1.0,
             proc("CH", "CH", g): ch, proc("DE", "DE", g): 3.0, proc("GR", "GR", g): gr, proc("FR", "FR", g): glob,
             proc("CH, high stack", "CH", h): ch / 2,
             proc("RER", "RER", g): (ch + 3.0 + gr + (len(rer) - 3) * glob) / len(rer)}
    S = models.system()
    for p, want in cases.items():
        # the normal factor reaches the matrices as float32 (Brightway's processed data): 1e-7 where it counts
        rel = 1e-7 if bd.get_node(id=p)["location"] in ("FR", "RER") else 1e-9
        assert S.score({p: 1.0}, method) == pytest.approx(want, rel=rel), bd.get_node(id=p)["name"]
    marginal = (unit_tables.PM_FAMILY, unit_tables.PM_CATEGORY, "Marginal")
    assert S.score({list(cases)[1]: 1.0}, marginal) == pytest.approx(1.5 * ch, rel=1e-9)
    assert regional.table_rows(method) == []  # a table over all units is not listed row by row
    # without the table, the methods keep their normal factors
    unit_tables.unload(entry["id"])
    assert models.system().score({list(cases)[1]: 1.0}, method) == pytest.approx(glob, rel=1e-7)


def test_table_by_watershed(layer, tmp_path, cleanup):  # noqa: F811
    bd.projects.set_current(TEST_PROJECT)
    co2 = next(f for f in bd.Database(BIO) if f["name"] == "Carbon dioxide, fossil")
    path = tmp_path / "water by basin.csv"
    path.write_text(f"BAS34S_ID,flow,factor\nGLO,{co2['code']},1.0\n100,{co2['code']},10\n200,{co2['code']},20\n",
                    encoding="utf-8")
    t = unit_tables.read(path)
    assert t["flows"][co2["code"]] == {"default": 1.0, "levels": {"watershed": {"100": 10.0, "200": 20.0}}}
    eco = tmp_path / "land.csv"
    eco.write_text("eco_code;flow;factor\npa0445;x;2\n20025;x;3\n", encoding="utf-8")
    assert unit_tables.read(eco)["flows"]["x"]["levels"] == {"ecoregion": {"PA0445": 2.0}, "marine": {"20025": 3.0}}
    with pytest.raises(ValueError):
        unit_tables.read_table([["a", "b"], ["1", "2"]])  # no key, flow and factor columns
    entry = unit_tables.store(t, "water by basin.csv")
    w = unit_tables.write_methods(entry["id"])
    method = tuple(w["methods"][0])
    assert method == (unit_tables.TABLE_FAMILY, "water by basin", "watershed")
    models.create_database(MODEL_DB)
    p = int(models.create_process(MODEL_DB, "at a point", "kilogram", "DE"))
    models.add_exchange(p, co2.id, 1.0)
    models.update_process(p, {"lca_wrench_lat": "46.5", "lca_wrench_lon": "7"})
    q = int(models.create_process(MODEL_DB, "Switzerland", "kilogram", "CH"))
    models.add_exchange(q, co2.id, 1.0)
    S = models.system()
    assert S.score({p: 1.0}, method) == pytest.approx(10.0, rel=1e-12)
    assert S.score({q: 1.0}, method) == pytest.approx(area_mean([0, 1], [10.0, 20.0]), rel=1e-12)


def test_api(layer, tmp_path, cleanup):  # noqa: F811
    c = TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"})
    r = c.post("/api/units/load?name=6_CFs_LCI-LCIA_universal_matching_polygons.csv", content=pm_csv(tmp_path).read_bytes())
    assert r.status_code == 200 and r.json()["written"]["count"] == 3
    assert r.json()["state"]["unit_tables"]["methods"] == 3
    assert c.post("/api/units/load?name=x.csv", content=b"no;table\n1;2\n").status_code == 400
    fid = r.json()["entry"]["id"]
    assert c.post("/api/units/write").json()["written"]["count"] == 3
    assert c.post("/api/units/unload", json={"name": fid}).json()["files"] == []


# ---------- AWARE per watershed, on a water use method with EF's world factor ----------

def aware_xlsx(tmp_path):
    """The layout of AWARE_watersheds_v12: sheet AWARE100, YR_TOT per BAS34S_ID, the consumption, -99999 for no data."""
    import openpyxl

    wb = openpyxl.Workbook()
    wb.active.title = "Info"
    ws = wb.create_sheet("AWARE100")
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    ws.append(["FID", "BAS34S_ID", "BASIN0_ID", "CONSUMPTION", "Area m2", "FILTER", *months, "YR_NONIRRI", "YR_IRRI",
               "YR_TOT", "YR_IRRI_isweighted"])
    for fid, (basin, cons, cf) in enumerate(((100, 1.0, 10.0), (200, 3.0, 20.0), (300, 5.0, -99999))):
        ws.append([fid, basin, basin, cons, 1e8, 1, *[cf] * 12, cf, cf, cf, "false"])
    path = tmp_path / "AWARE_watersheds_v12_20240531.xlsx"
    wb.save(path)
    return path


@pytest.fixture
def co2_flows():
    bd.projects.set_current(TEST_PROJECT)
    return [f.id for f in bd.Database(BIO) if f["name"] == "Carbon dioxide, fossil"]


@pytest.fixture
def water_method(co2_flows):
    """A water use method as EF 3.1 counts it: a withdrawal at +42.95, a release at -42.95, a country copy at 1.34."""
    name = ("zz Units Test", "EF v3.1", "Water use")
    w, r, other = co2_flows[:3]
    m = bd.Method(name)
    m.register(unit="m3 world eq. deprived")
    m.write([(w, 42.95), (r, -42.95), (other, 1.34)])
    yield name, w, r, other
    bd.Method(name).deregister()


def test_aware_on_water_use(layer, tmp_path, cleanup, water_method):  # noqa: F811
    name, w, r, other = water_method
    t = unit_tables.read(aware_xlsx(tmp_path))
    assert t["kind"] == "aware" and t["factors"] == {"100": 10.0, "200": 20.0}  # no data: left out
    unit_tables.store(t, "AWARE_watersheds_v12_20240531.xlsx")
    assert unit_tables.write_methods()["methods"] == [list(unit_tables.AWARE_METHOD)]  # and a method of its own
    T = regional.table(name)
    assert set(T.spatial) == {w, r}  # the flows with the world factor; the country copy keeps its own
    models.create_database(MODEL_DB)

    def proc(label, loc, flow, point=None):
        p = int(models.create_process(MODEL_DB, label, "cubic meter", loc))
        models.add_exchange(p, flow, 1.0)
        if point:
            models.update_process(p, {"lca_wrench_lat": point[0], "lca_wrench_lon": point[1]})
        return p

    a2, a3 = area_of(1), area_of(2)
    # a country's mean weighted by consumption: watershed 200's consumption shared by area between CH and DE
    w1, w2 = 1.0, 3.0 * a2 / (a2 + a3)
    ch = (10.0 * w1 + 20.0 * w2) / (w1 + w2)
    cases = {proc("withdrawal at a point", "DE", w, (46.5, 7.0)): 10.0,
             proc("release at a point", "DE", r, (46.5, 7.0)): -10.0,
             proc("withdrawal in CH", "CH", w): ch, proc("withdrawal in DE", "DE", w): 20.0,
             proc("withdrawal in GR", "GR", w): 42.95,  # no watershed with a factor there: the world factor
             proc("country copy at a point", "DE", other, (46.5, 7.0)): 1.34}
    S = models.system()
    for p, want in cases.items():
        rel = 1e-7 if want in (42.95, 1.34) else 1e-9
        assert S.score({p: 1.0}, name) == pytest.approx(want, rel=rel), bd.get_node(id=p)["name"]
        # AWARE's own method: the same on the flows at the world factor; the flow at 1.34 is none of them
        own = 0.0 if want == 1.34 else want
        assert S.score({p: 1.0}, unit_tables.AWARE_METHOD) == pytest.approx(own, rel=rel), bd.get_node(id=p)["name"]


COPY_DB = "zz-units-copies"
M_EVAP = ("zz Units Test", "Water use, evaporation")


@pytest.fixture
def water_copy(water_method, co2_flows):
    """The water use method with a country copy of the withdrawal for Switzerland (as EF 3.1 PEF projects carry them,
    at the JRC's country factor), and a second water use method counting evaporation, with fewer flows at 42.95."""
    name, w, r, other = water_method
    gen = bd.get_node(id=w)
    if COPY_DB in bd.databases:
        del bd.databases[COPY_DB]
    bd.Database(COPY_DB).write({(COPY_DB, f"{gen['code']}_CH"): {
        "name": f"{gen['name']}, CH", "categories": tuple(gen["categories"]), "unit": gen["unit"], "type": "emission",
        "location": "CH"}})
    copy = bd.get_node(database=COPY_DB, code=f"{gen['code']}_CH").id
    bd.Method(name).write([(w, 42.95), (r, -42.95), (other, 1.34), (copy, 1.34)])
    bd.Method(M_EVAP).register(unit="m3 world eq. deprived")
    bd.Method(M_EVAP).write([(co2_flows[3], 42.95)])
    yield {"name": name, "w": w, "r": r, "copy": copy, "evap": co2_flows[3]}
    bd.projects.set_current(TEST_PROJECT)
    bd.Method(M_EVAP).deregister()
    if COPY_DB in bd.databases:
        del bd.databases[COPY_DB]


def test_aware_method_of_its_own(layer, tmp_path, water_copy, cleanup):  # noqa: F811
    """AWARE's own method: the flows and signs of the water use method with the most flows at the world factor, the
    normal factor 42.95, the watershed's factor at a point, a country's mean by consumption, that mean for a country
    copy; the JRC's country factors stay with EF. Where only normal factors count, as bw2calc computes it."""
    from lca_wrench import factor_files

    x = water_copy
    w, r, copy = x["w"], x["r"], x["copy"]
    res = TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"}).post(
        "/api/units/load?name=AWARE_watersheds_v12_20240531.xlsx", content=aware_xlsx(tmp_path).read_bytes()).json()
    assert res["written"]["methods"] == [list(unit_tables.AWARE_METHOD)] and res["written"]["without"] == []
    assert [f["methods"] for f in res["state"]["unit_tables"]["files"]] == [1]
    a2, a3 = area_of(1), area_of(2)
    w1, w2 = 1.0, 3.0 * a2 / (a2 + a3)  # watershed 200's consumption shared by area between CH and DE
    ch = (10.0 * w1 + 20.0 * w2) / (w1 + w2)
    rows = {row[0]: row[1] for row in bd.Method(unit_tables.AWARE_METHOD).load()}
    assert rows == pytest.approx({w: 42.95, r: -42.95, copy: ch}, rel=1e-12)  # not the flow at 1.34, not evaporation
    meta = bd.methods[unit_tables.AWARE_METHOD]
    link = meta["lca_wrench_units"]
    assert meta["unit"] == unit_tables.AWARE_UNIT and link["flows"] == {str(w): 1.0, str(r): -1.0, str(copy): 1.0}
    assert link["homes"] == {str(copy): "CH"}  # the copy is Switzerland's water

    models.create_database(MODEL_DB)

    def proc(label, loc, flow, point=None):
        p = int(models.create_process(MODEL_DB, label, "cubic meter", loc))
        models.add_exchange(p, flow, 1.0)
        if point:
            models.update_process(p, {"lca_wrench_lat": point[0], "lca_wrench_lon": point[1]})
        return p

    glo, in_ch = proc("withdrawal, GLO", "GLO", w), proc("withdrawal in CH", "CH", w)
    copy_ch = proc("Swiss copy", "CH", copy)
    cases = {proc("withdrawal at a point", "DE", w, (46.5, 7.0)): 10.0,
             proc("release at a point", "DE", r, (46.5, 7.0)): -10.0,
             in_ch: ch, proc("withdrawal in DE", "DE", w): 20.0, proc("withdrawal in GR", "GR", w): 42.95, glo: 42.95,
             copy_ch: ch, proc("Swiss copy at a point in CH", "DE", copy, (46.5, 7.0)): 10.0,  # inside its country
             proc("Swiss copy at a point in DE", "CH", copy, (47.5, 9.0)): ch,  # outside: its country's mean
             proc("evaporation", "CH", x["evap"]): 0.0}
    S = models.system()
    for p, want in cases.items():
        rel = 1e-9 if want in (10.0, -10.0, 20.0) or p == in_ch else 1e-7  # normal factors reach the matrix as float32
        assert S.score({p: 1.0}, unit_tables.AWARE_METHOD) == pytest.approx(want, rel=rel), bd.get_node(id=p)["name"]
    for p in (glo, copy_ch):  # only normal factors count here: what bw2calc gives (its matrices hold float32)
        lca = bc.LCA({bd.get_node(id=p): 1.0}, unit_tables.AWARE_METHOD)
        lca.lci()
        lca.lcia()
        assert S.score({p: 1.0}, unit_tables.AWARE_METHOD) == pytest.approx(lca.score, rel=1e-7)
    # the JRC's country factors of EF 3.1 water use: for the EF method on these flows, not for AWARE's own
    factor_files.load(jrc_workbook([(bd.get_node(id=w)["code"], "Water use", 42.95, {"CH": 1.34, "ES": 77.7}),
                                    (bd.get_node(id=r)["code"], "Water use", -42.95, {"CH": -1.34, "ES": -77.7})]),
                      "EF-LCIAMethod_CF(test).xlsx")
    try:
        assert regional.table(x["name"]).source[(w, "ES")] == "ef3.1"
        assert not [s for s in regional.table(unit_tables.AWARE_METHOD).source.values() if isinstance(s, str)]
        assert not regional.summary(unit_tables.AWARE_METHOD)["loadable"] and regional.summary(x["name"])["loadable"]
        assert models.system().score({in_ch: 1.0}, unit_tables.AWARE_METHOD) == pytest.approx(ch, rel=1e-9)
    finally:
        factor_files.unload("ef3.1")


def bafu_flow(name, cats):
    return next(f.id for f in bd.Database(BIO) if f["name"] == name and tuple(f["categories"]) == tuple(cats))


def test_aware_by_name_and_compartment(layer, tmp_path, cleanup):  # noqa: F811
    """Without a water use method at the world factor (BAFU 2025 has Ecological Scarcity only), AWARE's flows by name
    and compartment, as AWARE counts consumption: withdrawals +, releases to freshwater -, per m3 (kilograms per
    1000), turbine water withdrawn and released alike; not sea or salt water or water to air. A flow named after a
    country is that
    country's water wherever the process is, and a point refines it only inside that country; one named after a
    region gets the mean over its countries. Where only normal factors count, as bw2calc computes it."""
    bd.projects.set_current(TEST_PROJECT)
    unit_tables.store(unit_tables.read(aware_xlsx(tmp_path)), "AWARE_watersheds_v12_20240531.xlsx")
    written = unit_tables.write_methods()
    assert written["methods"] == [list(unit_tables.AWARE_METHOD)] and written["without"] == []
    res = ("resources", "in water")
    f = {"CH": bafu_flow("Water, unspecified natural origin, CH", res),
         "ES": bafu_flow("Water, unspecified natural origin, ES", res),
         "RER": bafu_flow("Water, unspecified natural origin, RER", res),
         "Europe": bafu_flow("Water, unspecified, Europe", res),
         "river": bafu_flow("Water, river", res),
         "release CH": bafu_flow("Water, CH", ("emissions to water", "river")),
         "release kg": bafu_flow("Water", ("emissions to water", "river")),  # in kilograms
         "process kg": bafu_flow("Water, process, unspecified natural origin/kg", ("resources",)),
         "turbine": bafu_flow("Water, turbine use, unspecified natural origin", res),
         "fossil": bafu_flow("Water, fossil", res)}
    left_out = [bafu_flow("Water, salt, ocean", res), bafu_flow("Water, CH", ("emissions to air",)),
                bafu_flow("Water", ("emissions to water", "ocean"))]
    a2, a3 = area_of(1), area_of(2)
    w1, w2 = 1.0, 3.0 * a2 / (a2 + a3)  # watershed 200's consumption shared by area between CH and DE
    ch = (10.0 * w1 + 20.0 * w2) / (w1 + w2)
    rer = regions.members("RER")
    rer_mean = (ch + 20.0 + (len(rer) - 2) * 42.95) / len(rer)  # of its countries only CH and DE have a factor
    rows = {row[0]: row[1] for row in bd.Method(unit_tables.AWARE_METHOD).load()}
    assert {k: rows[i] for k, i in f.items()} == pytest.approx(
        {"CH": ch, "ES": 42.95, "RER": rer_mean, "Europe": rer_mean, "river": 42.95, "release CH": -ch,
         "release kg": -0.04295, "process kg": 0.04295, "turbine": 42.95, "fossil": 42.95}, rel=1e-12)
    assert not set(left_out) & set(rows)
    homes = bd.methods[unit_tables.AWARE_METHOD]["lca_wrench_units"]["homes"]
    assert homes[str(f["CH"])] == "CH" and homes[str(f["Europe"])] == "RER" and str(f["river"]) not in homes

    models.create_database(MODEL_DB)

    def proc(label, loc, flow, amount=1.0, point=None):
        p = int(models.create_process(MODEL_DB, label, "cubic meter", loc))
        models.add_exchange(p, flow, amount)
        if point:
            models.update_process(p, {"lca_wrench_lat": point[0], "lca_wrench_lon": point[1]})
        return p

    glo, swiss_de = proc("river water, GLO", "GLO", f["river"]), proc("Swiss water in DE", "DE", f["CH"])
    cases = {glo: 42.95, swiss_de: ch,
             proc("Swiss water at a point in CH", "DE", f["CH"], point=(46.5, 7.0)): 10.0,  # inside its country
             proc("Swiss water at a point in DE", "CH", f["CH"], point=(47.5, 9.0)): ch,  # outside: its country's
             proc("river water in DE", "DE", f["river"]): 20.0,
             proc("river water at a point", "DE", f["river"], point=(46.5, 7.0)): 10.0,
             proc("European water in CH", "CH", f["RER"]): rer_mean,
             proc("release to a river in CH", "CH", f["release kg"], 1000.0): -ch,  # 1000 kg are 1 m3
             proc("process water in DE", "DE", f["process kg"], 1000.0): 20.0,
             proc("Swiss release in GR", "GR", f["release CH"]): -ch,
             proc("salt water", "CH", left_out[0]): 0.0}
    # water released to the sea is no release to freshwater: no factor, also not completed from the release to water
    assert completion.candidates(unit_tables.AWARE_METHOD) == {}
    cases[proc("release to the sea", "CH", left_out[2], 1000.0)] = 0.0
    # a hydropower plant as BAFU 2025 records it: turbine water taken in m3, given back as "Water" in kilograms
    hydro = int(models.create_process(MODEL_DB, "hydropower in CH", "kilowatt hour", "CH"))
    models.add_exchange(hydro, f["turbine"], 9.0)
    models.add_exchange(hydro, f["release kg"], 9000.0)
    cases[hydro] = 0.0
    S = models.system()
    for p, want in cases.items():  # 1e-7: normal factors reach the matrices as float32
        assert S.score({p: 1.0}, unit_tables.AWARE_METHOD) == pytest.approx(want, rel=1e-7, abs=1e-9), bd.get_node(id=p)["name"]
    for p in (glo, swiss_de):  # only normal factors count here: what bw2calc gives
        lca = bc.LCA({bd.get_node(id=p): 1.0}, unit_tables.AWARE_METHOD)
        lca.lci()
        lca.lcia()
        assert S.score({p: 1.0}, unit_tables.AWARE_METHOD) == pytest.approx(lca.score, rel=1e-7)


def test_aware_without_water_flows(layer, tmp_path, cleanup, monkeypatch):  # noqa: F811
    """No water flows at all: no AWARE method, and the answer says so."""
    bd.projects.set_current(TEST_PROJECT)
    monkeypatch.setattr(unit_tables, "_water_by_name", lambda: {})
    unit_tables.store(unit_tables.read(aware_xlsx(tmp_path)), "AWARE_watersheds_v12_20240531.xlsx")
    written = unit_tables.write_methods()
    assert written["count"] == 0 and written["without"] == ["aware"] and unit_tables.AWARE_METHOD not in bd.methods
    assert [f["methods"] for f in unit_tables.info()["files"]] == [0]


# ---------- land use per ecoregion (Scherer et al. 2023) ----------

LAND = {"Cropland_Intense": {"PA0445": 2.0, "PA0402": 4.0, "PA1201": 6.0},
        "Managed_forest_Minimal": {"PA0445": 1.0, "PA0402": 1.0, "PA1201": 3.0}}
LAND_GLOBAL = {"Cropland_Intense": 5.0, "Managed_forest_Minimal": 2.0}
SCALE = {"CF_occ_avg_glo": 1.0, "CF_occ_avg_reg": 1e3, "CF_occ_mar_glo": 1.5, "CF_occ_mar_reg": 1.5e3,
         "CF_tra_avg_glo": 30.0, "CF_tra_avg_reg": 3e4, "CF_tra_mar_glo": 45.0, "CF_tra_mar_reg": 4.5e4}


def _q(s):
    return '"' + s + '"'


def scherer_csvs(tmp_path):
    cols = list(SCALE)
    eco = tmp_path / "CF_domain.csv"
    head = ["realm", "biome", "eco_id", "eco_name", "species_group", "kingdom", "habitat_id", "habitat", *cols,
            "quality_reg", "quality_glo"]
    lines = [",".join(_q(h) for h in head)]
    for habitat, by_eco in LAND.items():
        for code, v in by_eco.items():
            eco_id = 80000 + int(code[2:])
            lines.append(",".join([_q(code[:2]), code[2:4], str(eco_id), _q("Forêts"), _q("Eukaryota"), "NA", "2",
                                   _q(habitat), *(repr(v * SCALE[c]) for c in cols), _q("original"), _q("original")]))
    eco.write_bytes("\n".join(lines).encode("cp1252"))  # Scherer's ecoregion names are not UTF-8
    glo = tmp_path / "CF_domain_global.csv"
    ghead = ["species_group", "kingdom", "habitat_id", "habitat", *cols, "quality", "weighting"]
    rows = [",".join([_q("Eukaryota"), "NA", "2", _q(h), *(repr(g * SCALE[c] * (1.0 if wt == "land_use" else 9.0))
                                                           for c in cols), _q("original"), _q(wt)])
            for h, g in LAND_GLOBAL.items() for wt in ("land_use", "ecoregion_area")]
    glo.write_text("\n".join([",".join(_q(h) for h in ghead), *rows]), encoding="utf-8")
    return eco, glo


@pytest.fixture
def land_flows():
    """Land use flows named as in the EF 3.1 flow list."""
    bd.projects.set_current(TEST_PROJECT)
    db = "zz-units-land"
    if db in bd.databases:
        del bd.databases[db]
    occ, tra = ("Land use", "Land occupation"), ("Land use", "Land transformation")
    bd.Database(db).write({
        (db, "occ-arable"): {"name": "Arable", "categories": occ, "unit": "square meter-year", "type": "natural resource"},
        (db, "from-forest"): {"name": "From Forest, Natural", "categories": tra, "unit": "square meter", "type": "natural resource"},
        (db, "to-arable"): {"name": "To Arable", "categories": tra, "unit": "square meter", "type": "natural resource"},
        (db, "occ-glacier"): {"name": "Glacier", "categories": occ, "unit": "square meter-year", "type": "natural resource"},
    })
    yield {k: bd.get_node(database=db, code=k).id for k in ("occ-arable", "from-forest", "to-arable", "occ-glacier")}
    bd.projects.set_current(TEST_PROJECT)
    if db in bd.databases:
        del bd.databases[db]


def test_land_use_flows_of_bafu_2025():
    """BAFU 2025's land use flows, codes of their own: by the name of the flow mapping's ecoinvent flow, else by their
    own name in EF 3.1's words; none for water and the sea."""
    bd.projects.set_current(TEST_PROJECT)
    got = {i: (h, k, s) for i, h, k, s in unit_tables._land_flows()}

    def classes(name):
        ids = [f.id for f in bd.Database(BIO) if f["name"] == name]
        assert ids, name
        return {got.get(i) for i in ids}

    assert classes("Occupation, annual crop, non-irrigated, intensive") == {("Cropland_Intense", "occ", 1.0)}
    assert classes("Transformation, from forest, natural") == {("Managed_forest_Minimal", "tra", -1.0)}
    assert classes("Occupation, traffic area, rail network, CH") == {("Urban_Intense", "occ", 1.0)}  # a country at the end
    assert classes("Occupation, forest, intensive, normal") == {("Managed_forest_Intense", "occ", 1.0)}  # ecoinvent 2
    assert classes("Transformation, from pasture and meadow") == {("Pasture_Intense", "tra", -1.0)}
    assert classes("Occupation, seabed, infrastructure") == {None}
    assert unit_tables._land_by_name("Transformation, from annual crop, non-irrigated, fallow") == (
        "Cropland_Minimal", "tra", -1.0)
    assert unit_tables._land_by_name("Occupation, water bodies, artificial") is None
    assert len(got) > 100  # of BAFU 2025's 152 land use flows (and the EF ones of other tests' lists)


def test_land_use_by_ecoregion(layer, tmp_path, cleanup, land_flows):  # noqa: F811
    eco, glo = scherer_csvs(tmp_path)
    t = unit_tables.read(eco)
    assert t["part"] == "ecoregions" and t["ecoregions"]["Cropland_Intense"]["CF_occ_avg_glo"]["PA0445"] == 2.0
    unit_tables.store(t, "CF_domain.csv")
    entry = unit_tables.store(unit_tables.read(glo), "CF_domain_global.csv")
    assert entry["global"] and entry["files"] == ["CF_domain.csv", "CF_domain_global.csv"]
    w = unit_tables.write_methods(entry["id"])
    assert [m[2] for m in w["methods"]] == ["Average, global PDF", "Average, regional PDF", "Marginal, global PDF",
                                            "Marginal, regional PDF"]
    # regional species loss is marked not recommended, global species loss carries no mark
    marks = {m[2]: (bd.methods[tuple(m)].get("lca_wrench_caution") or {}).get("level") for m in w["methods"]}
    assert marks == {"Average, global PDF": None, "Average, regional PDF": "not_recommended",
                     "Marginal, global PDF": None, "Marginal, regional PDF": "not_recommended"}
    method = (unit_tables.LAND_FAMILY, unit_tables.LAND_CATEGORY, "Average, global PDF")
    rows = {r[0]: r[1] for r in bd.Method(method).load()}
    f = land_flows
    # the global factors weighted by land use (not by ecoregion area); transformation from a class negative
    # (the method also holds the land use flows of BAFU 2025, test_land_use_flows_of_bafu_2025)
    assert {i: rows.get(i) for i in f.values()} == {f["occ-arable"]: 5.0, f["from-forest"]: -2.0 * 30.0,
                                                   f["to-arable"]: 5.0 * 30.0, f["occ-glacier"]: None}
    models.create_database(MODEL_DB)

    def proc(label, loc, flow, point=None):
        p = int(models.create_process(MODEL_DB, label, "kilogram", loc))
        models.add_exchange(p, flow, 1.0)
        if point:
            models.update_process(p, {"lca_wrench_lat": point[0], "lca_wrench_lon": point[1]})
        return p

    cases = {proc("arable in PA0445", "DE", f["occ-arable"], (46.5, 7.0)): 2.0,
             proc("arable in DE (PA0402)", "DE", f["occ-arable"]): 4.0,
             proc("arable in CH", "CH", f["occ-arable"]): 2.0,  # both Swiss units lie in PA0445
             proc("arable in GR", "GR", f["occ-arable"]): 6.0,  # both Greek units lie in PA1201
             proc("arable in FR", "FR", f["occ-arable"]): 5.0,  # no unit: the global factor
             proc("forest cleared in PA0445", "DE", f["from-forest"], (46.5, 7.0)): -1.0 * 30.0}
    S = models.system()
    for p, want in cases.items():
        rel = 1e-7 if bd.get_node(id=p)["location"] == "FR" else 1e-9
        assert S.score({p: 1.0}, method) == pytest.approx(want, rel=rel), bd.get_node(id=p)["name"]
    marginal = (unit_tables.LAND_FAMILY, unit_tables.LAND_CATEGORY, "Marginal, regional PDF")
    assert S.score({list(cases)[0]: 1.0}, marginal) == pytest.approx(2.0 * 1.5e3, rel=1e-9)


def test_aware_flows_of_two_lists(water_method):
    """Two lists of elementary flows (a project with two ecoinvent versions has two biosphere databases), each with its
    own water use method at AWARE's world factor: AWARE counts the water of both lists, each with its own list's method.
    A list without such a method would count its water flows by name."""
    name, w, r, _other = water_method  # on BAFU 2025's flows
    bio2, m2 = "zz-units-second-flows", ("zz Units Test 2", "EF v3.1", "Water use")
    bd.projects.set_current(TEST_PROJECT)
    if bio2 in bd.databases:
        del bd.databases[bio2]
    bd.Database(bio2).write({
        (bio2, "in"): {"name": "Water, river", "categories": ("natural resource", "in water"), "unit": "cubic meter",
                       "type": "natural resource"},
        (bio2, "out"): {"name": "Water", "categories": ("water", "surface water"), "unit": "cubic meter",
                        "type": "emission"}})
    try:
        bd.Method(m2).register(unit="m3 world eq. deprived")
        bd.Method(m2).write([((bio2, "in"), 42.95), ((bio2, "out"), -42.95)])
        w2, r2 = bd.get_node(database=bio2, code="in").id, bd.get_node(database=bio2, code="out").id
        sources, flows = unit_tables._water_flows()
        assert sources == sorted([name, m2])
        assert (flows[w], flows[r], flows[w2], flows[r2]) == ((1.0, None), (-1.0, None), (1.0, None), (-1.0, None))
        bd.Method(m2).deregister()  # the second list without a water use method: its flows by name
        sources, flows = unit_tables._water_flows()
        assert sources == [name] and flows[w2] == (1.0, None) and flows[r2] == (-1.0, None)
    finally:
        if m2 in bd.methods:
            bd.Method(m2).deregister()
        del bd.databases[bio2]
