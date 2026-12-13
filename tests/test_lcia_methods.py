"""ecoinvent's LCIA methods as bw2io ships them, written onto the open project's flow lists (lcia_methods.py).

The test project (a copy of BAFU 2025) has a list with ecoinvent's names but codes of its own (BAFU-2025-biosphere)
and the template's own Ecological Scarcity 2021. The tests add a small list coded with ecoinvent's UUIDs and a small EF
3.1 list, whose codes come from the flow mapping (and, for the flows the mapping has no pair for, codes of their own),
and a process emitting onto the EF list. The expected factors are read from bw2io's file, so they do not depend on its
numbers.
"""

import uuid

import bw2calc as bc
import bw2data as bd
import pytest
from fastapi.testclient import TestClient

from conftest import TEST_PROJECT
from lca_wrench import lcia_methods as L
from lca_wrench import flowmap, service, singlescore
from lca_wrench.api import app

EI, EF, PROC, RESID = "zz-lcia-ecoinvent", "zz-lcia-ef", "zz-lcia-products", "zz-lcia-residual"
URBAN = ("air", "urban air close to ground")
EF_URBAN = ("Emissions", "Emissions to air", "Emissions to urban air close to ground")
EF_STRAT = ("Emissions", "Emissions to air", "Emissions to lower stratosphere and upper troposphere")
EF_COAL = ("Resources", "Resources from ground", "Non-renewable energy resources from ground")
GWP = ("IPCC 2021", "climate change", "global warming potential (GWP100)")
FAMILIES = ["IPCC 2021", "EF v3.1", "ReCiPe 2016 v1.03, midpoint (H)", "ReCiPe 2016 v1.03, endpoint (H)"]


def _row(method: tuple, name: str, cats: tuple) -> tuple[str, float]:
    """(ecoinvent UUID, factor) of a flow in a method of the file."""
    m = next(m for m in L._data() if m["name"] == method)
    return next((u, f) for u, n, c, f in m["rows"] if n == name and c == cats)


def _method(family: str, start: str) -> tuple:
    return next(m["name"] for m in L._data() if m["name"][0] == family and m["name"][1].startswith(start))


def _ef(u: str) -> tuple[str, float]:
    """The EF flow the mapping gives an ecoinvent flow, and the scale."""
    (t, scale), = L._to_ef()[u]
    return t, scale


def _drop():
    L.remove(FAMILIES)
    for n in (PROC, EF, EI, RESID):
        if n in bd.databases:
            service._strip_methods(n)
            del bd.databases[n]


@pytest.fixture
def lists():
    """The two small lists and a process on the EF list: 1 kg fossil CO2 near ground, 2 MJ hard coal, 1e-6 kg halon
    1301 into the stratosphere (no pair in the mapping), 1e-3 kg PM10 near ground (EF's name of ecoinvent's coarse
    fraction) and 1 m3 water to air. The EF list also has a final repository for radioactive waste (no pair either)."""
    bd.projects.set_current(TEST_PROJECT)
    _drop()
    co2, _ = _row(GWP, "Carbon dioxide, fossil", URBAN)
    coal, _ = _row(L.NCV_METHOD, "Coal, hard, unspecified", ("natural resource", "in ground"))
    halon, _ = _row(_method("EF v3.1", "ozone depletion"), "Methane, bromotrifluoro-, Halon 1301", URBAN)
    water, _ = _row(_method("EF v3.1", "water use"), "Water", ("air",))
    codes = {"co2": _ef(co2)[0], "coal": _ef(coal)[0], "halon": _ef(halon)[0], "water": _ef(water)[0],
             "strat": str(uuid.uuid5(uuid.NAMESPACE_URL, "lca-wrench-test-lcia-strat")),
             "pm10": str(uuid.uuid5(uuid.NAMESPACE_URL, "lca-wrench-test-lcia-pm10")),
             "repo": str(uuid.uuid5(uuid.NAMESPACE_URL, "lca-wrench-test-lcia-repository"))}
    for n in (EI, EF, PROC, RESID):
        bd.Database(n).register()
    # ecoinvent's names, codes of its own, and no method with a factor on it (as BAFU 2026's residual flows)
    bd.Database(RESID).write({(RESID, "co2"): {"name": "Carbon dioxide, fossil", "categories": ("emissions to air",
                                               "high. pop."), "unit": "kilogram", "type": "emission"}})
    bd.Database(EI).write({(EI, co2): {"name": "Carbon dioxide, fossil", "categories": URBAN, "unit": "kilogram",
                                       "type": "emission"}})
    flow = lambda name, cats, unit="kilogram": {"name": name, "categories": cats, "unit": unit, "type": "emission"}
    bd.Database(EF).write({
        (EF, codes["co2"]): flow("Carbon dioxide (fossil)", EF_URBAN),
        (EF, codes["coal"]): {**flow("hard coal", EF_COAL, "megajoule"), "type": "natural resource"},
        (EF, codes["halon"]): flow("Bromotrifluoromethane", EF_URBAN),
        (EF, codes["strat"]): flow("Bromotrifluoromethane", EF_STRAT),
        (EF, codes["pm10"]): flow("Particles (PM10)", EF_URBAN),
        (EF, codes["water"]): flow("Water", ("Emissions", "Emissions to air", "Emissions to air, unspecified"),
                                   "cubic meter"),
        (EF, codes["repo"]): {**flow("Volume Occupied, Final Repository For Radioactive Waste", ("land use",),
                                     "cubic meter"), "type": "natural resource"}})
    amounts = {"co2": 1.0, "coal": 2.0, "strat": 1e-6, "pm10": 1e-3, "water": 1.0}
    bd.Database(PROC).write({(PROC, "thing"): {
        "name": "thing", "unit": "unit", "location": "CH", "type": "process",
        "exchanges": [{"input": (PROC, "thing"), "amount": 1.0, "type": "production"},
                      *({"input": (EF, codes[k]), "amount": a, "type": "biosphere"} for k, a in amounts.items())]}})
    yield codes
    _drop()


def _score(method: tuple) -> float:
    lca = bc.LCA({bd.get_node(database=PROC, code="thing"): 1}, method)
    lca.lci()
    lca.lcia()
    return lca.score


def test_written_onto_every_kind_of_flow_list(lists):
    """By UUID on ecoinvent's list, through the mapping on the EF list (fossil fuels per MJ through their net calorific
    value; halon into the stratosphere and PM10 through the bridge), by name and compartment on BAFU 2025's list (not
    on a list of such names no other method has factors on). The
    methods keep ecoinvent's names and note their source and coverage; water methods on the EF list are marked."""
    out = L.write(FAMILIES)
    ipcc = out["families"]["IPCC 2021"]
    assert out["refused"] == [] and ipcc["methods"] + ipcc["empty"] == 32 and GWP in bd.methods
    # by UUID on ecoinvent's list, and on BAFU 2025's "Carbon dioxide, fossil" near ground ("high. pop.")
    rows = {fid: f for fid, f, *_ in bd.Method(GWP).load()}
    assert rows[bd.get_node(database=EI, code=_row(GWP, "Carbon dioxide, fossil", URBAN)[0]).id] == 1.0
    bafu = [a for a in bd.Database("BAFU-2025-biosphere")
            if a["name"] == "Carbon dioxide, fossil" and tuple(a["categories"]) == ("emissions to air", "high. pop.")]
    assert bafu and rows[bafu[0].id] == 1.0
    assert bd.get_node(database=RESID, code="co2").id not in rows  # it would count as missing from every other method
    meta = bd.methods[GWP][L.META]
    assert meta["lists"]["ecoinvent"] and meta["lists"]["ef"] and meta["lists"]["named"] and meta["found"] <= meta["factors"]
    # the process on the EF list
    halon = _row(GWP, "Methane, bromotrifluoro-, Halon 1301", ("air", "lower stratosphere + upper troposphere"))[1]
    assert _score(GWP) == pytest.approx(1.0 + 1e-6 * halon)  # the halon warms too
    fossil = _method("ReCiPe 2016 v1.03, midpoint (H)", "energy resources")
    per_kg = _row(fossil, "Coal, hard, unspecified", ("natural resource", "in ground"))[1]
    ncv = _row(L.NCV_METHOD, "Coal, hard, unspecified", ("natural resource", "in ground"))[1]
    assert _score(fossil) == pytest.approx(2.0 * per_kg / ncv)
    assert _score(L.NCV_METHOD) == pytest.approx(2.0)  # EF's own fossil fuels: 1 per MJ, as EF 3.1 counts them
    odp = _method("EF v3.1", "ozone depletion")
    strat = _row(odp, "Methane, bromotrifluoro-, Halon 1301", ("air", "lower stratosphere + upper troposphere"))[1]
    assert _score(odp) == pytest.approx(1e-6 * strat)
    pm = _method("EF v3.1", "particulate matter")
    assert _score(pm) == pytest.approx(1e-3 * _row(pm, "Particulate Matter, > 2.5 um and < 10um", URBAN)[1])
    water = _method("EF v3.1", "water use")
    assert _score(water) == pytest.approx(_row(water, "Water", ("air",))[1])
    assert bd.methods[water]["lca_wrench_caution"]["level"] == "caution"
    assert "lca_wrench_caution" not in bd.methods[GWP]


def test_bafu_2025_names_and_units():
    """BAFU 2025's names reach ecoinvent's without a region or a unit at the end ("Water, RER", "Gas, natural/m3") and
    where they are short ("Coal, hard"). The units must go together: water emitted in kg takes a thousandth of the
    factor per m3, an activity in Bq a thousandth of the factor per kBq, natural gas in Nm3 the factor per Sm3; wood in
    kg gets none of the factor per m3 and is listed."""
    bd.projects.set_current(TEST_PROJECT)
    assert flowmap.ei3_keys("Gas, natural/m3", {"categories": ("resources", "in ground"), "unit": "normal cubic meter"})[::2] \
        == (("gas, natural/m3", "gas, natural"), "Nm3")
    assert "water, unspecified natural origin" in flowmap.ei3_keys(
        "Water, unspecified natural origin, GLO", {"categories": ("resources", "in water")})[0]
    others = [mt for mt in bd.methods if not isinstance(bd.methods[mt].get(L.META), dict)]
    named_dbs = frozenset().union(*(flowmap.method_dbs(mt) for mt in others))
    assert "BAFU-2025-biosphere" in named_dbs
    water = _method("EF v3.1", "water use")
    ced = ("Cumulative Energy Demand (CED)", "energy resources: non-renewable, fossil", "energy content (HHV)")
    rad = ("Ecological Scarcity 2021", "emissions to water", "radioactive substances into water")
    wood = next(m["name"] for m in L._data() if m["name"][0] == "EDIP 2003"
                and any(n == "Wood, unspecified, standing" for _u, n, _c, _f in m["rows"]))
    methods = {mt: next(m for m in L._data() if m["name"] == mt) for mt in (water, ced, GWP, rad, wood)}
    flows = L._flows({u for m in methods.values() for u, *_ in m["rows"]}, named_dbs)
    bafu = {(a["name"], tuple(a["categories"]), a["unit"]): a.id for a in bd.Database("BAFU-2025-biosphere")}
    got = {}
    for mt, m in methods.items():
        data, info = L.rows_for(m, flows)
        got[mt] = (dict(data), info)
    cf = lambda mt, name, cats, unit: got[mt][0].get(bafu[(name, cats, unit)])
    per_m3 = _row(water, "Water", ("air",))[1]
    assert cf(water, "Water, RER", ("emissions to air",), "kilogram") == pytest.approx(per_m3 / 1000)
    assert cf(water, "Water", ("emissions to air", "high. pop."), "kilogram") == pytest.approx(_row(water, "Water", URBAN)[1] / 1000)
    assert cf(water, "Water/m3", ("emissions to air", "low. pop."), "cubic meter") == pytest.approx(
        _row(water, "Water", ("air", "non-urban air or from high stacks"))[1])
    gas = _row(ced, "Gas, natural", ("natural resource", "in ground"))[1]
    assert cf(ced, "Gas, natural/m3", ("resources", "in ground"), "normal cubic meter") == gas
    assert cf(ced, "Gas, natural/m3", ("resources", "in ground"), "cubic meter") == gas
    assert cf(ced, "Coal, hard", ("resources", "in ground"), "kilogram") == \
        _row(ced, "Coal, hard, unspecified", ("natural resource", "in ground"))[1]
    assert cf(GWP, "Carbon dioxide", ("emissions to air",), "kilogram") == 1.0  # as BAFU's own method counts it
    radium = _row(rad, "Radium-226", ("water", "surface water"))[1]
    assert cf(rad, "Radium-226", ("emissions to water", "river"), "kilo Becquerel") == radium
    assert cf(rad, "Radium-226", ("emissions to water", "river"), "Becquerel") == pytest.approx(radium / 1000)
    assert cf(wood, "Wood, unspecified, standing/kg", ("resources",), "kilogram") is None
    assert cf(wood, "Wood, unspecified, standing/m3", ("resources", "biotic"), "cubic meter") == \
        _row(wood, "Wood, unspecified, standing", ("natural resource", "biotic"))[1]
    assert got[wood][1]["units"] == ["Wood, unspecified, standing"] and not got[water][1]["units"]


def test_repository_for_radioactive_waste(lists):
    """EF 3.1 has the volume of a final repository for radioactive waste under "land use", ecoinvent as a resource:
    the EF flow gets the factor of ecoinvent's (SAME_PLACE)."""
    mt = ("EDIP 2003", "land filling", "radioactive waste")
    m = next(m for m in L._data() if m["name"] == mt)
    data = dict(L.rows_for(m, L._flows({u for u, *_ in m["rows"]}))[0])
    repo = bd.get_node(database=EF, code=lists["repo"]).id
    assert data[repo] == _row(mt, "Volume occupied, final repository for radioactive waste", ("natural resource", "in ground"))[1]


def test_single_scores_and_the_catalogue(lists):
    """ReCiPe's endpoint becomes a single score like after an ecoinvent import. A family the project has from
    elsewhere (the template's Ecological Scarcity 2021) is not offered and not written; written again, a family is
    replaced, not doubled; removed, it goes, also from a calculation setup."""
    cat = {f["family"]: f for f in L.catalog()["families"]}
    assert cat["Ecological Scarcity 2021"]["state"] == "other" and cat["Ecological Scarcity 2021"]["single"]
    assert cat["ReCiPe 2016 v1.03, endpoint (H)"]["single"] and not cat["IPCC 2021"]["single"]
    assert cat["IPCC 2021 no LT"]["no_lt"] and cat["IPCC 2021"]["state"] is None
    before = {m for m in bd.methods if m[0] == "Ecological Scarcity 2021"}
    out = L.write(["Ecological Scarcity 2021", "ReCiPe 2016 v1.03, endpoint (H)"])
    assert out["refused"] == ["Ecological Scarcity 2021"]
    assert {m for m in bd.methods if m[0] == "Ecological Scarcity 2021"} == before
    sets = [s for s in singlescore.sets() if s["kind"] == "recipe2016"]
    assert [s["family"] for s in sets] == [("ReCiPe 2016 v1.03, endpoint (H)",)] and not sets[0]["missing"]
    n = sum(1 for m in bd.methods if m[0] == "ReCiPe 2016 v1.03, endpoint (H)")
    L.write(["ReCiPe 2016 v1.03, endpoint (H)"])
    assert sum(1 for m in bd.methods if m[0] == "ReCiPe 2016 v1.03, endpoint (H)") == n
    total = next(iter(sets[0]["totals"].values()))
    bd.calculation_setups["zz-lcia"] = {"inv": [], "ia": [list(total), list(L.NCV_METHOD)]}
    try:
        gone = L.remove(["ReCiPe 2016 v1.03, endpoint (H)"])
        assert gone["removed"] == n and gone["setups"] == ["zz-lcia"]
        assert bd.calculation_setups["zz-lcia"]["ia"] == [list(L.NCV_METHOD)]
        assert not any(m[0] == "ReCiPe 2016 v1.03, endpoint (H)" for m in bd.methods)
        assert {m for m in bd.methods if m[0] == "Ecological Scarcity 2021"} == before
    finally:
        del bd.calculation_setups["zz-lcia"]


def test_ores_go_to_their_metal():
    """An ore of ecoinvent 3.9 the mapping knows under another name goes to the EF flow of its metal."""
    ore = "Copper, 0.99% in sulfide, Cu 0.36% and Mo 8.2E-3% in crude ore"
    m = _method("ReCiPe 2016 v1.03, midpoint (H)", "material resources")
    u, _f = _row(m, ore, ("natural resource", "in ground"))
    copper = {r["target"]["uuid"] for r in L._mapping() if L._metal(r["source"]["name"]) == "copper"
              and L._ctx(r["source"].get("context")) == ("natural resource", "in ground")}
    assert L._to_ef()[u] == ((next(iter(copper)), 1.0),) and len(copper) == 1


def test_api(lists):
    with TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"}) as cl:
        cat = cl.get("/api/lcia-methods").json()
        assert cat["available"] and any(f["family"] == "EPS 2020d" for f in cat["families"])
        assert cl.post("/api/lcia-methods/write", json={"families": ["No such method"]}).status_code == 400
        assert cl.post("/api/lcia-methods/write", json={"families": []}).status_code == 422
        r = cl.post("/api/lcia-methods/write", json={"families": ["IPCC 2021"]})
        assert r.status_code == 200, r.text
        assert any(m["id"] == list(GWP) for m in r.json()["state"]["methods"])
        r = cl.post("/api/lcia-methods/remove", json={"families": ["IPCC 2021"]})
        assert r.status_code == 200 and r.json()["removed"]["removed"] > 10
        assert not any(m["id"][0] == "IPCC 2021" for m in r.json()["state"]["methods"])
