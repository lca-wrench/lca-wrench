"""GLAM toxicity methods, with the freshwater types of their metal factors.

GLAM, the Global Impact Assessment Method of the UNEP Life Cycle Initiative, publishes two Excel workbooks per impact
category (beta 1.1, Zenodo record 20630461, 24 June 2026, CC BY 4.0):

- the public one ("GLAM_HH_Human_Toxicity.xlsx", "GLAM_EQ_FW_Ecotoxicity.xlsx"): the factors matched to the EF 3.1
  flow list, one per flow, compartment and location (all GLO for toxicity). Flows without an EF 3.1 UUID (new
  substances, product applications) are left out here: Brightway has no flow for them;
- the researcher one ("GLAM_researcher_…", given on request): the developers' factors. For human toxicity and
  freshwater ecotoxicity they give the factors of metal ions (9 and 15) for three kinds of receiving freshwater, by
  water chemistry: "world neutral, medium hardness & DOC", "alkaline, high/medium DOC" and "acidic, low hardness &
  DOC". The public workbook has one factor, their average (checked: each public metal factor is the mean of the
  researcher's average factors of the compartments behind it, COMPARTMENTS).

LCA Wrench reads a public workbook into Brightway methods of the open project (family "GLAM"): the EF 3.1 flows by
their UUID, ecoinvent's through the flow mapping, the flows of a list with ecoinvent's names but codes of its own
(BAFU 2025) by the name of the ecoinvent flow (flowmap.named), else by their CAS number and compartment where the
workbook has one EF flow with them. With the researcher workbook of the same category loaded too, each
metal flow also gets one row per freshwater type, ``(flow, factor, ("freshwater", type))``: GLAM's own construction
of the public factor (the mean over the compartments behind it) with the type's factors instead of the average. A
process gets the factor of its freshwater type (``lca_wrench_freshwater``: neutral, alkaline or acidic; regional.py);
without one, GLAM's average applies. Neither workbook says which type applies where, so no location gets one by
itself. The workbooks stay on this computer (next to lca-wrench.json); nothing of them is bundled.
"""

from __future__ import annotations

import datetime
import gzip
import hashlib
import io
import json
import re
import threading

from .i18n import _

MAX_BYTES = 200 * 1024 * 1024  # the researcher workbooks are about 65 MB
FORMAT = "lca-wrench glam 1"
FAMILY = "GLAM"
LEVEL = "freshwater"
ARCHETYPES = {"world neutral, medium hardness & DOC": "neutral", "alkaline, high/medium DOC": "alkaline",
              "acidic, low hardness & DOC": "acidic"}
PUBLIC_SHEETS = ("CF_GLAM_midpoint", "CF_GLAM_damage", "Endpoint disag.")
RESEARCHER_SHEETS = ("CF_GLAM_researcher_midpoint", "CF_GLAM_researcher_damage")
# the public workbook's compartment (EF 3.1) and the researcher's compartments behind it: GLAM took the mean of these
COMPARTMENTS = {
    "Emissions to urban air close to ground": ("Emission to urban air",),
    "Emissions to non-urban air close to ground": ("Emission to cont. rural air",),
    "Emissions to air, unspecified": ("Emission to urban air", "Emission to cont. rural air"),
    "Emissions to air, indoor": ("Emission to household indoor air", "Emission to industrial indoor air"),
    "Emissions to household indoor air": ("Emission to household indoor air",),
    "Emissions to industrial indoor air": ("Emission to industrial indoor air",),
    "Emissions to near-person air": ("Emission to near-person air",),
    "Emissions to fresh water": ("Emission to cont. freshwater",),
    "Emissions to sea water": ("Emission to cont. sea water",),
    "Emissions to water, unspecified": ("Emission to cont. freshwater", "Emission to cont. sea water"),
    "Emissions to agricultural soil": ("Emission to cont. agric. soil",),
    "Emissions to non-agricultural soil": ("Emission to cont. natural soil",),
    "Emissions to soil, unspecified": ("Emission to cont. agric. soil", "Emission to cont. natural soil"),
}
_ARCH = re.compile(r"^(.*?) - to (.+?) water$")
# ISO2 codes GLAM's files lose: Namibia's "NA" reads as "not available" where the files are made, so its rows have an
# empty ISO2 code next to the ISO3 code "NAM"
_ISO2_LOST = {"NAM": "NA"}

_lock = threading.RLock()
_cache: dict = {}


def cas(value) -> str:
    """A CAS number without the leading zeros of GLAM's public files ("0007440-66-6" -> "7440-66-6")."""
    s = str(value or "").strip()
    return re.sub(r"^0+(?=\d)", "", s)


def _num(v) -> float | None:
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


# ---------- reading the workbooks ----------

def read(data: bytes) -> dict:
    """A public or a researcher GLAM workbook of toxicity."""
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 - zip, XML or openpyxl errors: not a workbook
        raise ValueError(_("Das ist keine Excel-Datei, die sich lesen lässt ({error}).", error=type(e).__name__)) from e
    try:
        if any(sh in wb.sheetnames for sh in RESEARCHER_SHEETS):
            return _read_researcher(wb)
        if any(sh in wb.sheetnames for sh in PUBLIC_SHEETS[:2]):
            return _read_public(wb)
        raise ValueError(_("Das ist keine Datei von GLAM (es fehlen die Blätter «CF_GLAM_midpoint» und "
                           "«CF_GLAM_damage»)."))
    finally:
        wb.close()


def _columns(ws, need: tuple[str, ...]):
    rows = ws.iter_rows(values_only=True)
    head = [str(h).strip() if h is not None else "" for h in next(rows, ())]
    col = {h: i for i, h in enumerate(head) if h}
    missing = [h for h in need if h not in col]
    if missing:
        raise ValueError(_("Im Blatt «{sheet}» fehlen Spalten ({error}).", sheet=ws.title, error=", ".join(missing)))
    return rows, col


def _key(typ, scenario, unit) -> str:
    return "|".join(str(x or "").strip() for x in (typ, scenario, unit))


def _read_public(wb) -> dict:
    need = ("FLOW_uuid", "FLOW_casnumber", "CF", "Unit", "FLOW_class2", "LCIAMethod_type", "LCIAMethod_name")
    methods: dict[str, list] = {}
    category = ""
    for sheet in PUBLIC_SHEETS:
        if sheet not in wb.sheetnames:
            continue
        rows, c = _columns(wb[sheet], need)
        i_iso2, i_loc = c.get("LCIAMethod_location_ISO2"), c.get("LCIAMethod_location")
        i_sc, i_name = c.get("Scenario"), c.get("FLOW_name")
        for r in rows:
            uuid, cf = r[c["FLOW_uuid"]], _num(r[c["CF"]])
            if not uuid or cf is None:
                continue  # no EF 3.1 flow (a new substance, an application to a product): nothing to match in Brightway
            loc = location(r[i_iso2] if i_iso2 is not None else None, r[i_loc] if i_loc is not None else None)
            if loc is None:
                continue  # a place that is not a country: not placed here (toxicity has GLO only)
            category = category or str(r[c["LCIAMethod_name"]] or "").strip()
            k = _key(r[c["LCIAMethod_type"]], r[i_sc] if i_sc is not None else "", r[c["Unit"]])
            methods.setdefault(k, []).append([str(uuid).strip(), cf, cas(r[c["FLOW_casnumber"]]),
                                              str(r[c["FLOW_class2"]] or "").strip(),
                                              str(r[i_name] or "").strip() if i_name is not None else "", loc])
    if not methods:
        raise ValueError(_("In der Datei stehen keine Faktoren mit einem Fluss von EF 3.1."))
    return {"kind": "public", "category": category or "GLAM", "methods": methods}


def location(iso2, loc) -> str | None:
    """A row's place: "" for the world (GLO, or no place given at all), a country's ISO2 code (from the ISO2 column,
    else from a lost one's ISO3 code, else a two-letter code in the location column), None for any other place.
    Only GLO counts as the world: a country whose code went missing must not stand for it."""
    a, b = str(iso2 or "").strip(), str(loc or "").strip()
    code = a or _ISO2_LOST.get(b) or (b if re.fullmatch(r"[A-Z]{2}|GLO", b) else "")
    if code == "GLO" or (not code and not b):
        return ""
    return code if re.fullmatch(r"[A-Z]{2}", code) else None


def _read_researcher(wb) -> dict:
    """The metal factors by freshwater type: {method key: {cas: {compartment: {"": average, type: factor}}}}, only for
    substances with factors by type, and their average factors."""
    need = ("FLOW_casnumber", "CF", "Unit", "FLOW_class1", "LCIAMethod_type", "LCIAMethod_name")
    every: dict[tuple, float] = {}  # (key, cas, compartment) -> the average factor, for every substance
    typed: dict[tuple, dict[str, float]] = {}
    names: dict[str, str] = {}
    category = ""
    for sheet in RESEARCHER_SHEETS:
        if sheet not in wb.sheetnames:
            continue
        rows, c = _columns(wb[sheet], need)
        i_sc, i_name = c.get("Scenario"), c.get("FLOW_name_org")
        for r in rows:
            cf = _num(r[c["CF"]])
            comp = str(r[c["FLOW_class1"]] or "").strip()
            if cf is None or not comp:
                continue
            category = category or str(r[c["LCIAMethod_name"]] or "").strip()
            k = _key(r[c["LCIAMethod_type"]], r[i_sc] if i_sc is not None else "", r[c["Unit"]])
            n = cas(r[c["FLOW_casnumber"]])
            m = _ARCH.match(comp)
            if m and m.group(2) in ARCHETYPES:
                typed.setdefault((k, n, m.group(1)), {})[ARCHETYPES[m.group(2)]] = cf
                if i_name is not None:
                    names[n] = str(r[i_name] or "").strip()
            else:
                every[(k, n, comp)] = cf
    factors: dict[str, dict] = {}
    for (k, n, comp), by_type in typed.items():
        if (k, n, comp) in every and len(by_type) == len(ARCHETYPES):
            factors.setdefault(k, {}).setdefault(n, {})[comp] = {"": every[(k, n, comp)], **by_type}
    if not factors:
        raise ValueError(_("In der Datei stehen keine Faktoren nach Gewässertyp."))
    return {"kind": "researcher", "category": category or "GLAM", "factors": factors, "names": names}


# ---------- keeping the files on this computer ----------

def folder():
    from . import factor_files

    return factor_files.folder() / "glam"


def _id(kind: str, category: str) -> str:
    return kind + "-" + ("".join(ch if ch.isalnum() else "-" for ch in category.lower()).strip("-") or "glam")


def files() -> list[dict]:
    from . import registry

    return sorted(registry.load().get("glam_files", {}).values(), key=lambda e: e["id"])


def load(data: bytes, filename: str) -> dict:
    if len(data) > MAX_BYTES:
        raise ValueError(_("Die Datei ist zu gross (höchstens {n} MB).", n=MAX_BYTES // (1024 * 1024)))
    return store(read(data), filename, hashlib.sha256(data).hexdigest())


def store(table: dict, filename: str, sha256: str = "") -> dict:
    """Keep a read workbook; replaces one of the same kind and category."""
    from . import registry

    fid = _id(table["kind"], table["category"])
    folder().mkdir(parents=True, exist_ok=True)
    path = folder() / f"{fid}.json.gz"
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(json.dumps({"format": FORMAT, "id": fid, "source": filename, **table},
                                             ensure_ascii=False).encode("utf-8")))
    tmp.replace(path)
    entry = {"id": fid, "kind": table["kind"], "category": table["category"], "file": filename, "stored": path.name,
             "loaded": datetime.date.today().isoformat(), "sha256": sha256}
    if table["kind"] == "public":
        entry["methods"] = len(table["methods"])
    else:
        entry["metals"] = len({n for by_cas in table["factors"].values() for n in by_cas})
    reg = registry.load()
    reg["glam_files"] = {**reg.get("glam_files", {}), fid: entry}
    registry.save(reg)
    with _lock:
        _cache.pop(fid, None)
    return entry


def unload(fid: str) -> None:
    from . import registry

    reg = registry.load()
    entry = reg.get("glam_files", {}).pop(fid, None)
    if entry is None:
        raise KeyError(_("Diese Datei von GLAM ist nicht geladen."))
    registry.save(reg)
    (folder() / entry["stored"]).unlink(missing_ok=True)
    with _lock:
        _cache.pop(fid, None)


def _table(entry: dict) -> dict | None:
    path = folder() / entry["stored"]
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    with _lock:
        hit = _cache.get(entry["id"])
        if hit and hit[0] == mtime:
            return hit[1]
    try:
        table = json.loads(gzip.decompress(path.read_bytes()))
    except (OSError, ValueError, EOFError):
        return None
    with _lock:
        _cache[entry["id"]] = (mtime, table)
    return table


# ---------- the methods in the project ----------

def method_name(category: str, key: str, keys=()) -> tuple[str, str, str]:
    """("GLAM", "HH Human Toxicity", "Midpoint, cancer"); with the unit only where two methods of the workbook would
    otherwise have the same name (the interface shows a method's unit anyway)."""
    typ, scenario, unit = key.split("|")
    label = ", ".join(x for x in (typ, scenario) if x)
    twins = [k for k in keys if k.rsplit("|", 1)[0] == key.rsplit("|", 1)[0]]
    return FAMILY, category, f"{label} ({unit})" if unit and len(twins) > 1 else label


def by_type(factors: dict, key: str, cas_no: str, compartment: str, cf: float) -> dict[str, float]:
    """The factor of each freshwater type for a row of the public workbook: GLAM's mean over the compartments behind
    it, with the type's factors, scaled to the public factor. {} where the researcher has no factors by type."""
    typ, scenario, unit = key.split("|")
    if typ.startswith("Damage"):  # "Damage (for analysis only)": the researcher's damage factors by scenario
        typ = "Damage"
    entry = factors.get(_key(typ, scenario, unit), {}).get(cas_no)
    comps = COMPARTMENTS.get(compartment)
    if not entry or not comps or any(c not in entry for c in comps):
        return {}
    average = sum(entry[c][""] for c in comps) / len(comps)
    if not average:
        return {}
    return {t: cf * (sum(entry[c][t] for c in comps) / len(comps)) / average for t in ARCHETYPES.values()}


def caution(category: str, key: str) -> dict:
    """The mark a GLAM method carries in the interface (metadata ``lca_wrench_caution``): factors in regional species
    loss (unit "regional PDF…") are not recommended, global species loss is the indicator to compare products with
    (the site methods of LCA Wrench used it only); and what GLAM's record says: the freshwater ecotoxicity factors are
    "under correction", damage factors "for analysis only", the beta is not intended to be cited."""
    typ, _scenario, unit = key.split("|")
    if unit.strip().lower().startswith("regional"):
        return {"level": "not_recommended",
                "reason": "Regional species loss: not recommended; use the methods in global species loss."}
    if "ecotox" in category.lower():
        return {"level": "not_recommended",
                "reason": "GLAM beta 1.1: the freshwater ecotoxicity factors are under correction (Zenodo record)."}
    if typ.startswith("Damage"):
        return {"level": "caution", "reason": "GLAM: damage factors for analysis only."}
    return {"level": "caution", "reason": "GLAM beta 1.1: not intended to be cited yet (UNEP Life Cycle Initiative)."}


def write_methods(category: str | None = None) -> dict:
    """Write the methods of every loaded public workbook (of one category, if given) into the open project, each metal
    flow with its factors by freshwater type where the researcher workbook of the same category is loaded. Returns
    what was written."""
    import bw2data as bd

    from . import factor_files

    loaded = files()
    researcher = {e["category"]: _table(e) for e in loaded if e["kind"] == "researcher"}
    written, flows, typed = [], 0, 0
    for e in loaded:
        if e["kind"] != "public" or (category is not None and e["category"] != category):
            continue
        table = _table(e)
        if not table:
            continue
        res = (researcher.get(table["category"]) or {}).get("factors", {})
        before = {m for m in bd.methods if len(m) == 3 and m[0] == FAMILY and m[1] == table["category"]}
        uuids = {row[0] for rows in table["methods"].values() for row in rows}
        codes = {u: [u, *factor_files._mapped(u)] for u in uuids}
        ids = factor_files._flow_ids({c for cs in codes.values() for c in cs})
        extra = _named_flows(table)  # BAFU 2025's flows: by ecoinvent's name, else by CAS number and compartment
        for key, rows in table["methods"].items():
            data, seen, n_typed = [], set(), 0
            for uuid, cf, cas_no, compartment, _name, loc in rows:
                targets = [fid for c in codes[uuid] for fid in ids.get(c, ())] + extra.get(uuid, [])
                if loc:  # a factor for a country (GLAM's regionalized categories): a row with that location
                    data.extend((fid, cf, loc) for fid in targets)
                    continue
                types = by_type(res, key, cas_no, compartment, cf) if res else {}
                for fid in targets:
                    if fid in seen:
                        continue  # two EF flows mapped onto one ecoinvent flow: the first one's factor
                    seen.add(fid)
                    data.append((fid, cf))
                    for t, v in types.items():
                        data.append((fid, v, (LEVEL, t)))
                    n_typed += bool(types)
            if not data:
                continue
            name = method_name(table["category"], key, table["methods"])
            m = bd.Method(name)
            m.register(unit=key.split("|")[2], source_file=e["file"],
                       description=f"GLAM (UNEP Life Cycle Initiative), beta, from {e['file']} (sha256 {e['sha256'][:12]}); "
                                   "metal factors by freshwater type from the researcher workbook where loaded.")
            bd.methods[name] = {**bd.methods[name], "lca_wrench_caution": caution(table["category"], key)}
            m.write(data)
            written.append(list(name))
            flows += len(seen)
            typed += n_typed
        for old in before - {tuple(w) for w in written}:  # a method of an earlier load under another name
            bd.Method(old).deregister()
    if written:
        from . import engine, regional

        regional.forget()
        engine.bump_all()
    return {"methods": written, "flows": flows, "typed": typed}


def _named_flows(table: dict) -> dict[str, list[int]]:
    """{EF 3.1 UUID: [flow ids]} of the flows of lists with ecoinvent's names but codes of their own (BAFU 2025): by
    the name of the mapping's ecoinvent flow, else by CAS number and the EF compartment their compartment translates
    to, where the workbook has exactly one EF flow with that CAS number in that compartment."""
    from bw2data.backends import ActivityDataset as AD

    from . import flowmap

    named = flowmap.named()
    out: dict[str, list[int]] = {}
    for i, (t, _c) in named.items():
        if t:
            out.setdefault(t["uuid"], []).append(i)
    rest = [i for i, (t, c) in named.items() if not t and c]
    if not rest:
        return out
    by_cas: dict[tuple, set] = {}
    for rows in table["methods"].values():
        for uuid, _cf, cas_no, compartment, _name, loc in rows:
            if cas_no and not loc:
                by_cas.setdefault((cas_no, compartment), set()).add(uuid)
    for k in range(0, len(rest), 900):
        for i, data in AD.select(AD.id, AD.data).where(AD.id << rest[k:k + 900]).tuples():
            c = cas((data or {}).get("CAS number"))
            hit = by_cas.get((c, named[i][1][-1])) if c else None
            if hit and len(hit) == 1:
                out.setdefault(next(iter(hit)), []).append(int(i))
    return out


def info() -> dict:
    """For the UI: the loaded workbooks and the GLAM methods of the open project."""
    import bw2data as bd

    return {"files": files(), "methods": sum(1 for m in bd.methods if m and m[0] == FAMILY)}
