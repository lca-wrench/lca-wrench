"""Characterization factors across elementary flow lists, through a flow mapping.

A project can hold data on two lists of elementary flows: ecoinvent's (biosphere3, also EXIOBASE as imported here)
and the EF 3.1 reference list (BAFU 2026 through sentier-brightway). A method is implemented on one of them: the
methods ecoinvent ships on biosphere3, sentier's EF 3.1 on ef-3.1-biosphere. On a product of the other list it finds
no factor and gives 0, which looks like a result.

The mapping "ecoinvent-3.11-biosphere-EF-3.1-biosphere" (randonneur_data, Chris Mutel and the UNEP GLAD mapping
task force, CC-BY 4.0; data/flowmaps) matches 9238 ecoinvent flows to EF 3.1 flows by UUID. With it, a method that
covers one list gets factors for the matched flows of the other: an EF flow takes the factor of the ecoinvent flows
matched to it (their mean), an ecoinvent flow the factor of its EF flow. Only flows of a list the method has no factor
on at all are filled, so a method's own factors (and its zeros) stay as they are; only pairs with the same unit count.

How well this works depends on the kind of impact. EF 3.1 is implemented on both lists in a project with ecoinvent's
LCIA methods and BAFU 2026, so each direction was checked against the native implementation on 7 to 8 products
(README): climate change, acidification, eutrophication, photochemical ozone, ionising radiation and land use agree
within a few per cent (mostly exactly) in both directions; ozone depletion only from EF to ecoinvent, mineral resources
only from ecoinvent to EF. Particulate matter (-5 to -25 %), toxicity, water use and energy resources (kg against
MJ) do not, so they are never filled. Topics as in overview.topic.

Applied in the calculation (engine.cvec, the cross-check, Monte Carlo), not written into the project. On by default,
can be switched off (registry "flowmap").

A flow list with ecoinvent's names but codes of its own (BAFU 2025, with ecoinvent 2's compartments: "high. pop." is
ecoinvent 3's "urban air close to ground") reaches the mapping through the names of its ecoinvent flows (`named`):
same name, unit and compartment. The methods written from GLAM's workbooks and Scherer et al.'s land use tables use
it to find their EF 3.1 flows in such a list; the calculation does not.
"""

from __future__ import annotations

import gzip
import json
import logging
import re
import threading
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
MAPPING = HERE / "data" / "flowmaps" / "ecoinvent-3.11-biosphere-EF-3.1-biosphere.json.gz"
SOURCE = ("ecoinvent 3.11 ↔ EF 3.1 (randonneur_data: Chris Mutel, UNEP GLAD mapping task force; CC-BY 4.0)")
TO_EF = frozenset({"climate", "acidification", "eutrophication", "smog", "radiation", "land", "minerals"})
TO_EI = frozenset({"climate", "acidification", "eutrophication", "smog", "radiation", "land", "ozone"})
_SAME_UNIT = {("m2*year", "m2*a"), ("m3*year", "m3*a")}
# ecoinvent 2's compartments, as BAFU 2025 names them, in ecoinvent 3's words (the contexts of the mapping's flows)
EI2_TOP = {"emissions to air": "air", "emissions to water": "water", "emissions to soil": "soil",
           "resources": "natural resource"}
EI2_SUB = {("air", "high. pop."): "urban air close to ground", ("air", "low. pop."): "non-urban air or from high stacks",
           ("air", "low. pop., long-term"): "low population density, long-term",
           ("air", "stratosphere + troposphere"): "lower stratosphere + upper troposphere",
           ("water", "river"): "surface water", ("water", "lake"): "surface water", ("water", "groundwater"): "ground-",
           ("water", "groundwater, long-term"): "ground-, long-term", ("water", "fossilwater"): "fossil well"}
UNITS = {"kilogram": "kg", "kilo becquerel": "kBq", "becquerel": "Bq", "square meter": "m2",
         "square meter-year": "m2*year", "cubic meter": "m3", "normal cubic meter": "Nm3", "cubic meter-year": "m3*year",
         "megajoule": "MJ"}
# a country or region at the end of a name: "Water, well, CH", "Water, RER", "Water, unspecified natural origin, GLO"
_COUNTRY = re.compile(r", (?:[A-Z]{2}|GLO|RoW|R[A-Z]{2})$")
# BAFU 2025's unit in a name: "Gas, natural/m3", "Wood, unspecified, standing/kg"
_PER_UNIT = re.compile(r"/(?:m3|kg)$")
# BAFU 2025's short names for ecoinvent's flows, as ecoinvent 3 names them ("Carbon dioxide" in air: BAFU's own
# Ecological Scarcity 2021 gives it the factor of "Carbon dioxide, fossil")
EI2_NAMES = {"coal, hard": "coal, hard, unspecified", "sand": "sand, unspecified", "clay": "clay, unspecified",
             "water, well": "water, well, in ground", "carbon dioxide": "carbon dioxide, fossil"}

_lock = threading.RLock()
_pairs: list[tuple[str, str]] | None = None
_index: dict = {}  # project -> (stamp, Index)
_added: dict = {}  # (project, stamp, method, num_cfs) -> {flow id: factor}
_dbs: dict = {}  # (project, stamp, method, num_cfs) -> frozenset of databases with factors
_named: dict = {}  # (project, stamp) -> {flow id: (EF flow or None, EF context or None)}
_source: tuple | None = None  # ({(name, context, unit): EF flow}, {ecoinvent context: EF context})


def pairs() -> list[tuple[str, str]]:
    """(ecoinvent UUID, EF 3.1 UUID) of the mapping, same unit only. Empty when the file is missing or broken, e.g.
    a new version copied over an older folder without it: then no factors are mapped, but everything else works."""
    global _pairs
    if _pairs is None:
        try:
            rows = json.loads(gzip.decompress(MAPPING.read_bytes()))["replace"]
        except (OSError, ValueError, KeyError, EOFError) as e:
            logging.getLogger("lca_wrench").error(
                "Flow mapping not available (%s): %s. Calculating without it. Unpack LCA Wrench again into an "
                "empty folder to get it back.", MAPPING, e)
            _pairs = []
            return _pairs
        _pairs = [(r["source"]["uuid"], r["target"]["uuid"]) for r in rows
                  if float(r["target"].get("unit_scaling", 1.0)) == 1.0
                  and (r["source"].get("unit") == r["target"].get("unit_name")
                       or (r["source"].get("unit"), r["target"].get("unit_name")) in _SAME_UNIT)]
    return _pairs


def enabled() -> bool:
    from . import registry

    return registry.load().get("flowmap", True) is not False


def set_enabled(on: bool) -> None:
    from . import engine, registry

    reg = registry.load()
    reg["flowmap"] = bool(on)
    registry.save(reg)
    with _lock:
        _added.clear()
    engine.bump_all()


class Index:
    """Which database each node id belongs to, and the matched flows of the project's lists."""

    def __init__(self):
        import bw2data as bd
        from bw2data.backends import ActivityDataset as AD

        src = {s for s, _ in pairs()}
        tgt = {t for _, t in pairs()}
        names = sorted(bd.databases)
        pos = {n: i for i, n in enumerate(names)}
        ids, dbi = [], []
        code_id: dict[str, dict[str, int]] = {}
        n_src: dict[str, int] = {}
        n_tgt: dict[str, int] = {}
        size: dict[str, int] = {}
        for i, code, db in AD.select(AD.id, AD.code, AD.database).tuples().iterator():
            if db not in pos:
                continue
            ids.append(i)
            dbi.append(pos[db])
            size[db] = size.get(db, 0) + 1
            if code in src or code in tgt:
                code_id.setdefault(db, {})[code] = i
                n_src[db] = n_src.get(db, 0) + (code in src)
                n_tgt[db] = n_tgt.get(db, 0) + (code in tgt)
        order = np.argsort(np.array(ids, dtype=np.int64))
        self.ids = np.array(ids, dtype=np.int64)[order]
        self.dbi = np.array(dbi, dtype=np.int32)[order]
        self.names = names
        # a list on one side of the mapping: most of its flows matched, or most of the mapping's side found in it
        ei = [db for db in names if (k := n_src.get(db, 0)) and k >= max(1, 0.5 * min(size[db], len(src)))]
        ef = [db for db in names if (k := n_tgt.get(db, 0)) and k >= max(1, 0.5 * min(size[db], len(tgt)))]
        self.links = []  # (ecoinvent list, EF list, {ei id: ef id}, {ef id: [ei ids]})
        for a in ei:
            for b in ef:
                if a == b:
                    continue
                to_ef, to_ei = {}, {}
                ca, cb = code_id.get(a, {}), code_id.get(b, {})
                for s, t in pairs():
                    if s in ca and t in cb:
                        to_ef[ca[s]] = cb[t]
                        to_ei.setdefault(cb[t], []).append(ca[s])
                if to_ef:
                    self.links.append((a, b, to_ef, to_ei))

    def dbs_of(self, node_ids) -> set[str]:
        node_ids = np.asarray(node_ids, dtype=np.int64)
        if not len(node_ids) or not len(self.ids):
            return set()
        k = np.searchsorted(self.ids, node_ids)
        k = np.clip(k, 0, len(self.ids) - 1)
        hit = self.ids[k] == node_ids
        return {self.names[i] for i in np.unique(self.dbi[k[hit]])}


def _stamp() -> tuple:
    """The databases of the project, by name: flow lists change with them (editing a model does not change them)."""
    import bw2data as bd

    return tuple(sorted(bd.databases))


def index() -> Index:
    import bw2data as bd

    p = bd.projects.current
    st = _stamp()
    with _lock:
        hit = _index.get(p)
        if hit is None or hit[0] != st:
            hit = (st, Index())
            _index[p] = hit
        return hit[1]


def _key(method: tuple) -> tuple:
    import bw2data as bd

    return (bd.projects.current, _stamp(), tuple(method), (bd.methods.get(tuple(method)) or {}).get("num_cfs"))


def forget_method(method: tuple) -> None:
    """Drop what is kept of one method (its factors changed: method_editor.py), and the flow lists all methods cover."""
    method = tuple(method)
    with _lock:
        for d in (_added, _dbs):
            for k in [k for k in d if k[2] == method or k[2] == "*"]:
                del d[k]


def method_dbs(method: tuple) -> frozenset[str]:
    """The databases (flow lists) the method has factors on."""
    from . import engine

    k = _key(method)
    with _lock:
        if k not in _dbs:
            _dbs[k] = frozenset(index().dbs_of(list(engine.method_cfs(tuple(method)))))
        return _dbs[k]


def _topic(method: tuple) -> str:
    from . import overview

    return overview.topic(tuple(method))


def fills(method: tuple) -> list[tuple[str, str]]:
    """(from list, to list) for each list the method gets factors on through the mapping."""
    if not enabled():
        return []
    have, tp = method_dbs(method), _topic(method)
    out = []
    for a, b, _, _ in index().links:
        if a in have and b not in have and tp in TO_EF:
            out.append((a, b))
        if b in have and a not in have and tp in TO_EI:
            out.append((b, a))
    return out


def added(method: tuple) -> dict[int, float]:
    """The factors the method gets through the mapping, per flow id (empty when none or switched off)."""
    from . import engine

    if not enabled():
        return {}
    k = _key(method)
    with _lock:
        if k in _added:
            return _added[k]
    out: dict[int, float] = {}
    todo = fills(method)
    if todo:
        cf = engine.method_cfs(tuple(method))
        for a, b, to_ef, to_ei in index().links:
            if (a, b) in todo:  # ecoinvent factors onto EF flows: the mean of the matched ecoinvent flows
                for ef_id, ei_ids in to_ei.items():
                    vals = [cf[i] for i in ei_ids if i in cf]
                    if vals:
                        out[ef_id] = sum(vals) / len(vals)
            if (b, a) in todo:  # EF factors onto ecoinvent flows
                for ei_id, ef_id in to_ef.items():
                    if ef_id in cf:
                        out[ei_id] = cf[ef_id]
    with _lock:
        _added[k] = out
    return out


def addition(method: tuple, flow_ids) -> np.ndarray | None:
    """The mapped factors over `flow_ids` (a matrix's biosphere rows), to add to the method's own; None if none."""
    add = added(method)
    if not add:
        return None
    vec = np.fromiter((add.get(int(f), 0.0) for f in flow_ids), dtype=float, count=len(flow_ids))
    return vec if vec.any() else None


def characterized() -> frozenset[str]:
    """The flow lists any method of the project has factors on. A list none has (BAFU's residual flows) cannot be
    missing from one method."""
    import bw2data as bd

    k = (bd.projects.current, _stamp(), "*", len(bd.methods))
    with _lock:
        if k not in _dbs:
            _dbs[k] = frozenset().union(*(method_dbs(m) for m in bd.methods)) if len(bd.methods) else frozenset()
        return _dbs[k]


def coverage(method: tuple, lists: set[str]) -> tuple[str, list[str]]:
    """How the method covers the flow lists a result draws on: "native", "mapped" (some through the mapping) or
    "missing", with the lists it has no factor for (only lists some method has factors on)."""
    lists = set(lists) & characterized()
    have = method_dbs(method)
    mapped = {b for _, b in fills(method)}
    missing = sorted(lists - have - mapped)
    if missing:
        return "missing", missing
    return ("mapped" if lists & mapped - have else "native"), []


def info() -> dict:
    """For the UI: is it on, and which lists of this project it links."""
    try:
        links = [[a, b] for a, b, _, _ in index().links]
    except Exception:  # noqa: BLE001 - an unusual project must not break the state
        links = []
    return {"enabled": enabled(), "links": links, "source": SOURCE}


# ---------- a flow list with ecoinvent's names but codes of its own (BAFU 2025) ----------

def _by_source() -> tuple[dict, dict]:
    """The mapping's ecoinvent flows {(name, context, unit): EF flow} (same scale only), and for each ecoinvent context
    the EF context most of its flows map to."""
    global _source
    if _source is None:
        try:
            rows = json.loads(gzip.decompress(MAPPING.read_bytes()))["replace"]
        except (OSError, ValueError, KeyError, EOFError):
            rows = []
        by: dict = {}
        contexts: Counter = Counter()
        for r in rows:
            s, t = r["source"], r["target"]
            if float(t.get("unit_scaling", 1.0)) != 1.0:
                continue
            ctx = tuple(str(c).lower() for c in s.get("context") or ())
            by.setdefault((str(s.get("name") or "").lower(), ctx, s.get("unit")), t)
            contexts[(ctx, tuple(t.get("context") or ()))] += 1
        to_ef: dict = {}
        for (a, b), _n in contexts.most_common():
            to_ef.setdefault(a, b)
        _source = (by, to_ef)
    return _source


def ei3_keys(name, data) -> tuple[tuple[str, ...], list[tuple], str | None] | None:
    """A flow of a list with ecoinvent's names (BAFU 2025) in ecoinvent 3's words: its names in lower case (also
    without a country or region at the end, "…, CH", "…, RER", without a unit at the end, "Gas, natural/m3", and in
    ecoinvent 3's words where BAFU's are short, EI2_NAMES), the compartments its own translate to (a land use flow in
    ecoinvent's land; a top-level compartment as itself and as "unspecified", a resource there also in each kind of
    resource), its unit as the mapping writes it (UNITS). None without a name or compartment."""
    cats = [str(c).strip().lower() for c in (data or {}).get("categories") or ()]
    if not name or not cats:
        return None
    top = EI2_TOP.get(cats[0], cats[0])
    if name.startswith(("Occupation, ", "Transformation, ")):
        contexts = [("natural resource", "land")]
    elif len(cats) > 1:
        contexts = [(top, EI2_SUB.get((top, cats[1]), cats[1]))]
    else:
        contexts = [(top, "unspecified"), (top,)]
        if top == "natural resource":
            contexts += [(top, s) for s in ("in ground", "in water", "in air", "biotic")]
    plain = [name.strip(), _COUNTRY.sub("", name.strip())]
    low = [n.lower() for n in dict.fromkeys(plain + [_PER_UNIT.sub("", n) for n in plain])]
    names = tuple(dict.fromkeys(low + [EI2_NAMES[n] for n in low if n in EI2_NAMES]))
    return names, contexts, UNITS.get(str((data or {}).get("unit") or "").strip().lower())


def named() -> dict[int, tuple[dict | None, tuple | None]]:
    """The flows of the project's lists whose codes are on neither side of the mapping (BAFU 2025): {flow id: (the EF
    3.1 flow the mapping's ecoinvent flow of the same name, unit and compartment leads to, else None; the EF context
    the flow's compartment translates to, else None)}. A name with a country at the end ("…, CH") also counts without
    it; a land use flow is in ecoinvent's land; a resource without sub-compartment takes the one its name has, if
    only one."""
    import bw2data as bd
    from bw2data.backends import ActivityDataset as AD

    from .engine import BIOSPHERE_NODE_TYPES

    # by the time each list was last written: a list written again under its name has other ids
    k = (bd.projects.current, tuple(sorted((n, str(m.get("modified"))) for n, m in bd.databases.items())))
    with _lock:
        if k not in _named:
            for old in [o for o in _named if o[0] == k[0]]:
                del _named[old]
        else:
            return _named[k]
    by, to_ef = _by_source()
    known = {s for s, _ in pairs()} | {t for _, t in pairs()}
    rows = list(AD.select(AD.id, AD.code, AD.database, AD.name, AD.data)
                .where(AD.type << list(BIOSPHERE_NODE_TYPES)).tuples().iterator())
    coded = {db for _i, code, db, _n, _d in rows if code in known}  # ecoinvent's or EF's list: by UUID, not here
    out: dict[int, tuple[dict | None, tuple | None]] = {}
    for i, _code, db, name, data in rows:
        if db in coded or not (keys := ei3_keys(name, data)):
            continue
        names, contexts, unit = keys
        hits: dict = {}
        for n in names:
            for c in contexts:
                t = by.get((n, c, unit))
                if t:
                    hits.setdefault(t["uuid"], t)
            if hits:
                break
        ef_ctx = next((to_ef[c] for c in contexts if c in to_ef), None)
        out[int(i)] = (next(iter(hits.values())) if len(hits) == 1 else None, ef_ctx)
    with _lock:
        _named[k] = out
    return out
