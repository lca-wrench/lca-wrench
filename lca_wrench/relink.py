"""A model moved to another background database for good: e.g. a model built on ecoinvent 3.10 moved to 3.12, from
BAFU to ecoinvent (or back), or onto a premise scenario, all in the current project.

The inputs are relinked with the counterparts "Other database" (crosswalk.py) finds and the user reviewed there:

- an input moves when its counterpart is sure or reviewed: the same code, the same name, product, location and unit,
  the user's choice (also a suggestion the user confirmed) or a mapping file. Its amount is multiplied by the unit
  factor; into an input-output table in money (EXIOBASE) by the price, as in "Other database". A waste treatment
  stored with +1 (BAFU, ecoinvent 2) and with -1 in the target (ecoinvent 3) changes its sign
  (crosswalk.production_signs);
- an input stays with its old supplier, and is listed, when its counterpart is only a suggestion nobody confirmed,
  when there is none (or the user chose none), when the units do not convert or a sector in money has no price;
- the model's own emissions move to the flows of the target's flow list (crosswalk.flow_counterparts: the same code,
  else the same name and compartment, the unit converted) when the target uses another one; those without a
  counterpart stay and are listed;
- inputs from other models stay linked to them. By default the models the model uses are moved with it, and their
  copies are linked to each other, as reproject.py does.

Background data LCA Wrench added on top of another background (HESTIA's crops on BAFU 2026, hestia.py) moves like a
model: its inputs from the database below it are relinked, its links inside itself go to the copy, and the copy is
background data on top of the target, with the original's licence, citation and mark (not a model).

The move makes a copy, "Model [target]", and leaves the original as it is, as "Move to another region" does: the
original stays the reference to check the copy against (the result of "Other database" is computed from it), a
second move from it with more reviewed matches is possible, and models made elsewhere (Activity Browser), which LCA
Wrench only reads, can be moved too. One undo step removes the copy, or the copies made together.

Refused, as in reproject.py: models with parameters and models with several products per process (Activity Browser 3),
and a target that is not a background database of this project (one compared in another project has to be added
here first).

After the move the copy is calculated on the target as the models are linked (nothing substituted) and checked: the
part of its score from what moved equals what "Other database" gives for the same inputs (B, on the original); the
copy's score differs from B only by what stayed (`_check`).
"""

from __future__ import annotations

import copy
import logging
from collections import defaultdict

import bw2data as bd
import numpy as np
from bw2data.backends.schema import ActivityDataset as AD
from bw2data.backends.schema import ExchangeDataset as ED

from . import backgrounds, crosswalk, engine, functional, hestia, models, sectors
from .analysis import short_unit
from .i18n import _, msg
from .versions import _node_attrs

log = logging.getLogger("lca_wrench")

SURE = ("same", "code", "exact", "user", "file")  # origins of crosswalk.counterpart that move without a confirmation
_ORDER = {"stay": 0, "move": 1, "there": 2}


class _Fields:
    """An exchange as plain data, as models.rescale_uncertainty expects an exchange."""

    def __init__(self, data: dict):
        self._data = data

    def get(self, key, default=None):
        return self._data.get(key, default)

    def __getitem__(self, key):
        return self._data[key]

    def __setitem__(self, key, value):
        self._data[key] = value


# ---------- what can be moved ----------

def _check_target(target: str, project: str | None) -> None:
    if project and project != bd.projects.current:
        raise ValueError(_("«{name}» liegt im Projekt «{project}». Ein Modell lässt sich nur auf eine Hintergrund-Datenbank "
                           "dieses Projekts verschieben: füge sie unter Start bei «Datenbank hinzufügen» hinzu und "
                           "vergleiche hier mit ihr.", name=target, project=project))
    if target not in bd.databases or models.roles().get(target) != "background":
        raise ValueError(_("Die Datenbank «{name}» gibt es in diesem Projekt nicht.", name=target))


def _check_model(name: str) -> None:
    from bw2data.parameters import ActivityParameter, DatabaseParameter

    if name not in bd.databases or (models.roles().get(name) != "model" and not backgrounds.on_top(name)):
        raise ValueError(_("«{name}» ist kein Modell.", name=name))
    if functional.is_functional(name):
        raise ValueError(_("«{name}» hat Prozesse mit mehreren Produkten (Format des Activity Browser 3). Solche Modelle "
                           "lassen sich noch nicht auf eine andere Hintergrund-Datenbank verschieben.", name=name))
    if DatabaseParameter.select().where(DatabaseParameter.database == name).exists() or \
            ActivityParameter.select().where(ActivityParameter.database == name).exists():
        raise ValueError(_("«{name}» hat Parameter. Modelle mit Parametern lassen sich noch nicht auf eine andere "
                           "Hintergrund-Datenbank verschieben.", name=name))


def uses(names: list[str]) -> list[str]:
    """The other models these models take inputs from, also through further models, in the order found."""
    roles = models.roles()
    seen, todo, out = set(names), list(names), []
    while todo:
        q = ED.select(ED.input_database).where((ED.output_database << todo) & ED.input_database.not_in(list(seen)))
        todo = sorted({db for (db,) in q.distinct().tuples() if roles.get(db) == "model"})
        seen |= set(todo)
        out += todo
    return out


def _members(database: str, together: bool) -> list[str]:
    return [database] + (uses([database]) if together else [])


def _copy_name(base: str, taken: set[str]) -> str:
    name, n = base, 1
    while name in bd.databases or name in taken:
        n += 1
        name = f"{base} ({n})"
    return name


# ---------- the preview ----------

def _reason(cp: dict) -> str:
    """Why an input stays: an unconfirmed suggestion, no price, units that do not convert, a saved counterpart that is
    gone, the user's "no counterpart", or nothing found."""
    if cp["origin"] == "auto":
        return "suggestion"
    if cp.get("problem") == "price":
        return "price"
    if cp["origin"] == "unit":
        return "unit"
    if cp["origin"] == "missing":
        return "missing"
    if cp["origin"] in ("user", "file"):
        return "none"
    return "nothing"


def _nodes(keys) -> dict[tuple, dict]:
    by_db: dict[str, list[str]] = defaultdict(list)
    for db, code in keys:
        by_db[db].append(code)
    out = {}
    for db, codes in by_db.items():
        for i in range(0, len(codes), 500):
            for nid, code, data in AD.select(AD.id, AD.code, AD.data).where(
                    (AD.database == db) & (AD.code << codes[i:i + 500])).tuples():
                out[(db, code)] = {"id": nid, "database": db, "code": code, "name": data.get("name", ""),
                                   "product": data.get("reference product"), "location": data.get("location"),
                                   "unit": data.get("unit"), "categories": tuple(data.get("categories") or ())}
    return out


def _plan(databases: list[str], target: str, project: str | None = None) -> dict:
    _check_target(target, project)
    for db in databases:
        _check_model(db)
    roles = models.roles()
    tech: dict[tuple, int] = defaultdict(int)
    bio: dict[tuple, int] = defaultdict(int)
    others: set[str] = set()
    for idb, icode, etype in ED.select(ED.input_database, ED.input_code, ED.type).where(
            ED.output_database << databases).tuples():
        if idb in databases:  # within what moves (background data on top of another one too): to the copies
            continue
        role = roles.get(idb)
        if role == "background" and etype not in engine.BIOSPHERE:
            tech[(idb, icode)] += 1
        elif role == "biosphere" and etype in engine.BIOSPHERE:
            bio[(idb, icode)] += 1
        elif role == "model" and idb not in databases:
            others.add(idb)

    # inputs from background data: the counterparts of "Other database"
    nodes = _nodes(tech)
    index = crosswalk._index(bd.projects.current, target)
    extra = sectors.source_info([d["id"] for d in nodes.values()])
    choices = {db: crosswalk.saved(db, target) for db in {k[0] for k in nodes}}
    found = {key: crosswalk.counterpart(d, target, index, extra, choices[key[0]]) for key, d in nodes.items()}
    sign_a = crosswalk.production_signs(list(nodes))
    sign_b = crosswalk.production_signs([(target, cp["target"]["code"]) for cp in found.values() if cp["k"] is not None])
    inputs, swaps = [], {}
    for key, d in nodes.items():
        cp, t = found[key], found[key]["target"]
        row = {"id": str(d["id"]), "key": f"{key[0]}|{key[1]}", "database": key[0], "code": key[1], "name": d["name"],
               "location": d["location"], "unit": short_unit(d["unit"]), "exchanges": tech[key],
               "origin": cp["origin"], "quality": cp["quality"], "match": None}
        if t is not None:
            row["match"] = {"code": t["code"], "name": t["name"], "location": t["location"], "unit": short_unit(t["unit"])}
        if cp["origin"] == "same":
            row["status"] = "there"
        elif cp["k"] is not None and cp["origin"] in SURE:
            k = cp["k"] * sign_a[key] * sign_b[(target, t["code"])]
            row["status"], row["factor"] = "move", k
            swaps[key] = ((target, t["code"]), k, {"name": t["name"], "unit": t["unit"], "location": t["location"],
                                                    "reference product": t["product"]})
        else:
            row["status"], row["reason"] = "stay", _reason(cp)
        inputs.append(row)
    inputs.sort(key=lambda r: (_ORDER[r["status"]], r["name"].lower(), r["location"] or ""))

    # the model's own emissions: into the target's flow list
    lists = crosswalk.flow_lists(target)
    fnodes = _nodes(k for k in bio if k[0] not in lists)
    fmatch = crosswalk.flow_counterparts({d["id"]: d for d in fnodes.values()}, lists)
    tinfo = {}
    if fmatch:
        for nid, db, code, data in AD.select(AD.id, AD.database, AD.code, AD.data).where(
                AD.id << [t for t, _k in fmatch.values()]).tuples():
            tinfo[nid] = {"key": (db, code), "name": data.get("name"), "unit": data.get("unit"),
                          "categories": tuple(data.get("categories") or ())}
    flows, fswaps = [], {}
    for key, d in fnodes.items():
        row = {"key": f"{key[0]}|{key[1]}", "name": d["name"], "categories": " / ".join(d["categories"]),
               "unit": short_unit(d["unit"]), "exchanges": bio[key]}
        if d["id"] in fmatch:
            tid, k = fmatch[d["id"]]
            t = tinfo[tid]
            row.update(status="move", factor=k, to={"name": t["name"], "categories": " / ".join(t["categories"]),
                                                    "unit": short_unit(t["unit"])})
            fswaps[key] = (t["key"], k, {"name": t["name"], "unit": t["unit"], "categories": t["categories"]})
        else:
            row.update(status="stay", reason="nothing")
        flows.append(row)
    flows.sort(key=lambda r: (_ORDER[r["status"]], r["name"].lower()))

    taken: set[str] = set()
    names = {}
    for db in databases:
        names[db] = _copy_name(f"{db} [{target}]", taken)
        taken.add(names[db])
    n = lambda status, rows: sum(1 for r in rows if r["status"] == status)  # noqa: E731
    return {"target": target, "kind": backgrounds.kind(target), "databases": databases, "names": names,
            "uses": sorted(others), "inputs": inputs, "flows": flows,
            "counts": {"inputs": len(inputs), "move": n("move", inputs), "there": n("there", inputs),
                       "stay": n("stay", inputs), "converted": sum(1 for r in inputs if r.get("factor", 1.0) != 1.0),
                       "flows": len(bio), "flows_move": n("move", flows), "flows_stay": n("stay", flows),
                       "flows_there": len(bio) - len(flows)},
            "_swaps": swaps, "_flows": fswaps}


def plan(database: str, target: str, project: str | None = None, together: bool = True) -> dict:
    """What a move of model `database` (with the models it uses, `together`) to `target` would change, without
    changing anything."""
    return {k: v for k, v in _plan(_members(database, together), target, project).items() if not k.startswith("_")}


# ---------- the move ----------

def _relink(exc: dict, key: tuple, k: float, fields: dict) -> None:
    """One exchange to its counterpart: the amount in its unit (and its distribution with it), and the copies of the
    input's name, unit and location some exchanges carry."""
    exc["input"] = key
    if k != 1.0:
        old = float(exc.get("amount") or 0.0)
        exc["amount"] = old * k
        models.rescale_uncertainty(_Fields(exc), old, old * k)
    for f, v in fields.items():
        if f in exc:
            exc[f] = v


_OWN_META = ("backend", "depends", "number", "modified", "processed", "dirty", "searchable", "geocollections")


def _moved_metadata(db: str, target: str) -> dict:
    """The copy of background data on top of another background (HESTIA): its licence, citation and mark, with what
    the move changed (hestia.moved)."""
    meta = {k: v for k, v in (bd.databases.get(db) or {}).items() if k not in _OWN_META}
    return {**hestia.moved(meta, db, target), "backend": "sqlite"}


def move(database: str, target: str, project: str | None = None, together: bool = True, node_id: int | None = None,
         amount: float = 1.0, method: tuple | None = None, target_method: list | None = None) -> dict:
    """Copy model `database` (and the models it uses, `together`) with its inputs relinked to `target`. One undo step
    removes the copies. With a product of the model (node_id, amount, method and the method there as in "Other
    database"), the copy's score is checked against that comparison."""
    dbs = _members(database, together)
    p = _plan(dbs, target, project)
    if not p["_swaps"] and not p["_flows"]:
        raise ValueError(_("Es gibt nichts zu verschieben: kein Input hat in «{name}» ein sicheres oder bestätigtes "
                           "Gegenstück. Bestätige zuerst die Vorschläge.", name=target))
    names = p["names"]
    on_top = {db for db in dbs if backgrounds.on_top(db)}  # their copies are background data, not models
    made: list[str] = []
    try:
        written = []
        for db in dbs:
            src = bd.Database(db)
            data = src.relabel_data(copy.deepcopy(src.load()), db, names[db])
            for ds in data.values():
                for exc in ds.get("exchanges", []):
                    key = tuple(exc.get("input") or ())
                    if key in p["_swaps"] and exc.get("type") not in engine.BIOSPHERE:
                        _relink(exc, *p["_swaps"][key])
                    elif key in p["_flows"] and exc.get("type") in engine.BIOSPHERE:
                        _relink(exc, *p["_flows"][key])
                    elif key and key[0] in names:  # another model moved with it: its copy
                        exc["input"] = (names[key[0]], key[1])
            new = bd.Database(names[db])
            if db in on_top:
                meta = _moved_metadata(db, target)
                for ds in data.values():  # the copy's mark on each dataset too, as the import writes it (repair.py)
                    ds[hestia.MARK] = meta["lca_wrench"]
                new.register(**meta)
            else:
                new.register(backend="sqlite", description=f"{db}, moved to {target} in LCA Wrench")
            made.append(names[db])
            new.write(data, process=False)  # the copies may use each other: processed once all are written
            written.append(new)
            if db not in on_top:
                models.add_model(names[db])
        for new in written:
            new.process()
    except Exception:  # nothing half done stays behind
        reg = models.registry.load()
        lst = reg.get("models", {}).get(bd.projects.current, [])
        for name in made:
            if name in lst:
                lst.remove(name)
            if name in bd.databases:
                del bd.databases[name]
        models.registry.save(reg)
        engine.bump_foreground(bd.projects.current)
        raise
    new_names = [names[d] for d in dbs]
    label = msg("Datenbank «{name}» auf «{target}» verschoben: «{new}»", name=database, target=target,
                new=names[database]) if database in on_top else \
        msg("Modell «{name}» auf «{target}» verschoben: «{new}»", name=database, target=target, new=names[database])
    models._changed(label,
                    {"op": "delete_database", "name": names[database], "names": new_names, "project_params": [],
                     **({"background": [names[d] for d in dbs if d in on_top]} if on_top else {})})
    check = None
    if node_id is not None and method:
        try:
            check = _check(p, names, target, int(node_id), amount, tuple(method), target_method)
        except Exception as e:  # the copy is made; a check that cannot run says why
            log.exception("Checking the moved model failed")
            check = {"error": str(e)}
    scores, fscores = (check or {}).get("scores", {}), (check or {}).get("flow_scores", {})
    ch = backgrounds.choice(models.roles())
    return {"database": names[database], "made": new_names, "target": target, "counts": p["counts"],
            "uses": p["uses"], "background_data": database in on_top,
            "stays": [{**r, "score": scores.get(r["id"])} for r in p["inputs"] if r["status"] == "stay"],
            "flows": [{**r, "score": fscores.get(r["key"])} for r in p["flows"] if r["status"] == "stay"],
            "check": {k: v for k, v in check.items() if k not in ("scores", "flow_scores")} if check else None,
            # the calculation's background: with one chosen that leaves the target out, the copy's inputs from it
            # are calculated with their counterparts there (backgrounds.py), not as moved
            "background": ch["databases"] if ch["mode"] != "auto" and target not in ch["databases"] else None}


# ---------- the check ----------

def _check(p: dict, names: dict[str, str], target: str, node_id: int, amount: float, method: tuple,
           target_method: list | None) -> dict | None:
    """The copy of product `node_id` on the target, as linked, against "Other database" for the original.

    h_copy = moved + stayed: the parts from the datasets of the target (and the emissions in its flow list) and from
    what stayed. "Other database" gives B = b_moved + b_stayed for the original: b_moved for what moved, b_stayed for
    the suggestions nobody confirmed (inputs without a counterpart count as zero there). The move is right when moved
    equals b_moved; then h_copy - B = stayed - b_stayed."""
    node = AD.get_or_none(AD.id == node_id)
    if node is None or node.database not in names:
        return None
    copy_id = AD.select(AD.id).where((AD.database == names[node.database]) & (AD.code == node.code)).scalar()
    method_b = tuple(target_method) if target_method else crosswalk.match_method(method, sorted(bd.methods))
    if copy_id is None or method_b is None or method_b not in bd.methods:
        return None
    # as the models are linked: the automatic background calculates so (its factorization is reused), else the target
    # with every database the models link to. Background data on top of another background (HESTIA) and its copy are
    # calculated as models here, as "Other database" compares them
    auto = backgrounds.choice(models.roles())["mode"] == "auto"
    on_top = [d for d in [*names, *names.values()] if backgrounds.on_top(d)]
    if auto:
        S = models.system_with(on_top) if on_top else models.system()
    else:
        S = engine.system(models.model_databases() | set(on_top), [target], substitute=False)
    cmp = crosswalk.compare(node_id, amount, method, bd.projects.current, target, list(method_b), system=S)
    side = crosswalk._demand(copy_id, amount, method_b, S)
    info = _node_attrs(side["ids"])
    parts = np.asarray(side["d"]) * np.asarray(side["s"])
    there = np.array([info[i]["database"] == target for i in side["ids"]], dtype=bool)
    lists = set(crosswalk.flow_lists(target))
    finfo = _node_attrs(side["flow_ids"])
    fparts = np.asarray(side["g"]) * np.asarray(side["c"])
    fthere = np.array([finfo[f]["database"] in lists for f in side["flow_ids"]], dtype=bool)
    moved = float(parts[there].sum() + fparts[fthere].sum())
    stayed = float(parts[~there].sum() + fparts[~fthere].sum())
    status = {r["key"]: r["status"] for r in p["inputs"]}
    b_moved = sum(r.get("score_b", 0.0) for r in cmp["rows"] if status.get(r["key"]) in ("move", "there"))
    b_moved += cmp["direct"]["score_b"]
    b_stayed = sum(r.get("score_b", 0.0) for r in cmp["rows"] if status.get(r["key"]) not in ("move", "there"))
    scale = float(np.abs(parts[there]).sum() + np.abs(fparts[fthere]).sum()) or 1e-300
    # models the product uses that were not moved: their inputs stay where they are, the check covers the rest
    x = S.supply({copy_id: amount})[S.nb:]
    partial = sorted({S.fg.nodes[int(a)]["database"] for a, v in zip(S.fg.act_ids, x) if v != 0} - set(names.values()))
    unit = bd.methods[method_b].get("unit")
    return {"method": list(method_b), "unit": unit, "amount": amount, "product": str(copy_id),
            "score": side["score"], "a": cmp["a"]["score"], "a_unit": cmp["a"]["unit"], "b": cmp["b"]["score"],
            "moved": moved, "b_moved": b_moved, "stayed": stayed, "b_stayed": b_stayed,
            "ok": None if partial else bool(abs(moved - b_moved) <= 1e-6 * scale), "partial": partial,
            "scores": {str(i): float(v) for i, v, t in zip(side["ids"], parts, there) if not t},
            "flow_scores": {f"{finfo[f]['database']}|{finfo[f]['code']}": float(v)
                            for f, v, t in zip(side["flow_ids"], fparts, fthere) if not t}}
