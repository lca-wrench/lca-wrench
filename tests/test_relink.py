"""A model moved to another background database (lca_wrench/relink.py), in the test project.

Two small background databases with their own flow lists: "src" (what the model is built on) and "tgt" (where it
moves). The model takes an input of every kind: the same code, the same name, product, location and unit, the user's
choice with another unit, a mapping file, a suggestion nobody confirmed, one without any counterpart, a waste
treatment stored with +1 here and -1 there, and a part made in a second model; it emits CO2 and methane (counterparts
in the other flow list, methane in grams there) and N2O (none there).

Checked: what moves and what stays (preview and copy), the unit factor and the sign, the emissions in the other flow
list, the copies linked to each other, the original unchanged; the copy's score against bw2calc and against "Other
database" (B for what moved, the difference only from what stayed); undo; the refusals (parameters, several products,
a database of another project, nothing to move); the API in both languages.
"""

import json

import bw2calc as bc
import bw2data as bd
import pytest
from fastapi.testclient import TestClient

from conftest import TEST_PROJECT
from lca_wrench import crosswalk as cw
from lca_wrench import engine, models, registry, relink
from lca_wrench import service as s
from lca_wrench.api import app

BIO_A, BIO_B = "Test Move bio A", "Test Move bio B"
SRC, TGT = "Test Move src", "Test Move tgt"
MODEL, PART = "Test Move Modell", "Test Move Teil"
GWP = ("Test Move", "GWP")
COPY, PART_COPY = f"{MODEL} [{TGT}]", f"{PART} [{TGT}]"

# (code, name, product, location, unit, kg CO2 per unit, production amount)
SRC_DATA = [
    ("elec", "market for electricity, low voltage", "electricity, low voltage", "CH", "kilowatt hour", 0.1, 1),
    ("steel", "steel production", "steel", "GLO", "kilogram", 2.0, 1),
    ("heat", "heat production, natural gas", "heat", "CH", "megajoule", 0.07, 1),
    ("cement", "cement production", "cement", "CH", "kilogram", 0.8, 1),
    ("lorry", "transport, freight, lorry", "transport, freight, lorry", "RER", "ton kilometer", 0.2, 1),
    ("rare", "unobtainium extraction", "unobtainium", "GLO", "kilogram", 5.0, 1),
    ("waste", "treatment of municipal solid waste", "municipal solid waste", "CH", "kilogram", 0.5, 1),
]
TGT_DATA = [
    ("elec", "market for electricity, low voltage", "electricity, low voltage", "CH", "kilowatt hour", 0.08, 1),
    ("steel-312", "steel production", "steel", "GLO", "kilogram", 1.8, 1),
    ("heat-kwh", "heat, district or industrial", "heat, district", "CH", "kilowatt hour", 0.2, 1),
    ("cement-312", "cement, Portland", "cement, Portland", "CH", "kilogram", 0.7, 1),
    ("lorry-312", "transport, freight, lorry 16-32 metric ton", "transport, freight, lorry 16-32 metric ton", "RER",
     "ton kilometer", 0.15, 1),
    # ecoinvent 3: the waste is the product, produced in a negative amount; 0.4 kg CO2 per kg treated
    ("waste-312", "treatment of municipal solid waste", "municipal solid waste", "CH", "kilogram", 0.4, -1),
]
# what the device takes: (code, amount); the part takes 5 kWh of electricity
DEVICE = [("elec", 10.0), ("steel", 1.0), ("heat", 36.0), ("cement", 4.0), ("lorry", 2.0), ("rare", 0.5), ("waste", 0.3)]


def _db(name, rows, bio, co2):
    data = {}
    for code, nm, product, loc, unit, kg, prod in rows:
        data[(name, code)] = {"name": nm, "reference product": product, "location": loc, "unit": unit, "type": "process",
                              "exchanges": [{"input": (name, code), "amount": prod, "type": "production"},
                                            {"input": (bio, co2), "amount": kg * abs(prod), "type": "biosphere"}]}
    d = bd.Database(name)
    d.register()
    d.write(data)


def _drop(*names):
    for n in names:
        if n in bd.databases:
            del bd.databases[n]


def _bw2calc(node, method=GWP) -> float:
    lca = bc.LCA({node: 1}, method)
    lca.lci()
    lca.lcia()
    return lca.score


def _clear_matches():
    reg = registry.load()
    reg.get("matches", {}).pop(cw._pair(SRC, TGT), None)
    registry.save(reg)


@pytest.fixture(scope="module")
def world():
    bd.projects.set_current(TEST_PROJECT)
    s.set_project(TEST_PROJECT)
    _drop(COPY, PART_COPY, MODEL, PART, SRC, TGT, BIO_A, BIO_B)
    a = bd.Database(BIO_A)
    a.register()
    a.write({(BIO_A, "co2"): {"name": "Carbon dioxide, fossil", "categories": ("air",), "unit": "kilogram", "type": "emission"},
             (BIO_A, "ch4"): {"name": "Methane, fossil", "categories": ("air",), "unit": "kilogram", "type": "emission"},
             (BIO_A, "n2o"): {"name": "Dinitrogen monoxide", "categories": ("air",), "unit": "kilogram", "type": "emission"}})
    b = bd.Database(BIO_B)
    b.register()
    b.write({(BIO_B, "B-co2"): {"name": "Carbon Dioxide (fossil)", "categories": ("Emissions", "Emissions to air"),
                                "unit": "kilogram", "type": "emission"},
             (BIO_B, "B-ch4"): {"name": "Methane, fossil", "categories": ("air", "urban air close to ground"),
                                "unit": "gram", "type": "emission"}})
    m = bd.Method(GWP)
    m.register(unit="kg CO2-Eq")
    m.write([((BIO_A, "co2"), 1.0), ((BIO_A, "ch4"), 28.0), ((BIO_A, "n2o"), 265.0),
             ((BIO_B, "B-co2"), 1.0), ((BIO_B, "B-ch4"), 0.028)])
    _db(SRC, SRC_DATA, BIO_A, "co2")
    _db(TGT, TGT_DATA, BIO_B, "B-co2")
    engine.bump_background(TEST_PROJECT)
    _clear_matches()
    models.create_database(PART)
    part = int(models.create_process(PART, "Teil", "unit", "CH"))
    models.add_exchange(part, bd.get_node(database=SRC, code="elec").id, 5.0)
    models.create_database(MODEL)
    dev = int(models.create_process(MODEL, "Gerät", "unit", "CH"))
    for code, amount in DEVICE:
        models.add_exchange(dev, bd.get_node(database=SRC, code=code).id, amount)
    models.add_exchange(dev, part, 1.0)
    for code, amount in (("co2", 0.5), ("ch4", 0.01), ("n2o", 0.001)):
        models.add_exchange(dev, bd.get_node(database=BIO_A, code=code).id, amount)
    # reviewed in "Other database": heat by the user (MJ -> kWh), cement from a mapping file
    cw.choose(SRC, "heat", TGT, "heat-kwh")
    pkg = {"replace": [{"source": {"code": "cement"}, "target": {"database": TGT, "code": "cement-312"}}]}
    assert cw.import_mapping(SRC, TGT, json.dumps(pkg).encode()) == 1
    yield {"device": dev, "part": part}
    bd.projects.set_current(TEST_PROJECT)
    _clear_matches()
    for name in (COPY, PART_COPY):
        if name in bd.databases:
            models.delete_databases([n for n in (COPY, PART_COPY) if n in bd.databases])
            break
    for name in (MODEL, PART):
        if name in bd.databases:
            models.delete_database(name)
    _drop(SRC, TGT, BIO_A, BIO_B)
    if GWP in bd.methods:
        bd.Method(GWP).deregister()
    engine.bump_background(TEST_PROJECT)


def _rows(p):
    return {r["code"]: r for r in p["inputs"]}


def test_preview(world):
    p = relink.plan(MODEL, TGT)
    assert p["databases"] == [MODEL, PART] and p["names"] == {MODEL: COPY, PART: PART_COPY} and p["uses"] == []
    rows = _rows(p)
    assert {c: r["status"] for c, r in rows.items()} == {
        "elec": "move", "steel": "move", "heat": "move", "cement": "move", "waste": "move", "lorry": "stay", "rare": "stay"}
    assert rows["elec"]["origin"] == "code" and rows["steel"]["origin"] == "exact"
    assert rows["heat"]["origin"] == "user" and rows["cement"]["origin"] == "file"
    assert rows["heat"]["factor"] == pytest.approx(1 / 3.6) and rows["waste"]["factor"] == -1.0
    assert rows["lorry"]["reason"] == "suggestion" and rows["lorry"]["match"]["code"] == "lorry-312"
    assert rows["rare"]["reason"] == "nothing" and rows["rare"]["match"] is None
    assert rows["elec"]["exchanges"] == 2  # the device's and the part's
    assert p["inputs"][0]["status"] == "stay"  # what stays first
    assert p["counts"] == {"inputs": 7, "move": 5, "there": 0, "stay": 2, "converted": 2, "flows": 3, "flows_move": 2,
                           "flows_stay": 1, "flows_there": 0}
    flows = {f["name"]: f for f in p["flows"]}
    assert flows["Carbon dioxide, fossil"]["to"]["name"] == "Carbon Dioxide (fossil)"
    assert flows["Methane, fossil"]["factor"] == pytest.approx(1000.0)  # kg here, g there
    assert flows["Dinitrogen monoxide"]["status"] == "stay"
    # without the models it uses: the part stays linked to the original
    alone = relink.plan(MODEL, TGT, together=False)
    assert alone["databases"] == [MODEL] and alone["uses"] == [PART]
    assert _rows(alone)["elec"]["exchanges"] == 1
    assert MODEL in bd.databases and COPY not in bd.databases  # nothing changed


def test_other_database_counts_the_sign_and_the_flow_units(world):
    """The comparison "Other database" itself: the waste treatment with its sign, methane in grams there."""
    res = cw.compare(world["device"], 1.0, GWP, TEST_PROJECT, TGT)
    rows = {r["code"]: r for r in res["rows"]}
    assert rows["waste"]["match"]["factor"] == -1.0 and rows["waste"]["score_b"] == pytest.approx(0.3 * 0.4, rel=1e-6)
    assert res["direct"]["score_b"] == pytest.approx(0.5 + 0.01 * 1000 * 0.028, rel=1e-6)
    assert [f["name"] for f in res["direct"]["unmatched"]] == ["Dinitrogen monoxide"]


def test_move_check_and_undo(world):
    before = len(models.journal())
    orig = {(e.input["database"], e.input["code"]): e["amount"] for e in bd.get_node(id=world["device"]).exchanges()}
    res = cw.compare(world["device"], 2.0, GWP, TEST_PROJECT, TGT)
    r = relink.move(MODEL, TGT, node_id=world["device"], amount=2.0, method=GWP)
    assert r["database"] == COPY and r["made"] == [COPY, PART_COPY] and r["background"] is None
    assert len(models.journal()) == before + 1 and COPY in models.writable_databases()
    dev = next(a for a in bd.Database(COPY) if a["name"] == "Gerät")
    got = {(e.input["database"], e.input["code"]): e["amount"] for e in dev.exchanges() if e["type"] != "production"}
    assert got == pytest.approx({
        (TGT, "elec"): 10.0, (TGT, "steel-312"): 1.0, (TGT, "heat-kwh"): 10.0, (TGT, "cement-312"): 4.0,
        (TGT, "waste-312"): -0.3, (SRC, "lorry"): 2.0, (SRC, "rare"): 0.5, (PART_COPY, bd.get_node(id=world["part"])["code"]): 1.0,
        (BIO_B, "B-co2"): 0.5, (BIO_B, "B-ch4"): 10.0, (BIO_A, "n2o"): 0.001})
    part = next(iter(bd.Database(PART_COPY)))
    assert [(e.input["database"], e.input["code"]) for e in part.technosphere()] == [(TGT, "elec")]
    # the original as it was
    assert {(e.input["database"], e.input["code"]): e["amount"] for e in bd.get_node(id=world["device"]).exchanges()} == orig
    # the copy's score: bw2calc, and "Other database" for what moved; the rest is what stayed
    moved = 15 * 0.08 + 1.8 + 10 * 0.2 + 4 * 0.7 + 0.3 * 0.4 + 0.5 + 10 * 0.028
    stayed = 2 * 0.2 + 0.5 * 5.0 + 0.001 * 265
    c = r["check"]
    assert c["ok"] and c["partial"] == [] and c["method"] == list(GWP)
    assert c["score"] == pytest.approx(2 * _bw2calc(dev.id), rel=1e-6) == pytest.approx(2 * (moved + stayed), rel=1e-6)
    assert c["moved"] == pytest.approx(2 * moved, rel=1e-6) and c["b_moved"] == pytest.approx(c["moved"], rel=1e-9)
    assert c["stayed"] == pytest.approx(2 * stayed, rel=1e-6)
    assert c["b"] == pytest.approx(res["b"]["score"], rel=1e-9) and c["a"] == pytest.approx(res["a"]["score"], rel=1e-9)
    assert c["b_stayed"] == pytest.approx(2 * 2 * 0.15, rel=1e-6)  # the lorry's suggestion counts there, not here
    assert c["score"] - c["b"] == pytest.approx(c["stayed"] - c["b_stayed"], rel=1e-6)
    stays = {x["code"]: x for x in r["stays"]}
    assert set(stays) == {"lorry", "rare"} and stays["rare"]["score"] == pytest.approx(2 * 0.5 * 5.0, rel=1e-6)
    assert [f["name"] for f in r["flows"]] == ["Dinitrogen monoxide"]
    assert r["flows"][0]["score"] == pytest.approx(2 * 0.001 * 265, rel=1e-6)
    # a second move from the same original gets a name of its own
    assert relink.plan(MODEL, TGT)["names"][MODEL] == f"{COPY} (2)"
    # one undo step removes both copies
    models.undo()
    assert COPY not in bd.databases and PART_COPY not in bd.databases and len(models.journal()) == before
    assert MODEL in bd.databases and COPY not in models.model_databases()


def test_confirmed_suggestion_moves_and_background_note(world):
    """A suggestion the user confirmed moves; with a background chosen that leaves the target out, the result says so."""
    from lca_wrench import backgrounds

    lorry = next(r for r in relink.plan(MODEL, TGT)["inputs"] if r["code"] == "lorry")
    assert cw.confirm_all(SRC, TGT, [{"source": "lorry", "target": lorry["match"]["code"]}]) == 1
    try:
        backgrounds.set_choice("single", [SRC], models.roles())
        r = relink.move(MODEL, TGT, together=False, node_id=world["device"], method=GWP)
        assert r["made"] == [COPY] and r["background"] == [SRC]
        dev = next(iter(bd.Database(COPY)))
        inputs = {(e.input["database"], e.input["code"]) for e in dev.technosphere()}
        assert (TGT, "lorry-312") in inputs and (PART, bd.get_node(id=world["part"])["code"]) in inputs
        # checked as linked, not on the chosen background; the part was not moved: its electricity stays here, and
        # "Other database" (which moves it) is no measure for the copy
        c = r["check"]
        assert c["score"] == pytest.approx(_bw2calc(dev.id), rel=1e-6) and c["partial"] == [PART] and c["ok"] is None
        assert c["moved"] == pytest.approx(10 * 0.08 + 1.8 + 2.0 + 2.8 + 0.12 + 2 * 0.15 + 0.78, rel=1e-6)
        models.undo()
        assert COPY not in bd.databases
    finally:
        backgrounds.set_choice("auto", [], models.roles())
        cw.choose(SRC, "lorry", TGT, None, reset=True)


def test_refusals(world):
    from bw2data.parameters import DatabaseParameter

    with pytest.raises(ValueError, match="im Projekt «anderes»"):
        relink.plan(MODEL, TGT, project="anderes")
    with pytest.raises(ValueError, match="gibt es in diesem Projekt nicht"):
        relink.plan(MODEL, "gibt-es-nicht")
    with pytest.raises(ValueError, match="gibt es in diesem Projekt nicht"):
        relink.plan(MODEL, PART)  # a model, not background data
    with pytest.raises(ValueError, match="kein Modell"):
        relink.plan(SRC, TGT)
    with pytest.raises(ValueError, match="nichts zu verschieben"):
        relink.move(MODEL, SRC)  # everything is there already
    several = "Test Move mehrere Produkte"
    models.create_database(several, several_products=True)
    try:
        with pytest.raises(ValueError, match="mehreren Produkten"):
            relink.plan(several, TGT)
    finally:
        models.delete_database(several)
    bd.parameters.new_database_parameters([{"name": "n", "amount": 2.0}], PART)
    try:
        with pytest.raises(ValueError, match="hat Parameter"):
            relink.plan(MODEL, TGT)  # the part, moved with it, has parameters
        assert relink.plan(MODEL, TGT, together=False)["databases"] == [MODEL]
    finally:
        DatabaseParameter.delete().where(DatabaseParameter.database == PART).execute()
    assert COPY not in bd.databases


def test_api(world):
    c = TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"})
    body = {"model": MODEL, "target": TGT, "project": TEST_PROJECT}
    p = c.post("/api/crosswalk/move/plan", json=body)
    assert p.status_code == 200, p.text
    assert p.json()["counts"]["move"] == 5 and "_swaps" not in p.json()
    r = c.post("/api/crosswalk/move/plan", json={**body, "project": "anderes"}, headers={"X-Lang": "en"})
    assert r.status_code == 400 and "is in the project “anderes”" in r.json()["detail"]
    r = c.post("/api/crosswalk/move", json={**body, "target": SRC}, headers={"X-Lang": "en"})
    assert r.status_code == 400 and r.json()["detail"].startswith("There is nothing to move")
    r = c.post("/api/crosswalk/move", json={**body, "id": str(world["device"]), "amount": 1.0, "method": list(GWP)})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["database"] == COPY and out["check"]["ok"] and any(d["name"] == COPY for d in out["state"]["databases"])
    u = c.post("/api/models/undo", json={})
    assert u.status_code == 200 and COPY not in bd.databases
    assert bd.projects.current == TEST_PROJECT
