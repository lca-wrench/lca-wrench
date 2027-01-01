"""Background choice (one database or several combined), premise scenarios and EXIOBASE.

A miniature "ecoinvent" world in the test project: a biosphere with two flows, a GWP method, three processes
(electricity, steel, heat), a "2040 scenario" of it and a model using all three. premise itself is replaced by a
stand-in with the same interface (tests/fake_premise), EXIOBASE by a 2-region, 2-sector table in its file format.
"""

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

import bw2calc as bc
import bw2data as bd
import numpy as np
import pytest
from fastapi.testclient import TestClient

from conftest import TEST_PROJECT
from lca_wrench import backgrounds, engine, exiobase, flowmap, models, montecarlo, scenarios
from lca_wrench import service as s
from lca_wrench.api import app

BIO, EI, SC, MODEL = "Test EI biosphere", "ecoinvent-3.10-cutoff", "Test 2040 remind SSP2-NPi 2040", "Test Szenario Modell"
GWP = ("Test", "GWP")
CO2, CH4 = (BIO, "co2"), (BIO, "ch4")


def _proc(db, code, name, product, loc, unit, inputs=(), bio=()):
    exc = [{"input": (db, code), "amount": 1, "type": "production"}]
    exc += [{"input": (db, c), "amount": a, "type": "technosphere"} for c, a in inputs]
    exc += [{"input": f, "amount": a, "type": "biosphere"} for f, a in bio]
    return {(db, code): {"name": name, "reference product": product, "location": loc, "unit": unit, "type": "process",
                         "exchanges": exc}}


def _ei(db, elec_co2, steel_code="steel", heat=True):
    data = {}
    data.update(_proc(db, "elec", "market for electricity, low voltage", "electricity, low voltage", "CH", "kilowatt hour",
                      [(steel_code, 0.001)], [(CO2, elec_co2)]))
    data.update(_proc(db, steel_code, "steel production", "steel", "GLO", "kilogram", (), [(CO2, 2.0), (CH4, 0.01)]))
    if heat:
        data.update(_proc(db, "heat", "heat production", "heat", "CH", "megajoule", (), [(CO2, 0.07)]))
    return data


def _drop(*names):
    """Delete these databases, their flows first out of every method: EXIOBASE and REX add theirs to the project's
    climate methods, and left behind a method would name flows that are gone (it could not be written again)."""
    from lca_wrench import service

    for n in names:
        if n in bd.databases:
            service._strip_methods(n)
            del bd.databases[n]


def _bw2calc_score(node, method) -> float:
    """Plain bw2calc. Its LCA keeps the matrix files open while it lives; here it is gone before a test removes the
    database (Windows cannot delete an open file)."""
    lca = bc.LCA({node: 1}, method)
    lca.lci()
    lca.lcia()
    return lca.score


@pytest.fixture(scope="module")
def world():
    bd.projects.set_current(TEST_PROJECT)
    reg = models.registry.load()
    _drop(MODEL, SC, EI, BIO)
    b = bd.Database(BIO)
    b.register()
    b.write({CO2: {"name": "Carbon dioxide, fossil", "categories": ("air",), "unit": "kilogram", "type": "emission"},
             CH4: {"name": "Methane, fossil", "categories": ("air",), "unit": "kilogram", "type": "emission"}})
    m = bd.Method(GWP)
    m.register(unit="kg CO2-Eq")
    m.write([(CO2, 1.0), (CH4, 28.0)])
    for name, data in ((EI, _ei(EI, 0.1)), (SC, _ei(SC, 0.02, "steel-2040", heat=False))):
        d = bd.Database(name)
        d.register()
        d.write(data)
    meta = dict(bd.databases[SC])
    meta["lca_wrench"] = {"kind": "scenario"}
    bd.databases[SC] = meta
    bd.databases.flush()
    models.create_database(MODEL)
    dev = int(models.create_process(MODEL, "Device", "unit", "CH"))
    for code, amount in (("elec", 10.0), ("steel", 1.0), ("heat", 5.0)):
        models.add_exchange(dev, bd.get_node(database=EI, code=code).id, amount)
    engine.bump_background(TEST_PROJECT)
    yield dev
    bd.projects.set_current(TEST_PROJECT)
    backgrounds.set_choice("auto", [], models.roles())
    models.delete_database(MODEL)
    _drop(SC, EI, BIO, *[n for n in bd.databases if n.startswith(EI) or n.startswith("EXIOBASE")])
    if GWP in bd.methods:
        bd.Method(GWP).deregister()
    models.registry.save({**models.registry.load(), "backgrounds": reg.get("backgrounds", {})})
    engine.bump_background(TEST_PROJECT)


# Brightway keeps matrix values as float32: compared to about 1e-6
TODAY = 10 * (0.1 + 0.001 * 2.28) + 2.28 + 5 * 0.07  # 3.6528
Y2040 = 10 * (0.02 + 0.001 * 2.28) + 2.28 + 5 * 0.07  # heat has no counterpart: from today


def test_default_is_all_process_databases(world):
    roles = models.roles()
    assert backgrounds.kind(SC) == "scenario" and backgrounds.kind(EI) == "lci"
    ch = backgrounds.choice(roles)
    assert ch["mode"] == "auto" and EI in ch["databases"] and SC not in ch["databases"]
    S = models.system()
    assert S.score({world: 1}, GWP) == pytest.approx(TODAY, rel=1e-6) and S.substituted == 0
    # BAFU (sparse) and the small matrix (dense) side by side: one solver each
    assert S.bg.solver is not None and sorted(S.bg.solver.kinds) == ["dense", "sparse"]


def test_single_scenario_takes_the_counterparts(world):
    roles = models.roles()
    backgrounds.set_choice("single", [SC], roles)
    try:
        S = models.system()
        assert S.score({world: 1}, GWP) == pytest.approx(Y2040, rel=1e-6)
        assert S.substituted == 2 and S.pulled == [EI]  # electricity by code, steel by name; heat from today
        # a dataset of today, calculated on the scenario
        elec = bd.get_node(database=EI, code="elec")
        r = s.calculate(elec.id, 1, GWP)
        assert r["score"] == pytest.approx(0.02 + 0.001 * 2.28, rel=1e-6)
        assert r["counterpart"]["database"] == SC
        # the search shows the chosen background (and the models), not BAFU
        hits = s.search("steel production")
        assert hits and {h["database"] for h in hits} <= {SC, EI, MODEL}
        assert all(h["database"] != "BAFU-2025-v2" for h in s.search("electricity"))
        with pytest.raises(ValueError, match="Unsicherheitsrechnung"):
            s.monte_carlo_start([{"id": world, "amount": 1}], [GWP], n=20)
    finally:
        backgrounds.set_choice("auto", [], roles)


def test_working_copy_keeps_the_background_choice(world):
    """Regression: the copy reverted to "auto" and calculated on today's data instead of the chosen scenario."""
    roles = models.roles()
    backgrounds.set_choice("single", [SC], roles)
    name = None
    try:
        name = s.make_working_copy()
        assert bd.projects.current == name
        assert backgrounds.choice(models.roles()) == {"mode": "single", "databases": [SC]}
        assert models.system().score({world: 1}, GWP) == pytest.approx(Y2040, rel=1e-6)
        # a lognormal background amount set to 0: no distribution left (it sampled around the old amount);
        # undo brings the distribution back exactly
        exc = next(iter(bd.get_node(database=EI, code="elec").technosphere()))
        exc.update({"uncertainty type": 2, "loc": float(np.log(0.001)), "scale": 0.3})
        exc.save()
        eid = exc._document.id
        s.edit_exchange(eid, 0.0)
        e = next(iter(bd.get_node(database=EI, code="elec").technosphere()))
        assert e["amount"] == 0 and int(e.get("uncertainty type") or 0) == 0 and e.get("loc") is None
        s.undo_change(eid)
        e = next(iter(bd.get_node(database=EI, code="elec").technosphere()))
        assert e["amount"] == pytest.approx(0.001) and e["uncertainty type"] == 2 and e["scale"] == 0.3
        assert e["loc"] == pytest.approx(np.log(0.001)) and s.state()["changes"] == []
    finally:
        bd.projects.set_current(TEST_PROJECT)
        if name:
            s.remove_project(name)
            reg = models.registry.load()
            for key in ("copies", "backgrounds", "models"):
                reg.get(key, {}).pop(name, None)
            models.registry.save(reg)
        backgrounds.set_choice("auto", [], roles)


def test_reused_working_copy_name_is_not_served_from_the_cache(world):
    """Regression: a new copy with the name of a deleted, edited one returned the deleted copy's cached score."""
    names = []

    def drop(name):
        bd.projects.set_current(TEST_PROJECT)
        s.remove_project(name)
        reg = models.registry.load()
        for key in ("copies", "backgrounds", "models"):
            reg.get(key, {}).pop(name, None)
        models.registry.save(reg)

    try:
        names.append(s.make_working_copy())
        co2 = next(iter(bd.get_node(database=EI, code="elec").biosphere()))
        s.edit_exchange(co2._document.id, 10.0)
        assert models.system().score({world: 1}, GWP) > 50
        drop(names.pop())
        names.append(s.make_working_copy())
        assert models.system().score({world: 1}, GWP) == pytest.approx(TODAY, rel=1e-6)
    finally:
        for name in names:
            drop(name)
        bd.projects.set_current(TEST_PROJECT)


def test_combined_and_compare_per_item(world):
    roles = models.roles()
    st = backgrounds.set_choice("combined", [EI, SC], roles)
    assert st["mode"] == "combined" and st["databases"] == [EI, SC]
    assert models.system().score({world: 1}, GWP) == pytest.approx(TODAY, rel=1e-6)  # links as stored
    backgrounds.set_choice("auto", [], roles)
    # automatic: a model linked to the scenario stays on it (no counterpart taken from today)
    fut = int(models.create_process(MODEL, "Device 2040", "unit", "CH"))
    models.add_exchange(fut, bd.get_node(database=SC, code="elec").id, 10.0)
    S = models.system()
    assert S.score({fut: 1}, GWP) == pytest.approx(10 * (0.02 + 0.001 * 2.28), rel=1e-6)
    assert S.substituted == 0 and SC in S.pulled
    models.delete_process(fut)
    # automatic: a dataset of the scenario itself is the scenario's, not today's dataset of the same name (premise
    # keeps ecoinvent's datasets, so every one has that counterpart)
    sc_elec = bd.get_node(database=SC, code="elec").id
    assert models.system_for(sc_elec).score({sc_elec: 1}, GWP) == pytest.approx(0.02 + 0.001 * 2.28, rel=1e-6)
    assert s.activity(sc_elec, GWP)["calculated_alone"] == SC
    with TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"}) as c:
        items = [{"project": TEST_PROJECT, "id": str(world), "amount": 2},
                 {"project": TEST_PROJECT, "id": str(world), "amount": 2, "background": [SC]},
                 {"project": TEST_PROJECT, "id": str(sc_elec), "amount": 1}]
        r = c.post("/api/compare", json={"items": items, "method": list(GWP)}).json()
        assert [x["score"] for x in r] == pytest.approx([2 * TODAY, 2 * Y2040, 0.02 + 0.001 * 2.28], rel=1e-6)
        assert r[2]["used"] == [SC]
        st = c.post("/api/background", json={"mode": "single", "databases": [SC]}).json()
        assert st["background"]["mode"] == "single" and st["background"]["substituted"] == 2
        assert c.post("/api/background", json={"mode": "single", "databases": [EI, SC]}).status_code == 400
        c.post("/api/background", json={"mode": "auto"})


def _wait(c, job, limit=300):
    for _ in range(limit):
        st = c.get("/api/import/status", params={"id": job["id"]}).json()["job"]
        if st["state"] != "läuft":
            return st
        time.sleep(1)
    raise AssertionError("job did not end")


def test_premise_job_with_stand_in(world, monkeypatch):
    monkeypatch.setenv("LCA_WRENCH_PREMISE_PYTHON", sys.executable)
    monkeypatch.setenv("LCA_WRENCH_PREMISE_PATH", str(Path(__file__).parent / "fake_premise"))
    scenarios.forget_constants()
    names = [scenarios.scenario_name(EI, "remind", "TEST-50", y) for y in (2030, 2050)]
    try:
        with TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"}) as c:
            o = c.get("/api/import/options").json()
            assert o["premise"]["ei_versions"] == ["3.10"] and [x["name"] for x in o["premise_sources"]] == [EI]
            body = {"name": TEST_PROJECT, "source": "premise", "source_db": EI, "model": "remind", "pathway": "TEST-50",
                    "years": [2050, 2030], "key": "x" * 44}
            assert c.post("/api/import/start", json={**body, "key": ""}).status_code == 400  # no key
            assert c.post("/api/import/start", json={**body, "pathway": "nope"}).status_code == 400
            st = _wait(c, c.post("/api/import/start", json=body).json())
            assert st["state"] == "fertig", st
            assert all(n in bd.databases and backgrounds.kind(n) == "scenario" for n in names)
            # only what was asked for goes into the metadata, not what premise added to it (a path broke the
            # database list: bw2data then leaves databases.json empty)
            assert bd.databases[names[0]]["lca_wrench"]["scenario"] == {"model": "remind", "pathway": "TEST-50",
                                                                       "year": 2030, "source": EI}
            listing = json.loads((Path(bd.projects.dir) / "databases.json").read_text())
            assert names[0] in listing and listing[names[0]]["scratch"].endswith("premise")
            # the scenario halves electricity's emissions: the model on it
            roles = models.roles()
            backgrounds.set_choice("single", [names[1]], roles)
            elec = 10 * (0.05 + 0.001 * 2.28)
            assert models.system().score({world: 1}, GWP) == pytest.approx(elec + 2.28 + 0.35, rel=1e-6)
            backgrounds.set_choice("auto", [], roles)
            # a failing scenario leaves nothing behind
            n0 = set(bd.databases)
            st = _wait(c, c.post("/api/import/start", json={**body, "pathway": "TEST-FAIL"}).json())
            assert st["state"] == "fehler" and "on purpose" in st["error"] and set(bd.databases) == n0
            # failing after the databases are written: they are removed again, rows too, the list stays readable
            late = [scenarios.scenario_name(EI, "remind", "TEST-60-LATE", y) for y in (2030, 2050)]
            st = _wait(c, c.post("/api/import/start", json={**body, "pathway": "TEST-60-LATE"}).json())
            assert st["state"] == "fehler" and "after writing" in st["error"], st
            assert set(bd.databases) == n0
            assert set(json.loads((Path(bd.projects.dir) / "databases.json").read_text())) == n0
            from bw2data.backends import ActivityDataset
            assert not ActivityDataset.select().where(ActivityDataset.database << late).count()
    finally:
        _drop(*names)
        scenarios.forget_constants()



def test_premise_job_keeps_databases_made_meanwhile(world, monkeypatch, tmp_path):
    """The user keeps working while premise runs (the dialog says so). A database made meanwhile stays in
    databases.json when the job succeeds (the worker used to write back its stale copy) and is not deleted when the
    job fails (the cleanup used to remove every database newer than the job)."""
    monkeypatch.setenv("LCA_WRENCH_PREMISE_PYTHON", sys.executable)
    monkeypatch.setenv("LCA_WRENCH_PREMISE_PATH", str(Path(__file__).parent / "fake_premise"))
    monkeypatch.setenv("FAKE_PREMISE_GATE", str(tmp_path))
    scenarios.forget_constants()
    names = [scenarios.scenario_name(EI, "remind", "TEST-50", y) for y in (2030, 2050)]
    mine = {"TEST-50": "Mein Modell waehrend premise", "TEST-FAIL": "Mein Modell waehrend premise (Fehler)"}
    try:
        with TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"}) as c:
            body = {"name": TEST_PROJECT, "source": "premise", "source_db": EI, "model": "remind",
                    "years": [2050, 2030], "key": "x" * 44}
            for pathway, state in (("TEST-50", "fertig"), ("TEST-FAIL", "fehler")):
                for f in tmp_path.iterdir():
                    f.unlink()
                job = c.post("/api/import/start", json={**body, "pathway": pathway}).json()
                for _ in range(600):  # the worker has read the database list and is "running premise"
                    if (tmp_path / "ready").exists():
                        break
                    time.sleep(0.1)
                assert (tmp_path / "ready").exists()
                db = mine[pathway]
                with s.LOCK:
                    bd.Database(db).register()
                    bd.Database(db).write(_proc(db, "wp", "Waermepumpe", "heat", "CH", "megajoule"))
                (tmp_path / "go").touch()
                st = _wait(c, job)
                assert st["state"] == state, st
                listing = json.loads((Path(bd.projects.dir) / "databases.json").read_text())
                assert db in listing and db in bd.databases, (pathway, sorted(listing))
                assert len(bd.Database(db)) == 1
                if state == "fertig":
                    assert all(n in listing for n in names)
            assert all(d in bd.databases for d in mine.values())
    finally:
        _drop(*names, *mine.values())
        scenarios.forget_constants()


def test_premise_environment_has_the_apps_brightway():
    """What premise-requirements.txt pins and the app's lock has too is the same version: bw2data 4.7 there and 4.8
    in the app brought deepdiff 7.0.1, with two security issues, into the premise environment."""
    lock = {}
    for line in (Path(__file__).resolve().parent.parent / "requirements-lock.txt").read_text(encoding="utf-8").splitlines():
        if m := re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s\\;]+)", line):
            lock[re.sub(r"[-_.]+", "-", m[1]).lower()] = m[2]
    pins = scenarios.pins()
    shared = sorted(set(pins) & set(lock))
    assert {"bw2data", "bw2calc", "bw2io", "deepdiff"} <= set(shared)
    assert {n: pins[n] for n in shared} == {n: lock[n] for n in shared}


def test_outdated_premise_environment(tmp_path, monkeypatch):
    """An environment set up by an earlier LCA Wrench keeps its packages (the setup runs only while its Python is
    missing): outdated() lists what differs from premise-requirements.txt."""
    monkeypatch.delenv("LCA_WRENCH_PREMISE_PYTHON", raising=False)
    monkeypatch.setattr(scenarios, "ENV_DIR", tmp_path / ".premise-venv")
    assert scenarios.outdated() == []  # not set up
    py = scenarios.env_python()
    py.parent.mkdir(parents=True)
    py.write_bytes(b"")
    site = scenarios.ENV_DIR / ("Lib/site-packages" if os.name == "nt" else "lib/python3.12/site-packages")
    pins = scenarios.pins()

    def install(versions):
        shutil.rmtree(site, ignore_errors=True)
        for name, version in versions.items():
            info = site / f"{name.replace('-', '_')}-{version}.dist-info"
            info.mkdir(parents=True)
            (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n", encoding="utf-8")

    install({**pins, "bw2data": "4.7", "deepdiff": "7.0.1"})
    assert sorted(scenarios.outdated()) == [f"bw2data 4.7 → {pins['bw2data']}", f"deepdiff 7.0.1 → {pins['deepdiff']}"]
    install({n: v for n, v in pins.items() if n != "premise"})
    assert scenarios.outdated() == [f"premise – → {pins['premise']}"]
    install(pins)
    assert scenarios.outdated() == []
    install({**pins, "bw2data": "4.7"})
    monkeypatch.setenv("LCA_WRENCH_PREMISE_PYTHON", sys.executable)  # a Python of one's own: left as it is
    assert scenarios.outdated() == []


def test_premise_job_updates_an_outdated_environment_first(world, monkeypatch, tmp_path):
    """The next scenario job brings an outdated premise environment up to date before premise runs. If that fails,
    premise does not run and nothing is written."""
    monkeypatch.setenv("LCA_WRENCH_PREMISE_PYTHON", sys.executable)
    monkeypatch.setenv("LCA_WRENCH_PREMISE_PATH", str(Path(__file__).parent / "fake_premise"))
    monkeypatch.setattr(scenarios, "outdated", lambda: ["bw2data 4.7 → 4.8"])
    marker = tmp_path / "updated"
    update = ("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2]); "
              "print('the update says ' + sys.argv[2]); sys.exit(int(sys.argv[2]))")
    scenarios.forget_constants()
    names = [scenarios.scenario_name(EI, "remind", "TEST-50", y) for y in (2030, 2050)]
    try:
        with TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"}) as c:
            body = {"name": TEST_PROJECT, "source": "premise", "source_db": EI, "model": "remind", "pathway": "TEST-50",
                    "years": [2050, 2030], "key": "x" * 44}
            n0 = set(bd.databases)
            monkeypatch.setattr(scenarios, "update_command", lambda: [sys.executable, "-c", update, str(marker), "1"])
            st = _wait(c, c.post("/api/import/start", json=body).json())
            assert st["state"] == "fehler" and "the update says 1" in st["error"], st
            assert marker.read_text() == "1" and set(bd.databases) == n0
            monkeypatch.setattr(scenarios, "update_command", lambda: [sys.executable, "-c", update, str(marker), "0"])
            st = _wait(c, c.post("/api/import/start", json=body).json())
            assert st["state"] == "fertig", st
            assert marker.read_text() == "0" and all(n in bd.databases for n in names)
    finally:
        _drop(*names)
        scenarios.forget_constants()


def test_premise_offers_only_scenarios_in_its_archive(world, tmp_path, monkeypatch):
    """premise lists every pathway for every model, but its Zenodo archive has only some pairs (premise 2.5.2: no
    SSP2-Base at all, which failed with a 404). Offered are the pairs whose file is in the archive or on this computer."""
    pkg = tmp_path / "premise"
    (pkg / "iam").mkdir(parents=True)
    (pkg / "__init__.py").write_text("__version__ = (2, 5, 2)\n")
    (pkg / "utils.py").write_text(
        "def load_constants():\n"
        "    return {'SUPPORTED_EI_VERSIONS': ['3.10'], 'SUPPORTED_MODELS': ['remind', 'image', 'gcam'],\n"
        "            'SUPPORTED_PATHWAYS': ['SSP2-Base', 'SSP2-NPi', 'SSP2-M', 'SSP1-VLLO', 'SSP2-PkBudg500'],\n"
        "            'UNAVAILABLE_PATHWAYS': ['SSP2-PkBudg500']}\n")
    (pkg / "scenario_downloader.py").write_text(
        "ZENODO_IAM_SCENARIO_RECORD_ID = '123'\n"
        "def get_scenario_file_stems(model, pathway):\n"
        "    a, b = f'{model}_{pathway}', f\"{model}_{pathway.replace('-', '_')}\"\n"
        "    return (a, b) if model == 'image' and a != b else (a,)\n"
        "def get_scenario_url(model, pathway):\n"
        "    return f'https://zenodo.org/records/123/files/{get_scenario_file_stems(model, pathway)[-1]}.csv'\n")
    (pkg / "filesystem_constants.py").write_text(f"from pathlib import Path\nIAM_OUTPUT_DIR = Path({str(pkg / 'iam')!r})\n")
    (pkg / "iam" / "gcam_SSP2-Base.xlsx").write_text("")  # a scenario file of the user's own
    monkeypatch.setenv("LCA_WRENCH_PREMISE_PYTHON", sys.executable)
    monkeypatch.setenv("LCA_WRENCH_PREMISE_PATH", str(tmp_path))
    archive = {"remind_SSP2-NPi.csv", "remind_SSP1-VLLO.csv", "image_SSP2_M.csv", "image_SSP1_VLLO.csv",
               "image_SSP2-NPi.csv", "remind_SSP2-PkBudg500.csv"}  # image with hyphens: not premise's name for it
    monkeypatch.setattr(scenarios, "archive_files", lambda record: archive if record == "123" else None)
    scenarios.forget_constants()
    try:
        c = scenarios.constants()
        assert c["record"] == "123" and c["files"]["image"]["SSP2-M"] == "image_SSP2_M.csv"
        assert c["local"]["gcam"] == ["SSP2-Base"]
        assert scenarios.offered(c) == {"remind": ["SSP2-NPi", "SSP1-VLLO"], "image": ["SSP2-M", "SSP1-VLLO"],
                                        "gcam": ["SSP2-Base"]}
        with TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"}) as cl:
            o = cl.get("/api/import/options").json()
            assert o["premise_available"]["image"] == ["SSP2-M", "SSP1-VLLO"]
            body = {"name": TEST_PROJECT, "source": "premise", "source_db": EI, "model": "image", "pathway": "SSP2-Base",
                    "years": [2030], "key": "x" * 44}
            r = cl.post("/api/import/start", json=body)
            assert r.status_code == 400 and "SSP2-Base" in r.json()["detail"] and "SSP2-M, SSP1-VLLO" in r.json()["detail"]
        # archive not reachable: premise's own list, as before
        monkeypatch.setattr(scenarios, "archive_files", lambda record: None)
        assert scenarios.offered(c) is None
    finally:
        scenarios.forget_constants()
    err = "HTTPError: 404 Client Error: NOT FOUND for url: https://zenodo.org/records/22227290/files/image_SSP2_Base.csv"
    assert "image_SSP2_Base.csv" in scenarios.explain(err) and "Zenodo" in scenarios.explain(err)
    assert scenarios.explain("RuntimeError: other") == "RuntimeError: other"



# real UUIDs, matched in the flow mapping (lca_wrench/data/flowmaps): fossil CO2 and water, both to air
EI_CO2, EF_CO2 = "349b29d1-3e58-4c66-98b9-9d1a076efd2e", "08a91e70-3ddc-11dd-923d-0050c2490048"
EI_H2O, EF_H2O = "075e433b-4be4-448e-9510-9a5029c1ce94", "0342f5e5-b53e-4cec-9e67-fb197f24fff0"


def test_flow_mapping_fills_factors_across_flow_lists(world):
    """ecoinvent's methods are on its flow list, BAFU 2026 on EF 3.1's: on the other list a method finds no factor
    and gives 0. Through the flow mapping it gets the matched flows' factors, only for checked kinds of impact."""
    bd.projects.set_current(TEST_PROJECT)
    EIB, EFB, EIP, EFP = "Test flows ecoinvent", "Test flows EF", "Test process ecoinvent", "Test process EF"
    flow = lambda name, unit: {"name": name, "unit": unit, "type": "emission", "categories": ("air",)}  # noqa: E731
    GWP_EI, WATER_EI, GWP_EF = ("Test map", "climate change", "GWP100"), ("Test map", "water use", "m3"), ("Test EF", "Climate change")
    try:
        bd.Database(EIB).write({(EIB, EI_CO2): flow("Carbon dioxide, fossil", "kilogram"), (EIB, EI_H2O): flow("Water", "cubic meter")})
        bd.Database(EFB).write({(EFB, EF_CO2): flow("carbon dioxide (fossil)", "kilogram"), (EFB, EF_H2O): flow("Water", "cubic meter")})
        bd.Database(EIP).write(_proc(EIP, "p", "ei thing", "ei thing", "CH", "kilogram", bio=[((EIB, EI_CO2), 1.0), ((EIB, EI_H2O), 1.0)]))
        bd.Database(EFP).write(_proc(EFP, "p", "ef thing", "ef thing", "CH", "kilogram", bio=[((EFB, EF_CO2), 2.0), ((EFB, EF_H2O), 3.0)]))
        for m, data in ((GWP_EI, [((EIB, EI_CO2), 1.0)]), (WATER_EI, [((EIB, EI_H2O), 10.0)]), (GWP_EF, [((EFB, EF_CO2), 1.0)])):
            bd.Method(m).register(unit="x")
            bd.Method(m).write(data)
        engine.bump_background(TEST_PROJECT)
        assert (EIB, EFB) in [tuple(link[:2]) for link in flowmap.index().links]
        ei, ef = bd.get_node(database=EIP, code="p").id, bd.get_node(database=EFP, code="p").id
        assert models.system_for(ef).score({ef: 1}, GWP_EI) == pytest.approx(2.0)  # ecoinvent's factor on the EF flow
        assert models.system_for(ei).score({ei: 1}, GWP_EF) == pytest.approx(1.0)  # EF's factor on the ecoinvent flow
        assert models.system_for(ef).score({ef: 1}, WATER_EI) == 0.0  # water: never through the mapping
        assert models.system_for(ei).score({ei: 1}, GWP_EI) == pytest.approx(1.0)  # its own factors as they are
        with TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"}) as c:
            items = [{"project": TEST_PROJECT, "id": str(ef), "amount": 1}, {"project": TEST_PROJECT, "id": str(ei), "amount": 1}]
            r = c.post("/api/compare", json={"items": items, "method": list(GWP_EI)}).json()
            assert [x["coverage"] for x in r] == ["mapped", "native"] and r[0]["score"] == pytest.approx(2.0)
            cov = {tuple(m): how for m, how in r[0]["covering"]}
            assert cov[GWP_EI] == "mapped" and cov[GWP_EF] == "native" and WATER_EI not in cov
            r = c.post("/api/compare", json={"items": items, "method": list(WATER_EI)}).json()
            assert r[0]["coverage"] == "missing" and r[0]["missing"] == [EFB] and r[1]["coverage"] == "native"
            assert s.verify([{"id": ef, "amount": 1}], [GWP_EI, GWP_EF])["ok"]  # bw2calc plus the same factors
            draws = montecarlo.run_chunk(TEST_PROJECT, [(ef, 1.0)], [GWP_EI], 2, 1)  # no uncertainty: all alike
            assert draws[:, 0, 0] == pytest.approx([2.0, 2.0])
            assert c.get("/api/state").json()["flowmap"]["enabled"] is True
            assert c.post("/api/flowmap", json={"enabled": False}).json()["enabled"] is False
            r = c.post("/api/compare", json={"items": items, "method": list(GWP_EI)}).json()
            assert r[0]["coverage"] == "missing" and r[0]["score"] == 0.0
    finally:
        flowmap.set_enabled(True)
        for m in (GWP_EI, WATER_EI, GWP_EF):
            if m in bd.methods:
                bd.Method(m).deregister()
        _drop(EFP, EIP, EFB, EIB)
        engine.bump_background(TEST_PROJECT)


def test_flow_mapping_missing_file_does_not_stop_calculations(world, monkeypatch, tmp_path, caplog):
    """A new version copied over an older folder lost data/flowmaps on one PC: opening the default project then
    failed in engine.cvec. Without the file the mapping is empty and logged; methods and the index still work."""
    bd.projects.set_current(TEST_PROJECT)
    monkeypatch.setattr(flowmap, "MAPPING", tmp_path / "missing.json.gz")
    monkeypatch.setattr(flowmap, "_pairs", None)
    flowmap._index.clear()
    flowmap._dbs.clear()
    flowmap._added.clear()
    try:
        with caplog.at_level("ERROR", logger="lca_wrench"):
            assert flowmap.pairs() == []
        assert "Flow mapping not available" in caplog.text
        assert flowmap.index().links == []
        m = next(iter(bd.methods))
        assert flowmap.fills(m) == [] and flowmap.addition(m, [1, 2, 3]) is None
    finally:
        flowmap._pairs = None
        flowmap._index.clear()
        flowmap._dbs.clear()
        flowmap._added.clear()


def _exio_files(root: Path, extra: dict | None = None) -> Path:
    """A 2-region, 2-sector EXIOBASE in its own file format (as on Zenodo, unpacked); `extra` adds stressors
    {name: (unit, four values)}."""
    d = root / "IOT_2022_pxp"
    (d / "satellite").mkdir(parents=True)
    regions, sectors = ["AT", "AT", "DE", "DE"], ["Coal power (01)", "Services (02)", "Coal power (01)", "Services (02)"]
    A = [[0.05, 0.02, 0.01, 0.0], [0.10, 0.04, 0.0, 0.03], [0.02, 0.0, 0.06, 0.01], [0.0, 0.05, 0.08, 0.02]]
    lines = ["region\tsector\t" + "\t".join(regions), "region\tsector\t" + "\t".join(sectors)]
    lines += [f"{regions[i]}\t{sectors[i]}\t" + "\t".join(str(v) for v in A[i]) for i in range(4)]
    (d / "A.txt").write_text("\n".join(lines) + "\n")
    (d / "unit.txt").write_text("region\tsector\tunit\n" + "".join(f"{r}\t{n}\tM.EUR\n" for r, n in zip(regions, sectors)))
    (d / "x.txt").write_text("region\tsector\tindout\n" + "".join(f"{r}\t{n}\t1000\n" for r, n in zip(regions, sectors)))
    S = {"CO2 - combustion - air": [9e5, 1e4, 7e5, 2e4], "CH4 - combustion - air": [100, 10, 80, 5],
         "PFC - air": [0, 50, 0, 40], "Unknown stressor X": [1, 1, 1, 1]}
    units = {k: "kg CO2-eq" if k == "PFC - air" else "kg" for k in S}
    for k, (unit, vals) in (extra or {}).items():
        S[k], units[k] = vals, unit
    lines = ["stressor\t" + "\t".join(regions), "stressor\t" + "\t".join(sectors)]
    lines += [f"{k}\t" + "\t".join(str(v) for v in vals) for k, vals in S.items()]
    (d / "satellite" / "S.txt").write_text("\n".join(lines) + "\n")
    (d / "satellite" / "unit.txt").write_text("stressor\tunit\n" + "".join(f"{k}\t{units[k]}\n" for k in S))
    return d, np.array(A), S



def test_repair_rebuilds_an_empty_database_list(world, tmp_path):
    """A failed write leaves databases.json empty (bw2data swaps the file in anyway) and the project cannot be opened.
    repair.py rebuilds the list from the data: backends (EXIOBASE an IO table), dependencies, LCA Wrench's tags."""
    bd.projects.set_current(TEST_PROJECT)
    folder, _, _ = _exio_files(tmp_path)
    name = "EXIOBASE repair"
    gwp = bd.Method(GWP).load()
    listing = Path(bd.projects.dir) / "databases.json"
    try:
        exiobase.write(folder, name, BIO)
        engine.bump_background(TEST_PROJECT)
        model_score = models.system().score({world: 1}, GWP)
        serv = next(a for a in bd.Database(name) if a["name"] == "Services" and a["location"] == "AT")
        io_score = models.system_for(serv.id).score({serv.id: 1}, GWP)
        before = {n: (m.get("backend"), sorted(m.get("depends") or [])) for n, m in bd.databases.items()}
        listing.write_bytes(b"")
        with pytest.raises(ValueError):
            bd.projects.set_current(TEST_PROJECT)
        # the app says what is wrong and how to repair it, and does not start on it
        with pytest.raises(ValueError, match="lca_wrench.repair"):
            s.set_project(TEST_PROJECT)
        assert s.pick_start_project(TEST_PROJECT) != TEST_PROJECT
        from lca_wrench import repair

        with pytest.raises(SystemExit):  # nothing written without --write, and only into a broken list
            repair.rebuild(TEST_PROJECT, write=True, drop=("nope",), out=lambda *a: None)
        assert listing.read_bytes() == b""
        repair.rebuild(TEST_PROJECT, write=True, out=lambda *a: None)
        after = {n: (m.get("backend"), sorted(m.get("depends") or [])) for n, m in bd.databases.items()}
        assert after == before and before[name][0] == "iotable"
        assert backgrounds.kind(name) == "mrio" and backgrounds.kind(SC) == "scenario"
        engine.bump_background(TEST_PROJECT)
        assert models.system().score({world: 1}, GWP) == pytest.approx(model_score, rel=1e-9)
        assert models.system_for(serv.id).score({serv.id: 1}, GWP) == pytest.approx(io_score, rel=1e-9)
        assert list(listing.parent.glob("databases.json.broken-*"))
        with pytest.raises(SystemExit):  # a readable list is never overwritten
            repair.rebuild(TEST_PROJECT, write=True, out=lambda *a: None)
    finally:
        for f in listing.parent.glob("databases.json.broken-*"):
            f.unlink()
        if repair_needed := not listing.read_bytes():
            listing.write_text("{}")
        bd.projects.set_current(TEST_PROJECT)
        _drop(name)
        bd.Method(GWP).write(gwp)
        engine.bump_background(TEST_PROJECT)
        assert not repair_needed


def test_exiobase_import_dense_solver_and_hybrid(world, tmp_path):
    bd.projects.set_current(TEST_PROJECT)
    folder, A, S = _exio_files(tmp_path)
    name = "EXIOBASE test"
    before = bd.Method(GWP).load()
    try:
        info = exiobase.write(folder, name, BIO)
        assert info["sectors"] == 4 and info["left_out"] == ["Unknown stressor X"] and info["patched_methods"] >= 1
        assert backgrounds.kind(name) == "mrio" and models.roles()[name] == "background"
        engine.bump_background(TEST_PROJECT)
        roles = models.roles()
        backgrounds.set_choice("combined", [EI, name], roles)
        Sy = models.system()
        assert sorted(Sy.bg.solver.kinds) == ["dense", "dense"]
        serv = next(a for a in bd.Database(name) if a["name"] == "Services" and a["location"] == "AT")
        # by hand: h = c · S · (I - A)^-1 e  (CO2 1, CH4 28, PFC 1 after the patch)
        c = np.array([1.0, 28.0, 1.0])
        Sm = np.array([S["CO2 - combustion - air"], S["CH4 - combustion - air"], S["PFC - air"]])
        x = np.linalg.solve(np.eye(4) - A, np.eye(4)[1])
        want = float(c @ Sm @ x)
        assert Sy.score({serv.id: 1}, GWP) == pytest.approx(want, rel=1e-6)
        assert _bw2calc_score(serv, GWP) == pytest.approx(want, rel=1e-6)
        # before any model uses the table: search finds its sectors (also by "money"), and a sector outside the chosen
        # background is calculated on its table alone (data sheet, result)
        backgrounds.set_choice("auto", [], roles)
        assert name not in models.system().bg.dbs
        hits = {(h["database"], h["name"], h["location"]) for h in s.search("Services", unit="currency")}
        assert {(name, "Services", "AT"), (name, "Services", "DE")} <= hits
        sheet = s.activity(serv.id, GWP)
        assert sheet["calculated_alone"] == name and sheet["score"] == pytest.approx(want, rel=1e-6)
        assert sheet["technosphere"] and all(e["exchange"] is None for e in sheet["technosphere"])
        assert s.calculate(serv.id, 1.0, GWP)["score"] == pytest.approx(want, rel=1e-6)
        assert s.verify([{"id": serv.id, "amount": 1.0}], [GWP])["ok"]
        backgrounds.set_choice("combined", [EI, name], roles)
        assert s.activity(serv.id, GWP)["calculated_alone"] is None
        # hybrid: a model buying 0.001 million € of Austrian services and 1 kWh of electricity
        hyb = int(models.create_process(MODEL, "Hybrid", "unit", "CH"))
        models.add_exchange(hyb, serv.id, 0.001)
        models.add_exchange(hyb, bd.get_node(database=EI, code="elec").id, 1.0)
        assert models.system().score({hyb: 1}, GWP) == pytest.approx(0.001 * want + 0.10228, rel=1e-6)
        assert "currency" in s.search_options()["units"]
        # removing: refused while the model buys from it, and for databases LCA Wrench did not add
        with pytest.raises(ValueError):
            s.remove_background(name)
        with pytest.raises(ValueError):
            s.remove_background(EI)
        models.delete_process(hyb)
        backgrounds.set_choice("combined", [EI, name], roles)
        processed = Path(bd.Database(name).filepath_processed())
        st = s.remove_background(name)
        assert name not in bd.databases and name + " biosphere" not in bd.databases and not processed.exists()
        assert sorted(bd.Method(GWP).load()) == sorted(before)  # the factors the import added are gone again
        assert st["background"]["databases"] == [EI] and name not in st["background"]["used"]
        # databases from elsewhere (BAFU, ecoinvent) are never removable; SC only while it carries LCA Wrench's tag
        assert all(o["removable"] == backgrounds.removable(o["name"]) for o in st["background"]["options"])
        assert not any(o["removable"] for o in st["background"]["options"] if o["name"] != SC)
        backgrounds.set_choice("auto", [], models.roles())
        # the same as a job in its own process
        with TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"}) as cl:
            body = {"name": TEST_PROJECT, "source": "exiobase", "path": str(folder), "biosphere": BIO, "db_name": "EXIOBASE job"}
            assert cl.post("/api/import/start", json={**body, "biosphere": "nope"}).status_code == 400
            st = _wait(cl, cl.post("/api/import/start", json=body).json())
            assert st["state"] == "fertig", st
            assert st["result"]["sectors"] == 4 and "EXIOBASE job" in bd.databases
    finally:
        bd.Method(GWP).write(before)
        backgrounds.set_choice("auto", [], models.roles())
        _drop(name, name + " biosphere", "EXIOBASE job", "EXIOBASE job biosphere")
        os.environ.pop("LCA_WRENCH_PREMISE_PYTHON", None)


def test_exiobase_linked_to_the_ef_flows(world, tmp_path):
    """EXIOBASE linked to the EF 3.1 reference flows (BAFU 2026's ef-3.1-biosphere, other names than ecoinvent's):
    through the flow mapping ecoinvent ↔ EF 3.1, found by UUID. A flow without an EF counterpart in the list stays on
    EXIOBASE's own flow in its own unit (land in km², not scaled to m²). PFC and HFC count in the methods in "kg CO2 eq"
    (EF's spelling), not in the biogenic part."""
    bd.projects.set_current(TEST_PROJECT)
    by, _ = flowmap._by_source()
    co2 = by[("carbon dioxide, fossil", ("air", "unspecified"), "kg")]
    ch4 = by[("methane, fossil", ("air", "unspecified"), "kg")]
    ef, name = "Test ef-3.1-biosphere", "EXIOBASE EF test"
    ctx = ("Emissions", "Emissions to air", "Emissions to air, unspecified")
    _drop(ef, name, name + " biosphere")
    b = bd.Database(ef)
    b.register()
    b.write({(ef, co2["uuid"]): {"name": "Carbon Dioxide (fossil)", "categories": ctx, "unit": "kg", "type": "emission"},
             (ef, ch4["uuid"]): {"name": "Methane (fossil)", "categories": ctx, "unit": "kg", "type": "emission"}})
    total, biogenic = ("Test EF", "Climate change"), ("Test EF", "Climate change-Biogenic")
    for mt in (total, biogenic):
        bd.Method(mt).register(unit="kg CO2 eq")
    bd.Method(total).write([((ef, co2["uuid"]), 1.0), ((ef, ch4["uuid"]), 29.8)])
    bd.Method(biogenic).write([])
    folder, A, S = _exio_files(tmp_path, {"Cropland - Paddy rice": ("km2", [0.5, 0, 0.25, 0])})
    gwp = bd.Method(GWP).load()
    try:
        info = exiobase.write(folder, name, ef)
        # bw2io's table: every EXIOBASE flow of fossil CO2 or CH4 to air without sub-compartment (combustion, waste, …)
        assert info["mapped"] == info["linked"] >= 2 and info["own"] > 1000 and info["left_out"] == ["Unknown stressor X"]
        assert bd.Method(biogenic).load() == []
        serv = next(a for a in bd.Database(name) if a["name"] == "Services" and a["location"] == "AT")
        x = np.linalg.solve(np.eye(4) - A, np.eye(4)[1])
        Sm = np.array([S["CO2 - combustion - air"], S["CH4 - combustion - air"], S["PFC - air"]])
        want = float(np.array([1.0, 29.8, 1.0]) @ Sm @ x)
        engine.bump_background(TEST_PROJECT)
        assert models.system_for(serv.id).score({serv.id: 1}, total) == pytest.approx(want, rel=1e-6)
        assert _bw2calc_score(serv, total) == pytest.approx(want, rel=1e-6)
        rice = bd.get_node(database=name + " biosphere", code="Cropland - Paddy rice")
        coal = next(a for a in bd.Database(name) if a["name"] == "Coal power" and a["location"] == "AT")
        amounts = [e["amount"] for e in coal.biosphere() if e.input.id == rice.id]
        assert rice["unit"] == "square kilometer" and amounts == [pytest.approx(0.5)]
    finally:
        bd.Method(GWP).write(gwp)
        for mt in (total, biogenic):
            bd.Method(mt).deregister()
        _drop(name, name + " biosphere", ef)
        engine.bump_background(TEST_PROJECT)


def test_exiobase_from_a_file_chosen_in_the_browser(world, tmp_path):
    """A page does not get the path of a chosen file: the zip is copied to the server and imported from that copy,
    which goes once the import has worked. Year and table come from Zenodo's file name; a path with quotes (as
    Windows copies it) is still the path."""
    import shutil

    from lca_wrench import imports

    bd.projects.set_current(TEST_PROJECT)
    folder, _, _ = _exio_files(tmp_path / "files")
    archive = Path(shutil.make_archive(str(tmp_path / "IOT_2022_pxp"), "zip", folder.parent, folder.name))
    name = "EXIOBASE 3 2022 products"
    before = bd.Method(GWP).load()
    try:
        with TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"}) as cl:
            up = lambda fname, data: cl.post("/api/import/upload", params={"name": fname}, content=data)
            assert up("notes.txt", b"x").status_code == 400
            assert up("IOT_2022_pxp.zip", b"not a zip").status_code == 400 and not imports._uploads
            first = Path(up("IOT_2021_pxp.zip", archive.read_bytes()).json()["path"])
            r = up("IOT_2022_pxp.zip", archive.read_bytes())
            assert r.status_code == 200, r.text
            copy = Path(r.json()["path"])
            assert not first.parent.exists()  # another file chosen: the earlier copy goes
            assert copy.is_file() and copy.name == "IOT_2022_pxp.zip" and r.json()["size"] == archive.stat().st_size
            body = {"name": TEST_PROJECT, "source": "exiobase", "path": f'"{copy}"', "biosphere": BIO}
            st = _wait(cl, cl.post("/api/import/start", json=body).json())
            assert st["state"] == "fertig", st
            assert st["result"]["sectors"] == 4 and name in bd.databases
            assert not copy.parent.exists() and not imports._uploads  # imported: the copy is gone
            # a file of the user's own stays where it is
            _drop(name, name + " biosphere")
            bd.Method(GWP).write(before)
            st = _wait(cl, cl.post("/api/import/start", json={**body, "path": str(archive)}).json())
            assert st["state"] == "fertig", st
            assert archive.is_file() and name in bd.databases
    finally:
        bd.Method(GWP).write(before)
        backgrounds.set_choice("auto", [], models.roles())
        _drop(name, name + " biosphere")
        for d in imports._uploads:
            shutil.rmtree(d, ignore_errors=True)
        imports._uploads.clear()



def test_patching_leaves_a_method_naming_a_deleted_flow_as_it_was(world):
    """A method that names a flow whose database was deleted cannot be written again (Brightway processes it). The
    patch of EXIOBASE and REX leaves it as it was, rows and processed file, so it still calculates; a failed write
    would have left an empty processed file behind and every calculation with the method failing."""
    from lca_wrench import exiobase

    bd.projects.set_current(TEST_PROJECT)
    gone, mt, ok = "zz gone flows", ("zz Patch", "dangling", "kg CO2-eq"), ("zz Patch", "fine", "kg CO2-eq")
    _drop(gone)
    bd.Database(gone).write({(gone, "x"): {"name": "x", "unit": "kg", "type": "emission", "categories": ("air",)}})
    node = bd.get_node(database=EI, code="elec")
    try:
        for m_ in (mt, ok):
            bd.Method(m_).register(unit="kg CO2-eq")
        bd.Method(mt).write([(CO2, 1.0), ((gone, "x"), 5.0)])
        bd.Method(ok).write([(CO2, 1.0)])
        score = _bw2calc_score(node, mt)
        processed = Path(bd.Method(mt).filepath_processed())
        before = processed.read_bytes()
        del bd.databases[gone]  # the method names a flow that is gone now
        rows = bd.Method(mt).load()
        assert exiobase.add_factors(mt, [(CH4, 25.0)]) is None
        assert bd.Method(mt).load() == rows and processed.read_bytes() == before
        assert _bw2calc_score(node, mt) == pytest.approx(score)
        ok_rows = bd.Method(ok).load()
        assert exiobase.add_factors(ok, [(CH4, 25.0)]) == ok_rows  # the earlier rows
        got = {(r[0] if isinstance(r[0], int) else bd.get_id(r[0])): r[1] for r in bd.Method(ok).load()}
        assert got == {bd.get_id(CO2): 1.0, bd.get_id(CH4): 25.0}
    finally:
        _drop(gone)
        for m_ in (mt, ok):
            if m_ in bd.methods:
                bd.Method(m_).deregister()

def _rex_files(root: Path) -> tuple[Path, dict]:
    """A small REX in its own file format (MATLAB 7.3: HDF5, sparse matrices as data/ir/jc) with REX's labels: six
    sectors with output in Austria and Brazil, one without output but with inputs (bought by AT 0), and one without
    either (bought by BR 1). Returns the folder and the sectors' numbers."""
    import h5py
    import scipy.sparse as sps

    from lca_wrench import rex

    lab = rex.labels()
    k, n = len(lab["sectors"]), len(lab["countries"]) * len(lab["sectors"])
    br = [c for c, _iso in lab["countries"]].index("Brazil")
    num = {"AT0": 0, "AT1": 1, "AT2": 2, "BR0": br * k, "BR1": br * k + 1, "BR2": br * k + 2,
           "AT5": 5, "AT6": 6}  # AT5: no output, inputs; AT6: neither
    A = sps.lil_matrix((n, n))
    coef = {("AT1", "AT0"): 0.2, ("BR0", "AT0"): 0.1, ("AT2", "AT0"): 0.0004, ("AT5", "AT0"): 0.05,
            ("AT0", "AT1"): 0.05, ("BR2", "AT1"): 0.3, ("BR1", "BR0"): 0.25, ("AT6", "BR1"): 0.1,
            ("BR0", "BR1"): 0.4, ("BR2", "BR2"): 0.1, ("AT0", "BR2"): 0.02, ("AT1", "AT5"): 0.3,
            ("BR0", "AT2"): 0.9, ("BR1", "AT2"): 0.6}  # AT2: inputs worth 1.5 times its output
    for (i, j), a in coef.items():
        A[num[i], num[j]] = a
    x = sps.lil_matrix((n, 1))
    E = sps.lil_matrix((9, n))
    for key, out in (("AT0", 100.0), ("AT1", 50.0), ("AT2", 1.0), ("BR0", 80.0), ("BR1", 60.0), ("BR2", 40.0)):
        x[num[key], 0] = out
        for q in range(9):
            E[q, num[key]] = out * (q + 1) * (1 + num[key] % 7) * (10.0 if q == 1 else 1.0)
    d = root / "Year_2015_RMRIO"
    d.mkdir(parents=True)

    def write(name, M):
        M = sps.csc_matrix(M)
        with h5py.File(d / f"{name}.mat", "w") as h:
            g = h.create_group(name)
            g.attrs["MATLAB_class"] = np.bytes_(b"double")
            g.attrs["MATLAB_sparse"] = np.uint64(M.shape[0])
            g.create_dataset("data", data=M.data.astype(np.float64), compression="gzip")
            g.create_dataset("ir", data=M.indices.astype(np.uint64), compression="gzip")
            g.create_dataset("jc", data=M.indptr.astype(np.uint64), compression="gzip")

    write("A_RMRIO", A)
    write("TotalOut_RMRIO", x)
    write("Ext_RMRIO", E)
    return d, {"num": num, "A": A.tocsc(), "x": x.toarray().ravel(), "E": E.toarray()}


def test_rex_footprints_main_inputs_and_remainder(world, tmp_path):
    """REX: every sector's footprint s (I - A)^-1; its main inputs (1 % of a footprint) and the remainder make
    that footprint in the app's own calculation (to the 7 digits Brightway stores); climate counts in the other kg CO2-eq methods too; removing
    REX takes its methods and those factors away again."""
    pytest.importorskip("h5py")
    from lca_wrench import rex, sectors

    bd.projects.set_current(TEST_PROJECT)
    folder, f = _rex_files(tmp_path)
    num, A, x, E = f["num"], f["A"], f["x"], f["E"]
    b = rex.build(folder)
    used = list(b["used"])
    assert sorted(used) == sorted(num[k] for k in ("AT0", "AT1", "AT2", "BR0", "BR1", "BR2", "AT5"))  # not AT6
    Au = A[used][:, used].toarray()
    s_ = np.where(x[used] > 0, E[:, used] / np.where(x[used] > 0, x[used], 1), 0)
    want = s_ @ np.linalg.inv(np.eye(len(used)) - Au)
    assert np.allclose(b["m"], want, rtol=1e-6)
    at0 = used.index(num["AT0"])
    kept = set(b["rows"][b["cols"] == at0])
    assert used.index(num["AT1"]) in kept and used.index(num["BR0"]) in kept
    assert used.index(num["AT2"]) not in kept  # 0.04 % of each footprint: in the remainder
    assert used.index(num["AT5"]) not in kept  # no output, no process: in the remainder
    assert b["inflated"][used.index(num["AT2"])] and not b["inflated"][at0]
    name, gwp0 = "REX test", bd.Method(GWP).load()
    climate = ("REX", "Climate change", "kg CO2-Eq")
    try:
        info = rex.write(folder, name, 2015, str(folder))
        assert info["sectors"] == 6 and info["countries"] == 2 and info["methods"] == 9 and info["patched_methods"] >= 1
        assert backgrounds.kind(name) == "mrio" and models.roles()[name] == "background"
        engine.bump_background(TEST_PROJECT)
        everything = list(bd.Database(name))
        acts = {(a["location"], a["name"]): a for a in everything if a["unit"] == rex.UNIT}
        sec = rex.labels()["sectors"]
        assert set(acts) == {("AT", sec[0]), ("AT", sec[1]), ("AT", sec[2]), ("BR", sec[0]), ("BR", sec[1]),
                             ("BR", sec[2])}
        # the rest of blue water and land by origin country: processes of their own, not linked to the project's flows
        origin = [a for a in everything if a["unit"] != rex.UNIT]
        assert info["origin_processes"] == len(origin) > 0 and info["linked"] == {}
        assert {a["name"] for a in origin} == {"Blue water consumption" + rex.REST, "Land use" + rex.REST}
        assert {a["location"] for a in origin} <= {"AT", "BR", rex.OTHER}
        assert all(a["unit"] == "M.EUR" for a in acts.values()) and "inflated" in acts[("AT", sec[2])]["comment"]
        for (loc, nm), a in acts.items():
            j = used.index(num[f"{loc}{sec.index(nm)}"])
            for q, (_k, _f, _u, scale, _t, mt) in enumerate(rex.INDICATORS):
                got = models.system_for(a.id).score({a.id: 1}, mt)
                # Brightway stores its matrices in single precision: 7 digits
                assert got == pytest.approx(b["m"][q, j] * scale, rel=1e-6), (loc, nm, mt)
            assert models.system_for(a.id).score({a.id: 1}, GWP) == pytest.approx(b["m"][1, j], rel=1e-6)
        # a model buying from REX: its climate result in the project's method; the main inputs show in the sheet
        hyb = int(models.create_process(MODEL, "Hybrid REX", "unit", "CH"))
        models.add_exchange(hyb, acts[("BR", sec[0])].id, 0.001)
        backgrounds.set_choice("combined", [EI, name], models.roles())
        assert models.system().score({hyb: 1}, climate) == pytest.approx(0.001 * b["m"][1, used.index(num["BR0"])],
                                                                         rel=1e-6)
        sheet = s.activity(acts[("AT", sec[0])].id, climate)
        names = {e["name"] for e in sheet["technosphere"]}
        assert names - {o["name"] for o in origin} == {sec[1], sec[0]}  # AT1 and BR0 (same industry name)
        # "Other database": a Brazilian dataset finds the Brazilian sector, not a rest-of-world region; the processes
        # by origin country are no sectors
        rows = {a.id: {"name": a["name"], "location": a["location"], "volume": a.get("production volume")}
                for a in everything}
        S = sectors.Sectors(rows)
        assert S.system == "ixi" and S._in_regions(S.by_code[next(iter(S.by_code))], ["BR"])
        assert S.locations == {"AT", "BR"}
        models.delete_process(hyb)
        backgrounds.set_choice("auto", [], models.roles())
        st = s.remove_background(name)
        assert name not in bd.databases and name + " biosphere" not in bd.databases
        assert climate not in bd.methods and sorted(bd.Method(GWP).load()) == sorted(gwp0)
        assert name not in st["background"]["used"]
    finally:
        bd.Method(GWP).write(gwp0)
        backgrounds.set_choice("auto", [], models.roles())
        _drop(name, name + " biosphere")
        for mt in [m for m in bd.methods if m[0] == "REX"]:
            bd.Method(mt).deregister()



REX_LINK = "zz REX linked flows"
REX_REG = {"blue_water": ("zz REX regional", "Water"), "land": ("zz REX regional", "Land")}
REX_CF = {"blue_water": (1.0, {"AT": 3.0, "BR": 7.0}), "land": (0.5, {"AT": 2.0, "BR": 5.0})}  # normal, by country


def test_rex_water_and_land_by_origin_country(world, tmp_path, monkeypatch):
    """REX linked to the project's water and land flows: each sector's own at its place, the rest of its supply chain
    from processes by origin country. With every origin country on its own, a method with factors by location gives
    the exact result, the sum over the countries c of CF_c M_c (M_c: the footprint of what arises in c, from
    (I - A)^-1 here), and REX's own methods still give REX's footprints. With a high threshold the smaller countries
    come from "other countries" (GLO), with the method's normal factor."""
    pytest.importorskip("h5py")
    from lca_wrench import rex, sectors

    bd.projects.set_current(TEST_PROJECT)
    folder, f = _rex_files(tmp_path)
    num, A, x, E = f["num"], f["A"], f["x"], f["E"]
    lab = rex.labels()
    sec = lab["sectors"]
    names = ("REX linked", "REX linked GLO")
    _drop(*names, *(n + " biosphere" for n in names), REX_LINK)
    bd.Database(REX_LINK).write({
        (REX_LINK, "water"): {"name": rex.BY_ORIGIN["blue_water"][0], "categories": rex.BY_ORIGIN["blue_water"][1],
                              "unit": "cubic meter", "type": "natural resource"},
        (REX_LINK, "land"): {"name": rex.BY_ORIGIN["land"][0], "categories": rex.BY_ORIGIN["land"][1],
                             "unit": "square meter-year", "type": "natural resource"},
    })
    flow = {"blue_water": bd.get_node(database=REX_LINK, code="water").id,
            "land": bd.get_node(database=REX_LINK, code="land").id}
    for key, mt in REX_REG.items():
        normal, by = REX_CF[key]
        m = bd.Method(mt)
        m.register(unit="test")
        m.write([(flow[key], normal)] + [(flow[key], v, loc) for loc, v in by.items()])
    gwp0 = bd.Method(GWP).load()
    q = {key: i for i, (key, *_r) in enumerate(rex.INDICATORS)}
    scale = {key: rex.INDICATORS[q[key]][3] for key in REX_REG}

    def sectors_of(name):
        return [(a, used.index(num[f"{a['location']}{sec.index(a['name'])}"]))
                for a in bd.Database(name) if a["unit"] == rex.UNIT]

    try:
        # exact: what arises in each country, through the whole table
        b = rex.build(folder)
        used = list(b["used"])
        n = len(used)
        L = np.linalg.inv(np.eye(n) - A[used][:, used].toarray())
        xs = x[used]
        s_ = np.where(xs > 0, E[:, used] / np.where(xs > 0, xs, 1), 0)
        ctry = np.array([lab["countries"][u // len(sec)][1] for u in used])
        exact = {key: scale[key] * sum(cf * ((s_[q[key]] * (ctry == iso)) @ L) for iso, cf in REX_CF[key][1].items())
                 for key in REX_REG}
        info = rex.write(folder, names[0], 2015, str(folder), biosphere=REX_LINK)
        assert info["linked"] == {"blue_water": REX_LINK, "land": REX_LINK}
        engine.bump_background(TEST_PROJECT)
        for a, j in sectors_of(names[0]):
            S = models.system_for(a.id)
            for key, mt in REX_REG.items():
                assert S.score({a.id: 1}, mt) == pytest.approx(exact[key][j], rel=1e-5), (a["location"], a["name"])
                assert S.score({a.id: 1}, rex.INDICATORS[q[key]][5]) == pytest.approx(
                    b["m"][q[key], j] * scale[key], rel=1e-6)  # REX's own: the rest counted once

        # ORIGIN 90 %: a country below that comes from "other countries", with the normal factor
        monkeypatch.setattr(rex, "ORIGIN", 0.9)
        b2 = rex.build(folder)
        rex.write(folder, names[1], 2015, str(folder), biosphere=REX_LINK)
        engine.bump_background(TEST_PROJECT)
        everything = list(bd.Database(names[1]))
        glo = [a for a in everything if a["location"] == rex.OTHER]
        assert glo and {a["REX country"] for a in glo} == {"other countries"}
        rows = {a.id: {"name": a["name"], "location": a["location"], "volume": a.get("production volume")}
                for a in everything}
        assert sectors.Sectors(rows).locations == {"AT", "BR"}  # GLO is no place of the table's sectors
        K = np.zeros((n, n))
        K[b2["rows"], b2["cols"]] = b2["coef"]
        mine = sectors_of(names[1])
        for key, mt in REX_REG.items():
            normal, by = REX_CF[key]
            o = b2["origins"][key]
            d = np.array([by[c] for c in ctry]) * s_[q[key]] + normal * o["other"]
            np.add.at(d, o["sector"], o["amount"] * np.array([by[lab["countries"][c][1]] for c in o["country"]]))
            z = scale[key] * np.linalg.solve(np.eye(n) - K.T, d)  # z_j = d_j + sum of the kept a_ij z_i
            assert not np.allclose(z, exact[key], rtol=1e-3)  # some of it at the normal factor now
            for a, j in mine:
                S = models.system_for(a.id)
                assert S.score({a.id: 1}, mt) == pytest.approx(z[j], rel=1e-5), (a["location"], a["name"], key)
    finally:
        bd.Method(GWP).write(gwp0)
        backgrounds.set_choice("auto", [], models.roles())
        _drop(*names, *(n + " biosphere" for n in names), REX_LINK)
        for mt in [m for m in bd.methods if m[0] in ("REX", "zz REX regional")]:
            bd.Method(mt).deregister()

def test_rex_import_job_from_a_zip(world, tmp_path):
    """REX as a job in its own process, from the zip as on Zenodo (unpacked into a temporary folder); refused when the
    file is not there or the database exists."""
    pytest.importorskip("h5py")
    import shutil

    bd.projects.set_current(TEST_PROJECT)
    folder, _f = _rex_files(tmp_path / "src")
    archive = Path(shutil.make_archive(str(tmp_path / "Year_2015_RMRIO"), "zip", folder.parent, folder.name))
    gwp0 = bd.Method(GWP).load()
    try:
        with TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"}) as cl:
            body = {"name": TEST_PROJECT, "source": "rex", "path": str(archive)}
            assert cl.post("/api/import/start", json={**body, "path": str(tmp_path / "nope.zip")}).status_code == 400
            assert cl.post("/api/import/start", json={**body, "biosphere": "no such flows"}).status_code == 400
            st = _wait(cl, cl.post("/api/import/start", json={**body, "biosphere": BIO}).json())
            assert st["state"] == "fertig", st
            r = st["result"]
            assert r["linked"] == {}  # the test's flow list has neither water nor land: nothing to link
            assert r["database"] == "REX 2015" and r["sectors"] == 6 and r["countries"] == 2 and r["inflated"] == 1
            assert "REX 2015" in bd.databases and "REX 2015 biosphere" in bd.databases
            assert cl.post("/api/import/start", json=body).status_code == 400  # exists already
            assert cl.get("/api/import/options").json()["rex"] is True
    finally:
        bd.Method(GWP).write(gwp0)
        _drop("REX 2015", "REX 2015 biosphere")
        for mt in [m for m in bd.methods if m[0] == "REX"]:
            bd.Method(mt).deregister()


def test_other_database_scores_a_scenario_not_in_the_calculation(world):
    """"Other database" with a premise scenario: the scenario is not part of the calculation (automatic background),
    its datasets are scored on its own database, not as 0."""
    from lca_wrench import crosswalk as cw

    bd.projects.set_current(TEST_PROJECT)
    backgrounds.set_choice("auto", [], models.roles())
    assert SC not in models.system().bg.dbs
    res = cw.compare(world, 1.0, GWP, TEST_PROJECT, SC)
    rows = {r["code"]: r for r in res["rows"]}
    elec_2040 = 0.02 + 0.001 * 2.28
    assert rows["elec"]["origin"] == "code" and rows["elec"]["score_b"] == pytest.approx(10 * elec_2040, rel=1e-5)
    assert rows["steel"]["origin"] == "exact"  # new code in the scenario, same name, product, location and unit
    assert rows["steel"]["match"]["code"] == "steel-2040" and rows["steel"]["score_b"] == pytest.approx(2.28, rel=1e-5)
    assert res["b"]["score"] == pytest.approx(10 * elec_2040 + 2.28, rel=1e-5)  # heat has no counterpart there
    # one level down: the scenario's electricity, with its own inputs
    tr = cw.trace(bd.get_node(database=EI, code="elec").id, "elec", 10.0, 10.0, GWP, TEST_PROJECT, SC, list(GWP))
    assert tr["b"]["score"] == pytest.approx(10 * elec_2040, rel=1e-5)


def test_other_database_exiobase_proxy_sectors(world, tmp_path):
    """"Other database" with EXIOBASE: a dataset gets its proxy sector through its ISIC class (Peng & Pfister 2023)
    in the region of its location, and its amount in money through its price; without a price it waits for one."""
    from lca_wrench import crosswalk as cw
    from lca_wrench import sectors

    bd.projects.set_current(TEST_PROJECT)
    folder, _, _ = _exio_files(tmp_path)
    exio, src = "EXIOBASE proxy", "Test ISIC db"
    gwp = bd.Method(GWP).load()
    isic = [("ISIC rev.4 ecoinvent", "3510:Electric power generation, transmission and distribution")]
    try:
        exiobase.write(folder, exio, BIO)
        _drop(src)
        db = bd.Database(src)
        db.register()
        db.write({
            (src, "coal-de"): {"name": "electricity production, hard coal", "reference product": "electricity, high voltage",
                               "location": "DE", "unit": "kilowatt hour", "type": "process", "classifications": isic,
                               "exchanges": [{"input": (src, "coal-de"), "amount": 1, "type": "production",
                                              "properties": {"price": {"amount": 0.08, "unit": "EUR2005"}}},
                                             {"input": CO2, "amount": 1.0, "type": "biosphere"}]},
            (src, "coal-at"): {"name": "electricity production, hard coal", "reference product": "electricity, high voltage",
                               "location": "AT", "unit": "kilowatt hour", "type": "process", "classifications": isic,
                               "exchanges": [{"input": (src, "coal-at"), "amount": 1, "type": "production"},
                                             {"input": CO2, "amount": 1.0, "type": "biosphere"}]},
        })
        engine.bump_background(TEST_PROJECT)
        backgrounds.set_choice("auto", [], models.roles())
        assert sectors.regions_for("DE") == ["DE"] and "DE" in sectors.regions_for("RER")
        assert sectors.sectors_for_isic("35101") == sectors.sectors_for_isic("3510")  # coarsened
        unit = engine.alone(exio)
        coal = {a["location"]: a.id for a in bd.Database(exio) if a["name"] == "Coal power"}
        s_coal_de = unit.score({coal["DE"]: 1}, GWP)
        assert s_coal_de > 0

        node = bd.get_node(database=src, code="coal-de").id
        res = cw.compare(node, 1000.0, GWP, TEST_PROJECT, exio)
        (row,) = res["rows"]
        assert row["proxy"] == "isic" and row["origin"] == "auto" and row["quality"] == "good"
        assert (row["match"]["name"], row["match"]["location"]) == ("Coal power", "DE")
        assert row["match"]["factor"] == pytest.approx(0.08e-6) and row["price"] == pytest.approx(0.08)
        assert row["score_b"] == pytest.approx(1000 * 0.08e-6 * s_coal_de, rel=1e-6)

        # no price in the dataset: the sector is shown, the score waits for the user's price
        node_at = bd.get_node(database=src, code="coal-at").id
        (row,) = cw.compare(node_at, 1000.0, GWP, TEST_PROJECT, exio)["rows"]
        assert row["match"] is None and row["problem"] == "price" and row["pending"]["location"] == "AT"
        assert "score_b" not in row
        with pytest.raises(ValueError):
            cw.choose(src, "coal-at", exio, row["pending"]["code"], price=0)
        cw.choose(src, "coal-at", exio, row["pending"]["code"], price=0.1)
        (row,) = cw.compare(node_at, 1000.0, GWP, TEST_PROJECT, exio)["rows"]
        s_coal_at = unit.score({coal["AT"]: 1}, GWP)
        assert row["origin"] == "user" and row["score_b"] == pytest.approx(1000 * 0.1e-6 * s_coal_at, rel=1e-6)
        exported = cw.export_mapping(src, exio)["replace"]
        assert exported[0]["conversion_factor"] == pytest.approx(0.1e-6)
        # search: the sectors in money can be picked for a dataset in kWh
        hits = cw.search(TEST_PROJECT, exio, "coal power", unit="kilowatt hour")
        assert hits and all(h["convertible"] for h in hits)
    finally:
        reg = models.registry.load()
        reg.get("matches", {}).pop(cw._pair(src, exio), None)
        models.registry.save(reg)
        bd.projects.set_current(TEST_PROJECT)
        _drop(src, exio, exio + " biosphere")
        bd.Method(GWP).write(gwp)
        engine.bump_background(TEST_PROJECT)


def test_move_model_onto_exiobase_with_prices(world, tmp_path):
    """A model moved onto EXIOBASE (relink.py): a proxy sector moves once confirmed, with the dataset's price or the
    user's; one confirmed without any price stays; the copy in million euro gives what "Other database" gives."""
    from lca_wrench import crosswalk as cw
    from lca_wrench import relink

    bd.projects.set_current(TEST_PROJECT)
    folder, _, _ = _exio_files(tmp_path)
    exio, src, model = "EXIOBASE move", "Test ISIC move", "Test EXIOBASE Modell"
    copy = f"{model} [{exio}]"
    gwp = bd.Method(GWP).load()
    isic = [("ISIC rev.4 ecoinvent", "3510:Electric power generation, transmission and distribution")]

    def coal(code, loc, price=None):
        prod = {"input": (src, code), "amount": 1, "type": "production"}
        if price:
            prod["properties"] = {"price": {"amount": price, "unit": "EUR2005"}}
        return {(src, code): {"name": "electricity production, hard coal", "reference product": "electricity, high voltage",
                              "location": loc, "unit": "kilowatt hour", "type": "process", "classifications": isic,
                              "exchanges": [prod, {"input": CO2, "amount": 1.0, "type": "biosphere"}]}}

    try:
        exiobase.write(folder, exio, BIO)
        _drop(src)
        db = bd.Database(src)
        db.register()
        db.write({**coal("coal-de", "DE", 0.08), **coal("coal-at", "AT")})
        engine.bump_background(TEST_PROJECT)
        backgrounds.set_choice("auto", [], models.roles())
        models.create_database(model)
        dev = int(models.create_process(model, "Server", "unit", "DE"))
        models.add_exchange(dev, bd.get_node(database=src, code="coal-de").id, 1000.0)
        models.add_exchange(dev, bd.get_node(database=src, code="coal-at").id, 500.0)
        rows = {r["code"]: r for r in relink.plan(model, exio)["inputs"]}
        assert {r["status"] for r in rows.values()} == {"stay"}  # proxy sectors are suggestions: confirmed first
        assert rows["coal-de"]["reason"] == rows["coal-at"]["reason"] == "suggestion"
        for code in ("coal-de", "coal-at"):
            cw.choose(src, code, exio, rows[code]["match"]["code"])
        rows = {r["code"]: r for r in relink.plan(model, exio)["inputs"]}
        assert rows["coal-de"]["status"] == "move" and rows["coal-de"]["factor"] == pytest.approx(0.08e-6)
        assert rows["coal-at"]["status"] == "stay" and rows["coal-at"]["reason"] == "price"
        cw.choose(src, "coal-at", exio, rows["coal-at"]["match"]["code"], price=0.1)
        res = cw.compare(dev, 1.0, GWP, TEST_PROJECT, exio)
        r = relink.move(model, exio, node_id=dev, method=GWP)
        assert r["database"] == copy and r["counts"]["move"] == 2 and r["stays"] == []
        moved = next(iter(bd.Database(copy)))
        assert sorted(e["amount"] for e in moved.technosphere()) == pytest.approx(sorted([1000 * 0.08e-6, 500 * 0.1e-6]))
        assert {e.input["database"] for e in moved.technosphere()} == {exio}
        c = r["check"]
        assert c["ok"] and c["score"] == pytest.approx(res["b"]["score"], rel=1e-6) and c["stayed"] == 0
        models.undo()
        assert copy not in bd.databases
    finally:
        reg = models.registry.load()
        reg.get("matches", {}).pop(cw._pair(src, exio), None)
        models.registry.save(reg)
        bd.projects.set_current(TEST_PROJECT)
        for name in (copy, model):
            if name in bd.databases:
                models.delete_database(name)
        _drop(src, exio, exio + " biosphere")
        bd.Method(GWP).write(gwp)
        engine.bump_background(TEST_PROJECT)


def _exio_named(root: Path, system: str, names: list[str], volumes: dict | None = None) -> Path:
    """An EXIOBASE table in its file format with real sector names (industries or products), regions CH and DE."""
    d = root / f"IOT_2022_{system}"
    (d / "satellite").mkdir(parents=True)
    regions = [r for r in ("CH", "DE") for _ in names]
    sectors = names * 2
    n = len(sectors)
    A = [[0.01 if i != j else 0.02 for j in range(n)] for i in range(n)]
    lines = ["region\tsector\t" + "\t".join(regions), "region\tsector\t" + "\t".join(sectors)]
    lines += [f"{regions[i]}\t{sectors[i]}\t" + "\t".join(str(v) for v in A[i]) for i in range(n)]
    (d / "A.txt").write_text("\n".join(lines) + "\n")
    (d / "unit.txt").write_text("region\tsector\tunit\n" + "".join(f"{r}\t{s}\tM.EUR\n" for r, s in zip(regions, sectors)))
    vol = volumes or {}
    (d / "x.txt").write_text("region\tsector\tindout\n" + "".join(
        f"{r}\t{s}\t{vol.get((r, s), 1000)}\n" for r, s in zip(regions, sectors)))
    co2 = [1e5 * (k + 1) for k in range(n)]
    (d / "satellite" / "S.txt").write_text("stressor\t" + "\t".join(regions) + "\nstressor\t" + "\t".join(sectors)
                                           + "\nCO2 - combustion - air\t" + "\t".join(str(v) for v in co2) + "\n")
    (d / "satellite" / "unit.txt").write_text("stressor\tunit\nCO2 - combustion - air\tkg\n")
    return d


def test_exiobase_proxies_industries_and_products_for_ecoinvent_and_bafu(world, tmp_path):
    """Both EXIOBASE tables: industries (ixi) and products (pxp), recognised by their names. Datasets with an ISIC
    class (ecoinvent) and without, with a category (BAFU 2025) or a sector (BAFU 2026), get their proxy."""
    from lca_wrench import crosswalk as cw
    from lca_wrench import sectors

    bd.projects.set_current(TEST_PROJECT)
    gwp = bd.Method(GWP).load()
    ixi = ["Production of electricity by coal", "Petroleum Refinery", "Manufacture of gas; distribution of gaseous fuels "
           "through mains", "Other land transport", "Chemicals nec"]
    pxp = ["Electricity by coal", "Gas/Diesel Oil", "Motor Gasoline", "Distribution services of gaseous fuels through mains",
           "Other land transportation services", "Chemicals nec"]
    src = "Test proxy sources"

    def ds(code, name, loc, unit, **extra):
        return {(src, code): {"name": name, "reference product": name, "location": loc, "unit": unit,
                              "type": "process", **extra,
                              "exchanges": [{"input": (src, code), "amount": 1, "type": "production"}]}}

    sources = {}
    # ecoinvent: ISIC class (refined petroleum products), narrowed by name
    sources.update(ds("ei-diesel", "market for diesel, low-sulfur", "DE", "kilogram",
                      classifications=[("ISIC rev.4 ecoinvent", "1920:Manufacture of refined petroleum products")]))
    # BAFU 2025: EcoSpold01 category, no ISIC
    sources.update(ds("bafu-coal", "Electricity, hard coal, at power plant", "CH", "kilowatt hour",
                      categories=["electricity by fuel", "coal"]))
    sources.update(ds("bafu-petrol", "Petrol, unleaded, at regional storage", "CH", "kilogram",
                      categories=["oil", "fuels"]))
    sources.update(ds("bafu-lorry", "Transport, freight, lorry 16-32 metric ton, EURO5", "RER", "ton kilometer",
                      categories=["transport systems", "road"]))
    # BAFU 2026: a sector only
    sources.update(ds("b26-gas", "Natural gas, low pressure, at consumer", "CH", "megajoule", sector="energy"))
    sources.update(ds("b26-edta", "EDTA, ethylenediaminetetraacetic acid, at plant", "CH", "kilogram", sector="chemicals"))
    want = {  # code -> (industry table, product table)
        "ei-diesel": ("Petroleum Refinery", "Gas/Diesel Oil"),
        "bafu-coal": ("Production of electricity by coal", "Electricity by coal"),
        "bafu-petrol": ("Petroleum Refinery", "Motor Gasoline"),
        "bafu-lorry": ("Other land transport", "Other land transportation services"),
        "b26-gas": ("Manufacture of gas; distribution of gaseous fuels through mains",
                    "Distribution services of gaseous fuels through mains"),
        "b26-edta": ("Chemicals nec", "Chemicals nec"),
    }
    how = {"ei-diesel": "isic", "bafu-coal": "rule", "bafu-petrol": "rule", "bafu-lorry": "rule", "b26-gas": "rule",
           "b26-edta": "category"}
    names = {"ixi": ixi, "pxp": pxp}
    made = []
    try:
        _drop(src)
        db = bd.Database(src)
        db.register()
        db.write(sources)
        info = sectors.source_info([bd.get_node(database=src, code=c).id for c in want])
        for k, system in enumerate(("ixi", "pxp")):
            name = f"EXIOBASE {system} proxy"
            # RER covers CH and DE: the region with the larger production of the sector is taken
            big = {("DE", "Other land transport"): 5000, ("DE", "Other land transportation services"): 5000}
            exiobase.write(_exio_named(tmp_path / system, system, names[system], big), name, BIO)
            made.append(name)
            engine.bump_background(TEST_PROJECT)
            index = cw._index(TEST_PROJECT, name)
            assert index.sectors.system == system
            for code, (ind, prod) in want.items():
                node = bd.get_node(database=src, code=code)
                extra = info[node.id]
                sugg, found = index.sectors.propose(node["name"], node["reference product"], node["location"],
                                                    extra["isic"], extra["category"])
                assert found == how[code], (system, code, found)
                top = sugg[0][1]
                assert top["name"] == (ind, prod)[k], (system, code, top["name"])
                assert top["location"] == ("DE" if node["location"] in ("DE", "RER") else "CH"), (system, code)
                assert (sugg[0][0] >= 0.6) == (found != "category"), (system, code, sugg[0][0])
            # end to end: the comparison shows the proxy, waiting for a price (these datasets have none)
            node = bd.get_node(database=src, code="ei-diesel")
            (row,) = cw.compare(node.id, 1.0, GWP, TEST_PROJECT, name)["rows"]
            assert row["proxy"] == "isic" and row["problem"] == "price"
            assert row["pending"]["name"] == want["ei-diesel"][k] and row["pending"]["location"] == "DE"
    finally:
        bd.projects.set_current(TEST_PROJECT)
        _drop(src, *made, *[m + " biosphere" for m in made])
        bd.Method(GWP).write(gwp)
        engine.bump_background(TEST_PROJECT)


def _rex3_files(root: Path) -> tuple[Path, Path, dict]:
    """A small REX3 in its file format (MATLAB 7.3, dense T stored transposed, Q and Y) with REX3's 163 industries in
    two countries (Austria, Brazil; the labels are patched to these two), and a small open extension in the layout of
    the mrio-browser's public/ folder, version 3: four elementary flows (three of ef-3.1-biosphere, one of
    bafu-2026-residual) as the product of three anchors (ratios x accounts) and the social rows. Returns the REX3
    folder, the extension folder and the matrices."""
    import h5py
    import scipy.sparse as sps

    from lca_wrench import rex

    k = 163
    n = 2 * k
    num = {"AT0": 0, "AT1": 1, "AT2": 2, "BR0": k, "BR1": k + 1}
    T = np.zeros((n, n))
    for (i, j), v in {("AT1", "AT0"): 20.0, ("BR0", "AT0"): 10.0, ("AT0", "AT1"): 2.5, ("BR1", "AT1"): 6.0,
                      ("BR1", "BR0"): 15.0, ("BR0", "BR1"): 24.0, ("AT0", "BR0"): 1.6, ("AT2", "AT0"): 0.04,
                      ("BR0", "AT2"): 0.5}.items():
        T[num[i], num[j]] = v
    Y = np.zeros((n, 2))
    for key, v in {"AT0": 70.0, "AT1": 41.5, "AT2": 0.96, "BR0": 52.4, "BR1": 30.0}.items():
        Y[num[key], 0 if key.startswith("AT") else 1] = v
    x = T.sum(axis=1) + Y.sum(axis=1)
    Q = np.zeros((18, n))
    soc = np.zeros((6, n))
    risk = np.zeros((2, n))
    for key, j in num.items():
        Q[:, j] = x[j] * (np.arange(18) + 1) * (1 + j % 5)
        soc[:, j] = x[j] * np.array([0.01, 1e-4, 1e-3, 0.004, 0.02, 2e-4]) * (1 + j % 2)
        risk[:, j] = [soc[0, j], soc[0, j] * (2.0 + j % 4)]
    # the flows as version 3 publishes them: F = R B, three anchors, the third one in every second sector only
    g = x * (1 + np.arange(n) % 3)
    B = np.zeros((3, n))
    B[0], B[1] = g * 0.6, g * 0.4
    B[2, ::2] = g[::2]
    R = np.zeros((4, 3))
    R[:, 0] = R[:, 1] = [0.5, 0.01, 2.0, 0.3]
    R[2, 2], R[3, 2] = 1.25, 0.2  # the third and fourth flow also come from the third anchor, the third has a factor
    F = R @ B
    d = root / "REX3_2022"
    d.mkdir(parents=True)
    for name, arr in (("T_REX3", T.T), ("Q_REX3", Q.T), ("Y_REX3", Y.T)):  # h5py sees MATLAB's matrices transposed
        with h5py.File(d / f"{name}.mat", "w") as h:
            ds = h.create_dataset(name, data=arr, compression="gzip")
            ds.attrs["MATLAB_class"] = np.bytes_(b"double")
    e = root / "public"
    (e / "v3" / "extension").mkdir(parents=True)
    (e / "social" / "ilo_risk").mkdir(parents=True)
    sps.save_npz(e / rex.EXT_RATIOS, sps.csr_matrix(R))
    sps.save_npz(e / rex.EXT_ACCOUNTS, sps.csr_matrix(B))
    sps.save_npz(e / "social" / "F_social.npz", sps.csr_matrix(soc))
    sps.save_npz(e / "social" / "ilo_risk" / "F_social_ilo_risk.npz", sps.csr_matrix(risk))
    flows = [("ef-3.1-biosphere", "co2", "Carbon dioxide, fossil", "kilogram"),
             ("ef-3.1-biosphere", "ch4", "Methane, fossil", "kilogram"),
             ("ef-3.1-biosphere", "water", "Water, unspecified natural origin", "cubic meter"),
             ("bafu-2026-residual", "resid", "Residual flow", "kilogram")]
    (e / rex.EXT_FLOWS).write_text(
        "row,database,code,name,compartment,unit,account,family\n"
        + "".join(f"{i},{db},{c},\"{nm}\",air,{u},,\n" for i, (db, c, nm, u) in enumerate(flows)),
        encoding="utf-8")
    return d, e, {"num": num, "T": T, "x": x, "Q": Q, "F": F, "R": R, "B": B, "soc": soc, "risk": risk,
                  "flows": flows}


def test_read_extension_multiplies_the_ratios_and_the_accounts(tmp_path):
    """Version 3 of the extension publishes the flows as two factors, F = R B: read_extension multiplies them out,
    keeps the flow list, and refuses factors that do not fit each other or a table of another width."""
    import scipy.sparse as sps

    from lca_wrench import rex

    e = tmp_path / "public"
    (e / "v3" / "extension").mkdir(parents=True)
    (e / "social" / "ilo_risk").mkdir(parents=True)
    R = np.array([[2.0, 0.0], [0.5, 1.5]])
    B = np.array([[1.0, 0.0, 3.0], [0.0, 4.0, 1.0]])
    sps.save_npz(e / rex.EXT_RATIOS, sps.csr_matrix(R))
    sps.save_npz(e / rex.EXT_ACCOUNTS, sps.csr_matrix(B))
    soc = np.arange(1.0, 19.0).reshape(6, 3)
    risk = np.arange(100.0, 106.0).reshape(2, 3)
    sps.save_npz(e / "social" / "F_social.npz", sps.csr_matrix(soc))
    sps.save_npz(e / "social" / "ilo_risk" / "F_social_ilo_risk.npz", sps.csr_matrix(risk))
    (e / rex.EXT_FLOWS).write_text(
        "row,database,code,name,compartment,unit,account,family\n"
        "0,ef-3.1-biosphere,co2,Carbon dioxide,air,kilogram,,\n"
        "1,bafu-2026-residual,resid,Residual flow,air,kilogram,,\n", encoding="utf-8")
    base = rex.extension_files(tmp_path, e)
    ext = rex.read_extension(base, 3)
    assert np.allclose(ext["F"].toarray(), R @ B)
    assert ext["flows"][1] == ("bafu-2026-residual", "resid", "Residual flow", "kilogram")
    assert set(ext["social"]) == set(rex.SOCIAL_SRC)
    assert np.array_equal(ext["social"]["workers"], soc[0])  # each indicator from its own file and row
    assert np.array_equal(ext["social"]["child_labour"], soc[5])
    assert np.array_equal(ext["social"]["risk_employment"], risk[1])
    with pytest.raises(ValueError, match="the extension has"):  # the table is not as wide as REX3
        rex.read_extension(base, 4)
    sps.save_npz(e / rex.EXT_ACCOUNTS, sps.csr_matrix(np.ones((3, 3))))
    with pytest.raises(ValueError, match="do not fit"):  # as many anchors in the one factor as in the other
        rex.read_extension(base, 3)


def test_extension_files_needs_every_file(tmp_path):
    """A folder given as the extension must hold every file the pinned commit has, under its own path."""
    from lca_wrench import rex

    e = tmp_path / "public"
    (e / "v3" / "extension").mkdir(parents=True)
    (e / rex.EXT_FLOWS).write_text("row,database,code,name,compartment,unit,account,family\n", encoding="utf-8")
    with pytest.raises(ValueError, match="F_REX_v3_ratios"):
        rex.extension_files(tmp_path, e)


def test_the_extension_can_be_read_from_a_checkout(tmp_path):
    """Instead of downloading it, which a private repository refuses: the public/ folder of a checkout, or the
    checkout itself. A folder without the files is refused while the dialog is open, not during the import."""
    from lca_wrench import imports, rex
    from lca_wrench.api import ImportIn

    root = tmp_path / "mrio-browser"
    for f in rex.EXT_FILES:
        (root / "public" / f).parent.mkdir(parents=True, exist_ok=True)
        (root / "public" / f).write_bytes(b"")
    public = str(root / "public")
    assert imports._extension_folder({}) is None
    assert imports._extension_folder({"extension_path": "   "}) is None
    assert imports._extension_folder({"extension_path": public}) == public
    assert imports._extension_folder({"extension_path": str(root)}) == public  # the checkout, not its public/
    assert imports._extension_folder({"extension_path": f'"{root}"'}) == public  # pasted with its quotes
    with pytest.raises(ValueError, match="nicht gefunden"):
        imports._extension_folder({"extension_path": str(tmp_path / "gibt-es-nicht")})
    (root / "public" / rex.EXT_ACCOUNTS).unlink()
    with pytest.raises(ValueError, match="F_REX_v3_accounts"):  # the file that is missing, not the first of the list
        imports._extension_folder({"extension_path": public})
    with pytest.raises(ValueError, match="F_REX_v3_accounts"):  # and the folder looked in, not the one given
        imports._extension_folder({"extension_path": str(root)})
    with pytest.raises(ValueError, match="ist eine Datei"):
        imports._extension_folder({"extension_path": str(root / "public" / rex.EXT_FLOWS)})
    assert Path(imports._extension_folder({"extension_path": public.replace(str(tmp_path), str(tmp_path) + "/.")}
                                          )).is_absolute()  # the import runs elsewhere: the answer is absolute
    assert ImportIn(name="p", source="rex", extension_path=public).model_dump()["extension_path"] == public
    assert ImportIn(name="p", source="rex").model_dump()["extension_path"] is None  # it reaches the task at all


def test_the_pinned_extension_is_version_3():
    """The paths, the commit and the checksums the import downloads are spelled out here as well, because every other
    test writes the files through the same constants it reads them back from and would not notice a changed name."""
    from lca_wrench import rex

    assert rex.EXT_VERSION == 3 and rex.EXT_YEAR == 2022
    assert (rex.EXT_RATIOS, rex.EXT_ACCOUNTS, rex.EXT_FLOWS) == (
        "v3/extension/F_REX_v3_ratios.npz", "v3/extension/F_REX_v3_accounts.npz", "v3/extension/flows_v3.csv")
    assert set(rex.EXT_FILES) == {rex.EXT_RATIOS, rex.EXT_ACCOUNTS, rex.EXT_FLOWS,
                                  "social/F_social.npz", "social/ilo_risk/F_social_ilo_risk.npz"}
    assert re.fullmatch(r"[0-9a-f]{40}", rex.EXT_COMMIT)
    assert all(re.fullmatch(r"[0-9a-f]{64}", sha) for sha in rex.EXT_FILES.values())
    assert rex.EXT_URL.format(commit=rex.EXT_COMMIT, path=rex.EXT_RATIOS) == (
        "https://raw.githubusercontent.com/stephan-pfister/mrio-browser/"
        f"{rex.EXT_COMMIT}/public/v3/extension/F_REX_v3_ratios.npz")


EXT_METHOD = ("Test", "EF on the extension")


def test_rex3_with_the_open_lci_extension(world, tmp_path, monkeypatch):
    """REX3 with the open extension: every sector's footprint per elementary flow, s (I - A)^-1 with A = T diag(1/x)
    and x = T 1 + Y 1, is what a method on the project's flows gives (own plus rest of the supply chain, beyond the
    main inputs); the social indicators are REX-like indicators with their own methods; REX's climate flows are not
    added to other methods (the extension's own climate flows count), and nothing is linked."""
    pytest.importorskip("h5py")
    from lca_wrench import rex

    bd.projects.set_current(TEST_PROJECT)
    if set(rex.EXT_DBS) & set(bd.databases):
        pytest.skip("the test project has BAFU 2026's flow lists of its own")
    lab3 = rex.labels("rex3")
    small = {"countries": [["Austria", "AT"], ["Brazil", "BR"]], "sectors": lab3["sectors"]}
    real = rex.labels
    monkeypatch.setattr(rex, "labels", lambda version="rex1": small if version == "rex3" else real(version))
    folder, efolder, f = _rex3_files(tmp_path)
    name = "REX3 test LCI"
    _drop(name, name + " biosphere", *rex.EXT_DBS)
    for db_, codes in (("ef-3.1-biosphere", ("co2", "ch4", "water")), ("bafu-2026-residual", ("resid",))):
        bd.Database(db_).write({(db_, c): {"name": nm, "categories": ("air",), "unit": u, "type": "emission"}
                                for d_, c, nm, u in f["flows"] if d_ == db_ and c in codes})
    cf = {"co2": 1.0, "ch4": 25.0, "water": 2.0}  # the residual flow has no factor, as in BAFU 2026
    m_ = bd.Method(EXT_METHOD)
    m_.register(unit="test")
    m_.write([(bd.get_node(database="ef-3.1-biosphere", code=c).id, v) for c, v in cf.items()])
    gwp0 = bd.Method(GWP).load()
    try:
        ext = rex.read_extension(rex.extension_files(tmp_path, efolder), 2 * len(small["sectors"]), str(efolder))
        b = rex.build(folder, ext)
        assert b["version"] == "rex3" and len(b["inds"]) == len(rex.INDICATORS) + len(rex.SOCIAL)
        used = list(b["used"])
        T, x = f["T"], f["x"]
        A = T[np.ix_(used, used)] / np.where(x[used] > 0, x[used], 1)[None, :]
        L = np.linalg.inv(np.eye(len(used)) - A)
        xs = x[used]
        inv = np.where(xs > 0, 1 / np.where(xs > 0, xs, 1), 0)
        m_ext = (f["F"][:, used] * inv) @ L
        info = rex.write(folder, name, 2022, str(folder), ext=ext)
        prov = bd.databases[name]["lca_wrench"]["rex"]["extension"]
        assert prov["folder"] == str(efolder) and "commit" not in prov  # read from a folder, not the pinned commit
        assert info["version"] == "rex3" and info["extension_flows"] == 4 and info["patched_methods"] == 0
        assert info["linked"] == {} and info["biosphere_entries"] > 0
        assert info["methods"] == len(rex.INDICATORS) + len(rex.SOCIAL)
        assert sorted(bd.Method(GWP).load()) == sorted(gwp0)  # REX's climate flows not added
        assert set(rex.EXT_DBS) <= set(bd.databases[name]["depends"])
        engine.bump_background(TEST_PROJECT)
        acts = [a for a in bd.Database(name) if a["unit"] == rex.UNIT]
        assert {a["location"] for a in acts} == {"AT", "BR"} and len(acts) == 5
        sec = small["sectors"]
        social_scale = rex.scales("rex3", rex.SOCIAL)
        soc_rows = np.vstack([f["soc"], f["risk"][1:]])
        m_soc = (soc_rows[:, used] * inv) @ L
        for a in acts:
            j = used.index((0 if a["location"] == "AT" else 1) * len(sec) + sec.index(a["name"]))
            S = models.system_for(a.id)
            want = sum(v * m_ext[q, j] for q, v in zip((0, 1, 2), cf.values()))
            assert S.score({a.id: 1}, EXT_METHOD) == pytest.approx(want, rel=1e-5), a["name"]
            for q, (_k, _f, _u, _s, _t, mt) in enumerate(rex.SOCIAL):
                assert S.score({a.id: 1}, mt) == pytest.approx(m_soc[q, j] * social_scale[q], rel=1e-5), mt
            # REX3's own indicators: biodiversity in global PDF (REX3 gives 10^12 global PDF)
            bio = [i for i, (k_, *_r) in enumerate(rex.INDICATORS) if k_ == "biodiversity"][0]
            want_bio = ((f["Q"][rex.Q3_ROWS["biodiversity"], used] * inv) @ L)[j] * 1e-12
            assert S.score({a.id: 1}, rex.INDICATORS[bio][5]) == pytest.approx(want_bio, rel=1e-5)
        st = s.remove_background(name)
        assert name not in bd.databases and name + " biosphere" not in bd.databases
        assert not [m for m in bd.methods if m[0] == rex.SOCIAL_FAMILY]
        assert name not in st["background"]["used"]
    finally:
        bd.Method(GWP).write(gwp0)
        backgrounds.set_choice("auto", [], models.roles())
        _drop(name, name + " biosphere")
        for mt in [m for m in bd.methods if m[0] in ("REX", rex.SOCIAL_FAMILY) or m == EXT_METHOD]:
            bd.Method(mt).deregister()
        _drop(*rex.EXT_DBS)
