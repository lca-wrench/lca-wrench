"""Tables of factors by spatial unit (unit_tables.py) on the stand-in layer of test_spatial.py.

A PM table of the form of Oberschelp et al. (2020), "6_CFs_LCI-LCIA_universal_matching_polygons.csv", with made-up
numbers for the stand-in's units, and a generic table per watershed. The expected factors are worked out here: the
unit's factor at a point, a country's area-weighted mean, and the method's normal factor as the area-weighted mean
over all units with a factor.
"""

import bw2data as bd
import numpy as np
import pytest
from fastapi.testclient import TestClient

from conftest import TEST_PROJECT
from lca_wrench import models, regional, regions, unit_tables
from lca_wrench.api import app
from test_regional import BIO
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
    c = TestClient(app, base_url="http://127.0.0.1")
    r = c.post("/api/units/load?name=6_CFs_LCI-LCIA_universal_matching_polygons.csv", content=pm_csv(tmp_path).read_bytes())
    assert r.status_code == 200 and r.json()["written"]["count"] == 3
    assert r.json()["state"]["unit_tables"]["methods"] == 3
    assert c.post("/api/units/load?name=x.csv", content=b"no;table\n1;2\n").status_code == 400
    fid = r.json()["entry"]["id"]
    assert c.post("/api/units/write").json()["written"]["count"] == 3
    assert c.post("/api/units/unload", json={"name": fid}).json()["files"] == []
