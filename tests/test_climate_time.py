"""Climate over time (climate_time.py): the engine's numbers against dynamic_characterization called directly.

A small model with timings (a use phase spread over 20 years, the end of life after 50, a credit a year later and a
loop with a delay) on BAFU 2025. The reference is built without the engine: the activity of the models year by year
by hand, the greenhouse gases of each background product with bw2calc, and dynamic_characterization.characterize on
that inventory, for radiative forcing and dynamic GWP with a fixed end year and with the horizon per emission.
"""

from collections import defaultdict

import bw2calc as bc
import bw2data as bd
import numpy as np
import pandas as pd
import pytest
from bw2data.backends.schema import ActivityDataset as AD
from dynamic_characterization import characterize
from fastapi.testclient import TestClient

from conftest import TEST_PROJECT
from lca_wrench import climate_time, engine, models, registry, service as s
from lca_wrench.api import app

DB = "zz Klima Testmodell"
METHOD = s.CLIMATE_METHOD  # LCA Wrench's climate method of BAFU 2025, kg CO2-eq
Y0, H = 2025, 100
LOOP = 0.01  # the end of life needs 1 % of a new building, 5 years later


def bafu(name, loc):
    return AD.select(AD.id).where(AD.database == "BAFU-2025-v2", AD.name == name, AD.location == loc).scalar()


def flow(name, cats=("emissions to air",)):
    return AD.select(AD.id).where(AD.database == "BAFU-2025-biosphere", AD.name == name).scalar() if cats is None else \
        next(f.id for f in bd.Database("BAFU-2025-biosphere") if f["name"] == name and tuple(f["categories"]) == cats)


@pytest.fixture(scope="module")
def m():
    bd.projects.set_current(TEST_PROJECT)
    if DB in bd.databases:
        del bd.databases[DB]
    models.create_database(DB)
    p = {k: bafu(*v) for k, v in {
        "el": ("Electricity, low voltage, at grid", "CH"),
        "co": ("Concrete, normal, at plant, with resource correction", "CH"),
        "tr": ("Transport, freight, lorry, 7.5t-16t gross weight, fleet average", "CH"),
        "al": ("Aluminium, primary, at plant", "RER")}.items()}
    co2, ch4 = flow("Carbon dioxide, fossil"), flow("Methane, fossil")
    g = int(models.create_process(DB, "Gebäude", "unit", "CH"))
    r = int(models.create_process(DB, "Rückbau", "unit", "CH"))
    ex = {"g_el": models.add_exchange(g, p["el"], 100.0), "g_co": models.add_exchange(g, p["co"], 0.2),
          "g_r": models.add_exchange(g, r, 1.0), "g_co2": models.add_exchange(g, co2, 5.0),
          "g_ch4": models.add_exchange(g, ch4, 0.1), "r_tr": models.add_exchange(r, p["tr"], 10.0),
          "r_co2": models.add_exchange(r, co2, 2.0), "r_al": models.add_exchange(r, p["al"], 0.05, "substitution"),
          "r_g": models.add_exchange(r, g, LOOP)}
    models.set_timing(int(ex["g_el"]), 0, 20)  # use phase: evenly over the years 0 … 19
    models.set_timing(int(ex["g_r"]), 50, 0)  # end of life after 50 years
    models.set_timing(int(ex["g_ch4"]), 10, 5)  # leaks in the years 10 … 14
    models.set_timing(int(ex["r_co2"]), 2, 0)
    models.set_timing(int(ex["r_al"]), 1, 0)  # the credit a year after the end of life
    models.set_timing(int(ex["r_g"]), 5, 0)
    yield {"g": g, "r": r, "p": p, "co2": co2, "ch4": ch4, "ex": ex}
    bd.projects.set_current(TEST_PROJECT)
    models.delete_database(DB)
    reg = registry.load()
    reg.get("journal", {}).pop(TEST_PROJECT, None)
    registry.save(reg)


def activities():
    """Activity of the building (g) and its end of life (r) per year, by hand: g at 0, r 50 years after g, g again
    5 years after r (LOOP of it), until the amounts are negligible."""
    act = {"g": defaultdict(float), "r": defaultdict(float)}
    todo = [("g", 0, 1.0)]
    while todo:
        k, t, a = todo.pop()
        if abs(a) < 1e-18:
            continue
        act[k][t] += a
        todo.append(("r", t + 50, a) if k == "g" else ("g", t + 5, LOOP * a))
    return act


def reference_inventory(m, flows):
    """Emissions of the greenhouse gases `flows` per year, {(year, flow): kg}, without the engine."""
    act = activities()
    emis = defaultdict(float)
    buys = defaultdict(float)  # (year, product): amount
    for t, a in act["g"].items():
        emis[(t, m["co2"])] += 5.0 * a
        for k in range(5):
            emis[(t + 10 + k, m["ch4"])] += 0.1 / 5 * a
        for k in range(20):
            buys[(t + k, m["p"]["el"])] += 100.0 / 20 * a
        buys[(t, m["p"]["co"])] += 0.2 * a
    for t, a in act["r"].items():
        emis[(t + 2, m["co2"])] += 2.0 * a
        buys[(t, m["p"]["tr"])] += 10.0 * a
        buys[(t + 1, m["p"]["al"])] -= 0.05 * a  # avoided
    per_unit = {}
    for prod in m["p"].values():
        lca = bc.LCA({bd.get_node(id=prod): 1.0})
        lca.lci()
        g = np.asarray(lca.inventory.sum(axis=1)).ravel()
        per_unit[prod] = {f: float(g[lca.dicts.biosphere[f]]) for f in flows if f in lca.dicts.biosphere}
    for (t, prod), amount in buys.items():
        for f, v in per_unit[prod].items():
            emis[(t, f)] += amount * v
    return {k: v for k, v in emis.items() if v and k[1] in flows}


def dataframe(emis):
    rows = [{"date": pd.Timestamp(f"{Y0 + t}-01-01"), "amount": v, "flow": f, "activity": 1} for (t, f), v in emis.items()]
    return pd.DataFrame(rows).astype({"date": "datetime64[s]"})


def by_year(df, n):
    """Characterized rows of dynamic_characterization summed per year after Y0 (its years are 365.2425 days). Emissions
    after a fixed end year come back as empty rows (no date, no amount)."""
    df = df.dropna(subset=["date", "amount"])
    out = np.zeros(n)
    k = np.rint((df["date"] - pd.Timestamp(f"{Y0}-01-01")).dt.days / 365.2425).astype(int)
    np.add.at(out, k[k < n], df["amount"][k < n])
    return out


@pytest.fixture(scope="module")
def ref(m):
    S = models.system()
    c = S.cvec(METHOD)
    flows = [int(f) for f in S.bio_ids[np.flatnonzero(c)]]
    fns = {f: v[0] for f, v in climate_time.gas_functions(flows)[0].items()}
    emis = reference_inventory(m, set(fns))
    return {"S": S, "fns": fns, "emis": emis, "df": dataframe(emis), "flows": flows}


def test_timing_is_stored_shown_and_undone(m):
    detail = models.process_detail(m["g"], METHOD)
    row = next(e for e in detail["technosphere"] if e["exchange"] == m["ex"]["g_el"])
    assert row["timing"] == {"delay": 0, "spread": 20}
    assert next(e for e in detail["technosphere"] if e["exchange"] == m["ex"]["g_co"])["timing"] is None
    n = models.journal_length()
    models.set_timing(int(m["ex"]["g_co"]), 3, 0)
    assert models.journal_length() == n + 1
    assert models.journal()[0]["label"].startswith("Zeitpunkt von")
    models.undo()
    assert bd.get_node(id=m["g"]) and engine.exchange_timing(
        next(e for e in bd.get_node(id=m["g"]).technosphere() if e._document.id == int(m["ex"]["g_co"]))) is None
    models.set_timing(int(m["ex"]["g_co"]), 0, 0)  # nothing to change: no step
    assert models.journal_length() == n
    for bad in ((-1, 0), (1.5, 0), (0, 501), ("x", 0)):
        with pytest.raises(ValueError):
            models.set_timing(int(m["ex"]["g_co"]), *bad)
    prod = next(e for e in bd.get_node(id=m["g"]).production())
    with pytest.raises(ValueError):
        models.set_timing(prod._document.id, 5, 0)


def test_timing_leaves_the_static_result(m):
    S = models.system()
    lca = bc.LCA({bd.get_node(id=m["g"]): 1.0}, METHOD)
    lca.lci()
    lca.lcia()
    assert S.score({m["g"]: 1.0}, METHOD) == pytest.approx(lca.score, rel=1e-7)


def test_emissions_per_year_match_the_hand_made_inventory(m, ref):
    S = ref["S"]
    rows = np.array([S.bio_row[f] for f in ref["flows"]])
    E = climate_time.in_time(S, {m["g"]: 1.0}, rows)["E"]
    mine = {(t, ref["flows"][i]): E[i, t] for i, t in zip(*np.nonzero(E))}
    keys = set(mine) | set(ref["emis"])
    scale = max(abs(v) for v in ref["emis"].values())
    worst = max(abs(mine.get(k, 0.0) - ref["emis"].get(k, 0.0)) for k in keys if k[1] in ref["fns"])
    assert worst <= 1e-9 * scale
    # the sum over the years is the static inventory
    x = S.supply({m["g"]: 1.0})
    assert np.allclose(E.sum(axis=1), S.inventory(x)[rows], rtol=1e-9, atol=1e-12 * scale)


@pytest.mark.parametrize("fixed", [True, False])
def test_radiative_forcing_matches_dynamic_characterization(m, ref, fixed):
    r = climate_time.calculate(ref["S"], {m["g"]: 1.0}, METHOD, H, fixed, Y0)
    n = len(r["forcing_total"])
    assert n == (H if fixed else r["years"] - 1 + H)
    kw = {"fixed_time_horizon": True, "time_horizon_start": pd.Timestamp(f"{Y0}-01-01")} if fixed else {}
    theirs = characterize(ref["df"], metric="radiative_forcing", characterization_functions=ref["fns"], time_horizon=H,
                          **kw)
    want = by_year(theirs, n)
    got = np.array(r["forcing_total"])
    assert np.max(np.abs(got - want)) <= 1e-9 * np.max(np.abs(want))
    assert np.allclose(r["cumulative"], np.cumsum(want), rtol=1e-9)


@pytest.mark.parametrize("fixed", [True, False])
def test_dynamic_gwp_matches_dynamic_characterization(m, ref, fixed):
    r = climate_time.calculate(ref["S"], {m["g"]: 1.0}, METHOD, H, fixed, Y0)
    kw = {"fixed_time_horizon": True, "time_horizon_start": pd.Timestamp(f"{Y0}-01-01")} if fixed else {}
    theirs = characterize(ref["df"], metric="GWP", characterization_functions=ref["fns"], time_horizon=H, **kw)
    assert r["dynamic"] == pytest.approx(float(theirs["amount"].sum()), rel=1e-9)
    assert r["dynamic"] == pytest.approx(r["gwp_fixed"] if fixed else r["gwp_emission"])
    # the cumulative forcing at the end, over the AGWP of CO2: the same number
    assert r["cumulative"][-1] / r["agwp_co2"] == pytest.approx(r["dynamic"], rel=1e-9)
    # later emissions count less up to a fixed end year
    assert r["gwp_fixed"] < r["gwp_emission"]
    assert sum(g["gwp"] for g in r["gases"]) == pytest.approx(r["gwp_emission"])


def test_static_part_and_gases(m, ref):
    S = ref["S"]
    r = climate_time.calculate(S, {m["g"]: 1.0}, METHOD, H, True, Y0)
    assert r["static"] == pytest.approx(S.score({m["g"]: 1.0}, METHOD), rel=1e-9)
    assert sum(r["emissions_total"]) == pytest.approx(r["static"], rel=1e-9)
    assert r["covered"] + sum(u["static"] for u in r["uncovered"]) == pytest.approx(r["static"], rel=1e-9)
    names = {g["name"] for g in r["gases"]}
    assert {"CO2", "CH4, fossil"} <= names
    assert r["timed"] == 6 and r["last_year"] > Y0 + 50


def test_without_timing_all_happens_at_once(m, ref):
    """A background dataset: everything in year 0, so both horizons give AR6's GWP100 of the inventory."""
    S = ref["S"]
    el = m["p"]["el"]
    r = climate_time.calculate(S, {el: 1.0}, METHOD, H, True, Y0)
    assert r["years"] == 1 and r["timed"] == 0
    assert r["gwp_fixed"] == pytest.approx(r["gwp_emission"], rel=1e-12)
    inv = S.inventory(S.supply({el: 1.0}))
    want = sum(inv[S.bio_row[f]] * fn(climate_time._UNIT._replace(date=pd.Timestamp("2000-01-01")), H).amount.sum()
               for f, fn in ref["fns"].items()) / r["agwp_co2"]
    assert r["gwp_emission"] == pytest.approx(want, rel=1e-9)


def test_timing_survives_the_excel_round_trip(m):
    from lca_wrench import excel

    def timings(db):
        return sorted((e.output["name"], e.input["name"], e["timing"]["delay"], e["timing"]["spread"])
                      for a in bd.Database(db) for e in a.exchanges() if e.get("timing"))

    data, fname = excel.export_model(DB)
    r = excel.import_model(data, "zz Klima Import")
    try:
        assert len(timings(DB)) == 6 and timings(r["database"]) == timings(DB)
    finally:
        models.delete_database(r["database"])


def test_gas_matching_for_bafu_and_ef_names():
    def flow_(name, cas=None, kind="emission", cats=("emissions to air",)):
        return climate_time._Flow(1, {"name": name, "CAS number": cas, "type": kind, "categories": cats})

    o = climate_time._override
    assert o(flow_("Ethane, pentafluoro-, HFC-125"), None, None) == {"species": "354-33-6"}  # not "ethane"
    assert o(flow_("PFC-116"), None, None) == {"species": "76-16-4"}
    assert o(flow_("Nitrogen fluoride"), None, None) == {"species": "7783-54-2"}
    assert o(flow_("Carbon dioxide, land transformation"), None, None) == {"species": "CO2"}
    assert o(flow_("Methane, biogenic", "74-82-8"), "CH4", None) == {"origin": "non-fossil"}
    assert o(flow_("Methane (fossil)", "74-82-8"), "CH4", None) == {"origin": "fossil"}
    assert o(flow_("Methane (land Use Change)", "74-82-8"), "CH4", None) == {"origin": "fossil"}
    # EF 3.1: CO2 taken from the air is a resource "from air", factor -1
    assert o(flow_("Carbon Dioxide (land Use Change)", "124-38-9", "natural resource",
                   ("Resources", "Resources from air")), "CO2", None) == {"species": "CO2 uptake"}
    assert o(flow_("Propane, perfluorocyclo-"), None, None) == {}  # not in AR6's table: stays uncovered


def test_api(m):
    with TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1", "X-Lang": "en"}) as c:
        r = c.post("/api/climate-time", json={"id": str(m["g"]), "amount": 2.0, "method": list(METHOD), "horizon": 50,
                                              "fixed": True, "start_year": Y0})
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["method_unit"] and len(d["forcing_total"]) == 50 and d["end_year"] == Y0 + 50
        one = climate_time.calculate(models.system(), {m["g"]: 1.0}, METHOD, 50, True, Y0)
        assert d["dynamic"] == pytest.approx(2 * one["dynamic"], rel=1e-9)
        bad = c.post("/api/climate-time", json={"id": str(m["g"]), "method": list(s.UBP_TOTAL_METHOD)})
        assert bad.status_code == 400 and "climate method" in bad.json()["detail"]
        assert c.post("/api/models/exchange/timing", json={"exchange": m["ex"]["g_co"], "delay": 7, "spread": 2}).status_code == 200
        row = next(e for e in models.process_detail(m["g"], METHOD)["technosphere"] if e["exchange"] == m["ex"]["g_co"])
        assert row["timing"] == {"delay": 7, "spread": 2}
        assert c.post("/api/models/exchange/timing", json={"exchange": m["ex"]["g_co"], "delay": -2}).status_code == 400
        models.undo()
