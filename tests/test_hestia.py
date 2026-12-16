"""HESTIA's crops added to a project with BAFU 2026 (lca_wrench/hestia.py, "Add database → HESTIA").

A project of its own, `lca-wrench-test-hestia`, stands in for BAFU 2026 as LCA Wrench imports it: databases named
`bafu-2026` (three processes), `ef-3.1-biosphere` (four flows) and `bafu-2026-residual`, and the method
("sentier", "EF v3.1", "Climate change"). The prepared HESTIA file is made up in the same format as the real one
(gzipped JSON, {"database|code": dataset}, codes with "|" in them, links to BAFU with name, product, unit and location):
wheat grain in France with its own seed, and flour from it. The real BAFU 2026 is used in tests/test_bafu2026.py.
"""

import gzip
import hashlib
import json
import time
from pathlib import Path

import bw2calc as bc
import bw2data as bd
import pytest
from fastapi.testclient import TestClient

from conftest import TEST_PROJECT
from lca_wrench import backgrounds, crosswalk, engine, hestia, imports, models, opendata, regional, relink, repair
from lca_wrench import service as s
from lca_wrench.api import app

PROJECT = "lca-wrench-test-hestia"
DB = "hestia-2026-04-30"
BAFU, BIO, RESIDUAL = "bafu-2026", "ef-3.1-biosphere", "bafu-2026-residual"
CLIMATE = ("sentier", "EF v3.1", "Climate change")
MODEL = "Test Bäckerei"
GRAIN, FLOUR = "wheatGrain-france-2015-2024-20260430|Wheat, grain", "wheatFlour-france-2015-2024-20260430"
PROCS = {"an-rer": ("Ammonium nitrate, as N, at regional storehouse", "RER", "kilogram"),
         "diesel-rer": ("Diesel, at regional storage", "RER", "kilogram"),
         "elec-ch": ("Electricity mix", "CH", "kilowatt hour")}
AIR = ("Emissions", "Emissions to air", "Emissions to air, unspecified")
FLOWS = {"co2-fossil": ("Carbon Dioxide (fossil)", AIR, "kilogram", "emission"),
         "n2o": ("Nitrous Oxide", AIR, "kilogram", "emission"),
         "no3": ("Nitrate", ("Emissions", "Emissions to water", "Emissions to fresh water"), "kilogram", "emission"),
         "arable": ("Arable", ("Land use", "Land occupation"), "square meter-year", "natural resource")}

# climate change by hand: ammonium nitrate 8 kg CO2 + 0.01 kg N2O (273) + 2 kWh at 0.1; diesel 0.5; electricity 0.1.
# A hectare of wheat gives 7500 kg grain and takes 200 kg of it back as seed.
AN = 8.0 + 0.01 * 273 + 2.0 * 0.1
GRAIN_SCORE = (150 * AN + 80 * 0.5 + 50 * 0.1 + 2.5 * 273 + 1.0) / (7500 - 200)
FLOUR_SCORE = 1.3 * GRAIN_SCORE + 0.05 * 0.1
# what the import (or a move) writes into the database's metadata, and repair.py puts back
CREDIT = ("format", "source", "license", "license_url", "citation", "changes", "caution", "code", "lca_wrench")


def _drop_project(name):
    if name in bd.projects:
        if bd.projects.current == name:
            bd.projects.set_current(TEST_PROJECT)
        s.remove_project(name)


def _bafu_like():
    """The three databases of BAFU 2026 as sentier-brightway writes them, in miniature."""
    bio = bd.Database(BIO)
    bio.register()
    bio.write({(BIO, code): {"name": n, "categories": c, "unit": u, "type": t} for code, (n, c, u, t) in FLOWS.items()})
    res = bd.Database(RESIDUAL)
    res.register()
    res.write({(RESIDUAL, "noise"): {"name": "Noise", "categories": ("Emissions",), "unit": "unit", "type": "emission"}})

    def proc(code, bio=(), tech=()):
        name, loc, unit = PROCS[code]
        exc = [{"input": (BAFU, code), "amount": 1.0, "type": "production"}]
        exc += [{"input": (BAFU, c), "amount": a, "type": "technosphere"} for c, a in tech]
        exc += [{"input": f, "amount": a, "type": "biosphere"} for f, a in bio]
        return {(BAFU, code): {"name": name, "reference product": name, "location": loc, "unit": unit,
                               "type": "processwithreferenceproduct", "exchanges": exc}}

    data = {**proc("an-rer", [((BIO, "co2-fossil"), 8.0), ((BIO, "n2o"), 0.01)], [("elec-ch", 2.0)]),
            **proc("diesel-rer", [((BIO, "co2-fossil"), 0.5), ((RESIDUAL, "noise"), 1.0)]),
            **proc("elec-ch", [((BIO, "co2-fossil"), 0.1)])}
    db = bd.Database(BAFU)
    db.register()
    db.write(data)
    m = bd.Method(CLIMATE)
    m.register(unit="kg CO2 eq")
    m.write([((BIO, "co2-fossil"), 1.0), ((BIO, "n2o"), 273.0)])


def _hestia(db=DB) -> dict:
    """A prepared file's content: {"database|code": dataset}, as export_hestia_db.py writes it."""
    grain, flour = "Wheat, grain, france, HESTIA 2015-2024", "Wheat, flour, france, HESTIA 2015-2024"

    def bafu(code, amount):
        name, loc, unit = PROCS[code]
        return {"type": "technosphere", "amount": amount, "input": [BAFU, code], "name": name, "product": name,
                "unit": unit, "location": loc}

    def flow(code, amount):
        return {"type": "biosphere", "amount": amount, "input": [BIO, code]}

    own = {"product": "Wheat, grain", "unit": "kilogram", "location": "FR"}
    return {
        f"{db}|{GRAIN}": {
            "database": db, "code": GRAIN, "name": grain, "location": "FR", "unit": "kilogram", "type": "process",
            "reference product": "Wheat, grain", "comment": "HESTIA aggregated cycle (CC-BY 4.0), made up for the tests",
            "exchanges": [{"type": "production", "amount": 7500.0, "input": [db, GRAIN], "name": grain, **own},
                          bafu("an-rer", 150.0), bafu("diesel-rer", 80.0), bafu("elec-ch", 50.0),
                          flow("n2o", 2.5), flow("no3", 40.0), flow("co2-fossil", 1.0), flow("arable", 10000.0),
                          # seed: its own grain, named by the product as in the real file
                          {"type": "technosphere", "amount": 200.0, "input": [db, GRAIN], "name": "Wheat, grain", **own}]},
        f"{db}|{FLOUR}": {
            "database": db, "code": FLOUR, "name": flour, "location": "FR", "unit": "kilogram", "type": "process",
            "reference product": "Wheat, flour", "allocation": {"rule": "economic", "factor": 0.9},
            "exchanges": [{"type": "production", "amount": 1.0, "input": [db, FLOUR], "name": flour,
                           "product": "Wheat, flour", "unit": "kilogram", "location": "FR"},
                          {"type": "technosphere", "amount": 1.3, "input": [db, GRAIN], "name": "Wheat, grain", **own},
                          bafu("elec-ch", 0.05)]},
    }


def _file(path: Path, data, packed=True) -> Path:
    raw = data if isinstance(data, bytes) else json.dumps(data).encode("utf-8")
    path.write_bytes(gzip.compress(raw) if packed else raw)
    return path


def _job(opts, name=PROJECT) -> dict:
    job = imports.start(name, "hestia", opts)
    while imports.JOBS[job["id"]].state == "läuft":
        time.sleep(0.1)
    return imports.status(job["id"])


def _wait(c, job):
    for _ in range(300):
        st = c.get("/api/import/status", params={"id": job["id"]}).json()["job"]
        if st["state"] != "läuft":
            return st
        time.sleep(0.2)
    raise AssertionError("job did not end")


def _node(code, db=DB):
    return bd.get_node(database=db, code=code)


def _bw2calc(node, method) -> float:
    lca = bc.LCA({node: 1}, method)
    lca.lci()
    lca.lcia()
    return lca.score


@pytest.fixture(scope="module")
def project():
    _drop_project(PROJECT)
    bd.projects.create_project(PROJECT)
    s.set_project(PROJECT)
    _bafu_like()
    yield
    bd.projects.set_current(TEST_PROJECT)
    _drop_project(PROJECT)
    bd.projects.set_current(TEST_PROJECT)


@pytest.fixture
def imported(project, tmp_path):
    """HESTIA in the project (imported again if a test removed it), in the automatic choice."""
    s.set_project(PROJECT)
    if DB not in bd.databases:
        st = _job({"path": str(_file(tmp_path / "hestia-2026-04-30.json.gz", _hestia()))})
        assert st["state"] == "fertig", st
    backgrounds.set_choice("auto", [], models.roles())
    yield
    s.set_project(PROJECT)
    backgrounds.set_choice("auto", [], models.roles())
    if MODEL in bd.databases:
        models.delete_database(MODEL)


def test_import_writes_hestia_as_background_data(project, tmp_path):
    s.set_project(PROJECT)
    if DB in bd.databases:
        s.remove_background(DB)
    path = _file(tmp_path / "hestia-2026-04-30.json.gz", _hestia())
    st = _job({"path": f'"{path}"'})  # a path copied with its quotes is still the path
    assert st["state"] == "fertig", st
    r = st["result"]
    assert (r["database"], r["datasets"], r["release"]) == (DB, 2, "2026-04-30")
    assert (r["links_bafu"], r["links_flows"], r["links_own"]) == (4, 4, 4)
    assert r["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest() and r["file"] == path.name
    meta = bd.databases[DB]
    # credit: CC BY 4.0, the registry's citation, the changes made to HESTIA's data
    assert meta["license"] == "CC BY 4.0" and meta["license_url"] == "https://creativecommons.org/licenses/by/4.0/"
    assert meta["citation"] == hestia.CITATION and "registry.opendata.aws/hestia-aggregated-data" in meta["citation"]
    assert "2026-04-30" in meta["source"] and "bafu-2026" in meta["changes"]
    # the variant with PEF rules (the file's name says so; no published checksum here): its caution, the code that made it
    assert (meta["format"], meta["caution"]) == (hestia.VARIANTS["pef"]["format"], hestia.VARIANTS["pef"]["caution"])
    assert meta["code"] == f"{hestia.CODE} (python hestia_db.py --rules pef)"
    assert meta["lca_wrench"] == {"kind": "lci", "background": True, "source": "hestia", "release": "2026-04-30",
                                  "file": {"name": path.name, "sha256": r["sha256"]}}
    assert sorted(meta["depends"]) == [BAFU, BIO]
    # background data, though it links into bafu-2026; part of the automatic choice; removable, unlike BAFU
    roles = models.roles()
    assert roles == {BAFU: "background", DB: "background", BIO: "biosphere", RESIDUAL: "biosphere"}
    assert backgrounds.kind(DB) == "lci" and backgrounds.default(roles) == [BAFU, DB]
    opts = {o["name"]: o for o in backgrounds.options(roles)}
    assert opts[DB] == {"name": DB, "kind": "lci", "scenario": None, "removable": True, "source": "hestia",
                        "movable": True, "base": [BAFU]}  # Start: "Process data on bafu-2026"
    assert opts[BAFU]["removable"] is False and "source" not in opts[BAFU] and "movable" not in opts[BAFU]
    assert sorted(models.system().bg.dbs) == [BAFU, DB]
    # the same numbers as by hand and as bw2calc (Brightway keeps the matrices in single precision)
    grain, flour = _node(GRAIN), _node(FLOUR)
    assert grain["name"] == "Wheat, grain, france, HESTIA 2015-2024" and flour["allocation"]["rule"] == "economic"
    assert s.unit_score(grain.id, CLIMATE) == pytest.approx(GRAIN_SCORE, rel=1e-6)
    assert s.unit_score(flour.id, CLIMATE) == pytest.approx(FLOUR_SCORE, rel=1e-6)
    assert _bw2calc(flour, CLIMATE) == pytest.approx(FLOUR_SCORE, rel=1e-6)
    # read only, like any background database
    with pytest.raises(models.ReadOnlyError, match="Hintergrund-Datenbank"):
        models.create_process(DB, "Wheat, grain, mine")


def test_citation_has_the_access_date_of_the_published_file():
    """The prepared file of the 2026-04-30 release, known by its checksum, was taken from the registry on a known day;
    any other file keeps the registry's DATE for the user to fill in."""
    known = {"name": "hestia-2026-04-30.json.gz",
             "sha256": "996cfcf100610f0cbfdf81500dfd67cc73310282c401762bb8ca5d67fbf8d7b3"}
    assert hestia.metadata(DB, known)["citation"] == (
        "HESTIA Aggregated Agri-food Life Cycle Assessment (LCA) Data was accessed on 2026-12-11 from "
        "https://registry.opendata.aws/hestia-aggregated-data.")
    assert hestia.metadata(DB, {"name": "other.json.gz", "sha256": "0" * 64})["citation"] == hestia.CITATION
    assert "accessed on DATE" in hestia.CITATION and hestia.metadata(DB)["citation"] == hestia.CITATION


def test_found_and_calculated_with_bafu_below_it(imported):
    roles = models.roles()
    flour = _node(FLOUR)
    found = (DB, "Wheat, flour, france, HESTIA 2015-2024")
    assert found in {(h["database"], h["name"]) for h in s.search("wheat flour")}
    # BAFU 2026 alone: HESTIA is not calculated, but found (BAFU has none of its datasets) to be used in a model
    backgrounds.set_choice("single", [BAFU], roles)
    assert models.system().bg.dbs == [BAFU]
    assert found in {(h["database"], h["name"]) for h in s.search("wheat flour")}
    backgrounds.set_choice("auto", [], roles)
    models.create_database(MODEL)
    bread = int(models.create_process(MODEL, "Brot", "kilogram", "CH"))
    models.add_exchange(bread, flour.id, 0.8)
    models.add_exchange(bread, _node("elec-ch", BAFU).id, 0.5)
    want = 0.8 * FLOUR_SCORE + 0.5 * 0.1
    assert models.roles()[MODEL] == "model" and models.roles()[DB] == "background"
    assert models.system().score({bread: 1}, CLIMATE) == pytest.approx(want, rel=1e-6)
    # BAFU 2026 alone: HESTIA joins the calculation for the model's flour
    backgrounds.set_choice("single", [BAFU], roles)
    S = models.system()
    assert S.pulled == [DB] and sorted(S.bg.dbs) == [BAFU, DB]
    assert S.score({bread: 1}, CLIMATE) == pytest.approx(want, rel=1e-6)
    # HESTIA alone, or combined on its own: BAFU 2026 below it comes along, as itself, not as a stand-in
    for mode in ("single", "combined"):
        backgrounds.set_choice(mode, [DB], roles)
        S = models.system()
        assert sorted(S.bg.dbs) == [BAFU, DB] and S.pulled == [] and S.substituted == 0, mode
        assert S.score({bread: 1}, CLIMATE) == pytest.approx(want, rel=1e-6)
        assert s.background_state()["used"] == [BAFU, DB]
    # a HESTIA dataset calculated on its own database (not in the calculation) has BAFU below it too
    alone = engine.alone(DB)
    assert sorted(alone.bg.dbs) == [BAFU, DB]
    assert alone.score({flour.id: 1}, CLIMATE) == pytest.approx(FLOUR_SCORE, rel=1e-6)


def test_roles_of_databases_around_it(imported):
    """A database from elsewhere that links into HESTIA is a model, as one linking into BAFU; background data marked
    like HESTIA that links into a model is a model too."""
    other, marked = "Bäckerei von anderswo", "hestia-test-on-a-model"
    try:
        for name, inp in ((other, (DB, FLOUR)), (marked, None)):
            db = bd.Database(name)
            db.register()
            if inp is None:  # links into the model below
                models.create_database(MODEL)
                inp = (MODEL, "x")
                bd.Database(MODEL).write({inp: {"name": "x", "unit": "kilogram", "location": "CH", "type": "process",
                                                "exchanges": [{"input": inp, "amount": 1.0, "type": "production"}]}})
            db.write({(name, "a"): {"name": "a", "unit": "kilogram", "location": "CH", "type": "process", "exchanges": [
                {"input": (name, "a"), "amount": 1.0, "type": "production"},
                {"input": inp, "amount": 0.8, "type": "technosphere"}]}})
        meta = dict(bd.databases[marked])
        meta["lca_wrench"] = {"kind": "lci", "background": True}
        bd.databases[marked] = meta
        bd.databases.flush()
        roles = models.roles()
        assert roles[other] == "model" and roles[marked] == "model" and roles[DB] == "background"
        assert roles[BAFU] == "background" and roles[MODEL] == "model"
    finally:
        for name in (other, marked):
            if name in bd.databases:
                del bd.databases[name]


OTHER, OTHER_BIO = "Other LCI", "Other LCI flows"
GWP2 = ("Test HESTIA", "GWP, both flow lists")


def _other_background():
    """Another background with a flow list of its own, made up (it stands for any other process database):
    electricity and diesel under the names, products, locations and units of BAFU's (counterparts "exact"), a urea in
    place of the ammonium nitrate (only a suggestion), and a flow list in which only nitrous oxide has a counterpart."""
    bio = bd.Database(OTHER_BIO)
    bio.register()
    bio.write({(OTHER_BIO, "dinitrogen-monoxide"): {"name": "Nitrous oxide", "categories": ("air",), "unit": "kilogram",
                                                    "type": "emission"},
               (OTHER_BIO, "co2"): {"name": "Carbon dioxide, from fossil sources", "categories": ("air",),
                                    "unit": "kilogram", "type": "emission"}})

    def proc(code, name, loc, unit, co2):
        return {(OTHER, code): {"name": name, "reference product": name, "location": loc, "unit": unit, "type": "process",
                                "exchanges": [{"input": (OTHER, code), "amount": 1.0, "type": "production"},
                                              {"input": (OTHER_BIO, "co2"), "amount": co2, "type": "biosphere"}]}}

    db = bd.Database(OTHER)
    db.register()
    db.write({**proc("o-elec", "Electricity mix", "CH", "kilowatt hour", 0.2),
              **proc("o-diesel", "Diesel, at regional storage", "RER", "kilogram", 0.7),
              **proc("o-urea", "Urea, as N, at regional storehouse", "RER", "kilogram", 3.0)})
    m = bd.Method(GWP2)
    m.register(unit="kg CO2 eq")
    m.write([((BIO, "co2-fossil"), 1.0), ((BIO, "n2o"), 273.0), ((OTHER_BIO, "co2"), 1.0),
             ((OTHER_BIO, "dinitrogen-monoxide"), 273.0)])
    engine.bump_background(PROJECT)


def test_moved_to_another_background_like_a_model(imported):
    """HESTIA is moved to another background as a model is ("Other database", then "Move to this background",
    relink.py): its inputs from BAFU 2026 go to their counterparts there, its links inside itself to the copy, and an
    emission to the other flow list; the copy is background data on top of the other background, and undo removes it."""
    flour = _node(FLOUR)
    copy_name = f"{DB} [{OTHER}]"
    try:
        _other_background()
        # "Other database" compares a HESTIA product as a model's: by what HESTIA takes from BAFU 2026 below it
        cmp = crosswalk.compare(flour.id, 1.0, GWP2, PROJECT, OTHER, list(GWP2))
        assert cmp["product"]["database"] == DB and cmp["a"]["score"] == pytest.approx(FLOUR_SCORE, rel=1e-6)
        rows = {r["code"]: r for r in cmp["rows"]}
        assert set(rows) == set(PROCS) and {r["database"] for r in cmp["rows"]} == {BAFU}
        assert rows["elec-ch"]["origin"] == rows["diesel-rer"]["origin"] == "exact"
        assert rows["an-rer"]["origin"] == "auto" and rows["an-rer"]["match"]["code"] == "o-urea"
        # the preview: two inputs move, the suggestion stays; one of four emissions moves to the other flow list
        p = relink.plan(DB, OTHER)
        assert {r["code"]: r["status"] for r in p["inputs"]} == {"elec-ch": "move", "diesel-rer": "move", "an-rer": "stay"}
        assert {r["name"]: r["status"] for r in p["flows"]} == {"Nitrous Oxide": "move", "Nitrate": "stay",
                                                                "Carbon Dioxide (fossil)": "stay", "Arable": "stay"}
        assert p["names"] == {DB: copy_name} and p["uses"] == []
        r = relink.move(DB, OTHER, node_id=flour.id, amount=1.0, method=GWP2, target_method=list(GWP2))
        assert r["database"] == copy_name and r["background_data"] is True
        assert r["check"]["ok"] is True, r["check"]
        assert [x["code"] for x in r["stays"]] == ["an-rer"]
        # background data on top of the other background, with HESTIA's credit and the move noted; not a model
        roles = models.roles()
        assert roles[copy_name] == "background" and roles[DB] == "background" and copy_name not in models.model_databases()
        meta = bd.databases[copy_name]
        assert meta["license"] == "CC BY 4.0" and meta["citation"] == hestia.CITATION and OTHER in meta["changes"]
        moved = meta["lca_wrench"]["moved"]
        assert (moved["from"], moved["to"]) == (DB, OTHER) and "file" not in meta["lca_wrench"]
        assert moved["file"] == bd.databases[DB]["lca_wrench"]["file"]  # the original's file, for its citation
        assert meta["format"].endswith(f"moved to {OTHER} in LCA Wrench")
        # the copy's mark on each of its datasets too (repair.py); the undo step names a database, not a model
        assert _node(GRAIN, copy_name)[hestia.MARK] == _node(FLOUR, copy_name)[hestia.MARK] == meta["lca_wrench"]
        assert models.journal()[0]["label"].startswith(f"Datenbank «{DB}» auf «{OTHER}» verschoben")
        assert sorted(meta["depends"]) == sorted([BAFU, BIO, OTHER, OTHER_BIO])
        assert backgrounds.removable(copy_name) and backgrounds.on_top(copy_name)
        # its links: the grain inside the copy, electricity and diesel from the other background, the ammonium nitrate
        # still from BAFU, nitrous oxide in the other flow list, the other emissions as they were
        cflour, cgrain = _node(FLOUR, copy_name), _node(GRAIN, copy_name)
        assert {e.input.key for e in cflour.technosphere()} == {(copy_name, GRAIN), (OTHER, "o-elec")}
        assert {e.input.key for e in cgrain.technosphere()} == {(copy_name, GRAIN), (BAFU, "an-rer"), (OTHER, "o-diesel"),
                                                                (OTHER, "o-elec")}
        assert {e.input.key for e in cgrain.biosphere()} == {(OTHER_BIO, "dinitrogen-monoxide"), (BIO, "no3"),
                                                             (BIO, "co2-fossil"), (BIO, "arable")}
        grain_b = (150 * AN + 80 * 0.7 + 50 * 0.2 + 2.5 * 273 + 1.0) / (7500 - 200)
        assert s.unit_score(cflour.id, GWP2) == pytest.approx(1.3 * grain_b + 0.05 * 0.2, rel=1e-6)
        assert s.unit_score(flour.id, GWP2) == pytest.approx(FLOUR_SCORE, rel=1e-6)  # the original is unchanged
        # only what LCA Wrench may move: BAFU itself is no model
        with pytest.raises(ValueError, match="kein Modell"):
            relink.plan(BAFU, OTHER)
        # one undo removes the copy again, as Start would
        models.undo()
        assert copy_name not in bd.databases and DB in bd.databases
    finally:
        if copy_name in bd.databases:
            s.remove_background(copy_name)
        for name in (OTHER, OTHER_BIO):
            if name in bd.databases:
                s._strip_methods(name)
                del bd.databases[name]
        if GWP2 in bd.methods:
            bd.Method(GWP2).deregister()
        engine.bump_background(PROJECT)
    assert models.roles() == {BAFU: "background", DB: "background", BIO: "biosphere", RESIDUAL: "biosphere"}


def _drop_other():
    for name in (OTHER, OTHER_BIO):
        if name in bd.databases:
            s._strip_methods(name)
            del bd.databases[name]
    if GWP2 in bd.methods:
        bd.Method(GWP2).deregister()
    engine.bump_background(PROJECT)


def test_pulled_in_with_bafu_below_it(imported):
    """Another background chosen and a model that takes a HESTIA product: HESTIA has no counterpart there and is pulled
    into the calculation, and BAFU 2026 below it with it, named, so that the factors by location know where its
    processes are (they read the places of the background's databases only)."""
    flour, elec = _node(FLOUR), _node("elec-ch", BAFU)
    try:
        _other_background()
        models.create_database(MODEL)
        bread = int(models.create_process(MODEL, "Brot", "kilogram", "CH"))
        models.add_exchange(bread, flour.id, 0.8)
        models.add_exchange(bread, elec.id, 0.5)  # has its counterpart in the other background
        backgrounds.set_choice("single", [OTHER], models.roles())
        S = models.system()
        assert S.pulled == [BAFU, DB] and sorted(S.bg.dbs) == sorted([BAFU, DB, OTHER]) and S.substituted == 1
        assert regional.activity_info([elec.id], databases=S.bg.dbs)[elec.id][3] == "CH"
        # the model's electricity from the other background, HESTIA's from BAFU 2026 below it
        assert S.score({bread: 1}, GWP2) == pytest.approx(0.8 * FLOUR_SCORE + 0.5 * 0.2, rel=1e-6)
    finally:
        backgrounds.set_choice("auto", [], models.roles())
        if MODEL in bd.databases:
            models.delete_database(MODEL)
        _drop_other()


def test_repair_knows_hestia_by_its_mark(imported):
    """repair.py knows HESTIA by the mark on its datasets, not by its name: a copy moved onto another background gets
    its metadata back as the move wrote them, and a model from elsewhere whose name begins with "hestia" stays a model."""
    copy_name, farm = f"{DB} [{OTHER}]", "hestia Hof"
    listing = Path(bd.projects.dir) / "databases.json"
    try:
        _other_background()
        relink.move(DB, OTHER)
        f = bd.Database(farm)  # as the Activity Browser writes a model: no mark
        f.register()
        f.write({(farm, "milk"): {"name": "Milch", "unit": "kilogram", "location": "CH", "type": "process",
                                  "exchanges": [{"input": (farm, "milk"), "amount": 1.0, "type": "production"},
                                                {"input": (BAFU, "elec-ch"), "amount": 0.3, "type": "technosphere"}]}})
        roles, before = models.roles(), {n: dict(bd.databases[n]) for n in (DB, copy_name)}
        assert roles[farm] == "model" and roles[copy_name] == "background"
        engine.forget(PROJECT)
        listing.write_bytes(b"")
        try:
            repair.rebuild(PROJECT, write=True, out=lambda *a: None)
        finally:
            for b in listing.parent.glob("databases.json.broken-*"):
                b.unlink()
        s.set_project(PROJECT)
        for n in (DB, copy_name):
            assert {k: bd.databases[n].get(k) for k in CREDIT} == {k: before[n].get(k) for k in CREDIT}, n
        assert "lca_wrench" not in bd.databases[farm] and "license" not in bd.databases[farm]
        assert models.roles() == roles
    finally:
        if not listing.read_bytes():
            listing.write_text(json.dumps({}))
        if copy_name in bd.databases:
            s.remove_background(copy_name)
        if farm in bd.databases:
            del bd.databases[farm]
        _drop_other()


def test_linked_onto_another_background(imported, tmp_path, monkeypatch):
    """With a link table (made up here, for the made-up file), HESTIA is written onto another background instead of
    BAFU 2026: each input to the dataset there for the HESTIA dataset's place, times the table's factor; EF 3.1 flows
    to the other flow list; flows without a counterpart left out and counted. It is background data on top of it."""
    path = _file(tmp_path / "hestia-2026-04-30.json.gz", _hestia())
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    links = tmp_path / "links"
    links.mkdir()
    table = {"format": hestia.LINK_FORMAT, "file": path.name, "file_sha256": sha,
             "source": {"database": BAFU, "biosphere": BIO}, "target": {"database": OTHER, "biosphere": OTHER_BIO},
             "inputs": {"an-rer": {"factor": 1.0, "by_location": {"FR": "o-urea"}},
                        "diesel-rer": {"factor": 1.0, "by_location": {"FR": "o-diesel"}},
                        "elec-ch": {"factor": 2.0, "by_location": {"FR": "o-elec"}}},
             "flows": {"n2o": "dinitrogen-monoxide", "co2-fossil": "co2"}, "unlinked_flows": ["no3", "arable"],
             # made up: the fossil CO2 once more as a hundredth of nitrous oxide (for ecoinvent: water taken, also
             # as evaporation and return)
             "also": {"co2-fossil": [{"flow": "dinitrogen-monoxide", "factor": 0.01, "comment": "a made-up share"}]},
             "also_note": "A made-up share."}
    (links / f"links-{OTHER}.json").write_text(json.dumps(table), encoding="utf-8")
    (links / "links-broken.json").write_text("{not json", encoding="utf-8")  # skipped
    monkeypatch.setattr(hestia, "LINKS", links)
    linked = f"{DB} [{OTHER}]"
    try:
        assert hestia.link_targets() == []  # the target is not in the project yet
        with pytest.raises(ValueError, match="fehlt Other LCI"):
            imports.start(PROJECT, "hestia", {"path": str(path), "link": OTHER})
        with pytest.raises(ValueError, match="keine Verknüpfung von HESTIA mit «nowhere»"):
            imports.start(PROJECT, "hestia", {"path": str(path), "link": "nowhere"})
        _other_background()
        assert hestia.link_targets() == [OTHER]
        # a table naming a dataset the target does not have: refused, naming the target (not BAFU 2026), nothing written
        bad = {**table, "inputs": {**table["inputs"], "diesel-rer": {"factor": 1.0, "by_location": {"FR": "o-gone"}}}}
        (links / f"links-{OTHER}.json").write_text(json.dumps(bad), encoding="utf-8")
        st = _job({"path": str(path), "link": OTHER})
        assert st["state"] == "fehler" and f"1 Verknüpfungen mit «{OTHER}» passen nicht" in st["error"], st
        assert "BAFU 2026" not in st["error"] and linked not in bd.databases
        (links / f"links-{OTHER}.json").write_text(json.dumps(table), encoding="utf-8")
        st = _job({"path": str(path), "link": OTHER})
        assert st["state"] == "fertig", st
        r = st["result"]
        assert (r["database"], r["linked_to"], r["left_out_flows"], r["left_out_exchanges"]) == (linked, OTHER, 2, 2)
        assert (r["links_bafu"], r["links_flows"], r["links_own"], r["added_exchanges"]) == (4, 3, 4, 1)
        meta = dict(bd.databases[linked])
        assert sorted(meta["depends"]) == [OTHER, OTHER_BIO] and meta["license"] == "CC BY 4.0"
        assert meta["lca_wrench"]["linked"] == {"target": OTHER, "table": f"links-{OTHER}.json", "left_out_flows": 2,
                                                "left_out_exchanges": 2, "added_exchanges": 1,
                                                "note": "A made-up share."}
        assert OTHER in meta["changes"] and "A made-up share." in meta["changes"]
        assert meta["lca_wrench"]["background"] is True
        assert models.roles()[linked] == "background" and backgrounds.removable(linked)
        grain, flour = _node(GRAIN, linked), _node(FLOUR, linked)
        assert grain[hestia.MARK] == flour[hestia.MARK] == meta["lca_wrench"]
        assert {(e.input.key, e["amount"]) for e in grain.technosphere()} == {
            ((linked, GRAIN), 200.0), ((OTHER, "o-urea"), 150.0), ((OTHER, "o-diesel"), 80.0), ((OTHER, "o-elec"), 100.0)}
        assert sorted((e.input["code"], e["amount"], e.get("comment") == "a made-up share")
                      for e in grain.biosphere()) == [("co2", 1.0, False), ("dinitrogen-monoxide", 0.01, True),
                                                      ("dinitrogen-monoxide", 2.5, False)]
        assert {e.input["database"] for e in grain.biosphere()} == {OTHER_BIO}
        grain_b = (150 * 3.0 + 80 * 0.7 + 100 * 0.2 + 2.5 * 273 + 1.0 + 0.01 * 273) / (7500 - 200)
        assert s.unit_score(flour.id, GWP2) == pytest.approx(1.3 * grain_b + 0.05 * 2 * 0.2, rel=1e-6)
        # a lost list of databases (repair.py): the linked database gets its mark and credit back
        listing = Path(bd.projects.dir) / "databases.json"
        engine.forget(PROJECT)
        listing.write_bytes(b"")
        try:
            repair.rebuild(PROJECT, write=True, out=lambda *a: None)
        finally:
            for f in listing.parent.glob("databases.json.broken-*"):
                f.unlink()
        s.set_project(PROJECT)
        back = bd.databases[linked]
        assert {k: back[k] for k in CREDIT} == {k: meta[k] for k in CREDIT}  # as the import wrote them
        assert "A made-up share." in back["changes"]
        assert models.roles()[linked] == "background"
        # the table is for one file, by its checksum: another file is refused, nothing written
        other_file = _file(tmp_path / "hestia-other.json.gz", _hestia("hestia-2026-04-30"), packed=False)
        st = _job({"path": str(other_file), "link": OTHER})
        assert st["state"] == "fehler" and "gilt für die vorbereitete Datei" in st["error"]
        st = _job({"path": str(path), "link": OTHER})  # the same again: the database exists
        assert st["state"] == "fehler" and "gibt es schon" in st["error"]
    finally:
        if linked in bd.databases:
            s.remove_background(linked)
        for name in (OTHER, OTHER_BIO):
            if name in bd.databases:
                s._strip_methods(name)
                del bd.databases[name]
        if GWP2 in bd.methods:
            bd.Method(GWP2).deregister()
        engine.bump_background(PROJECT)
    assert models.roles() == {BAFU: "background", DB: "background", BIO: "biosphere", RESIDUAL: "biosphere"}


def test_refused_without_bafu_2026(project, tmp_path):
    """BAFU 2025 (the test project) is not what HESTIA links into: refused at once, nothing written."""
    path = _file(tmp_path / "hestia.json.gz", _hestia())
    s.set_project(TEST_PROJECT)
    try:
        before = set(bd.databases)
        assert not hestia.ready()
        with pytest.raises(ValueError, match="baut auf BAFU 2026 auf.*fehlt bafu-2026, ef-3.1-biosphere"):
            imports.start(TEST_PROJECT, "hestia", {"path": str(path)})
        assert set(bd.databases) == before
    finally:
        s.set_project(PROJECT)
    with pytest.raises(ValueError, match="vorbereitete HESTIA-Datei"):
        imports.start(PROJECT, "hestia", {})
    with pytest.raises(ValueError, match="Datei nicht gefunden"):
        imports.start(PROJECT, "hestia", {"path": str(tmp_path / "nope.json.gz")})
    with pytest.raises(ValueError, match="nur dem offenen Projekt"):  # always added to the open project
        imports.start(TEST_PROJECT, "hestia", {"path": str(path)})


def test_links_that_do_not_fit_are_refused(project, tmp_path):
    """Every link is checked before anything is written: a code BAFU does not have, a dataset under another name, an
    emission linked to a process, a database the project does not have."""
    s.set_project(PROJECT)
    name = "hestia-test-links"
    data = _hestia(name)
    exs = data[f"{name}|{GRAIN}"]["exchanges"]
    exs[2]["input"] = [BAFU, "diesel-xx"]  # not in BAFU
    exs[1]["name"] = "Ammonium nitrate, as N, somewhere else"  # another dataset under this code
    exs[4]["input"] = [BAFU, "an-rer"]  # an emission into a process
    dbs, methods = set(bd.databases), set(bd.methods)
    st = _job({"path": str(_file(tmp_path / "links.json.gz", data))})
    assert st["state"] == "fehler"
    assert st["error"].startswith("3 Verknüpfungen der Datei passen nicht zu diesem Projekt"), st["error"]
    assert "bafu-2026 «Diesel, at regional storage» (RER): fehlt" in st["error"]
    assert "im Projekt name «Ammonium nitrate, as N, at regional storehouse»" in st["error"]
    assert "kein Elementarfluss" in st["error"] and "Es wurde nichts geschrieben" in st["error"]
    assert set(bd.databases) == dbs and set(bd.methods) == methods
    assert bd.projects.current == PROJECT == s.OPEN["project"]
    data = _hestia(name)
    data[f"{name}|{FLOUR}"]["exchanges"][2]["input"] = ["another-database", "elec"]
    st = _job({"path": str(_file(tmp_path / "other.json.gz", data))})
    assert st["state"] == "fehler" and "nicht hat: another-database" in st["error"]
    assert set(bd.databases) == dbs


def test_existing_database_is_never_overwritten(imported, tmp_path):
    before = len(bd.Database(DB))
    st = _job({"path": str(_file(tmp_path / "again.json.gz", _hestia()))})
    assert st["state"] == "fehler" and "«hestia-2026-04-30» gibt es schon" in st["error"]
    assert DB in bd.databases and len(bd.Database(DB)) == before and models.roles()[DB] == "background"


@pytest.mark.parametrize("content, packed, why", [
    (b"not json at all", True, "lässt sich nicht lesen"),
    (b"\x1f\x8b broken gzip", False, "lässt sich nicht lesen"),
    ([], True, r"keine vorbereitete HESTIA-Datei \(no datasets\)"),
    ({"crops|a": {"name": "a", "exchanges": []}}, True, r"\(database 'crops'\)"),
    ({"hestia-x": {"name": "a", "exchanges": []}}, False, r"\(key 'hestia-x'\)"),
    ({"hestia-x|a": {"name": "a", "exchanges": []}, "hestia-y|b": {"name": "b", "exchanges": []}}, True,
     "two databases"),
    ({"hestia-x|a": {"name": "a", "exchanges": [{"input": ["bafu-2026"], "amount": 1, "type": "technosphere"}]}},
     True, r"dataset 'hestia-x\|a', exchange 1"),
    ({"hestia-x|a": {"name": "a", "exchanges": [{"input": ["b", "c"], "amount": "1", "type": "technosphere"}]}},
     True, "exchange 1"),
    ({"hestia-x|a": {"name": "a", "exchanges": [{"input": ["b", "c"], "amount": 1, "type": "fancy"}]}}, True,
     "exchange 1"),
])
def test_what_is_not_a_prepared_file(tmp_path, content, packed, why):
    path = _file(tmp_path / "file.json.gz", content, packed)
    with pytest.raises(ValueError, match=why):
        hestia.read(path)


def test_plain_json_reads_like_gzip(tmp_path):
    a = hestia.read(_file(tmp_path / "a.json", _hestia(), packed=False))
    b = hestia.read(_file(tmp_path / "b.json.gz", _hestia()))
    assert a[0] == b[0] == DB and a[1] == b[1]
    data = a[1]
    assert set(data) == {(DB, GRAIN), (DB, FLOUR)}
    assert all(isinstance(e["input"], tuple) for ds in data.values() for e in ds["exchanges"])


def test_failed_write_removes_what_it_wrote(project, tmp_path, monkeypatch):
    s.set_project(PROJECT)
    name = "hestia-test-half"

    def half(db_name, data, file=None, linked=None):
        db = bd.Database(db_name)
        db.register()
        db.write(dict(list(data.items())[:1]))
        raise RuntimeError("abgebrochen")

    monkeypatch.setattr(hestia, "write", half)
    dbs, methods = set(bd.databases), set(bd.methods)
    st = _job({"path": str(_file(tmp_path / "half.json.gz", _hestia(name)))})
    assert st["state"] == "fehler" and "abgebrochen" in st["error"]
    assert name not in bd.databases and set(bd.databases) == dbs and set(bd.methods) == methods
    assert bd.projects.current == PROJECT == s.OPEN["project"]


def test_removed_like_exiobase(imported):
    flour = _node(FLOUR)
    models.create_database(MODEL)
    bread = int(models.create_process(MODEL, "Brot", "kilogram", "CH"))
    models.add_exchange(bread, flour.id, 0.8)
    with pytest.raises(ValueError, match="noch von 1 Prozess"):
        s.remove_background(DB)
    with pytest.raises(ValueError, match="nicht von LCA Wrench hinzugefügt"):
        s.remove_background(BAFU)
    models.delete_database(MODEL)
    backgrounds.set_choice("combined", [BAFU, DB], models.roles())
    processed = Path(bd.Database(DB).filepath_processed())
    assert processed.exists()
    st = s.remove_background(DB)
    assert DB not in bd.databases and not processed.exists()
    assert st["background"]["databases"] == [BAFU] and st["background"]["used"] == [BAFU]
    assert models.roles() == {BAFU: "background", BIO: "biosphere", RESIDUAL: "biosphere"}


def test_repair_puts_the_mark_back(imported):
    """A project whose list of databases was lost (repair.py): HESTIA is background data again, with its credit."""
    listing = Path(bd.projects.dir) / "databases.json"
    roles, meta = models.roles(), dict(bd.databases[DB])
    engine.forget(PROJECT)
    listing.write_bytes(b"")
    try:
        repair.rebuild(PROJECT, write=True, out=lambda *a: None)
        s.set_project(PROJECT)
        new = bd.databases[DB]
        assert new["lca_wrench"]["background"] and new["lca_wrench"]["source"] == "hestia"
        assert {k: new[k] for k in CREDIT} == {k: meta[k] for k in CREDIT}
        assert models.roles() == roles
    finally:
        for f in listing.parent.glob("databases.json.broken-*"):
            f.unlink()
        broken = not listing.read_bytes()
        if broken:
            listing.write_text(json.dumps({}))
    assert not broken


def test_api_upload_import_and_remove(project, tmp_path):
    """The file chosen in the browser is copied to the server, imported from the copy and the copy removed; a project
    without BAFU 2026 is refused with the reason."""
    s.set_project(PROJECT)
    if DB in bd.databases:
        s.remove_background(DB)
    path = _file(tmp_path / "hestia-2026-04-30.json.gz", _hestia())
    c = TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"})
    try:
        assert c.get("/api/import/options").json()["hestia"] is True
        up = lambda fname, data: c.post("/api/import/upload", params={"name": fname, "source": "hestia"}, content=data)  # noqa: E731
        assert up("hestia.zip", b"x").status_code == 400
        r = up("hestia.json.gz", b"not gzip")
        assert r.status_code == 400 and "weder gzip noch JSON" in r.json()["detail"] and not imports._uploads
        r = up(path.name, path.read_bytes())
        assert r.status_code == 200, r.text
        copy = Path(r.json()["path"])
        assert copy.read_bytes() == path.read_bytes() and copy.parent != path.parent
        st = _wait(c, c.post("/api/import/start", json={"name": PROJECT, "source": "hestia", "path": str(copy)}).json())
        assert st["state"] == "fertig", st
        assert st["result"]["datasets"] == 2 and st["result"]["processes"] == 5  # 3 of BAFU, 2 of HESTIA
        assert not copy.parent.exists() and not imports._uploads  # imported: the copy is gone
        state = c.get("/api/state").json()
        assert {d["name"]: d["role"] for d in state["databases"]}[DB] == "background"
        assert {o["name"]: o["removable"] for o in state["background"]["options"]} == {BAFU: False, DB: True}
        r = c.post("/api/background/remove", json={"name": DB})
        assert r.status_code == 200 and DB not in bd.databases
        s.set_project(TEST_PROJECT)
        assert c.get("/api/import/options").json()["hestia"] is False
        r = c.post("/api/import/start", json={"name": TEST_PROJECT, "source": "hestia", "path": str(path)},
                   headers={"X-Lang": "en"})
        assert r.status_code == 400 and r.json()["detail"].startswith("HESTIA builds on BAFU 2026"), r.text
    finally:
        s.set_project(PROJECT)
        for d in imports._uploads:
            import shutil

            shutil.rmtree(d, ignore_errors=True)
        imports._uploads.clear()


def _published(monkeypatch, content: bytes, sent: bytes | None = None, variant: str = "pef") -> list:
    """The published file of `variant` stands for `content` (its size and checksum); the network sends `sent` (else
    `content`). The URLs asked for are listed in the answer."""
    f = hestia.PUBLISHED[variant]
    monkeypatch.setitem(hestia.PUBLISHED, variant, opendata.File(f.name, f.url, len(content),
                                                                 "sha256:" + hashlib.sha256(content).hexdigest()))
    asked = []

    def chunks(url):
        asked.append(url)
        yield content if sent is None else sent
    monkeypatch.setattr(opendata, "_chunks", chunks)
    return asked


def _clear_uploads():
    import shutil

    for d in imports._uploads:
        shutil.rmtree(d, ignore_errors=True)
    imports._uploads.clear()


def test_published_file_downloaded_and_imported(project, monkeypatch):
    """"Download" in the dialog: the server downloads the file LCA Wrench publishes, checks it against its size and
    checksum, imports it like a chosen file and removes the download."""
    s.set_project(PROJECT)
    if DB in bd.databases:
        s.remove_background(DB)
    content = gzip.compress(json.dumps(_hestia()).encode("utf-8"))
    asked = _published(monkeypatch, content)
    c = TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"})
    try:
        offered = c.get("/api/import/options").json()["hestia_download"]
        assert offered[0] == {"variant": "pef", "name": "hestia-2026-04-30.json.gz", "size": len(content),
                              "release": "2026-04-30", "url": hestia.DOWNLOAD_PAGE, "code": hestia.CODE}
        assert [o["variant"] for o in offered] == ["pef", "original"]
        st = _wait(c, c.post("/api/import/start", json={"name": PROJECT, "source": "hestia", "download": True}).json())
        assert st["state"] == "fertig", st
        assert asked == [hestia.PUBLISHED["pef"].url] and st["result"]["datasets"] == 2
        assert not imports._uploads  # the download is gone with its folder
        assert bd.Database(DB).metadata["license"] == "CC BY 4.0"
    finally:
        _clear_uploads()


def test_download_that_is_not_the_published_file_writes_nothing(project, monkeypatch):
    s.set_project(PROJECT)
    if DB in bd.databases:
        s.remove_background(DB)
    content = gzip.compress(json.dumps(_hestia()).encode("utf-8"))
    try:
        _published(monkeypatch, content, sent=content[:-1] + b"x")  # the same size, another checksum
        st = _job({"download": True})
        assert st["state"] == "fehler" and "nicht die veröffentlichte Datei (andere Prüfsumme)" in st["error"], st
        assert DB not in bd.databases and not imports._uploads
        _published(monkeypatch, content, sent=content[:100])
        st = _job({"download": True})
        assert st["state"] == "fehler" and f"100 statt {len(content)} Bytes" in st["error"], st
        assert DB not in bd.databases and not imports._uploads
    finally:
        _clear_uploads()


def test_download_refused_at_once_without_bafu_2026(project, monkeypatch):
    """Nothing is downloaded for a project HESTIA cannot go into, and no folder is made for it."""
    asked = _published(monkeypatch, b"never sent")
    s.set_project(TEST_PROJECT)
    try:
        with pytest.raises(ValueError, match="baut auf BAFU 2026 auf"):
            imports.start(TEST_PROJECT, "hestia", {"download": True})
        assert not asked and not imports._uploads
    finally:
        s.set_project(PROJECT)
        _clear_uploads()


def test_published_file_is_the_one_linked_and_cited():
    """The files the app downloads are the ones the link tables are made for and whose access date the citation
    names: a file published anew needs all three changed together. Each is known as its variant by its checksum."""
    shas = set()
    for variant, f in hestia.PUBLISHED.items():
        sha = f.checksum.removeprefix("sha256:")
        assert f.checksum.startswith("sha256:") and sha in hestia.ACCESSED, variant
        assert f.url == f"{hestia.DOWNLOAD_PAGE.replace('/tag/', '/download/')}/{f.name}"
        assert hestia.release(f.name) == "2026-04-30" and hestia.variant_of("hestia", {"sha256": sha}) == variant
        shas.add(sha)
    assert {t["file_sha256"] for t in hestia.link_tables()} == shas
    assert hestia.DOWNLOAD == hestia.PUBLISHED["pef"] and set(hestia.VARIANTS) == set(hestia.PUBLISHED)
    assert hestia.CODE.startswith("https://github.com/") and "/tree/" in hestia.CODE


def test_variant_known_by_its_file_else_by_its_name():
    """The variant as HESTIA reports it is "…-original" (also its linked or moved copies); a published file is known by
    its checksum whatever its name; the PEF one otherwise. Its metadata say what it is, with a caution and the code."""
    pef, orig = (hestia.PUBLISHED[v].checksum.removeprefix("sha256:") for v in ("pef", "original"))
    assert hestia.variant_of("hestia-x", {"sha256": orig}) == "original"
    assert hestia.variant_of("hestia-x-original", {"sha256": pef}) == "pef"
    assert hestia.variant_of("hestia-2026-04-30-original [ecoinvent-3.13-cutoff]") == "original"
    assert hestia.variant_of("hestia-2026-04-30") == hestia.variant_of("hestia-2026-04-30 [other]") == "pef"
    m = hestia.metadata("hestia-2026-04-30-original")
    assert m["caution"].startswith("Not PEF-compliant") and "eroded soil" in m["changes"]
    assert m["code"] == f"{hestia.CODE} (python hestia_db.py --rules hestia)"
    assert m["format"] == "HESTIA aggregated data as HESTIA reports it, prepared for BAFU 2026"


def test_original_downloaded_next_to_the_pef_one(imported, monkeypatch):
    """"Download" with the variant as HESTIA reports it: a database of its own next to the PEF one, background data
    too, with what it is, its caution and the code that made it. A variant that does not exist is refused at once."""
    orig = "hestia-2026-04-30-original"
    content = gzip.compress(json.dumps(_hestia(orig)).encode("utf-8"))
    asked = _published(monkeypatch, content, variant="original")
    c = TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"})
    try:
        offered = c.get("/api/import/options").json()["hestia_download"]
        assert offered[1]["name"] == f"{orig}.json.gz" and offered[1]["size"] == len(content)
        st = _wait(c, c.post("/api/import/start", json={"name": PROJECT, "source": "hestia", "download": True,
                                                         "variant": "original"}).json())
        assert st["state"] == "fertig", st
        assert asked == [hestia.PUBLISHED["original"].url] and st["result"]["database"] == orig
        meta = bd.databases[orig]
        assert (meta["format"], meta["caution"]) == (hestia.VARIANTS["original"]["format"],
                                                     hestia.VARIANTS["original"]["caution"])
        assert meta["code"].endswith("--rules hestia)") and meta["lca_wrench"]["file"]["name"] == f"{orig}.json.gz"
        assert bd.databases[DB]["caution"] == hestia.VARIANTS["pef"]["caution"]  # the PEF one stays as it is
        roles = models.roles()
        assert roles[DB] == roles[orig] == "background" and backgrounds.removable(orig)
        assert not imports._uploads
        with pytest.raises(ValueError, match="Diese Fassung von HESTIA gibt es nicht"):
            imports.start(PROJECT, "hestia", {"download": True, "variant": "nope"})
    finally:
        _clear_uploads()
        if orig in bd.databases:
            s.remove_background(orig)
