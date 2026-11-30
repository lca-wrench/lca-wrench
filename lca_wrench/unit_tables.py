"""Tables of factors by spatial unit, loaded from the user's files.

Two kinds, both read here and kept next to lca-wrench.json (never in a project, never bundled):

- **PM health impacts per unit of the universal layer** (Oberschelp, Pfister, Hellweg 2020, "Globally regionalized
  monthly life cycle impact assessment of particulate matter", ES&T 54, doi 10.1021/acs.est.0c05691): the aggregated
  table "6_CFs_LCI-LCIA_universal_matching_polygons.csv", one row per unit of the universal regionalization layer
  (spatial.py, by its OBJECTID), DALY per kg of PM2.5, SO2, NOx and NH3 for four emission heights, three effect models
  and each month and time of day. LCA Wrench keeps the annual, day-and-night averages (48 columns) and writes one
  method per effect model into the project. A flow's height follows its compartment (HEIGHTS); air without a height
  counts as ground level. The method's normal factor is the area-weighted mean over all units with a factor, the
  global counterpart of the table's location-unweighted factors.
- **A table of factors per watershed, ecoregion or unit** (TABLE_COLUMNS): a key column named after the level
  (BAS34S_ID, eco_code, OBJECTID …), a flow column (the flow's UUID or code) and a factor column. A row whose key is
  GLO or empty gives the flow's normal factor; without one, the area-weighted mean over the layer's units.

The methods written carry a link to their table (metadata ``lca_wrench_units``); regional.py reads the factors by
unit through `factors_for`. Both need the regionalization layer loaded (spatial.py).
"""

from __future__ import annotations

import csv
import datetime
import gzip
import json
import re
import threading
from pathlib import Path

import numpy as np

from .i18n import _

MAX_BYTES = 2 * 1024 ** 3  # the PM table of the universal layer is about 590 MB
FORMAT = "lca-wrench unit table 1"
PM_FAMILY = "Oberschelp et al. 2020"
PM_CATEGORY = "Particulate matter, human health"
PM_SUBSTANCES = {  # the table's substance and the names of the flows it applies to
    "PM2.5": re.compile(r"^(particles \((pm0\.2 - )?pm2\.5\)|particulates?, < 2\.5 um|particulate matter, < 2\.5 um)$", re.I),
    "SO2": re.compile(r"^sulph?fur dioxide$", re.I),
    "NOx": re.compile(r"^nitrogen (oxides|dioxide)$", re.I),  # NO2 counts as NOx (as NO2)
    "NH3": re.compile(r"^ammonia$", re.I),
}
HEIGHTS = ("Ground_level", "Low_stack", "High_stack", "Very_high_stack")
EFFECTS = ("Average", "Marginal", "Linear")
TABLE_FAMILY = "Factors by spatial unit"
TABLE_COLUMNS = {"flow": ("flow", "flow_uuid", "uuid", "code", "flow code"),
                 "factor": ("factor", "cf", "value", "characterization factor")}
# the key column of a generic table and its level (eco_code with numbers: marine ecoregions, as ECO_CODE in the layer)
KEYS = {"bas34s_id": "watershed", "watershed": "watershed", "basin": "watershed", "eco_code": "ecoregion",
        "ecoregion": "ecoregion", "objectid": "unit", "marine": "marine", "meow": "marine", "f_code": "fishing",
        "fishing area": "fishing", "fao": "fishing"}

_lock = threading.RLock()
_cache: dict = {}


def height(compartment: tuple) -> str | None:
    """The emission height class of an air compartment; None for compartments the table does not cover (indoor,
    stratosphere, long-term) or other media. Air without a height is ground level."""
    cats = [str(c).strip().lower() for c in compartment or ()]
    top = " ".join(cats[:2])
    if "air" not in top or "water" in top or "soil" in top:
        return None
    sub = cats[-1] if len(cats) > 1 and "emissions to air" != cats[-1] else ""
    if any(w in sub for w in ("long-term", "stratosphere", "indoor")):
        return None
    if "very high stack" in sub:
        return "Very_high_stack"
    if "low stack" in sub:
        return "Low_stack"
    if "high stack" in sub or "low. pop" in sub or "low population" in sub:  # ecoinvent 2: low population density
        return "High_stack"
    if not sub or "close to ground" in sub or "high. pop" in sub or "unspecified" in sub or sub == "air":
        return "Ground_level"
    return None


class UnitArray:
    """Factors by unit of the layer, indexed by its OBJECTID: a mapping {"42309": factor} over a numpy array."""

    def __init__(self, values: np.ndarray):
        self.values = values  # index: OBJECTID; NaN where the table has no factor

    def _i(self, key) -> int | None:
        try:
            i = int(key)
        except (TypeError, ValueError):
            return None
        return i if 0 <= i < len(self.values) and not np.isnan(self.values[i]) else None

    def __contains__(self, key) -> bool:
        return self._i(key) is not None

    def __getitem__(self, key) -> float:
        i = self._i(key)
        if i is None:
            raise KeyError(key)
        return float(self.values[i])

    def get(self, key, default=None):
        i = self._i(key)
        return default if i is None else float(self.values[i])

    def __len__(self) -> int:
        return int(np.count_nonzero(~np.isnan(self.values)))

    def items(self):
        for i in np.flatnonzero(~np.isnan(self.values)):
            yield str(int(i)), float(self.values[i])

    def at(self, objectids: np.ndarray) -> np.ndarray:
        """The factors of many units at once (NaN outside the table)."""
        ids = np.asarray(objectids, dtype=np.int64)
        out = np.full(len(ids), np.nan)
        ok = (ids >= 0) & (ids < len(self.values))
        out[ok] = self.values[ids[ok]]
        return out


# ---------- reading ----------

def read(path: str | Path, name: str = "") -> dict:
    """A table of factors by spatial unit from a file on this computer (CSV, or XLSX for the generic kind)."""
    path = Path(path)
    with path.open("rb") as f:
        head = f.read(4)
    if head[:2] != b"PK":
        with path.open(encoding="utf-8-sig", errors="replace", newline="") as f:
            first = f.readline()
        if first.startswith("Value;OBJECTID;") and "Characterization_factor_" in first:
            return read_pm(path)
    rows = _xlsx_rows(path) if head[:2] == b"PK" else _csv_rows(path)
    try:
        return read_table(rows)
    finally:
        rows.close()  # closes the file at once, also after an error (Windows cannot delete an open file)


def _csv_rows(path: Path):
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as f:
        sample = f.read(4096)
        f.seek(0)
        delim = ";" if sample.count(";") > sample.count(",") else ","
        yield from csv.reader(f, delimiter=delim)


def _xlsx_rows(path: Path):
    import openpyxl

    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 - zip, XML or openpyxl errors: not a workbook
        raise ValueError(_("Das ist keine Excel-Datei, die sich lesen lässt ({error}).", error=type(e).__name__)) from e
    try:
        for r in wb.worksheets[0].iter_rows(values_only=True):
            yield ["" if v is None else str(v) for v in r]
    finally:
        wb.close()


def _num(s) -> float:
    try:
        return float(str(s).strip())
    except (TypeError, ValueError):
        return np.nan  # "N/A" and empty cells


def read_pm(path: Path) -> dict:
    """The annual, day-and-night PM factors by unit of the universal layer, and the layer ids of each row to check
    that they belong to the loaded layer."""
    from . import spatial

    L = spatial.layer()
    if L is None:
        raise ValueError(_("Lade zuerst die Regionalisierungsschicht: die Faktoren gelten für ihre Einheiten."))
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as f:
        head = f.readline().rstrip("\r\n").split(";")
        meta = {}
        for _row in range(6):
            r = f.readline().rstrip("\r\n").split(";")
            meta[r[0].strip()] = r
        need = ("Substance", "Height_class", "Month", "Time_of_day", "Effect_model", "Unit")
        if any(k not in meta for k in need):
            raise ValueError(_("Der Kopf der Tabelle ist nicht der von Oberschelp et al. (Zeilen {rows}).",
                               rows=", ".join(need)))
        cols = [j for j, h in enumerate(head) if h.startswith("Characterization_factor")
                and meta["Month"][j] == "Annual_average" and meta["Time_of_day"][j] == "Day_night_average"]
        columns = [{"substance": meta["Substance"][j], "height": meta["Height_class"][j],
                    "effect": meta["Effect_model"][j], "unit": meta["Unit"][j]} for j in cols]
        if not columns:
            raise ValueError(_("In der Tabelle stehen keine Jahresmittel."))
        i_oid, i_ws = head.index("OBJECTID"), head.index("BAS34S_ID")
        oids, ws, rows = [], [], []
        for line in f:
            r = line.rstrip("\r\n").split(";")
            if len(r) < len(head):
                continue
            oids.append(int(_num(r[i_oid])))
            ws.append(r[i_ws].strip())
            rows.append([_num(r[j]) for j in cols])
    objectid = np.array(oids, dtype=np.int64)
    values = np.array(rows, dtype=float).reshape(len(oids), len(cols))
    # the rows must be the units of the loaded layer: their watersheds agree
    unit_of = {int(o): u for u, o in enumerate(L.objectid)}
    same = [L.id("watershed", unit_of[o]) == (w if w not in ("", "0", "-1", "N/A") else None)
            for o, w in zip(oids, ws) if o in unit_of]
    if len(same) < 0.99 * len(oids) or sum(same) < 0.99 * len(same):
        raise ValueError(_("Die Tabelle passt nicht zur geladenen Regionalisierungsschicht (andere Einheiten)."))
    return {"kind": "pm", "columns": columns, "objectid": objectid, "values": values}


def read_table(rows) -> dict:
    """A table of factors per watershed, ecoregion, marine ecoregion, fishing area or unit (TABLE_COLUMNS)."""
    from . import spatial

    rows = iter(rows)
    head = [h.strip() for h in next(rows, [])]
    low = [h.lower() for h in head]
    key = next(((j, KEYS[h]) for j, h in enumerate(low) if h in KEYS), None)
    flow = next((low.index(c) for c in TABLE_COLUMNS["flow"] if c in low), None)
    factor = next((low.index(c) for c in TABLE_COLUMNS["factor"] if c in low), None)
    if key is None or flow is None or factor is None:
        raise ValueError(_("Die Tabelle braucht eine Spalte für die Einheit (z.B. BAS34S_ID oder eco_code), eine für "
                           "den Fluss (flow) und eine für den Faktor (factor)."))
    j, level = key
    flows: dict[str, dict] = {}
    for r in rows:
        if len(r) <= max(j, flow, factor) or not str(r[flow]).strip():
            continue
        v = _num(r[factor])
        if np.isnan(v):
            continue
        f = flows.setdefault(str(r[flow]).strip(), {"default": None})
        k = str(r[j]).strip()
        if k in ("", "GLO"):
            f["default"] = v
            continue
        # eco_code names the terrestrial ecoregions (PA0445), ECO_CODE the marine ones (20025) in the layer
        lv = "marine" if level == "ecoregion" and re.fullmatch(r"\d+", k) else level
        f.setdefault("levels", {}).setdefault(lv, {})[spatial.normal_id(lv, k)] = v
    if not flows:
        raise ValueError(_("In der Tabelle stehen keine Faktoren."))
    return {"kind": "table", "flows": flows}


# ---------- keeping the tables on this computer ----------

def folder() -> Path:
    from . import factor_files

    return factor_files.folder() / "units"


def files() -> list[dict]:
    from . import registry

    return sorted(registry.load().get("unit_tables", {}).values(), key=lambda e: e["id"])


def store(table: dict, filename: str, sha256: str = "") -> dict:
    from . import registry

    stem = re.sub(r"[^a-z0-9.-]+", "-", Path(filename or "table").stem.lower()).strip("-") or "table"
    fid = ("pm-" if table["kind"] == "pm" else "table-") + stem
    folder().mkdir(parents=True, exist_ok=True)
    if table["kind"] == "pm":
        path = folder() / f"{fid}.npz"
        tmp = folder() / f"{fid}.tmp.npz"
        np.savez_compressed(tmp, objectid=table["objectid"], values=table["values"],
                            columns=np.array([json.dumps(c) for c in table["columns"]]))
        tmp.replace(path)
        extra = {"units": int(len(table["objectid"])), "columns": len(table["columns"])}
    else:
        path = folder() / f"{fid}.json.gz"
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(json.dumps({"format": FORMAT, **table}, ensure_ascii=False).encode("utf-8")))
        tmp.replace(path)
        levels = {lv for f in table["flows"].values() for lv in f.get("levels", {})}
        extra = {"flows": len(table["flows"]), "levels": sorted(levels)}
    entry = {"id": fid, "kind": table["kind"], "file": filename, "stored": path.name, "sha256": sha256,
             "loaded": datetime.date.today().isoformat(), **extra}
    reg = registry.load()
    reg["unit_tables"] = {**reg.get("unit_tables", {}), fid: entry}
    registry.save(reg)
    with _lock:
        _cache.clear()
    from . import engine, regional

    regional.forget()
    engine.bump_all()
    return entry


def unload(fid: str) -> None:
    from . import engine, registry, regional

    reg = registry.load()
    entry = reg.get("unit_tables", {}).pop(fid, None)
    if entry is None:
        raise KeyError(_("Diese Tabelle mit Faktoren nach räumlicher Einheit ist nicht geladen."))
    registry.save(reg)
    (folder() / entry["stored"]).unlink(missing_ok=True)
    with _lock:
        _cache.clear()
    regional.forget()
    engine.bump_all()


def _entry(fid: str) -> dict | None:
    from . import registry

    return registry.load().get("unit_tables", {}).get(fid)


def _load(entry: dict) -> dict | None:
    path = folder() / entry["stored"]
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    with _lock:
        hit = _cache.get(entry["id"])
        if hit and hit[0] == mtime:
            return hit[1]
    if entry["kind"] == "pm":
        with np.load(path, allow_pickle=False) as z:
            objectid, values = z["objectid"], z["values"]
            columns = [json.loads(c) for c in z["columns"]]
        size = int(objectid.max()) + 1 if len(objectid) else 0
        arrays = []
        for k in range(values.shape[1]):  # indexed by OBJECTID
            a = np.full(size, np.nan)
            a[objectid] = values[:, k]
            arrays.append(UnitArray(a))
        table = {"kind": "pm", "columns": columns, "arrays": arrays}
    else:
        table = json.loads(gzip.decompress(path.read_bytes()))
    with _lock:
        _cache[entry["id"]] = (mtime, table)
    return table


# ---------- the methods in the project ----------

def _air_flows() -> list[tuple[int, str, tuple]]:
    """(id, name, categories) of the project's elementary flows to air whose name is one of PM_SUBSTANCES'."""
    from bw2data.backends import ActivityDataset as AD

    from .engine import BIOSPHERE_NODE_TYPES

    out = []
    for i, name, data in AD.select(AD.id, AD.name, AD.data).where(AD.type << list(BIOSPHERE_NODE_TYPES)).tuples().iterator():
        if name and any(p.match(name.strip()) for p in PM_SUBSTANCES.values()):
            out.append((i, name.strip(), tuple((data or {}).get("categories") or ())))
    return out


def _global_mean(arr: UnitArray) -> float | None:
    """Area-weighted mean over the layer's units with a factor (a polygon repeated at sea counted once)."""
    from . import spatial

    L = spatial.layer()
    if L is None:
        return None
    v = arr.at(L.objectid)
    ok = ~np.isnan(v)
    w = L.weight[ok]
    return float((v[ok] * w).sum() / w.sum()) if w.sum() > 0 else None


def write_methods(fid: str | None = None) -> dict:
    """Write the methods of the loaded tables (or one) into the open project, each linked to its table."""
    import bw2data as bd

    from . import engine, regional

    written = []
    for e in files():
        if fid is not None and e["id"] != fid:
            continue
        table = _load(e)
        if not table:
            continue
        if table["kind"] == "pm":
            written += _write_pm(e, table)
        else:
            written += _write_table(e, table)
    if written:
        regional.forget()
        engine.bump_all()
    return {"methods": [list(w) for w in written], "count": len(written), "methods_in_project": sum(
        1 for m in bd.methods if (bd.methods.get(m) or {}).get("lca_wrench_units"))}


def _write_pm(e: dict, table: dict) -> list[tuple]:
    import bw2data as bd

    col = {(c["substance"], c["height"], c["effect"]): k for k, c in enumerate(table["columns"])}
    flows = []
    for i, name, cats in _air_flows():
        h = height(cats)
        sub = next((s for s, p in PM_SUBSTANCES.items() if p.match(name)), None)
        if h and sub:
            flows.append((i, sub, h))
    written = []
    for effect in EFFECTS:
        data, link = [], {}
        for i, sub, h in flows:
            k = col.get((sub, h, effect))
            if k is None:
                continue
            g = _global_mean(table["arrays"][k])
            if g is None:
                continue
            data.append((i, g))
            link[str(i)] = k
        if not data:
            continue
        name = (PM_FAMILY, PM_CATEGORY, effect)
        _register(name, "DALY/kg", {"table": e["id"], "flows": link},
                  f"PM2.5, SO2, NOx and NH3 by unit of the universal regionalization layer, {effect.lower()} effect "
                  f"model, annual average (Oberschelp, Pfister, Hellweg 2020), from {e['file']}. Normal factor: the "
                  "area-weighted global mean.")
        bd.Method(name).write(data)
        written.append(name)
    return written


def _write_table(e: dict, table: dict) -> list[tuple]:
    import bw2data as bd

    from . import factor_files, spatial

    codes = {c: [c, *factor_files._mapped(c)] for c in table["flows"]}
    ids = factor_files._flow_ids({x for cs in codes.values() for x in cs})
    L = spatial.layer()
    data, link = [], {}
    for code, f in table["flows"].items():
        default = f.get("default")
        if default is None and L is not None:  # no GLO row: the area-weighted mean over the units
            level = next((lv for lv in spatial.LEVELS if lv in f.get("levels", {})), None)
            default = _area_mean(L, level, f["levels"][level]) if level else None
        if default is None:
            continue
        for c in codes[code]:
            for i in ids.get(c, ()):
                if str(i) not in link:
                    data.append((i, default))
                    link[str(i)] = code
    if not data:
        return []
    name = (TABLE_FAMILY, Path(e["file"]).stem, ", ".join(e.get("levels") or ()))
    _register(name, "", {"table": e["id"], "flows": link}, f"Factors by spatial unit from {e['file']}.")
    bd.Method(name).write(data)
    return [name]


def _register(name: tuple, unit: str, link: dict, description: str) -> None:
    """Register a method (or update an existing one's metadata) with its link to the table."""
    import bw2data as bd

    m = bd.Method(name)
    if name not in bd.methods:
        m.register(unit=unit, description=description)
    bd.methods[name] = {**bd.methods[name], "unit": unit, "description": description, "lca_wrench_units": link}


def _area_mean(L, level: str, values: dict) -> float | None:
    uniq, inv = L.levels[level]
    v = np.array([values.get(str(i), np.nan) for i in uniq], dtype=float)
    per_unit = np.full(L.n, np.nan)
    has = inv >= 0
    per_unit[has] = v[inv[has]]
    ok = ~np.isnan(per_unit)
    w = L.weight[ok]
    return float((per_unit[ok] * w).sum() / w.sum()) if w.sum() > 0 else None


def factors_for(method: tuple):
    """(flow id, level, {id: factor}) of the table a method was written from (its metadata ``lca_wrench_units``)."""
    import bw2data as bd

    link = (bd.methods.get(tuple(method)) or {}).get("lca_wrench_units")
    e = _entry(link["table"]) if isinstance(link, dict) and link.get("table") else None
    table = _load(e) if e else None
    if not table:
        return
    for fid, ref in link.get("flows", {}).items():
        if table["kind"] == "pm":
            yield int(fid), "unit", table["arrays"][int(ref)]
        else:
            for level, values in table["flows"].get(ref, {}).get("levels", {}).items():
                yield int(fid), level, values


def info() -> dict:
    import bw2data as bd

    return {"files": files(), "methods": sum(1 for m in bd.methods if (bd.methods.get(m) or {}).get("lca_wrench_units"))}
