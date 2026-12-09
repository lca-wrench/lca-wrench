"""Own impact methods: a copy of a method that the user edits.

A method of the project (EF 3.1, Ecological Scarcity, IPCC, GLAM …) stays as it is. "Copy to edit" makes an own
method: every row of the original (also rows with a location, `(flow, factor, location)`, and rows by spatial unit),
its unit and the metadata that still fit (the link to a table by spatial unit, the caution of its source), with the
origin in ``lca_wrench_own``: ``{"from": [original name], "created": time}``. Only methods with that mark are changed.

Name of a copy: the family "Own methods" (in the language of the interface at the time, German "Eigene Methoden"),
then the original's category and indicator; "(copy 2)", "(copy 3)" … when that name exists. The name can be changed
later (family, category, indicator), and so can the unit.

Changes: a factor of a flow (its normal, global factor or its factor for a location), a flow added or removed, a
factor for a location added or removed, name and unit, deleting the method, and importing a factor list (CSV or
Excel). Each one is a step of the undo history (models.journal) with the op "method_state": the method as it was is
kept in a file next to the registry (lca-wrench-undo/), undo writes it back after checking that the method is still as
LCA Wrench left it (a fingerprint of its rows and unit).

Calculation setups follow: a renamed method is renamed in every setup that uses it, a deleted one is dropped from them
(the answer names them); undo brings both back.

The calculation caches only what belongs to the method (engine.forget_method and the caches of the flow mapping,
the completion and the factors by location), so a change shows at once without preparing the background again.
"""

from __future__ import annotations

import copy as _copy
import csv
import hashlib
import io
import json
import math
import pickle
import re
import threading
import time
import uuid
from pathlib import Path

import bw2data as bd
from bw2data.backends.schema import ActivityDataset as AD

from . import models, overview, registry, regions
from .analysis import short_unit
from .i18n import _, msg

OWN = "lca_wrench_own"
MANAGED = ("abbreviation", "num_cfs", "geocollections")  # Brightway sets these itself
MAX_BYTES = 25 * 1024 * 1024
# the columns of a factor list: those of bw2io's LCIA Excel format (name, categories joined by "::", amount) and a flow
# by its database and code, which is unique
COLUMNS = ("database", "code", "name", "categories", "unit", "location", "amount")
ALIASES = {
    "amount": ("amount", "factor", "cf", "characterization factor", "value", "faktor"),
    "name": ("name", "flow", "flow name", "stofffluss", "fluss"),
    "categories": ("categories", "compartment", "category", "kompartiment"),
    "unit": ("unit", "einheit"),
    "location": ("location", "loc", "ort"),
    "database": ("database", "datenbank"),
    "code": ("code", "flow code", "uuid"),
}
LIMIT = 400  # rows in one answer of the factor list

_lock = threading.RLock()
_rows_cache: dict = {}  # (project, method, file stamp) -> rows for the list
_undone: dict = {"method": None}  # the method an undo step left current, for the interface


# ---------- reading ----------

def is_own(method) -> bool:
    return isinstance((bd.methods.get(tuple(method)) or {}).get(OWN), dict)


def origin(method) -> tuple | None:
    own = (bd.methods.get(tuple(method)) or {}).get(OWN)
    src = own.get("from") if isinstance(own, dict) else None
    return tuple(src) if src else None


def _label(method) -> str:
    return " · ".join(str(p) for p in method)


def _require(method) -> tuple:
    m = tuple(method)
    if m not in bd.methods:
        raise KeyError(_("Diese Wirkungsmethode gibt es in diesem Projekt nicht."))
    return m


def _require_own(method) -> tuple:
    m = _require(method)
    if not is_own(m):
        raise models.ReadOnlyError(_("«{name}» ist keine eigene Methode und bleibt unverändert. Zum Ändern eine Kopie "
                                     "anlegen: «Zum Bearbeiten kopieren».", name=_label(m)))
    return m


def _fid(key) -> int | None:
    try:
        return int(bd.get_id(tuple(key)) if isinstance(key, (list, tuple)) else key)
    except (bd.errors.UnknownObject, TypeError, ValueError):
        return None


def _amount(cf) -> float:
    return float(cf.get("amount", 0.0) if isinstance(cf, dict) else cf)


def _loc_key(row):
    """None for a row without location or with the global one (what bw2calc uses), else its location."""
    if len(row) < 3 or row[2] is None or row[2] == bd.config.global_location:
        return None
    return row[2]


def _jsonable_loc(loc):
    return list(loc) if isinstance(loc, tuple) else loc


def _loc_text(loc) -> str:
    """A location in a file: a code as it is, a spatial unit (geocollection, id) as JSON."""
    if loc is None:
        return ""
    return json.dumps(list(loc), ensure_ascii=False) if isinstance(loc, (list, tuple)) else str(loc)


def _loc_from_text(text):
    s = str(text or "").strip()
    if not s:
        return None
    if s.startswith("["):
        try:
            v = json.loads(s)
        except ValueError:
            return s
        return tuple(v) if isinstance(v, list) else s
    return s


def _load(m: tuple) -> list:
    return list(bd.Method(m).load())


def _intermediate(m: tuple) -> Path:
    mm = bd.Method(m)
    return Path(bd.projects.dir) / mm._intermediate_dir / (mm.filename + ".pickle")


def fingerprint(m: tuple) -> str:
    """The rows and the unit of a method, to see whether it is still as LCA Wrench left it."""
    meta = bd.methods.get(tuple(m)) or {}
    h = hashlib.sha1(pickle.dumps(_load(tuple(m)), protocol=4))
    h.update(json.dumps([meta.get("unit"), meta.get("lca_wrench_units")], sort_keys=True, default=str).encode())
    return h.hexdigest()


def _flows(ids) -> dict[int, dict]:
    ids = list({int(i) for i in ids if i is not None})
    out: dict[int, dict] = {}
    for i in range(0, len(ids), 900):
        for nid, db, code, data in AD.select(AD.id, AD.database, AD.code, AD.data).where(AD.id << ids[i:i + 900]).tuples():
            out[nid] = {"name": data.get("name") or "", "categories": tuple(data.get("categories") or ()),
                        "unit": data.get("unit") or "", "database": db, "code": code, "type": data.get("type")}
    return out


def _rows(m: tuple) -> list[dict]:
    """The method's factors for the list: one per flow and location (rows of the same flow and location add up, as in
    bw2calc), sorted by flow name, compartment, then the normal factor before those by location."""
    try:
        st = _intermediate(m).stat()
        stamp = (st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = None
    k = (bd.projects.current, m, stamp)
    with _lock:
        if k in _rows_cache:
            return _rows_cache[k]
    data = _load(m)
    keys = {}
    for row in data:
        fid = _fid(row[0])
        key = (fid, _loc_key(row))
        if key in keys:
            keys[key]["factor"] += _amount(row[1])
            keys[key]["rows"] += 1
        else:
            keys[key] = {"factor": _amount(row[1]), "uncertain": isinstance(row[1], dict) and row[1].get("uncertainty type", 0) not in (0, 1),
                         "rows": 1}
    info = _flows(f for f, _l in keys)
    out = []
    for (fid, loc), v in keys.items():
        f = info.get(fid) or {"name": "?", "categories": (), "unit": "", "database": "", "code": ""}
        out.append({"flow": str(fid), "name": f["name"], "categories": " / ".join(f["categories"]), "unit": f["unit"],
                    "database": f["database"], "code": f["code"], "location": _jsonable_loc(loc),
                    "location_label": "" if loc is None else " · ".join(map(str, loc)) if isinstance(loc, tuple) else str(loc),
                    "factor": v["factor"], "uncertain": v["uncertain"], "missing": fid not in info,
                    **({"rows": v["rows"]} if v["rows"] > 1 else {})})
    out.sort(key=lambda r: (r["name"].lower(), r["categories"].lower(), r["flow"], r["location"] is not None, r["location_label"]))
    with _lock:
        for old in [o for o in _rows_cache if o[:2] == k[:2]]:
            del _rows_cache[old]
        while len(_rows_cache) > 6:
            _rows_cache.pop(next(iter(_rows_cache)))
        _rows_cache[k] = out
    return out


def setups_using(m: tuple) -> list[str]:
    return sorted(n for n, cs in bd.calculation_setups.items() if any(tuple(x) == m for x in cs.get("ia", [])))


def factors(method, q: str = "", offset: int = 0, limit: int = LIMIT, fu: dict | None = None) -> dict:
    """The method's factors for the editor: filtered by words (flow, compartment, location, database), a page of them;
    with `fu` ({"id", "amount"}) the product's score with this method, to see a change at once."""
    m = _require(method)
    meta = bd.methods[m]
    rows = _rows(m)
    words = [w for w in (q or "").lower().split() if w]
    hits = [r for r in rows if all(w in f"{r['name']} {r['categories']} {r['location_label']} {r['database']}".lower()
                                   for w in words)] if words else rows
    own = meta.get(OWN) if isinstance(meta.get(OWN), dict) else None
    src = tuple(own["from"]) if own and own.get("from") else None
    out = {"method": list(m), "family": overview.family_of(m), "name": overview.method_name(m),
           "unit": meta.get("unit") or "", "unit_short": short_unit(meta.get("unit")), "own": own is not None,
           "origin": list(src) if src else None, "origin_exists": bool(src and src in bd.methods),
           "created": own.get("created") if own else None, "description": meta.get("description") or "",
           "caution": meta.get("lca_wrench_caution") if isinstance(meta.get("lca_wrench_caution"), dict) else None,
           "units_table": bool(meta.get("lca_wrench_units")),
           "count": len(rows), "flows": len({r["flow"] for r in rows}),
           "by_location": sum(r["location"] is not None for r in rows),
           "matched": len(hits), "offset": int(offset), "rows": hits[int(offset):int(offset) + int(limit)],
           "setups": setups_using(m)}
    if fu:
        try:
            nid = int(fu["id"])
            out["score"] = {"id": str(nid), "amount": float(fu.get("amount", 1.0)),
                            "value": models.system_for(nid).score({nid: float(fu.get("amount", 1.0))}, m)}
        except Exception:  # noqa: BLE001 - a product that cannot be calculated here: the list still shows
            out["score"] = None
    return out


# ---------- writing ----------

def _backup_dir() -> Path:
    return registry.path().parent / "lca-wrench-undo"


def _backup(m: tuple) -> str:
    """The method as it is now, in a file for undo; its name."""
    folder = _backup_dir()
    folder.mkdir(parents=True, exist_ok=True)
    name = f"method-{uuid.uuid4().hex}.pickle"
    with open(folder / name, "wb") as f:
        pickle.dump({"name": list(m), "meta": _copy.deepcopy(dict(bd.methods[m])), "rows": _load(m)}, f, protocol=4)
    return name


def _read_backup(name: str) -> dict:
    with open(_backup_dir() / name, "rb") as f:  # written by _backup above, next to the registry
        return pickle.load(f)  # noqa: S301


def _prune() -> None:
    """Remove the files of steps no longer in any undo history (older than a minute: a step being written)."""
    folder = _backup_dir()
    if not folder.is_dir():
        return
    used = {e["undo"].get("before", {}).get("file") for j in registry.load().get("journal", {}).values() for e in j
            if isinstance(e.get("undo"), dict) and e["undo"].get("op") == "method_state"}
    now = time.time()
    for p in folder.glob("method-*.pickle"):
        try:
            if p.name not in used and now - p.stat().st_mtime > 60:
                p.unlink()
        except OSError:
            pass


def _put(m: tuple, meta: dict, rows: list) -> None:
    """Write the method under this name with this metadata and these rows (registered if new)."""
    clean = {k: v for k, v in _copy.deepcopy(dict(meta)).items() if k not in MANAGED}
    mm = bd.Method(m)
    if m in bd.methods:
        bd.methods[m] = {**clean, "abbreviation": bd.methods[m]["abbreviation"]}
    else:
        mm.register(**clean)
    mm.write(list(rows))


def _remove(m: tuple) -> None:
    """Deregister the method and remove its files (the undo history keeps its own copy)."""
    mm = bd.Method(m)
    files = []
    try:
        files = [_intermediate(m), mm.filepath_processed()]
    except Exception:  # noqa: BLE001 - metadata without abbreviation: nothing to remove
        pass
    mm.deregister()
    for p in files:
        try:
            Path(p).unlink(missing_ok=True)
        except OSError:
            pass


def forget(*methods) -> None:
    """Drop what the calculation keeps of these methods; the factorized background stays."""
    from . import completion, engine, flowmap, regional

    for mt in methods:
        if not mt:
            continue
        mt = tuple(mt)
        engine.forget_method(mt)
        flowmap.forget_method(mt)
        completion.forget_method(mt)
        regional.forget_method(mt)
        with _lock:
            for k in [k for k in _rows_cache if k[1] == mt]:
                del _rows_cache[k]


def _journal(label: tuple, now: tuple | None, before: tuple | None, file: str | None, setups: dict | None = None) -> None:
    u = {"op": "method_state", "now": {"name": list(now) if now else None, "fp": fingerprint(now) if now else None},
         "before": {"name": list(before) if before else None, "file": file}}
    if setups:
        u["setups"] = setups
    models._changed(label, u)
    _prune()


def _number(v) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(_("Der Faktor muss eine Zahl sein.")) from None
    if not math.isfinite(x):
        raise ValueError(_("Der Faktor muss eine Zahl sein."))
    return x


def _fmt(v: float) -> str:
    return f"{v:.6g}"


def _flow(flow) -> tuple[int, dict]:
    fid = _fid(flow)
    info = _flows([fid]).get(fid) if fid is not None else None
    if info is None:
        raise KeyError(_("Diesen Stofffluss gibt es in diesem Projekt nicht."))
    if models.roles().get(info["database"]) != "biosphere":
        raise ValueError(_("«{name}» ist kein Stofffluss (Emission oder Ressource).", name=info["name"]))
    return fid, info


def _flow_label(info: dict) -> str:
    return f"{info['name']} ({' / '.join(info['categories'])})" if info["categories"] else info["name"]


def _location(v):
    """A location from the interface: None (normal factor), a code, or a spatial unit as [geocollection, id]."""
    if v is None:
        return None
    if isinstance(v, (list, tuple)):
        if len(v) != 2:
            raise ValueError(_("Unbekannter Ort."))
        return tuple(v)
    s = str(v).strip()
    return None if not s or s == bd.config.global_location else s


def _write(m: tuple, rows: list, label: tuple) -> None:
    file = _backup(m)
    bd.Method(m).write(rows)
    forget(m)
    _journal(label, m, m, file)


def set_factor(method, flow, location, factor) -> dict:
    """The factor of a flow in an own method, its normal one (location None) or the one for a location; a flow or a
    location the method does not have yet is added. Rows of the same flow and location become one."""
    m = _require_own(method)
    fid, info = _flow(flow)
    loc = _location(location)
    value = _number(factor)
    rows = _load(m)
    hit = [i for i, r in enumerate(rows) if _fid(r[0]) == fid and _loc_key(r) == loc]
    if not hit and isinstance(loc, str):  # a country or region typed as a name ("Switzerland")
        loc = regions.resolve(loc) or loc
        hit = [i for i, r in enumerate(rows) if _fid(r[0]) == fid and _loc_key(r) == loc]
    name, where = _label(m), _flow_label(info)
    if hit:
        old = sum(_amount(rows[i][1]) for i in hit)
        first = rows[hit[0]]
        rows[hit[0]] = (first[0], value, *first[2:])
        for i in reversed(hit[1:]):
            del rows[i]
        label = (msg("Faktor von «{flow}» in «{method}»: {old} → {new}", flow=where, method=name, old=_fmt(old), new=_fmt(value))
                 if loc is None else
                 msg("Faktor von «{flow}» für {loc} in «{method}»: {old} → {new}", flow=where, loc=_loc_text(loc), method=name,
                     old=_fmt(old), new=_fmt(value)))
    else:
        rows.append((fid, value) if loc is None else (fid, value, loc))
        label = (msg("«{flow}» zu «{method}» hinzugefügt: {new}", flow=where, method=name, new=_fmt(value)) if loc is None else
                 msg("Faktor für {loc} zu «{flow}» in «{method}» hinzugefügt: {new}", flow=where, loc=_loc_text(loc), method=name,
                     new=_fmt(value)))
    _write(m, rows, label)
    return {"added": not hit, "location": _jsonable_loc(loc)}


def remove_factor(method, flow, location=None, whole: bool = False) -> dict:
    """Remove a flow from an own method (whole=True: with its factors by location), or its factor for a location
    (or its normal factor, location None)."""
    m = _require_own(method)
    fid = _fid(flow)
    info = _flows([fid]).get(fid) if fid is not None else None
    loc = _location(location)
    rows = _load(m)
    keep = [r for r in rows if not (_fid(r[0]) == fid and (whole or _loc_key(r) == loc))]
    if len(keep) == len(rows):
        raise KeyError(_("Diesen Faktor hat die Methode nicht."))
    if not keep:
        raise ValueError(_("Eine Methode braucht mindestens einen Faktor. Lösche sonst die ganze Methode."))
    where = _flow_label(info) if info else str(fid)
    label = (msg("«{flow}» aus «{method}» entfernt", flow=where, method=_label(m)) if whole or loc is None else
             msg("Faktor für {loc} von «{flow}» aus «{method}» entfernt", loc=_loc_text(loc), flow=where, method=_label(m)))
    meta = bd.methods[m]
    link = meta.get("lca_wrench_units")
    file = _backup(m)
    if whole and isinstance(link, dict) and str(fid) in (link.get("flows") or {}):
        # a flow of a table by spatial unit: its factors by unit go with it
        link = _copy.deepcopy(link)
        link["flows"].pop(str(fid), None)
        (link.get("homes") or {}).pop(str(fid), None)
        bd.methods[m] = {**meta, "lca_wrench_units": link}
    bd.Method(m).write(keep)
    forget(m)
    _journal(label, m, m, file)
    return {"removed": len(rows) - len(keep)}


def copy_name(method, family: str | None = None) -> tuple:
    """("Own methods", category, indicator) of the original, with "(copy 2)" … when that name exists."""
    m = tuple(method)
    rest = m[2:] if len(m) > 2 and overview._NAMESPACE.match(m[0]) else m[1:]
    rest = tuple(rest) or (m[0],)
    base = ((family or _("Eigene Methoden")),) + rest
    name, n = base, 1
    while name in bd.methods:
        n += 1
        name = base[:-1] + (_("{name} (Kopie {n})", name=base[-1], n=n),)
    return name


def copy(method) -> list:
    """An own method from any method: every row, the unit and the metadata, with its origin."""
    m = _require(method)
    new = copy_name(m)
    meta = _copy.deepcopy(dict(bd.methods[m]))
    meta[OWN] = {"from": list(m), "created": time.strftime("%Y-%m-%dT%H:%M:%S")}
    _put(new, meta, _load(m))
    forget(new)
    _journal(msg("Methode «{name}» kopiert als «{new}»", name=_label(m), new=_label(new)), new, None, None)
    return list(new)


def _rename_in_setups(old: tuple, new: tuple) -> list[str]:
    changed = []
    for name in list(bd.calculation_setups):
        cs = bd.calculation_setups[name]
        if any(tuple(x) == old for x in cs.get("ia", [])):
            cs["ia"] = [new if tuple(x) == old else x for x in cs["ia"]]
            bd.calculation_setups[name] = cs
            changed.append(name)
    if changed:
        bd.calculation_setups.serialize()
    return changed


def update(method, name: list[str] | None = None, unit: str | None = None) -> dict:
    """Rename an own method (family, category, indicator …) and/or change its unit, in one step. Calculation setups
    that use it are renamed along."""
    m = _require_own(method)
    new = m
    if name is not None:
        parts = [str(p).strip() for p in name]
        while parts and not parts[-1]:
            parts.pop()
        if len(parts) < 2 or not all(parts):
            raise ValueError(_("Der Name braucht mindestens zwei Teile: Methode und Kategorie."))
        new = tuple(parts)
        if new != m and new in bd.methods:
            raise ValueError(_("Eine Methode «{name}» gibt es schon.", name=_label(new)))
    meta = _copy.deepcopy(dict(bd.methods[m]))
    old_unit = meta.get("unit") or ""
    unit = old_unit if unit is None else str(unit).strip()
    if new == m and unit == old_unit:
        return {"method": list(m), "setups": []}
    file = _backup(m)
    meta["unit"] = unit
    setups = []
    if new != m:
        _put(new, meta, _load(m))
        _remove(m)
        setups = _rename_in_setups(m, new)
        label = msg("Methode «{name}» umbenannt in «{new}»", name=_label(m), new=_label(new))
    else:
        bd.methods[m] = meta
        label = msg("Einheit von «{name}»: {old} → {new}", name=_label(m), old=old_unit or "–", new=unit or "–")
    forget(m, new)
    _journal(label, new, m, file, {"rename": [list(new), list(m)]} if setups else None)
    return {"method": list(new), "setups": setups}


def delete(method) -> dict:
    """Delete an own method. Calculation setups that use it lose it (named in the answer); undo brings both back."""
    m = _require_own(method)
    file = _backup(m)
    dropped = {}
    for name in list(bd.calculation_setups):
        cs = bd.calculation_setups[name]
        ia = [tuple(x) for x in cs.get("ia", [])]
        if m in ia:
            dropped[name] = ia.index(m)
            cs["ia"] = [x for x in cs["ia"] if tuple(x) != m]
            bd.calculation_setups[name] = cs
    if dropped:
        bd.calculation_setups.serialize()
    _remove(m)
    forget(m)
    _journal(msg("Methode «{name}» gelöscht", name=_label(m)), None, m, file, {"restore": dropped} if dropped else None)
    return {"setups": sorted(dropped)}


# ---------- undo (models.undo) ----------

def check_undo(u: dict) -> None:
    now, before = u.get("now") or {}, u.get("before") or {}
    if now.get("name"):
        n = tuple(now["name"])
        if n not in bd.methods or fingerprint(n) != now.get("fp"):
            raise models.UndoConflict()
    if before.get("name") and before.get("name") != now.get("name") and tuple(before["name"]) in bd.methods:
        raise models.UndoConflict()
    if before.get("file") and not (_backup_dir() / before["file"]).is_file():
        raise models.UndoConflict()


def apply_undo(u: dict) -> None:
    now, before = u.get("now") or {}, u.get("before") or {}
    n = tuple(now["name"]) if now.get("name") else None
    b = tuple(before["name"]) if before.get("name") else None
    if n and (n != b or not before.get("file")):
        _remove(n)
    if before.get("file"):
        saved = _read_backup(before["file"])
        _put(tuple(saved["name"]), saved["meta"], saved["rows"])
    setups = u.get("setups") or {}
    if setups.get("rename"):
        new, old = (tuple(x) for x in setups["rename"])
        _rename_in_setups(new, old)
    if setups.get("restore") and b:
        for name, i in setups["restore"].items():
            if name in bd.calculation_setups:
                cs = bd.calculation_setups[name]
                ia = list(cs.get("ia", []))
                if b not in [tuple(x) for x in ia]:
                    ia.insert(min(int(i), len(ia)), b)
                    cs["ia"] = ia
                    bd.calculation_setups[name] = cs
        bd.calculation_setups.serialize()
    forget(n, b)
    _undone["method"] = list(b) if b else None


def take_undone() -> list | None:
    """The method the last undo step made current (or None), once."""
    m, _undone["method"] = _undone["method"], None
    return m


# ---------- export and import ----------

def _table(m: tuple) -> tuple[list[str], list[list]]:
    """The method's rows as a factor list (one line per row of the method)."""
    data = _load(m)
    info = _flows(_fid(r[0]) for r in data)
    lines = []
    for r in data:
        f = info.get(_fid(r[0])) or {"name": "", "categories": (), "unit": "", "database": "", "code": ""}
        loc = r[2] if len(r) > 2 else None
        lines.append([f["database"], f["code"], f["name"], "::".join(f["categories"]), f["unit"], _loc_text(loc), _amount(r[1])])
    lines.sort(key=lambda x: (x[2].lower(), x[3], x[5]))
    return list(COLUMNS), lines


def export(method, fmt: str = "csv") -> tuple[bytes, str, str]:
    m = _require(method)
    head, lines = _table(m)
    stem = re.sub(r'[\\/:*?"<>|]+', " ", " ".join(m)).strip()[:80] or "LCA Wrench"
    if fmt == "xlsx":
        import xlsxwriter

        buf = io.BytesIO()
        wb = xlsxwriter.Workbook(buf, {"in_memory": True, "nan_inf_to_errors": True})
        ws = wb.add_worksheet("LCIA")
        bold = wb.add_format({"bold": True, "bg_color": "#E8EEEA"})
        ws.write_row(0, 0, head, bold)
        for i, line in enumerate(lines, start=1):
            for j, v in enumerate(line):
                if isinstance(v, float):
                    ws.write_number(i, j, v)
                else:
                    ws.write_string(i, j, v)
        ws.freeze_panes(1, 0)
        for j, w in enumerate((18, 38, 40, 34, 10, 10, 14)):
            ws.set_column(j, j, w)
        wb.close()
        return buf.getvalue(), f"{stem}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    w.writerow(head)
    for line in lines:
        w.writerow([repr(v) if isinstance(v, float) else v for v in line])
    return ("﻿" + out.getvalue()).encode("utf-8"), f"{stem}.csv", "text/csv; charset=utf-8"


def _cells(data: bytes) -> list[list]:
    """The first sheet of an Excel file, or a CSV file (delimiter ; , or tab), as rows of cells."""
    if data[:4] == b"PK\x03\x04":
        import openpyxl

        try:
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as e:  # noqa: BLE001 - not a readable workbook
            raise ValueError(_("Die Datei lässt sich nicht lesen: {error}", error=str(e))) from None
        try:
            return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
        finally:
            wb.close()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):  # Excel on Windows writes cp1252; latin-1 reads any byte
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    first = text.split("\n", 1)[0]
    delim = max((";", ",", "\t"), key=first.count)
    return [r for r in csv.reader(io.StringIO(text), delimiter=delim)]


def _column(head: list) -> dict[str, int]:
    norm = [str(h or "").strip().lower() for h in head]
    out = {}
    for key, names in ALIASES.items():
        for i, h in enumerate(norm):
            if h in names:
                out[key] = i
                break
    return out


def _compartment(text) -> tuple:
    """A compartment as written in a file: "air::urban air close to ground" (bw2io) or "air / urban air …"."""
    s = str(text or "")
    parts = [p.strip() for p in (s.split("::") if "::" in s else s.split("/")) if p.strip()]
    return tuple(p.lower() for p in parts)


def _parse_number(v) -> float | None:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v) if math.isfinite(float(v)) else None
    s = str(v or "").strip().replace("−", "-").replace("'", "").replace("’", "")
    if not s:
        return None
    for t in (s, s.replace(",", ".")):
        try:
            x = float(t)
            return x if math.isfinite(x) else None
        except ValueError:
            continue
    return None


def read_table(data: bytes) -> tuple[list[tuple], list[dict], int]:
    """The rows of a factor list matched to the project's elementary flows: ([(flow id, factor, location)],
    [what did not match, with its line and why], number of lines read)."""
    rows = [r for r in _cells(data) if any(str(c or "").strip() for c in r)]
    start = next((i for i, r in enumerate(rows[:20]) if "amount" in _column(r) and ({"name", "code"} & set(_column(r)))), None)
    if start is None:
        raise ValueError(_("Die Datei hat keine Kopfzeile mit einer Spalte für den Faktor (amount oder factor) und einer "
                           "für den Fluss (code oder name)."))
    col = _column(rows[start])
    bio = [n for n, r in models.roles().items() if r == "biosphere"]
    by_name: dict | None = None
    matched, missing = [], []

    def cell(r, key):
        i = col.get(key)
        return r[i] if i is not None and i < len(r) else None

    for n, r in enumerate(rows[start + 1:], start=start + 2):
        name, comp, code, db = (str(cell(r, k) or "").strip() for k in ("name", "categories", "code", "database"))
        unit = str(cell(r, "unit") or "").strip()
        what = {"line": n, "name": name, "categories": str(cell(r, "categories") or "").strip(), "code": code}
        value = _parse_number(cell(r, "amount"))
        if value is None:
            missing.append({**what, "reason": "number"})
            continue
        ids = []
        if code:
            q = AD.select(AD.id).where(AD.code == code, AD.database << ([db] if db in bio else bio))
            ids = [i for (i,) in q.tuples()]
        if not ids and name:
            if by_name is None:
                by_name = {}
                for nid, d, data_ in AD.select(AD.id, AD.database, AD.data).where(AD.database << bio).tuples():
                    k = ((data_.get("name") or "").lower(), tuple(str(c).lower() for c in data_.get("categories") or ()))
                    by_name.setdefault(k, []).append((nid, d, data_.get("unit") or ""))
            key = _compartment(comp)
            cands = by_name.get((name.lower(), key)) or []
            if not cands and len(key) > 1 and key[-1] == "unspecified":  # bw2io drops it, flow lists differ
                cands = by_name.get((name.lower(), key[:-1])) or []
            if db in bio:
                cands = [c for c in cands if c[1] == db] or cands
            if unit:
                cands = [c for c in cands if c[2] == unit] or cands
            ids = [c[0] for c in cands]
        if not ids:
            missing.append({**what, "reason": "none"})
        elif len(ids) > 1:
            missing.append({**what, "reason": "several"})
        else:
            matched.append((ids[0], value, _loc_from_text(cell(r, "location"))))
    return matched, missing, len(rows) - start - 1


def import_table(method, data: bytes, filename: str = "", mode: str = "replace") -> dict:
    """A factor list (CSV or Excel) into an own method. mode "replace": the file's rows become the method's rows;
    "update": each row of the file sets the factor of its flow and location, the other factors stay. What did not
    match is reported; if nothing matched, nothing changes."""
    m = _require_own(method)
    if len(data) > MAX_BYTES:
        raise ValueError(_("Die Datei ist zu gross (höchstens 25 MB)."))
    if mode not in ("replace", "update"):
        raise ValueError(_("Unbekannte Art des Imports."))
    matched, missing, lines = read_table(data)
    if not matched:
        first = ", ".join(f"{x['line']}: {x['name'] or x['code']}" for x in missing[:5])
        raise ValueError(_("Keine Zeile der Datei passt zu einem Stofffluss dieses Projekts; nichts geändert ({lines}).",
                           lines=first or "–"))
    old = _load(m)
    kept = {}  # uncertainty of the rows as they were, where the file keeps their factor
    for r in old:
        if isinstance(r[1], dict):
            kept.setdefault((_fid(r[0]), _loc_key(r)), r[1])

    def cf(fid, loc, value):
        prev = kept.get((fid, None if loc in (None, bd.config.global_location) else loc))
        return prev if prev is not None and math.isclose(_amount(prev), value, rel_tol=1e-12, abs_tol=0) else value

    if mode == "replace":
        rows = [(fid, cf(fid, loc, v)) if loc is None else (fid, cf(fid, loc, v), loc) for fid, v, loc in matched]
    else:
        rows = list(old)
        for fid, v, loc in matched:
            key = None if loc in (None, bd.config.global_location) else loc
            hit = [i for i, r in enumerate(rows) if _fid(r[0]) == fid and _loc_key(r) == key]
            if hit:
                rows[hit[0]] = (rows[hit[0]][0], cf(fid, key, v), *rows[hit[0]][2:])
                for i in reversed(hit[1:]):
                    del rows[i]
            else:
                rows.append((fid, v) if loc is None else (fid, v, loc))
    label = msg("{n} Faktoren aus «{file}» in «{method}» übernommen", n=len(matched), file=filename or "?", method=_label(m))
    _write(m, rows, label)
    return {"lines": lines, "matched": len(matched), "unmatched": missing[:300], "unmatched_count": len(missing),
            "rows": len(rows), "mode": mode}
