"""Changes from outside: another process edits the project, the service notices and recalculates."""

import subprocess
import sys
import time

import bw2calc as bc
import bw2data as bd
import numpy as np
import pytest

from conftest import TEST_PROJECT
from lca_wrench import models, service as s

EXT_EDIT = """
import sys, warnings
warnings.filterwarnings("ignore")
import bw2data as bd
bd.projects.set_current(sys.argv[1])
from bw2data.backends.schema import ExchangeDataset as ED
from bw2data.backends.proxies import Exchange
e = Exchange(ED.get_by_id(int(sys.argv[2])))
e["amount"] = float(sys.argv[3])
e.save()
"""

EXT_NEW_BG = """
import sys, warnings
warnings.filterwarnings("ignore")
import bw2data as bd
bd.projects.set_current(sys.argv[1])
db = bd.Database(sys.argv[2])
db.write({(sys.argv[2], "a"): {"name": "a", "unit": "kg", "location": "CH", "type": "process",
          "exchanges": [{"input": (sys.argv[2], "a"), "amount": 1, "type": "production"}]}})
"""

# a model as the Activity Browser writes one, in Brightway's steps: the list and the rows (EXT_NEW_MODEL), then the
# list again when processed (EXT_PROCESS), which names the databases it links to
EXT_NEW_MODEL = """
import sys, warnings
warnings.filterwarnings("ignore")
import bw2data as bd
bd.projects.set_current(sys.argv[1])
bg = bd.get_node(id=int(sys.argv[3]))
bd.Database(sys.argv[2]).write({(sys.argv[2], "m"): {"name": "m", "unit": "unit", "location": "CH", "type": "process",
    "exchanges": [{"input": (sys.argv[2], "m"), "amount": 1, "type": "production"},
                  {"input": bg.key, "amount": 2, "type": "technosphere"}]}}, process=False)
"""

EXT_PROCESS = """
import sys, warnings
warnings.filterwarnings("ignore")
import bw2data as bd
bd.projects.set_current(sys.argv[1])
bd.Database(sys.argv[2]).process()
"""

# a method's factors changed as a script or the Activity Browser changes them: as many rows as before, so its entry in
# methods.json stays as it was
EXT_METHOD = """
import sys, warnings
warnings.filterwarnings("ignore")
import bw2data as bd
bd.projects.set_current(sys.argv[1])
m = bd.Method(tuple(sys.argv[2].split("|")))
m.write([(r[0], r[1] * float(sys.argv[3]), *r[2:]) for r in m.load()])
"""
M_EXT = ("zz Extern Test", "CO2 fossil, more in Switzerland")


def outside(code, *args):
    r = subprocess.run([sys.executable, "-c", code, TEST_PROJECT, *map(str, args)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]


@pytest.fixture()
def model():
    bd.projects.set_current(TEST_PROJECT)
    s.acknowledge()
    models.create_database("zz-Extern")
    hit = [h for h in s.search("electricity low voltage", "CH") if h["unit"] == "kWh"][0]
    pid = models.create_process("zz-Extern", "Strom-Test", "kilowatt hour", "CH")
    eid = models.add_exchange(pid, hit["id"], 3.0)
    s.acknowledge()
    yield int(pid), int(eid), int(hit["id"])
    bd.projects.set_current(TEST_PROJECT)
    s.sync_external()
    if "zz-Extern" in bd.databases:
        models.delete_database("zz-Extern")
    for name in ("zz-Extern-bg", "zz-Extern-m"):
        if name in bd.databases:
            del bd.databases[name]
    s.acknowledge()


@pytest.fixture()
def method():
    """Fossil CO2 with the factor 1, in Switzerland 3 (a factor by location, regional.py)."""
    bd.projects.set_current(TEST_PROJECT)
    co2 = [f.id for f in bd.Database("BAFU-2025-biosphere") if f["name"] == "Carbon dioxide, fossil"]
    m = bd.Method(M_EXT)
    m.register(unit="kg CO2")
    m.write([(f, 1.0) for f in co2] + [(f, 3.0, "CH") for f in co2])
    s.acknowledge()
    yield M_EXT
    bd.projects.set_current(TEST_PROJECT)
    s.sync_external()
    if M_EXT in bd.methods:
        bd.Method(M_EXT).deregister()
    s.acknowledge()


def bw2calc_score(node_id, method):
    lca = bc.LCA({node_id: 1.0}, method)
    lca.lci()
    lca.lcia()
    return lca.score


def by_location(S, node_id, method):
    """The part of the score the factors by location make."""
    return float(np.asarray(S.regional(method) @ S.supply({node_id: 1.0})).sum())


def test_no_change_no_reload(model):
    n = s.EXTERNAL["count"]
    assert s.sync_external() is False
    # our own edits are not "outside" changes
    models.update_exchange(model[1], amount=4.0)
    s.acknowledge()
    assert s.sync_external() is False and s.EXTERNAL["count"] == n


def test_outside_edit_is_noticed_and_recalculated(model):
    pid, eid, _ = model
    method = s.CLIMATE_METHOD
    before = models.system().score({pid: 1.0}, method)
    assert before == pytest.approx(bw2calc_score(pid, method), rel=1e-8)
    n = s.EXTERNAL["count"]
    bg_before = models.system().bg
    time.sleep(0.05)
    outside(EXT_EDIT, eid, 6.0)
    assert s.sync_external() is True
    assert s.EXTERNAL["count"] == n + 1 and "zz-Extern" in s.EXTERNAL["what"]
    after = models.system().score({pid: 1.0}, method)
    assert after == pytest.approx(2 * before, rel=1e-8)  # amount 3 -> 6
    assert after == pytest.approx(bw2calc_score(pid, method), rel=1e-8)
    assert models.system().bg is bg_before  # only a model changed: the slow background rebuild is skipped
    s.acknowledge()
    assert s.sync_external() is False


def test_method_changed_outside_is_calculated_with_its_new_factors(model, method):
    """Another program changes a method's factors (the Activity Browser, a script calling bd.Method(...).write): the
    next calculation uses them. The calculation keeps a method's factors and unit scores by its name, and the old
    ones counted until the app was restarted."""
    pid = model[0]
    S = models.system()
    before, part = S.score({pid: 1.0}, method), by_location(S, pid, method)
    assert abs(part) > 1e-3 * abs(before)  # the factor for Switzerland counts here
    bg = S.bg
    outside(EXT_METHOD, "|".join(method), 2.0)  # every factor doubled, that for Switzerland too
    assert s.sync_external() is True
    S = models.system()
    assert S.bg is bg  # no database changed: the background matrix stays
    after = S.score({pid: 1.0}, method)
    assert after == pytest.approx(2 * before, rel=1e-9)
    assert by_location(S, pid, method) == pytest.approx(2 * part, rel=1e-9)
    assert after - 2 * part == pytest.approx(bw2calc_score(pid, method), rel=1e-8)  # bw2calc: the normal factors
    s.acknowledge()
    assert s.sync_external() is False


def test_outside_change_clears_undo_steps(model):
    pid, eid, _ = model
    assert models.journal_length() > 0
    outside(EXT_EDIT, eid, 5.0)
    assert s.sync_external() is True
    assert models.journal_length() == 0


def test_new_background_database_rebuilds_background(model):
    bg_before = models.system().bg
    outside(EXT_NEW_BG, "zz-Extern-bg")
    assert s.sync_external() is True
    assert "zz-Extern-bg" in s.EXTERNAL["what"]
    assert models.system().bg is not bg_before
    assert "zz-Extern-bg" in {d["name"] for d in s.state()["databases"]}


def test_outside_change_during_a_request_is_left_for_the_next_one(model):
    """Another program writes while a request runs (between its check and its acknowledgement): the change is not
    taken as ours, the next request finds it and reloads; on a slow machine a new model otherwise never appeared."""
    assert s.sync_external() is False  # a request begins
    outside(EXT_NEW_BG, "zz-Extern-bg")  # meanwhile another program adds a database
    s.acknowledge()  # the request ends
    assert s.sync_external() is True and "zz-Extern-bg" in s.EXTERNAL["what"]
    assert "zz-Extern-bg" in {d["name"] for d in s.state()["databases"]}
    s.acknowledge()
    assert s.sync_external() is False


def test_last_step_of_an_outside_write_during_the_check_is_seen_next(model, monkeypatch):
    """The last step of Brightway's write lands while the app reads the first ones: the next check finds it. The
    stamp of the files used to be taken after that step, so it counted as known, and a model written from outside
    stayed a background database (no links listed yet) until the app was restarted."""
    name = "zz-Extern-m"
    outside(EXT_NEW_MODEL, name, model[2])
    real = s.engine.backgrounds_in_use

    def last_step_meanwhile(project):  # called by sync_external after it has read the files
        monkeypatch.setattr(s.engine, "backgrounds_in_use", real)
        outside(EXT_PROCESS, name)
        return real(project)

    monkeypatch.setattr(s.engine, "backgrounds_in_use", last_step_meanwhile)
    assert s.sync_external() is True
    assert models.roles()[name] == "background"  # what the first steps showed
    assert s.sync_external() is True  # the last step is a change of its own
    assert models.roles()[name] == "model"
    assert {d["name"]: d["role"] for d in s.state()["databases"]}[name] == "model"
    s.acknowledge()
    assert s.sync_external() is False


def test_a_list_being_replaced_is_not_taken_as_ours(model, monkeypatch):
    """A list another program is replacing at this moment may not be readable (on Windows a replace can copy over the
    file): that is not our write, the next check reads it. A list never written is ours while we hold none either."""
    monkeypatch.setattr(s.JsonWrapper, "load", lambda path: (_ for _ in ()).throw(ValueError("half written")))
    assert s._held(bd.databases) is False
    monkeypatch.setattr(s.JsonWrapper, "load", lambda path: (_ for _ in ()).throw(PermissionError(path)))
    assert s._held(bd.databases) is False
    monkeypatch.setattr(s.JsonWrapper, "load", lambda path: (_ for _ in ()).throw(FileNotFoundError(path)))
    assert s._held(bd.databases) is False  # we hold databases, the file is gone: not ours
    empty = type("List", (), {"filepath": "methods.json", "data": {}, "pack": staticmethod(lambda d: d)})()
    assert s._held(empty) is True
