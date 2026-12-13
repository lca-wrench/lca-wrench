"""The common impact methods for any project: ecoinvent's LCIA implementation as bw2io ships it.

bw2io, which LCA Wrench installs, carries ecoinvent's implementation of the common LCIA methods, version 3.9
(`bw2io/data/lcia/lcia_39_ecoinvent.zip`, from "LCIA_Implementation_3.9.xlsx": 762 methods in 44 families), on
ecoinvent's elementary flows (their UUIDs). Among them are the single scores LCA Wrench computes (singlescore.py):
ReCiPe 2016 endpoint (I, H, E), Ecological Scarcity 2021 (UBP) and EPS 2020d; and IMPACT 2002+, CML 2016, EDIP 2003,
TRACI 2.1, USEtox, IPCC 2013 and 2021, cumulative energy demand and others. A project gets them only with an ecoinvent
import. Here they are written into the open project (Start → Impact methods), onto the flow lists it has:

- ecoinvent's flow list: by UUID, as ecoinvent's own import does;
- the EF 3.1 flow list (BAFU 2026 through sentier-brightway): through the flow mapping (flowmap.py, CC BY 4.0). An EF
  flow matched by several ecoinvent flows gets their mean (they agree but for a handful of flows per method). Fossil
  fuels are in kg or m3 in ecoinvent and in MJ in EF 3.1: the factor per MJ is ecoinvent's per kg (or m3) divided by
  the fuel's net calorific value, from the same file (its EF 3.1 "fossil fuels" method: hard coal 18.01 MJ/kg, natural
  gas 36 MJ/m3, crude oil 43.4 MJ/kg …). Metal resources, which ecoinvent 3.9 names by their ore ("Copper, 0.99% in
  sulfide, Cu 0.36% and Mo 8.2E-3% in crude ore") and the mapping knows partly in other names, go to the EF flow the
  mapping gives the other ores of the same metal (kg of metal on both sides), where that is one flow. EF flows in a
  compartment the mapping leaves out (the lower stratosphere, which ozone depletion needs) take the factor of the
  ecoinvent flow of the same substance in the matching compartment (_bridge), EF's "Particles (PM10)" that of
  ecoinvent's coarse fraction, as ecoinvent's own EF 3.1 does (SAME_FLOW), and the volume of a final repository for
  radioactive waste, under "land use" in EF and a resource in ecoinvent, that of ecoinvent's flow (SAME_PLACE);
- a list with ecoinvent's names but codes of its own (BAFU 2025): by name and compartment (ecoinvent 2's compartments
  in ecoinvent 3's words, flowmap.ei3_keys), where the project's other methods have factors on the list. The units
  must go together (ecoinvent's are those of its elementary flows 3.9, the file's version, as bw2io ships them):
  water in kg against a factor per m3 takes a thousandth of it, activity in Bq against one per kBq too; natural gas in
  Nm3 counts as ecoinvent's Sm3 one to one, as ecoinvent's own table of version 2 to 3 flows does. Other units that
  differ (wood in kg against m3) get no factor and are listed ("units"). BAFU 2026's residual flows, which no method
  has a factor for, stay without: with factors from these methods only, the list would count as missing from every
  other method (flowmap.coverage).

Each method keeps ecoinvent's name, so its family, its single score and the method choice work as after an ecoinvent
import. A family the project has from elsewhere (ecoinvent's import, the Ecological Scarcity 2021 of the BAFU 2025
template) is not offered: two implementations in one family would mix in its single score. Each written method notes
its source and how many of its factors found a flow of the project (`lca_wrench_lcia`); written again, it is replaced,
and removed, it goes, together with its place in calculation setups.
"""

from __future__ import annotations

import gzip
import json
import re
import threading
from functools import lru_cache
from pathlib import Path

from .i18n import _

FILE = "lcia_39_ecoinvent.zip"
SOURCE = "ecoinvent LCIA implementation 3.9 (LCIA_Implementation_3.9.xlsx), as shipped by bw2io"
META = "lca_wrench_lcia"
# ecoinvent's EF 3.1 "fossil fuels": MJ (net calorific value) per kg or m3 of each fuel
NCV_METHOD = ("EF v3.1", "energy resources: non-renewable", "abiotic depletion potential (ADP): fossil fuels")
# the same flow under two names the mapping does not pair: ecoinvent's own EF 3.1 implementation (in the file) puts EF's
# factors of "Particles (PM10)" on its coarse fraction (5.48544e-05 near ground, 6.94042e-07 from high stacks)
SAME_FLOW = {"particles (pm10)": "particulate matter, > 2.5 um and < 10um"}
# the volume taken in a final repository for radioactive waste: in EF 3.1 under "land use", in ecoinvent a resource "in
# ground", same names and m3; the mapping pairs neither (Ecological Scarcity 2021 and EDIP 2003 characterize it)
_REPOSITORY = ("volume occupied, final repository for radioactive waste",
               "volume occupied, final repository for low-active radioactive waste")
SAME_PLACE = {(n, "land use"): (n, ("natural resource", "in ground")) for n in _REPOSITORY}
# a volume of gas: BAFU 2025 in m3 or Nm3, ecoinvent 3 in Sm3, one to one as in ecoinvent's table of version 2 to 3
# flows (bw2io's "ecoinvent elementary flows 2-3.xlsx": "Gas, natural, in ground" in Nm3 to the flow in Sm3)
_GAS = frozenset({"m3", "Nm3", "Sm3"})
FLOWS_39 = "ecoinvent elementary flows 3.9.xml"  # in bw2io's data/lci: the file's flows with their units
_ORE = re.compile(r"\bin (crude )?ore\b|%", re.I)
_NO_LT = re.compile(r"\bno LT$")
_SAME_UNIT = {("m2*year", "m2*a"), ("m3*year", "m3*a")}
# ecoinvent's methods count consumed water where ecoinvent's data put it, as water emitted to air (evaporation); data on
# the EF 3.1 list record withdrawals and releases and only part of the evaporation (BAFU 2026)
WATER_CAUTION = ("ecoinvent's implementation counts consumed water as water emitted to air (evaporation), as ecoinvent's "
                 "data record it. Data on the EF 3.1 flow list (BAFU 2026) record withdrawals and releases and only part "
                 "of the evaporation, so this method gets only part of their water consumption.")

_lock = threading.RLock()


def path() -> Path | None:
    """bw2io's file, None if this bw2io has none."""
    try:
        import bw2io
    except ImportError:
        return None
    p = Path(bw2io.__file__).resolve().parent / "data" / "lcia" / FILE
    return p if p.is_file() else None


@lru_cache(maxsize=1)
def _data() -> tuple[dict, ...]:
    """The file's methods: name (tuple), unit, rows (UUID, name, compartments, factor)."""
    import zipfile

    p = path()
    if p is None:
        return ()
    with zipfile.ZipFile(p) as z:
        raw = json.loads(z.read("data.json"))
    return tuple({"name": tuple(m["name"]), "unit": m.get("unit") or "",
                  "rows": tuple((e["input"][1], e["name"], _ctx(e.get("categories")), float(e["amount"]))
                                for e in m["exchanges"])}
                 for m in raw)


def _single(family: str) -> bool:
    """A family LCA Wrench makes a single score of (singlescore.py)."""
    from . import singlescore

    return any(p.search(family) for p in (singlescore._RECIPE, singlescore._ES, singlescore._EPS)) \
        or bool(singlescore._EF.match(family))


def families() -> list[dict]:
    """The file's families in its order: name, number of methods, single score or not, without long-term emissions
    (ecoinvent's "no LT") or not."""
    out: dict[str, dict] = {}
    for m in _data():
        f = m["name"][0]
        e = out.setdefault(f, {"family": f, "methods": 0, "single": _single(f), "no_lt": bool(_NO_LT.search(f))})
        e["methods"] += 1
    return list(out.values())


# ---------- from ecoinvent's flows to the EF 3.1 list ----------

@lru_cache(maxsize=1)
def _mapping() -> tuple[dict, ...]:
    """The rows of the flow mapping (flowmap.py); none when the file is missing or broken."""
    from . import flowmap

    try:
        return tuple(json.loads(gzip.decompress(flowmap.MAPPING.read_bytes()))["replace"])
    except (OSError, ValueError, KeyError, EOFError):
        return ()


@lru_cache(maxsize=1)
def _to_ef() -> dict[str, tuple[tuple[str, float], ...]]:
    """{ecoinvent UUID: ((EF 3.1 UUID, scale), …)}: the factor on the EF flow is the factor on the ecoinvent flow times
    the scale. Same unit: 1; a fuel in kg or m3 against MJ: 1 / its net calorific value; an ore without a pair of its
    own: the one EF flow of the other ores of its metal."""
    rows = _mapping()
    ncv = {}
    for m in _data():
        if m["name"] == NCV_METHOD:
            ncv = {u: f for u, _n, _c, f in m["rows"] if f > 0}
    out: dict[str, dict[str, float]] = {}
    metal: dict[str, set[str]] = {}
    for r in rows:
        s, t = r["source"], r["target"]
        su, tu = s.get("unit"), t.get("unit_name")
        if float(t.get("unit_scaling", 1.0)) != 1.0:
            continue
        if su == tu or (su, tu) in _SAME_UNIT:
            out.setdefault(s["uuid"], {})[t["uuid"]] = 1.0
            ctx = tuple(str(c).lower() for c in s.get("context") or ())
            if ctx == ("natural resource", "in ground") and su == "kg":
                metal.setdefault(_metal(s.get("name")), set()).add(t["uuid"])
        elif tu == "MJ" and ncv.get(s["uuid"]):
            out.setdefault(s["uuid"], {})[t["uuid"]] = 1.0 / ncv[s["uuid"]]
    for m in _data():
        for u, name, cats, _f in m["rows"]:
            if u in out or cats != ("natural resource", "in ground") or not _ORE.search(name):
                continue
            hit = metal.get(_metal(name), ())
            if len(hit) == 1:
                out[u] = {next(iter(hit)): 1.0}
    return {u: tuple(v.items()) for u, v in out.items()}


@lru_cache(maxsize=1)
def _units() -> dict[str, str]:
    """{ecoinvent UUID: unit} for the file's flows: ecoinvent's elementary flows 3.9 as bw2io ships them, else the flow
    mapping's."""
    out = {r["source"]["uuid"]: r["source"]["unit"] for r in _mapping() if r["source"].get("unit")}
    p = path()
    x = p.parent.parent / "lci" / FLOWS_39 if p else None
    if x is None or not x.is_file():
        return out
    import xml.etree.ElementTree as ET

    ns = "{http://www.EcoInvent.org/EcoSpold02}"
    try:
        for _ev, el in ET.iterparse(x):
            if el.tag == ns + "elementaryExchange":
                if u := (el.findtext(ns + "unitName") or "").strip():
                    out[el.get("id")] = u
                el.clear()
    except ET.ParseError:
        pass
    return out


def _scale(own: str | None, theirs: str | None, name: str) -> float | None:
    """The factor per unit of the project's flow is the file's (per `theirs`) times this; None if the units do not go
    together. A unit not known on either side: as it is."""
    if not own or not theirs or own == theirs or (own, theirs) in _SAME_UNIT or (theirs, own) in _SAME_UNIT \
            or (own in _GAS and theirs in _GAS):
        return 1.0
    per = {("Bq", "kBq"): 1e-3, ("kBq", "Bq"): 1e3}
    if name.strip().lower().startswith("water"):  # 1000 kg per m3
        per.update({("kg", "m3"): 1e-3, ("m3", "kg"): 1e3})
    return per.get((own, theirs))


def _metal(name) -> str:
    return str(name or "").split(",")[0].strip().lower()


def _ctx(c) -> tuple:
    return tuple(x for x in (str(y).strip().lower() for y in c or ()) if x and x != "unspecified")


@lru_cache(maxsize=1)
def _bridge() -> tuple[dict[str, set[str]], dict[tuple, tuple]]:
    """For EF flows the mapping has no ecoinvent flow for (the EF list has a flow per compartment, and the mapping
    leaves some compartments out, e.g. "Emissions to lower stratosphere and upper troposphere"): {EF UUID: the
    ecoinvent names the mapping pairs it with, in the file's version where the file has the flow (ecoinvent 3.11
    renamed some: "Methane, bromotrifluoro-, Halon 1301" is "Bromotrifluoromethane")}, and {EF compartments: the
    ecoinvent compartments most of the mapping's pairs from there have}."""
    from collections import Counter

    rows = _mapping()
    file_name = {u: name.strip().lower() for m in _data() for u, name, _c, _f in m["rows"]}  # 3.9's names
    names: dict[str, list[set]] = {}
    ctxs: Counter = Counter()
    for r in rows:
        s, t = r["source"], r["target"]
        e = names.setdefault(t["uuid"], [set(), set()])
        if float(t.get("unit_scaling", 1.0)) != 1.0 or not (
                s.get("unit") == t.get("unit_name") or (s.get("unit"), t.get("unit_name")) in _SAME_UNIT):
            continue
        # the file's name where it has the flow, else the mapping's (the file's names win: one of each would be two)
        if s["uuid"] in file_name:
            e[0].add(file_name[s["uuid"]])
        else:
            e[1].add(str(s.get("name") or "").strip().lower())
        ctxs[(_ctx(t.get("context")), _ctx(s.get("context")))] += 1
    to_ei: dict[tuple, tuple] = {}
    for (a, b), _n in ctxs.most_common():
        to_ei.setdefault(a, b)
    to_ei[("emissions", "emissions to air", "emissions to lower stratosphere and upper troposphere")] = \
        ("air", "lower stratosphere + upper troposphere")
    return {u: (a or b) for u, (a, b) in names.items()}, to_ei


# ---------- the open project's flows ----------

def _flows(uuids: set[str], named_dbs: frozenset = frozenset()) -> tuple[dict[str, list[int]], dict[str, list[int]], dict[tuple, list[int]],
                                     dict[tuple, list[int]]]:
    """The open project's flows: by ecoinvent UUID, by EF 3.1 UUID (the codes of the lists), those of lists with
    ecoinvent's names but codes of their own by (name, compartments) in ecoinvent 3's words, with their unit (of the
    lists in `named_dbs` only), and the EF flows the mapping has no ecoinvent flow for by the ecoinvent (name,
    compartments) they bridge to (_bridge, SAME_PLACE)."""
    from bw2data.backends import ActivityDataset as AD

    from . import factor_files, flowmap

    ef = {t for v in _to_ef().values() for t, _s in v}
    ids = factor_files._flow_ids(uuids | ef)
    by_ei = {u: ids.get(u, []) for u in uuids}
    by_ef = {u: ids.get(u, []) for u in ef}
    bridged: dict[tuple, list[int]] = {}
    pairs, to_ei = _bridge()
    found = sorted({i for v in by_ef.values() for i in v})
    lists: dict[str, int] = {}
    for k in range(0, len(found), 900):
        for (db,) in AD.select(AD.database).where(AD.id << found[k:k + 900]).tuples():
            lists[db] = lists.get(db, 0) + 1
    size = {d: AD.select().where(AD.database == d).count() for d in lists}
    # an EF 3.1 list: most of its flows with an EF UUID, or many (not a flow or two of another list)
    for db in [d for d, n in lists.items() if n >= min(100, 0.5 * size[d])]:
        flows = list(AD.select(AD.id, AD.code, AD.name, AD.data).where(AD.database == db).tuples().iterator())
        # the list's own names (sentier's "Bromotrifluoromethane"), learnt from its flows the mapping reaches, apart
        # for emissions and resources ("Arsenic" emitted is ecoinvent's "Arsenic ion", in the ground "Arsenic")
        names: dict[tuple, set[str]] = {(k, "emissions"): {v} for k, v in SAME_FLOW.items()}
        for _i, code, name, data in flows:
            if code in pairs and name:
                kind = (_ctx((data or {}).get("categories")) or ("",))[0]
                names.setdefault((name.strip().lower(), kind), set()).update(pairs[code])
        for i, code, name, data in flows:
            if code in pairs or not name:
                continue
            ctx = _ctx((data or {}).get("categories"))
            if same := SAME_PLACE.get((name.strip().lower(), (ctx or ("",))[0])):
                bridged.setdefault(same, []).append(int(i))
                continue
            ei = names.get((name.strip().lower(), (ctx or ("",))[0]), ())
            if len(ei) == 1 and (ei_ctx := to_ei.get(ctx)):
                bridged.setdefault((next(iter(ei)), ei_ctx), []).append(int(i))
    by_name: dict[tuple, list[tuple[int, str | None]]] = {}
    rest = sorted(flowmap.named()) if named_dbs else []
    for k in range(0, len(rest), 900):
        for i, db, name, data in (AD.select(AD.id, AD.database, AD.name, AD.data)
                                  .where(AD.id << rest[k:k + 900]).tuples()):
            keys = flowmap.ei3_keys(name, data) if db in named_dbs else None
            if not keys:
                continue
            names, contexts, unit = keys
            for n in names:
                for c in contexts:
                    by_name.setdefault((n, _ctx(c)), []).append((int(i), unit))
    return by_ei, by_ef, by_name, bridged


def rows_for(method: dict, flows) -> tuple[list[tuple[int, float]], dict]:
    """One method's rows for the open project, and what found a flow: {"factors", "found", "lists": {kind: n},
    "missing": [names], "units": [names found by name in a unit that does not go with the factor's]}."""
    by_ei, by_ef, by_name, bridged = flows
    to_ef = _to_ef()
    units = _units() if by_name else {}
    clash: dict[str, None] = {}
    direct: dict[int, float] = {}
    mapped: dict[int, list[float]] = {}
    found = 0
    lists = {"ecoinvent": 0, "ef": 0, "named": 0}
    missing: dict[str, None] = {}
    factors = 0
    for u, name, cats, f in method["rows"]:
        kinds = set()
        for i in by_ei.get(u, ()):
            direct.setdefault(i, f)
            kinds.add("ecoinvent")
        for t, scale in to_ef.get(u, ()):
            for i in by_ef.get(t, ()):
                mapped.setdefault(i, []).append(f * scale)
                kinds.add("ef")
        for i, own in by_name.get((name.lower(), cats), ()):
            scale = _scale(own, units.get(u), name)
            if scale is None:
                clash.setdefault(name)
                continue
            direct.setdefault(i, f * scale)
            kinds.add("named")
        for i in bridged.get((name.lower(), cats), ()):
            mapped.setdefault(i, []).append(f)
            kinds.add("ef")
        if f != 0:  # an explicit zero is written, but counts as no factor
            factors += 1
            found += bool(kinds)
            for k in kinds:
                lists[k] += 1
            if not kinds:
                missing.setdefault(name)
    data = list(direct.items()) + [(i, sum(v) / len(v)) for i, v in mapped.items() if i not in direct]
    return data, {"factors": factors, "found": found, "lists": lists, "missing": list(missing)[:20],
                  "units": list(clash)[:20]}


# ---------- the catalogue and writing ----------

def _family(mt: tuple) -> str:
    from . import overview

    return overview.method_family(mt)


def catalog() -> dict:
    """For the dialog: the file's families, each with its state in the open project ("written" by LCA Wrench from
    this file, "other" from elsewhere, so not offered, or none)."""
    import bw2data as bd

    ours: dict[str, int] = {}
    other: set[str] = set()
    for mt in bd.methods:
        if isinstance(bd.methods[mt].get(META), dict):
            ours[mt[0]] = ours.get(mt[0], 0) + 1
        else:
            other.add(_family(mt))
    fams = [{**f, "state": "written" if f["family"] in ours else "other" if f["family"] in other else None,
             "written": ours.get(f["family"], 0)} for f in families()]
    return {"available": path() is not None, "source": SOURCE, "families": fams}


def write(names: list[str]) -> dict:
    """Write the methods of these families into the open project (again, if written before). Returns per family the
    methods written and the share of factors that found a flow, and the families refused (from elsewhere)."""
    import bw2data as bd

    from . import engine, flowmap, method_editor, regional

    if path() is None:
        raise ValueError(_("Diese Installation von bw2io enthält die Methoden von ecoinvent nicht ({file}).", file=FILE))
    known = {f["family"] for f in families()}
    unknown = [n for n in names if n not in known]
    if unknown:
        raise ValueError(_("Unbekannte Methodenfamilie: {name}", name=", ".join(unknown)))
    cat = {f["family"]: f for f in catalog()["families"]}
    refused = [n for n in names if cat[n]["state"] == "other"]
    todo = [n for n in names if n not in refused]
    methods = [m for m in _data() if m["name"][0] in todo]
    # by name only onto lists other methods have factors on (BAFU 2025's): a list none has (BAFU 2026's residual
    # flows) cannot be missing from a method (flowmap.characterized), and with factors here it would be missing from all
    others = [mt for mt in bd.methods if not isinstance(bd.methods[mt].get(META), dict)]
    named_dbs = frozenset().union(*(flowmap.method_dbs(mt) for mt in others))
    with _lock:
        flows = _flows({u for m in methods for u, *_ in m["rows"]}, named_dbs)
    out: dict[str, dict] = {}
    touched = []
    for m in methods:
        data, info = rows_for(m, flows)
        fam = out.setdefault(m["name"][0], {"methods": 0, "empty": 0, "factors": 0, "found": 0})
        if not data:
            fam["empty"] += 1
            continue
        name = m["name"]
        mm = bd.Method(name)
        mm.register(unit=m["unit"], filename=FILE,
                    description=f"{SOURCE}. Written by LCA Wrench onto this project's flow lists.")
        extra = {}
        if info["lists"]["ef"] and any(f and (n == "Water" or n.startswith("Water, ")) for _u, n, _c, f in m["rows"]):
            extra["lca_wrench_caution"] = {"level": "caution", "reason": WATER_CAUTION}
        meta = {k: v for k, v in bd.methods[name].items() if k != "lca_wrench_caution"}
        bd.methods[name] = {**meta, META: {"source": SOURCE, **info}, **extra}
        mm.write(data)
        touched.append(name)
        fam["methods"] += 1
        fam["factors"] += info["factors"]
        fam["found"] += info["found"]
    # a method of these families written before, now without a flow of the project: it goes
    for mt in [mt for mt in bd.methods if mt[0] in todo and isinstance(bd.methods[mt].get(META), dict)
               and mt not in set(touched)]:
        _drop(mt)
    if touched:
        method_editor.forget(*touched)
        regional.forget()
        engine.bump_all()
    return {"families": out, "refused": refused}


def _drop(mt: tuple) -> list[str]:
    """Remove a written method and its place in calculation setups; the setups it was in."""
    import bw2data as bd

    from . import method_editor

    setups = []
    for name in list(bd.calculation_setups):
        cs = bd.calculation_setups[name]
        if any(tuple(x) == mt for x in cs.get("ia", [])):
            cs["ia"] = [x for x in cs["ia"] if tuple(x) != mt]
            bd.calculation_setups[name] = cs
            setups.append(name)
    if setups:
        bd.calculation_setups.serialize()
    method_editor._remove(mt)
    method_editor.forget(mt)
    return setups


def remove(names: list[str]) -> dict:
    """Remove the methods LCA Wrench wrote from the file for these families (never others of the same name)."""
    import bw2data as bd

    from . import engine

    gone, setups = 0, set()
    for mt in [mt for mt in bd.methods if mt[0] in names and isinstance(bd.methods[mt].get(META), dict)]:
        setups.update(_drop(mt))
        gone += 1
    if gone:
        engine.bump_all()
    return {"removed": gone, "setups": sorted(setups)}
