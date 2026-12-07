"""A model made elsewhere (the Activity Browser), which LCA Wrench only reads, copied as an own model: processes,
exchanges, parameters and results, also with several products per process (Activity Browser 3).

Waste treatments as ecoinvent 3 stores them: the waste is their product, produced in a negative amount (they take it
in). An input of one counts with its sign: negative is waste that arises, positive a credit (the treatment avoided),
in LCA Wrench as in bw2calc. BAFU's disposal services (ecoinvent 2) produce +1 and are entered positive. The data
sheet and the search mark the treatments.
"""

import bw2calc as bc
import bw2data as bd
import pytest
from bw2data.parameters import ActivityParameter, Group, GroupDependency, ParameterizedExchange

from conftest import TEST_PROJECT
from lca_wrench import engine, functional, models, params
from lca_wrench import service as s
from test_multifunctional import BG, CO2, GWP, _bw2calc, _drop, ab3, farm  # noqa: F401 (the fixtures)

AB = "Test AB model"
AB_GROUP = "frame (Activity Browser)"


def _copies(name):
    return [d for d in bd.databases if d.startswith(name + " (")]


@pytest.fixture()
def ab_model(farm):  # noqa: F811 (the fixture)
    """A model as the Activity Browser leaves it: linked to the background, not made in LCA Wrench (read-only here),
    with a database parameter, a process parameter in a group of the Activity Browser's naming and an exchange
    formula."""
    _drop(AB)
    bd.Database(AB).write({
        (AB, "frame"): {"name": "frame", "reference product": "frame", "unit": "kilogram", "location": "CH", "type": "process",
                        "exchanges": [{"input": (AB, "frame"), "amount": 1, "type": "production"},
                                      {"input": (BG, "elec"), "amount": 2, "type": "technosphere", "formula": "kwh_per_kg * share"},
                                      {"input": CO2, "amount": 0.1, "type": "biosphere"}]},
        (AB, "bike"): {"name": "bike", "reference product": "bike", "unit": "unit", "location": "CH", "type": "process",
                       "exchanges": [{"input": (AB, "bike"), "amount": 1, "type": "production"},
                                     {"input": (AB, "frame"), "amount": 3, "type": "technosphere"}]},
    })
    bd.parameters.new_database_parameters([{"name": "kwh_per_kg", "amount": 2}], AB)
    bd.parameters.new_activity_parameters([{"name": "share", "amount": 1, "database": AB, "code": "frame"}], AB_GROUP)
    bd.parameters.add_exchanges_to_group(AB_GROUP, bd.get_node(database=AB, code="frame"))
    engine.bump_foreground(TEST_PROJECT)
    yield
    bd.projects.set_current(TEST_PROJECT)
    for c in _copies(AB):
        models.delete_database(c)
    _drop(AB)
    ActivityParameter.delete().where(ActivityParameter.group == AB_GROUP).execute()
    ParameterizedExchange.delete().where(ParameterizedExchange.group == AB_GROUP).execute()
    GroupDependency.delete().where(GroupDependency.group << [AB_GROUP, AB]).execute()
    Group.delete().where(Group.name << [AB_GROUP, AB]).execute()
    from bw2data.parameters import DatabaseParameter
    DatabaseParameter.delete().where(DatabaseParameter.database == AB).execute()
    engine.bump_foreground(TEST_PROJECT)


def _score(db, code, S=None):
    return (S or models.system()).score({bd.get_node(database=db, code=code).id: 1}, GWP)


def test_copy_of_a_model_made_elsewhere(ab_model):
    assert models.roles()[AB] == "model" and AB not in models.writable_databases()
    with pytest.raises(models.ReadOnlyError):
        models.create_process(AB, "wheel")
    S = models.system()
    want = {c: _score(AB, c, S) for c in ("frame", "bike")}
    assert want["frame"] == pytest.approx(2 * 0.5 + 0.1) and want["bike"] == pytest.approx(3 * want["frame"])
    new = models.copy_database(AB)
    assert new.startswith(AB + " (") and new in models.writable_databases()
    S = models.system()
    for c, v in want.items():
        assert _score(new, c, S) == pytest.approx(v, rel=1e-12)
    # the bike's frame is the copy's, the electricity still the background's; the original is as it was
    assert [e.input.key for e in bd.get_node(database=new, code="bike").technosphere()] == [(new, "frame")]
    assert len(bd.Database(AB)) == 2 and AB not in models.writable_databases()
    # parameters grouped as LCA Wrench groups them, and they work in the copy: twice the electricity per kg
    st = params.state()
    g = params.group_of(new, "frame")
    assert st["database"][new]["kwh_per_kg"]["amount"] == 2 and st["groups"][g]["params"]["share"]["amount"] == 1
    assert [e["formula"] for e in st["exchanges"].values() if e["group"] == g] == ["kwh_per_kg * share"]
    params.set_parameter("database", "kwh_per_kg", "4", database=new)
    assert _score(new, "frame") == pytest.approx(4 * 0.5 + 0.1) and _score(AB, "frame") == pytest.approx(want["frame"])
    # a second copy gets a name of its own; undo takes back the last steps, the copies with them
    second = models.copy_database(AB)
    assert second != new and second.startswith(AB + " (")
    for _ in range(3):  # the second copy, the parameter, the first copy
        models.undo()
    assert not _copies(AB) and AB in bd.databases


def test_copy_refuses_background(ab_model):
    with pytest.raises(ValueError):
        models.copy_database(BG)
    assert not _copies(BG)


def test_copy_with_several_products(ab3):  # noqa: F811 (the fixture)
    """The farm as the Activity Browser 3 stores it: products name the copy's process, results as before."""
    from test_multifunctional import AB3

    new = models.copy_database(AB3)
    try:
        assert functional.is_functional(new)
        assert tuple(bd.get_node(database=new, code="milk")["processor"]) == (new, "farm")
        S = models.system()
        for code, want in (("milk", 0.45), ("meat", 5.4), ("cheese", 4.7)):
            assert _score(new, code, S) == pytest.approx(want, rel=1e-9)
            assert _bw2calc(bd.get_node(database=new, code=code).id) == pytest.approx(want, rel=1e-6)
    finally:
        models.delete_database(new)


# ---------- waste ----------

WASTE = "Test waste background"


@pytest.fixture()
def treatments(farm):  # noqa: F811 (the fixture)
    """Incineration as ecoinvent 3 stores it (produced -1 kg of waste) and as BAFU / ecoinvent 2 does (a disposal
    service, produced +1 kg); each emits 1 kg CO2 per kg treated. A model process with steel-like 2 kg CO2 of its own."""
    _drop(WASTE)
    bd.Database(WASTE).write({
        (WASTE, "inc3"): {"name": "treatment of waste X, incineration", "reference product": "waste X", "unit": "kilogram",
                          "location": "CH", "type": "process",
                          "exchanges": [{"input": (WASTE, "inc3"), "amount": -1, "type": "production"},
                                        {"input": CO2, "amount": 1, "type": "biosphere"}]},
        (WASTE, "inc2"): {"name": "disposal, waste X, to incineration", "reference product": "disposal, waste X",
                          "unit": "kilogram", "location": "CH", "type": "process",
                          "exchanges": [{"input": (WASTE, "inc2"), "amount": 1, "type": "production"},
                                        {"input": CO2, "amount": 1, "type": "biosphere"}]},
    })
    engine.bump_background(TEST_PROJECT)
    engine.bump_foreground(TEST_PROJECT)
    models.create_database("Test waste model")
    pid = models.create_process("Test waste model", "product P")
    models.add_exchange(pid, bd.get_node(database=BG, code="elec").id, 4)  # 2 kg CO2
    yield {"p": pid, "inc3": bd.get_node(database=WASTE, code="inc3").id, "inc2": bd.get_node(database=WASTE, code="inc2").id}
    bd.projects.set_current(TEST_PROJECT)
    models.delete_database("Test waste model")
    _drop(WASTE)
    engine.bump_background(TEST_PROJECT)
    engine.bump_foreground(TEST_PROJECT)


@pytest.mark.parametrize("treat,amount,want", [("inc3", -0.5, 2.5), ("inc3", 0.5, 1.5), ("inc2", 0.5, 2.5), ("inc2", -0.5, 1.5)])
def test_waste_counts_with_its_sign(treatments, treat, amount, want):
    exc = models.add_exchange(treatments["p"], treatments[treat], amount)
    try:
        assert s.unit_score(treatments["p"], GWP) == pytest.approx(want, rel=1e-9)
        bd.databases.clean()
        lca = bc.LCA({bd.get_node(id=treatments["p"]): 1}, GWP)
        lca.lci()
        lca.lcia()
        assert lca.score == pytest.approx(want, rel=1e-6)  # as Brightway counts it
        rows = {r["name"]: r for r in s.activity(treatments["p"], GWP)["technosphere"]}
        assert rows[bd.get_node(id=treatments[treat])["name"]].get("waste", False) is (treat == "inc3")
    finally:
        models.delete_exchange(int(exc))


def test_search_marks_waste_treatments(treatments):
    hits = {h["name"]: h for h in s.search("incineration waste X", database=WASTE)}
    assert hits["treatment of waste X, incineration"].get("waste") is True
    assert "waste" not in hits["disposal, waste X, to incineration"]
