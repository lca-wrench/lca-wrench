"""Own impact methods (method_editor.py): copy a method, edit its factors, rename, delete, import and export, undo.

On the BAFU 2025 data. The reference for every changed score is bw2calc on the method as it is then stored, or the
inventory of the flow times the change of its factor; factors by location are checked through regional.py.
"""

import io
import json
import os
import time

import bw2calc as bc
import bw2data as bd
import numpy as np
import openpyxl
import pytest
from bw2data.backends.schema import ActivityDataset as AD
from fastapi.testclient import TestClient

from conftest import TEST_PROJECT
from lca_wrench import completion, method_editor as me, models, regional, registry
from lca_wrench import service as s
from lca_wrench.api import app

BIO = "BAFU-2025-biosphere"
SRC = ("zz Methodentest", "Quelle", "mit Orten")
GW = (s.PROFILE_FAMILY, "Global warming")


def _flow(name, *categories):
    return next(f.id for f in bd.Database(BIO) if f["name"] == name and tuple(f["categories"]) == categories)


@pytest.fixture(autouse=True)
def clean():
    """Every test starts without own methods and setups; whatever it made is removed afterwards."""
    bd.projects.set_current(TEST_PROJECT)
    yield
    bd.projects.set_current(TEST_PROJECT)
    for m in list(bd.methods):
        if me.is_own(m) or m == SRC:
            me._remove(m)
            me.forget(m)
    for name in [n for n in bd.calculation_setups if n.startswith("zz ")]:
        del bd.calculation_setups[name]
    bd.calculation_setups.serialize()


@pytest.fixture(scope="module")
def electricity():
    bd.projects.set_current(TEST_PROJECT)
    return next(a.id for a in bd.Database("BAFU-2025-v2")
                if a["name"] == "Electricity, low voltage, at grid" and a.get("location") == "CH")


@pytest.fixture
def source():
    """A method with every kind of row: plain, with uncertainty, by country, by spatial unit; with a link to a table by
    spatial unit and a caution, as written by unit_tables.py and glam.py."""
    co2 = _flow("Carbon dioxide, fossil", "emissions to air")
    ch4 = _flow("Methane, fossil", "emissions to air")
    rows = [(co2, 1.0), (ch4, {"amount": 29.8, "uncertainty type": 2, "loc": np.log(29.8), "scale": 0.1}),
            (co2, 2.5, "CH"), (co2, 3.5, "DE"), (ch4, 7.0, ("watershed", 1234))]
    m = bd.Method(SRC)
    m.register(unit="kg CO2-eq", description="Quelle für die Tests")
    bd.methods[SRC] = {**bd.methods[SRC], "lca_wrench_units": {"table": "zz-nicht-geladen", "flows": {str(ch4): 1}},
                       "lca_wrench_caution": {"level": "caution", "reason": "Test"}}
    m.write(rows)
    return {"co2": co2, "ch4": ch4, "rows": rows}


def bw2calc_score(node_id, method):
    lca = bc.LCA({bd.get_node(id=node_id): 1.0}, method)
    lca.lci()
    lca.lcia()
    return lca


def score(node_id, method):
    return models.system_for(node_id).score({node_id: 1.0}, tuple(method))


def rows(m):
    return sorted(bd.Method(tuple(m)).load(), key=repr)


def test_copy_keeps_every_row_and_the_metadata(source):
    new = tuple(me.copy(SRC))
    assert new == ("Eigene Methoden", "Quelle", "mit Orten")
    assert rows(new) == rows(SRC) and len(rows(new)) == len(source["rows"])
    meta = bd.methods[new]
    assert meta["unit"] == "kg CO2-eq" and meta["description"] == "Quelle für die Tests"
    assert meta["lca_wrench_units"] == bd.methods[SRC]["lca_wrench_units"]
    assert meta["lca_wrench_caution"] == {"level": "caution", "reason": "Test"}
    assert meta["lca_wrench_own"]["from"] == list(SRC) and meta["lca_wrench_own"]["created"]
    assert me.is_own(new) and not me.is_own(SRC) and me.origin(new) == SRC
    # a second copy gets its own name; the state lists both as own methods, the original not
    again = tuple(me.copy(SRC))
    assert again == ("Eigene Methoden", "Quelle", "mit Orten (Kopie 2)")
    listed = {tuple(m["id"]): m for m in s.state()["methods"]}
    assert listed[new].get("own") and listed[again].get("own") and not listed[SRC].get("own")
    assert not listed[new].get("regional")  # own methods form a section of their own, not the regionalized one
    # the list of factors: one line per flow and location, the normal factor first, with flow name and compartment
    f = me.factors(new)
    assert f["own"] and f["origin"] == list(SRC) and f["count"] == 5 and f["flows"] == 2 and f["by_location"] == 3
    co2 = [r for r in f["rows"] if r["flow"] == str(source["co2"])]
    assert [r["location"] for r in co2] == [None, "CH", "DE"] and co2[0]["categories"] == "emissions to air"
    assert next(r for r in f["rows"] if r["flow"] == str(source["ch4"]) and r["location"] is None)["uncertain"]
    assert me.factors(new, q="methane watershed")["rows"][0]["location"] == ["watershed", 1234]


def test_a_copy_calculates_as_the_original_also_with_completed_factors(electricity):
    """The completion follows the method a copy was made from, so the copy gives the original's result."""
    try:
        completion.set_enabled(True)
        new = tuple(me.copy(GW))
        assert new == ("Eigene Methoden", "Global warming")
        assert completion.added(GW) and completion.added(new) == completion.added(GW)
        assert score(electricity, new) == pytest.approx(score(electricity, GW), rel=1e-12)
        total = tuple(me.copy(s.UBP_TOTAL_METHOD))
        assert score(electricity, total) == pytest.approx(score(electricity, s.UBP_TOTAL_METHOD), rel=1e-12)
        # an own method is no part of the UBP total, so editing it changes no other method's result
        assert new not in completion._summed(s.UBP_TOTAL_METHOD)
    finally:
        completion.set_enabled(False)


def test_a_changed_factor_changes_the_score_by_factor_times_inventory(electricity):
    new = tuple(me.copy(s.CLIMATE_METHOD))
    co2 = _flow("Carbon dioxide, fossil", "emissions to air")
    before = score(electricity, new)
    lca = bw2calc_score(electricity, new)
    assert before == pytest.approx(lca.score, rel=1e-9)
    amount = float(lca.inventory[lca.dicts.biosphere[co2], :].sum())
    old = me.factors(new, q="carbon dioxide fossil")["rows"]
    old = next(r["factor"] for r in old if r["flow"] == str(co2) and r["location"] is None)
    me.set_factor(new, str(co2), None, old + 2.0)
    after = score(electricity, new)
    assert after - before == pytest.approx(2.0 * amount, rel=1e-9)
    assert after == pytest.approx(bw2calc_score(electricity, new).score, rel=1e-9)
    # the original is untouched
    assert score(electricity, s.CLIMATE_METHOD) == pytest.approx(before, rel=1e-12)
    # undo: the factor and the score as before
    models.undo()
    assert score(electricity, new) == pytest.approx(before, rel=1e-12)
    assert me.factors(new, q="carbon dioxide fossil")["rows"][0]["factor"] == old


def test_add_and_remove_a_flow(electricity):
    new = tuple(me.copy(s.CLIMATE_METHOD))
    before_rows = rows(new)
    so2 = _flow("Sulfur dioxide", "emissions to air")
    assert so2 not in {r[0] for r in before_rows}
    before = score(electricity, new)
    lca = bw2calc_score(electricity, new)
    amount = float(lca.inventory[lca.dicts.biosphere[so2], :].sum())
    assert amount > 0
    r = me.set_factor(new, str(so2), None, 4.0)
    assert r["added"]
    assert score(electricity, new) - before == pytest.approx(4.0 * amount, rel=1e-9)
    assert score(electricity, new) == pytest.approx(bw2calc_score(electricity, new).score, rel=1e-9)
    me.remove_factor(new, str(so2), None, whole=True)
    assert rows(new) == before_rows and score(electricity, new) == pytest.approx(before, rel=1e-12)
    # only flows of the biosphere; a flow the method does not have cannot be removed; the last one stays
    with pytest.raises(ValueError):
        me.set_factor(new, str(electricity), None, 1.0)
    with pytest.raises(KeyError):
        me.remove_factor(new, str(so2), None, whole=True)
    models.undo()  # the removal
    assert so2 in {r[0] for r in rows(new)}
    models.undo()  # the addition
    assert rows(new) == before_rows


def test_last_factor_stays():
    co2 = _flow("Carbon dioxide, fossil", "emissions to air")
    m = bd.Method(SRC)
    m.register(unit="kg")
    m.write([(co2, 1.0)])
    new = tuple(me.copy(SRC))
    with pytest.raises(ValueError, match="mindestens einen Faktor"):
        me.remove_factor(new, str(co2), None, whole=True)


def test_a_factor_for_switzerland_applies_to_a_swiss_process():
    """A factor for CH on a flow: regional.py gives it to the activities in Switzerland, the normal one elsewhere."""
    new = tuple(me.copy(s.CLIMATE_METHOD))
    co2 = _flow("Carbon dioxide, fossil", "emissions to air")
    assert regional.table(new) is None
    el = next(a.id for a in bd.Database("BAFU-2025-v2") if a["name"] == "Electricity, low voltage, at grid" and a.get("location") == "CH")
    S = models.system_for(el)
    bg = S.bg
    row = bg.bio_row[co2]
    B = bg.B.tocsr()
    cols = [int(c) for c in B[row].indices if B[row, c] != 0]
    where = dict(AD.select(AD.id, AD.location).where(AD.id << [int(bg.act_ids[c]) for c in cols]).tuples())
    ch = [c for c in cols if where[int(bg.act_ids[c])] == "CH"]
    de = [c for c in cols if where[int(bg.act_ids[c])] == "DE"]
    assert ch and de
    normal = me.factors(new, q="carbon dioxide fossil")["rows"]
    normal = next(r["factor"] for r in normal if r["flow"] == str(co2) and r["location"] is None)
    d0 = S.direct(new).copy()
    me.set_factor(new, str(co2), "Switzerland", 10.0)  # a country by its name: stored as its code
    T = regional.table(new)
    assert T is not None and T.factors[co2] == {"CH": 10.0}
    S = models.system_for(el)
    d1 = S.direct(new)
    c = ch[0]
    assert d1[c] - d0[c] == pytest.approx((10.0 - normal) * B[row, c], rel=1e-9)
    assert d1[de[0]] == pytest.approx(d0[de[0]], rel=1e-12)  # elsewhere the normal factor
    # changed, then removed: the normal factor everywhere again
    me.set_factor(new, str(co2), "CH", 12.0)
    assert regional.table(new).factors[co2] == {"CH": 12.0}
    assert len([r for r in rows(new) if r[0] == co2]) == 2
    me.remove_factor(new, str(co2), "CH")
    assert regional.table(new) is None
    assert np.allclose(models.system_for(el).direct(new), d0, rtol=1e-12, atol=0)
    # undo, step by step: the factor 12, 10, none
    models.undo()
    assert regional.table(new).factors[co2] == {"CH": 12.0}
    models.undo()
    assert regional.table(new).factors[co2] == {"CH": 10.0}
    models.undo()
    assert regional.table(new) is None


def test_rename_and_delete_with_a_calculation_setup(electricity):
    new = tuple(me.copy(s.CLIMATE_METHOD))
    bd.calculation_setups["zz Methodenrechnung"] = {"inv": [{bd.get_node(id=electricity).key: 1.0}],
                                                   "ia": [s.UBP_TOTAL_METHOD, new]}
    bd.calculation_setups.serialize()
    before = score(electricity, new)
    r = me.update(new, ["Meine Methoden", "Klima", ""], "kg CO2e")
    renamed = ("Meine Methoden", "Klima")
    assert tuple(r["method"]) == renamed and r["setups"] == ["zz Methodenrechnung"]
    assert new not in bd.methods and renamed in bd.methods and bd.methods[renamed]["unit"] == "kg CO2e"
    assert me.is_own(renamed) and me.origin(renamed) == s.CLIMATE_METHOD
    assert [tuple(m) for m in bd.calculation_setups["zz Methodenrechnung"]["ia"]] == [s.UBP_TOTAL_METHOD, renamed]
    assert score(electricity, renamed) == pytest.approx(before, rel=1e-12)
    with pytest.raises(ValueError):
        me.update(renamed, [s.CLIMATE_METHOD[0], s.CLIMATE_METHOD[1], s.CLIMATE_METHOD[2]])  # taken
    with pytest.raises(ValueError):
        me.update(renamed, ["nur ein Teil"])
    # delete: the setup loses it and says so; undo brings both back, in their place
    r = me.delete(renamed)
    assert r["setups"] == ["zz Methodenrechnung"] and renamed not in bd.methods
    assert [tuple(m) for m in bd.calculation_setups["zz Methodenrechnung"]["ia"]] == [s.UBP_TOTAL_METHOD]
    models.undo()
    assert me.take_undone() == list(renamed)
    assert renamed in bd.methods and score(electricity, renamed) == pytest.approx(before, rel=1e-12)
    assert [tuple(m) for m in bd.calculation_setups["zz Methodenrechnung"]["ia"]] == [s.UBP_TOTAL_METHOD, renamed]
    models.undo()  # the renaming
    assert me.take_undone() == list(new)
    assert new in bd.methods and renamed not in bd.methods and bd.methods[new]["unit"] == "kg CO2-eq"
    assert [tuple(m) for m in bd.calculation_setups["zz Methodenrechnung"]["ia"]] == [s.UBP_TOTAL_METHOD, new]
    models.undo()  # the copy
    assert new not in bd.methods


def test_unit_alone_is_one_step():
    new = tuple(me.copy(s.CLIMATE_METHOD))
    n = models.journal_length()
    me.update(new, None, "g CO2-eq")
    assert bd.methods[new]["unit"] == "g CO2-eq" and models.journal_length() == n + 1
    assert me.update(new, None, "g CO2-eq")["setups"] == [] and models.journal_length() == n + 1  # nothing changed
    models.undo()
    assert bd.methods[new]["unit"] == "kg CO2-eq"


def test_undo_refuses_when_the_method_was_changed_elsewhere():
    new = tuple(me.copy(s.CLIMATE_METHOD))
    co2 = _flow("Carbon dioxide, fossil", "emissions to air")
    me.set_factor(new, str(co2), None, 3.0)
    bd.Method(new).write([(co2, 7.0)])  # another program writes the method
    with pytest.raises(models.UndoConflict):
        models.undo()
    assert rows(new) == [(co2, 7.0)]
    assert models.journal_length() == 0


def test_undo_files_are_kept_only_for_the_history():
    new = tuple(me.copy(s.CLIMATE_METHOD))
    co2 = _flow("Carbon dioxide, fossil", "emissions to air")
    me.set_factor(new, str(co2), None, 3.0)
    folder = me._backup_dir()
    j = registry.load()["journal"][TEST_PROJECT]
    file = j[-1]["undo"]["before"]["file"]
    assert (folder / file).is_file()
    models.undo()
    old = time.time() - 120
    os.utime(folder / file, (old, old))
    me.set_factor(new, str(co2), None, 4.0)  # a new step clears the files no step needs
    assert not (folder / file).exists()


def test_csv_and_excel_round_trip(source):
    new = tuple(me.copy(SRC))
    target = tuple(me.copy(SRC))
    co2 = source["co2"]
    for fmt in ("csv", "xlsx"):
        data, filename, _media = me.export(new, fmt)
        assert filename.endswith("." + fmt)
        me.set_factor(target, str(co2), None, 99.0)
        me.remove_factor(target, str(co2), "DE")
        assert rows(target) != rows(new)
        r = me.import_table(target, data, filename)
        assert r["matched"] == 5 and r["unmatched"] == [] and r["rows"] == 5
        assert rows(target) == rows(new)  # every row, also by country, by spatial unit and with its uncertainty
    # the file as bw2io writes it: name, categories joined by "::", amount; a line that matches nothing is named
    text = "name;categories;amount;location\nCarbon dioxide, fossil;emissions to air;2.0;\n" \
           "Carbon dioxide, fossil;emissions to air;4,5;FR\nKein solcher Stoff;air;1;\nMethane, fossil;emissions to air;x;\n"
    r = me.import_table(target, text.encode(), "liste.csv", mode="update")
    assert r["matched"] == 2 and r["unmatched_count"] == 2
    assert [(x["line"], x["reason"]) for x in r["unmatched"]] == [(4, "none"), (5, "number")]
    got = {(row[0], row[2] if len(row) > 2 else None): row[1] for row in bd.Method(target).load()}
    assert got[(co2, None)] == 2.0 and got[(co2, "FR")] == 4.5 and got[(co2, "CH")] == 2.5  # the others stay
    # nothing matches: an error, nothing changed
    before = rows(target)
    with pytest.raises(ValueError, match="nichts geändert"):
        me.import_table(target, b"name,categories,amount\nKein solcher Stoff,air,1\n", "leer.csv")
    with pytest.raises(ValueError, match="Kopfzeile"):
        me.import_table(target, b"a;b\n1;2\n", "falsch.csv")
    assert rows(target) == before
    # a workbook in bw2io's layout with codes only, replacing everything
    wb = openpyxl.Workbook()
    wb.active.append(["code", "amount"])
    wb.active.append([bd.get_node(id=co2)["code"], 5.0])
    buf = io.BytesIO()
    wb.save(buf)
    r = me.import_table(target, buf.getvalue(), "codes.xlsx")
    assert r["matched"] == 1 and rows(target) == [(co2, 5.0)]
    models.undo()
    assert rows(target) == before


def test_api_refuses_methods_that_are_not_own(electricity):
    with TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"}) as c:
        m = list(s.CLIMATE_METHOD)
        co2 = str(_flow("Carbon dioxide, fossil", "emissions to air"))
        before = rows(s.CLIMATE_METHOD)
        for path, body in [("/api/methods/factor", {"method": m, "flow": co2, "factor": 2.0}),
                           ("/api/methods/factor/delete", {"method": m, "flow": co2, "whole": True}),
                           ("/api/methods/update", {"method": m, "unit": "x"}),
                           ("/api/methods/delete", {"method": m})]:
            r = c.post(path, json=body)
            assert r.status_code == 409 and "keine eigene Methode" in r.json()["detail"], (path, r.text)
        r = c.post("/api/methods/import", params={"method": json.dumps(m)}, content=b"code;amount\n")
        assert r.status_code == 409
        assert rows(s.CLIMATE_METHOD) == before
        # the list of a method that is not own: read-only, with its factors
        f = c.post("/api/methods/factors", json={"method": m, "fu": {"id": str(electricity), "amount": 2}}).json()
        assert not f["own"] and f["count"] == 22
        assert f["score"]["value"] == pytest.approx(2 * score(electricity, s.CLIMATE_METHOD), rel=1e-9)
        # copy, edit, see the score change, undo through the history
        r = c.post("/api/methods/copy", json={"method": m}).json()
        new = r["method"]
        assert any(x["id"] == new and x.get("own") for x in r["state"]["methods"])
        r = c.post("/api/methods/factor", json={"method": new, "flow": co2, "location": None, "factor": 2.0})
        assert r.status_code == 200 and r.json()["state"]["journal"][0]["label"].startswith("Faktor von")
        f2 = c.post("/api/methods/factors", json={"method": new, "q": "carbon dioxide fossil", "fu": {"id": str(electricity), "amount": 2}}).json()
        assert f2["own"] and f2["score"]["value"] > f["score"]["value"]
        assert c.post("/api/methods/factor", json={"method": new, "flow": co2, "location": ["watershed", 7], "factor": 1.0}).status_code == 200
        assert c.post("/api/methods/factor/delete", json={"method": new, "flow": co2, "location": ["watershed", 7]}).status_code == 200
        exp = c.post("/api/methods/export", json={"method": new, "format": "csv"})
        assert exp.status_code == 200 and "attachment" in exp.headers["content-disposition"]
        r = c.post("/api/methods/import", params={"mode": "update", "name": "x.csv", "method": json.dumps(new)},
                   content=exp.content).json()
        assert r["matched"] == 22 and r["state"]["methods"]
        r = c.post("/api/methods/update", json={"method": new, "name": ["Eigene Methoden", "Klima neu"]}).json()
        assert r["method"] == ["Eigene Methoden", "Klima neu"]
        u = c.post("/api/models/undo", json={}).json()
        assert u["method"] == new
        r = c.post("/api/methods/delete", json={"method": new}).json()
        assert r["setups"] == [] and not any(x["id"] == new for x in r["state"]["methods"])
        assert c.post("/api/methods/factors", json={"method": new}).status_code == 404
