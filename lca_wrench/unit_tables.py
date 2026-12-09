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
- **Water scarcity per watershed, AWARE 1.2** (WULCA; Boulay et al. 2018): "AWARE_watersheds_v12_….xlsx", sheet
  AWARE100, the annual factor for unspecified use (YR_TOT) of 11,050 WaterGAP watersheds (BAS34S_ID, the layer's
  watersheds), and each watershed's water consumption. One method, AWARE_METHOD, on the flows of the project's water
  use method with AWARE's world factor ±42.95 (EF 3.1: withdrawals positive, releases negative); without one (BAFU
  2025), on its water flows by name and compartment, withdrawals minus releases to freshwater. Normal factor 42.95; a
  flow named after a country ("Water, unspecified natural origin, ES") or a country copy is that country's water: its
  mean, a point refines it only inside that country. The factors also apply to the EF 3.1 water use methods of the
  project, on the same flows. A country's mean is weighted by consumption (a watershed's consumption shared among its
  units by area), as AWARE's country factors are.
- **Land use per ecoregion** (Scherer, Rosa, Sun et al. 2023, "Biodiversity impact assessment considering land use
  intensities and fragmentation", ES&T, data Zenodo 10114493, CC BY 4.0; the land use model of GLAM): "CF_domain.csv",
  potentially disappeared fraction of species (Eukaryota) per WWF ecoregion and land use class (cropland, pasture,
  plantation, managed forest, urban; minimal, light, intense use), occupation and transformation, average and marginal,
  regional and global; with "CF_domain_global.csv" the global factors (weighted by land use, as GLAM). Four methods,
  average and marginal × global and regional. A land use flow's class follows GLAM's matching of the EF 3.1 land use
  types (LAND_TYPES); ecoinvent's flows through the flow mapping, BAFU 2025's by the name of the mapping's ecoinvent
  flow, else by their own name (_land_by_name). Transformation from a class counts negative.
- **LC-IMPACT 1.3 and AWARE 2.0 per unit** (layer_methods.py): the zip of the LCA Wrench site data (release 2), read
  and written into the project there; 17 methods, with the methods' own factors per country and LC-IMPACT's toxicity
  by sub-continental zone.
- **A table of factors per watershed, ecoregion or unit** (TABLE_COLUMNS): a key column named after the level
  (BAS34S_ID, eco_code, OBJECTID …), a flow column (the flow's UUID or code) and a factor column. A row whose key is
  GLO or empty gives the flow's normal factor; without one, the area-weighted mean over the layer's units.

The methods written carry a link to their table (metadata ``lca_wrench_units``); regional.py reads the factors by
unit through `factors_for`. All need the regionalization layer loaded (spatial.py).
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

AWARE_WORLD = 42.95  # AWARE's world factor for unspecified use, EF 3.1's water use factor
AWARE_METHOD = ("AWARE 1.2", "Water scarcity", "Annual, unspecified use")
AWARE_UNIT = "m3 world eq. deprived"
# AWARE's flows by name and compartment, where no water use method gives them (_water_by_name): water withdrawn and
# water released to freshwater, not sea or salt water, long-term releases or water to air (evaporation is the
# difference); per m3, a flow in kilograms or litres per 1000. Turbine and fossil water count withdrawn and released
# alike: BAFU 2025 releases turbine water as plain "Water" (in kilograms), so leaving out its withdrawal would count
# a hydropower plant's release as negative consumption.
WATER_NAME = re.compile(r"^(water|fresh ?water|ground ?water|lake water|river water|surface water)\b", re.I)
NOT_FRESHWATER = re.compile(r"\b(salt|sea\w*|ocean|sole|brackish|embodied)\b|long-term|\bin air\b", re.I)
VOLUME = {"cubic meter": 1.0, "m3": 1.0, "kilogram": 1e-3, "kg": 1e-3, "litre": 1e-3, "liter": 1e-3, "l": 1e-3}
LAND_FAMILY = "Scherer et al. 2023"
# regional species loss is marked not recommended, as for GLAM (glam.caution): global species loss is the indicator
# to compare products with (the site methods of LCA Wrench used it only)
REGIONAL_PDF = {"level": "not_recommended",
                "reason": "Regional species loss (regional PDF): not recommended; use the global PDF methods."}
LAND_CATEGORY = "Land use, biodiversity"
# the factor columns of Scherer et al.'s tables: (kind, approach, scale)
LAND_COLUMNS = {f"CF_{k}_{a}_{s}": (k, a, s) for k in ("occ", "tra") for a in ("avg", "mar") for s in ("glo", "reg")}
# GLAM's matching of the EF 3.1 land use types to the land use classes of Scherer et al. (GLAM matching table
# V1.0.2024.10, sheet EQ_Flow, impact category EQ_Land_Use)
LAND_TYPES = {
    "agriculture": "Cropland_Intense", "agriculture, mosaic": "Cropland_Minimal", "arable": "Cropland_Intense",
    "arable, fallow": "Cropland_Minimal", "arable, flooded crops": "Cropland_Intense", "arable, greenhouse": "Urban_Light",
    "arable, irrigated": "Cropland_Intense", "arable, irrigated, extensive": "Cropland_Light",
    "arable, irrigated, intensive": "Cropland_Intense", "arable, non-irrigated": "Cropland_Intense",
    "arable, non-irrigated, extensive": "Cropland_Minimal", "arable, non-irrigated, intensive": "Cropland_Intense",
    "field margins/hedgerows": "Cropland_Minimal", "permanent crops": "Cropland_Intense",
    "permanent crops, irrigated": "Cropland_Intense", "permanent crops, irrigated, extensive": "Cropland_Light",
    "permanent crops, irrigated, intensive": "Cropland_Intense", "permanent crops, non-irrigated": "Cropland_Intense",
    "permanent crops, non-irrigated, extensive": "Cropland_Minimal",
    "permanent crops, non-irrigated, intensive": "Cropland_Intense",
    "grassland": "Pasture_Minimal", "grassland, for livestock grazing": "Pasture_Minimal",
    "grassland, not used": "Pasture_Minimal", "unspecified, natural": "Pasture_Minimal",
    "pasture/meadow, extensive": "Pasture_Light", "pasture/meadow": "Pasture_Intense",
    "grassland/pasture/meadow": "Pasture_Intense", "pasture/meadow, intensive": "Pasture_Intense",
    "forest, primary": "Managed_forest_Minimal", "forest, natural": "Managed_forest_Minimal",
    "shrub land": "Managed_forest_Minimal", "forest, extensive": "Managed_forest_Light",
    "forest, secondary": "Managed_forest_Light", "forest, intensive": "Managed_forest_Intense",
    "forest": "Managed_forest_Intense", "forest, used": "Managed_forest_Intense",
    "plantation_forest_minimal": "Plantation_Minimal", "plantation_forest_light": "Plantation_Light",
    "plantation_forest_intense": "Plantation_Intense",
    "urban, green areas": "Urban_Minimal", "urban, discontinuously built": "Urban_Light",
    "traffic area, rail/road embankment": "Urban_Light", "urban/industrial fallow": "Urban_Light",
    "unspecified": "Urban_Intense", "unspecified, used": "Urban_Intense", "urban": "Urban_Intense",
    "urban, continuously built": "Urban_Intense", "industrial area": "Urban_Intense",
    "mineral extraction site": "Urban_Intense", "dump site": "Urban_Intense", "construction site": "Urban_Intense",
    "traffic area": "Urban_Intense", "traffic area, road network": "Urban_Intense",
    "traffic area, rail network": "Urban_Intense", "artificial areas": "Urban_Intense",
}

_lock = threading.RLock()
_cache: dict = {}


class Values:
    """Factors of a level as a mapping {id: factor}, times a number (a transformation from a class counts negative; for
    AWARE a release, and a flow in kilograms per 1000), with the weights of the ids for country means (AWARE: each
    watershed's consumption) and the place the flow is of (home: "Water, …, ES" is Spain's water, wherever the process
    is). Too many to list row by row."""
    bulk = True

    def __init__(self, base: dict, sign: float = 1.0, weights: dict | None = None, home: str | None = None):
        self.base, self.sign, self.weights, self.home = base, sign, weights, home

    def __contains__(self, key) -> bool:
        return key in self.base

    def __getitem__(self, key) -> float:
        return self.sign * self.base[key]

    def get(self, key, default=None):
        v = self.base.get(key)
        return default if v is None else self.sign * v

    def __len__(self) -> int:
        return len(self.base)

    def items(self):
        return ((k, self.sign * v) for k, v in self.base.items())

    def __iter__(self):
        return iter(self.base)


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
    bulk = True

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
    from . import layer_methods

    path = Path(path)
    with path.open("rb") as f:
        head = f.read(4)
    if head[:2] == b"PK" and layer_methods.is_release(path):
        return layer_methods.read(path)
    if head[:2] == b"PK" and "AWARE100" in _sheets(path):
        return read_aware(path)
    if head[:2] != b"PK":
        with path.open(encoding="utf-8-sig", errors="replace", newline="") as f:
            first = f.readline()
        if first.startswith("Value;OBJECTID;") and "Characterization_factor_" in first:
            return read_pm(path)
        if '"habitat"' in first or ",habitat," in first:
            return read_landuse(path)
    rows = _xlsx_rows(path) if head[:2] == b"PK" else _csv_rows(path)
    try:
        return read_table(rows)
    finally:
        rows.close()  # closes the file at once, also after an error (Windows cannot delete an open file)


def _workbook(fh):
    """openpyxl on an open file: a path is refused unless it ends in .xlsx (an upload is kept as .tmp)."""
    import openpyxl

    try:
        return openpyxl.load_workbook(fh, read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 - zip, XML or openpyxl errors: not a workbook
        raise ValueError(_("Das ist keine Excel-Datei, die sich lesen lässt ({error}).", error=type(e).__name__)) from e


def _sheets(path: Path) -> list[str]:
    with path.open("rb") as fh:
        try:
            wb = _workbook(fh)
        except ValueError:
            return []  # not a workbook: the generic reader says so
        try:
            return list(wb.sheetnames)
        finally:
            wb.close()


def read_aware(path: Path) -> dict:
    """AWARE's annual factor for unspecified use (YR_TOT) and the water consumption of each watershed (BAS34S_ID)."""
    fh = path.open("rb")
    wb = _workbook(fh)
    try:
        rows = wb["AWARE100"].iter_rows(values_only=True)
        head = [str(h).strip() if h is not None else "" for h in next(rows, ())]
        if any(h not in head for h in ("BAS34S_ID", "YR_TOT", "CONSUMPTION")):
            raise ValueError(_("Im Blatt «{sheet}» fehlen Spalten ({error}).", sheet="AWARE100",
                               error="BAS34S_ID, YR_TOT, CONSUMPTION"))
        i_ws, i_cf, i_cons = head.index("BAS34S_ID"), head.index("YR_TOT"), head.index("CONSUMPTION")
        factors, consumption = {}, {}
        for r in rows:
            ws, cf = _num(r[i_ws]), _num(r[i_cf])
            if np.isnan(ws) or np.isnan(cf) or cf < 0:  # no data: -99999
                continue
            factors[str(int(ws))] = float(cf)
            c = _num(r[i_cons])
            consumption[str(int(ws))] = 0.0 if np.isnan(c) else float(c)
    finally:
        wb.close()
        fh.close()
    if not factors:
        raise ValueError(_("In der Tabelle stehen keine Faktoren."))
    return {"kind": "aware", "factors": factors, "consumption": consumption}


def read_landuse(path: Path) -> dict:
    """Scherer et al.'s land use factors: per ecoregion (CF_domain.csv; eco_id to the WWF code, e.g. 10101 in AA to
    AA0101) or global (CF_domain_global.csv, weighted by land use as GLAM does)."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")  # the ecoregion names
    rows = list(csv.DictReader(text.splitlines()))
    if not rows or "habitat" not in rows[0]:
        raise ValueError(_("In der Tabelle stehen keine Faktoren."))
    if "species_group" in rows[0]:  # one taxon only: the domain (all eukaryotes), as GLAM
        rows = [r for r in rows if r["species_group"] == "Eukaryota"]
    cols = [c for c in LAND_COLUMNS if c in rows[0]] if rows else []
    if not rows or not cols:
        raise ValueError(_("Erwartet wird CF_domain.csv oder CF_domain_global.csv von Scherer et al. (2023)."))
    out: dict = {}
    if "eco_id" in rows[0]:
        for r in rows:
            code = f"{r['realm'].strip()}{int(float(r['eco_id'])) % 10000:04d}"
            for c in cols:
                v = _num(r[c])
                if not np.isnan(v):
                    out.setdefault(r["habitat"], {}).setdefault(c, {})[code] = v
        return {"kind": "landuse", "part": "ecoregions", "ecoregions": out}
    for r in rows:
        if r.get("weighting", "land_use") != "land_use":
            continue
        for c in cols:
            v = _num(r[c])
            if not np.isnan(v):
                out.setdefault(r["habitat"], {})[c] = v
    return {"kind": "landuse", "part": "global", "global": out}


def _csv_rows(path: Path):
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as f:
        sample = f.read(4096)
        f.seek(0)
        delim = ";" if sample.count(";") > sample.count(",") else ","
        yield from csv.reader(f, delimiter=delim)


def _xlsx_rows(path: Path):
    with path.open("rb") as fh:
        wb = _workbook(fh)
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
    from . import layer_methods, registry

    stem = re.sub(r"[^a-z0-9.-]+", "-", Path(filename or "table").stem.lower()).strip("-") or "table"
    fid = {"pm": "pm-" + stem, "aware": "aware", "landuse": "landuse-scherer-2023",
           layer_methods.KIND: layer_methods.FID}.get(table["kind"], "table-" + stem)
    folder().mkdir(parents=True, exist_ok=True)
    if table["kind"] == "landuse":  # two files, one table: the ecoregions and the global factors
        old = _entry(fid)
        kept = (_load(old) or {}) if old else {}
        table = {"kind": "landuse", "ecoregions": table.get("ecoregions", kept.get("ecoregions", {})),
                 "global": table.get("global", kept.get("global", {}))}
        files = sorted({*((old or {}).get("files") or []), filename})
    if table["kind"] in ("aware", "landuse"):
        path = folder() / f"{fid}.json.gz"
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(json.dumps({"format": FORMAT, **table}, ensure_ascii=False).encode("utf-8")))
        tmp.replace(path)
        if table["kind"] == "aware":
            extra = {"watersheds": len(table["factors"])}
        else:
            extra = {"ecoregions": len({c for h in table["ecoregions"].values() for v in h.values() for c in v}),
                     "global": bool(table["global"]), "files": files}
    elif table["kind"] == layer_methods.KIND:
        path = folder() / f"{fid}.npz"
        tmp = folder() / f"{fid}.tmp.npz"
        extra = layer_methods.save(table, tmp)
        tmp.replace(path)
    elif table["kind"] == "pm":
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
    from . import layer_methods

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
    elif entry["kind"] == layer_methods.KIND:
        table = layer_methods.load(path)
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

    from . import engine, layer_methods, regional

    written, without = [], []
    for e in files():
        if fid is not None and e["id"] != fid:
            continue
        table = _load(e)
        if not table:
            continue
        write = {"pm": _write_pm, "landuse": _write_landuse, "aware": _write_aware, "table": _write_table,
                 layer_methods.KIND: layer_methods.write_methods}.get(table["kind"])
        if write is None:
            continue
        names = write(e, table)
        written += names
        if not names:  # AWARE in a project without a water use method at its world factor, PM without PM flows …
            without.append(e["id"])
    if written:
        regional.forget()
        engine.bump_all()
    return {"methods": [list(w) for w in written], "count": len(written), "without": without,
            "methods_in_project": sum(1 for m in bd.methods if (bd.methods.get(m) or {}).get("lca_wrench_units"))}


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


# ecoinvent's (and ecoinvent 2's) land use types in the words of EF 3.1, for names the flow mapping does not know
_LAND_WORDS = ((r"^(arable|annual crop)\b.*\bfallow\b.*", "arable, fallow"), (r"^annual crop\b", "arable"),
               (r"^permanent crop\b(?!s)", "permanent crops"), (r"^pasture and meadow\b", "pasture/meadow"),
               (r"^pasture, man made\b", "pasture/meadow"), (r"^tropical rain forest\b", "forest, natural"),
               (r"^sealed soil\b", "artificial areas"), (r"^unknown\b", "unspecified"))
_NOT_LAND = re.compile(r"benthos|seabed|sea and ocean|\bocean\b|water bodies|water courses", re.I)


def _land_by_name(name: str, types: dict = LAND_TYPES) -> tuple[str, str, float] | None:
    """(class, "occ" or "tra", sign) of a land use flow by its own name ("Occupation, annual crop, irrigated" in BAFU
    2025): its type in the words of EF 3.1 (annual crop is arable, pasture and meadow pasture/meadow …), a country at
    the end left out, then qualifiers GLAM's matching does not know dropped from the end ("forest, intensive, normal"
    is "forest, intensive"). None for water and the sea, which Scherer et al.'s terrestrial classes do not cover.
    types: the classes of the land use types (LAND_TYPES; a type of None has no class)."""
    m = re.match(r"^(occupation|transformation), (from |to )?(.+)$", (name or "").strip(), re.I)
    if not m or _NOT_LAND.search(name):
        return None
    kind = "occ" if m.group(1).lower() == "occupation" else "tra"
    if kind == "tra" and not m.group(2):
        return None
    sign = -1.0 if (m.group(2) or "").strip().lower() == "from" else 1.0
    label = re.sub(r"\s*\(.*?\)", "", re.sub(r", [A-Z]{2}$", "", m.group(3).strip())).strip().lower()
    for pattern, word in _LAND_WORDS:
        label = re.sub(pattern, word, label)
    while label:
        if label in types:
            return (types[label], kind, sign) if types[label] else None
        label = label.rsplit(", ", 1)[0] if ", " in label else ""
    return None


def _land_flows(types: dict = LAND_TYPES) -> list[tuple[int, str, str, float]]:
    """(id, class of Scherer et al., "occ" or "tra", sign) of the project's land use flows: EF 3.1 flows by their name
    (occupation "forest, natural"; transformation "from arable" negative, "to arable" positive), ecoinvent's through
    the flow mapping to EF 3.1, BAFU 2025's by the name of the mapping's ecoinvent flow, else by their own name.
    types: the classes of EF 3.1's land use types (LAND_TYPES; layer_methods.LCI_LAND for LC-IMPACT's)."""
    from bw2data.backends import ActivityDataset as AD

    from . import flowmap
    from .engine import BIOSPHERE_NODE_TYPES

    ef_names = {}
    try:
        for r in json.loads(gzip.decompress(flowmap.MAPPING.read_bytes()))["replace"]:
            ctx = r["target"].get("context") or []
            if ctx[:1] == ["Land use"] and len(ctx) > 1:
                ef_names[r["source"]["uuid"]] = (str(r["target"]["name"]), ctx[1])
    except (OSError, ValueError, KeyError, EOFError):
        pass
    named = flowmap.named()
    out = []
    for i, code, name, data in (AD.select(AD.id, AD.code, AD.name, AD.data)
                                .where(AD.type << list(BIOSPHERE_NODE_TYPES)).tuples().iterator()):
        cats = [str(c).strip().lower() for c in (data or {}).get("categories") or ()]
        target = (named.get(i) or (None, None))[0]
        if cats[:1] == ["land use"] and len(cats) > 1:
            ef = (name or "", cats[1])
        elif code in ef_names:
            ef = ef_names[code]
        elif target and (target.get("context") or [""])[0] == "Land use" and len(target["context"]) > 1:
            ef = (str(target.get("name") or ""), target["context"][1])
        elif (name or "").startswith(("Occupation, ", "Transformation, ")):
            hit = _land_by_name(name, types)  # a name the flow mapping does not know (BAFU 2025)
            if hit:
                out.append((i, *hit))
            continue
        else:
            continue
        label, kind = ef[0].strip().lower(), ("occ" if "occupation" in ef[1].lower() else "tra")
        sign = 1.0
        if kind == "tra":
            if label.startswith("from "):
                label, sign = label[5:], -1.0
            elif label.startswith("to "):
                label = label[3:]
            else:
                continue
        habitat = types.get(label)
        if habitat:
            out.append((i, habitat, kind, sign))
    return out


def _write_landuse(e: dict, table: dict) -> list[tuple]:
    """Four methods (average and marginal × global and regional PDF), linked to the table."""
    import bw2data as bd

    from . import spatial

    L = spatial.layer()
    flows = _land_flows()
    written = []
    for approach, label in (("avg", "Average"), ("mar", "Marginal")):
        for scale, slabel in (("glo", "global"), ("reg", "regional")):
            data, link = [], {}
            for i, habitat, kind, sign in flows:
                col = f"CF_{kind}_{approach}_{scale}"
                g = (table.get("global") or {}).get(habitat, {}).get(col)
                eco = (table.get("ecoregions") or {}).get(habitat, {}).get(col)
                if g is None and eco and L is not None:  # no global file: the area-weighted mean over the layer
                    g = _area_mean(L, "ecoregion", eco)
                if g is None:
                    continue
                data.append((i, sign * g))
                link[str(i)] = [habitat, col, sign]
            if not data:
                continue
            name = (LAND_FAMILY, LAND_CATEGORY, f"{label}, {slabel} PDF")
            _register(name, f"{slabel} PDF·yr", {"table": e["id"], "flows": link},
                      f"Land use (occupation and transformation), {label.lower()} approach, {slabel} potentially "
                      f"disappeared fraction of species, per WWF ecoregion (Scherer et al. 2023), from {', '.join(e.get('files') or [e['file']])}. "
                      "Land use classes after GLAM's matching of the EF 3.1 land use types.",
                      REGIONAL_PDF if scale == "reg" else None)
            bd.Method(name).write(data)
            written.append(name)
    return written


def _world(cf: float) -> bool:
    """Plus or minus AWARE's world factor: a flow a water use method counts with AWARE (EF 3.1)."""
    return bool(cf) and abs(abs(cf) - AWARE_WORLD) <= 1e-3 * AWARE_WORLD


def _water_flows() -> tuple[list[tuple], dict[int, tuple[float, str | None]]]:
    """The flows of AWARE's method and where they come from: ([the methods they come from], {flow id: (number, the
    place the flow is of or None)}). The number is +1 for water withdrawn, -1 for water released (or a method's own
    sign), per 1000 for a flow in kilograms.

    Per list of elementary flows (biosphere database): from the project's water use method with the most of the list's
    flows at AWARE's world factor (EF 3.1: withdrawals +42.95, releases -42.95; ecoinvent's EF 3.1: water evaporated),
    with the country copies of those flows. One method per list: two water use methods may count consumption on
    different flows of a list, and both together would count it twice. A project with two ecoinvent versions has two
    lists, each with its own method (ecoinvent 3.9.1's EF 3.1 on its flows, 3.13's on its own). A list without such a
    method (BAFU 2025 has Ecological Scarcity only): by name and compartment."""
    import bw2data as bd
    from bw2data.backends import ActivityDataset as AD

    from . import overview, regional

    db_of: dict[int, str] = {}

    def databases(ids):
        new = sorted({int(i) for i in ids} - db_of.keys())
        for k in range(0, len(new), 900):
            db_of.update(AD.select(AD.id, AD.database).where(AD.id << new[k:k + 900]).tuples())

    best: dict[str, tuple[tuple, dict, int]] = {}  # list (database) -> (method, its flows of that list, generic flows)
    for m in sorted(bd.methods):
        if (bd.methods.get(m) or {}).get("lca_wrench_units") or overview.topic(m) != "water":
            continue
        normal: dict[int, float] = {}
        for row in bd.Method(m).load():
            if regional.is_global(row):
                fid = regional._flow_id(row[0])
                normal[fid] = normal.get(fid, 0.0) + regional._amount(row[1])
        signs = {fid: 1.0 if cf > 0 else -1.0 for fid, cf in normal.items() if _world(cf)}
        if not signs:
            continue
        flows: dict[int, tuple[float, str | None]] = {fid: (s, None) for fid, s in signs.items()}
        databases(signs)
        home = {fid: db_of.get(fid, "") for fid in signs}  # the list of each flow: a copy's is its generic flow's
        for generic, loc, _cf, copy in regional._copies(normal):
            if generic in signs:  # a country copy ("Water, AT"): that country's water
                flows[copy] = (signs[generic], loc)
                home[copy] = home[generic]
        by_list: dict[str, dict] = {}
        for fid, v in flows.items():
            by_list.setdefault(home[fid], {})[fid] = v
        for db, f in by_list.items():
            n = sum(1 for _s, home in f.values() if home is None)
            if n > (best[db][2] if db in best else 0):
                best[db] = (m, f, n)
    out: dict[int, tuple[float, str | None]] = {}
    for _m, f, _n in best.values():
        out.update(f)
    named = _water_by_name()  # the lists without such a method
    databases(named)
    out.update({fid: v for fid, v in named.items() if fid not in out and db_of.get(fid) not in best})
    return sorted({m for m, _f, _n in best.values()}), out


def _water_by_name() -> dict[int, tuple[float, str | None]]:
    """The project's water flows as AWARE counts consumption, by name and compartment: withdrawn (resources) +1,
    released to freshwater (rivers, lakes, groundwater, unspecified) -1, per m3 (VOLUME); not those NOT_FRESHWATER
    names, nor water to air. The place a flow is of: its location of its own, or a country or region its name ends
    with (BAFU 2025: "Water, unspecified natural origin, ES"); None for GLO and generic flows."""
    from bw2data.backends import ActivityDataset as AD

    from .engine import BIOSPHERE_NODE_TYPES

    out = {}
    for i, name, loc, data in (AD.select(AD.id, AD.name, AD.location, AD.data)
                               .where(AD.type << list(BIOSPHERE_NODE_TYPES)).tuples().iterator()):
        name = (name or "").strip()
        if not WATER_NAME.match(name):
            continue
        data = data or {}
        cats = [str(c).strip().lower() for c in data.get("categories") or ()]
        if cats[:1] in (["resources"], ["natural resource"], ["resource"]):
            sign = 1.0
        elif cats[:1] in (["emissions to water"], ["water"]) or cats[:2] == ["emissions", "emissions to water"]:
            sign = -1.0
        else:
            continue  # water to air, to soil …
        if NOT_FRESHWATER.search(name) or NOT_FRESHWATER.search(" / ".join(cats)):
            continue
        k = VOLUME.get(str(data.get("unit") or "").strip().lower())
        if k is not None:
            out[int(i)] = (sign * k, _home(name, loc))
    return out


def _home(name: str, location: str | None) -> str | None:
    """The place a water flow is of: its location of its own, else a country or region its name ends with ("Water,
    CH", "Water, unspecified, Europe" is RER); None for GLO, RoW and names that end otherwise ("Water, river")."""
    from . import regions

    for code in (location, name.rsplit(", ", 1)[1].strip() if ", " in name else None):
        if not code:
            continue
        c = regions.resolve(code)
        if c in ("GLO", "ROW", "RoW"):
            return None
        if regions.is_country(c) or regions.members(c) or re.fullmatch(r"[A-Z][A-Z0-9-]{1,5}", code):
            return c  # OECD and other codes without countries: the world factor
    return None


def _place_mean(means: dict[str, float], code: str) -> float:
    """AWARE's factor for the water of a place: a country's mean (by consumption), the mean over a region's countries
    (each counted once; one without a factor at the world factor), else the world factor."""
    from . import regional, regions

    def country(c):
        return next((means[a] for a in (c, *regional.ALIASES.get(c, ())) if a in means), None)

    v = country(code)
    if v is not None:
        return v
    vals = [country(c) for c in regions.members(code) or ()]
    if any(x is not None for x in vals):
        return float(np.mean([AWARE_WORLD if x is None else x for x in vals]))
    return AWARE_WORLD


def _write_aware(e: dict, table: dict) -> list[tuple]:
    """AWARE's own method, linked to the table: on the flows of _water_flows, the world factor 42.95 times their number
    as normal factor, the watershed's factor at a point, a country's mean by consumption. A flow of a place of its own
    has that place's factor as normal factor, and a point refines it only inside that country (regional.Table.home)."""
    import bw2data as bd

    from . import spatial

    source, flows = _water_flows()
    if not flows:
        return []
    L = spatial.layer()
    means = (L.means("watershed", Values(table["factors"], 1.0, table["consumption"]), AWARE_WORLD)
             if L is not None and any(home for _k, home in flows.values()) else {})
    data, link, homes = [], {}, {}
    for i, (k, home) in sorted(flows.items()):
        data.append((i, k * (AWARE_WORLD if home is None else _place_mean(means, home))))
        link[str(i)] = k
        if home is not None:
            homes[str(i)] = home
    how = (f"Flows and signs as in {'; '.join(' · '.join(m) for m in source)}" if source else
           "Flows by name and compartment: water withdrawn minus water released to freshwater (not sea or salt water, "
           "long-term releases or water to air; turbine water counts withdrawn and released), per m3 (kilograms and "
           "litres per 1000)")
    _register(AWARE_METHOD, AWARE_UNIT, {"table": e["id"], "flows": link, "homes": homes},
              "Water scarcity, AWARE 1.2 (WULCA; Boulay et al. 2018): the annual factor for unspecified use per "
              f"WaterGAP watershed, from {e['file']}. Normal factor: AWARE's world factor {AWARE_WORLD:g}; a country: "
              f"the mean over its watersheds weighted by consumption. {how}; a flow named after a country or region, "
              "or with a location of its own, is that place's water.")
    bd.Method(AWARE_METHOD).write(data)
    return [AWARE_METHOD]


def _register(name: tuple, unit: str, link: dict, description: str, caution: dict | None = None) -> None:
    """Register a method (or update an existing one's metadata) with its link to the table; caution: the mark the
    interface shows with it ({"level": "not_recommended" | "caution", "reason": …}), None for none."""
    import bw2data as bd

    m = bd.Method(name)
    if name not in bd.methods:
        m.register(unit=unit, description=description)
    meta = {**bd.methods[name], "unit": unit, "description": description, "lca_wrench_units": link}
    meta.pop("lca_wrench_caution", None)
    bd.methods[name] = {**meta, **({"lca_wrench_caution": caution} if caution else {})}


def _area_mean(L, level: str, values: dict) -> float | None:
    uniq, inv = L.levels[level]
    v = np.array([values.get(str(i), np.nan) for i in uniq], dtype=float)
    per_unit = np.full(L.n, np.nan)
    has = inv >= 0
    per_unit[has] = v[inv[has]]
    ok = ~np.isnan(per_unit)
    w = L.weight[ok]
    return float((per_unit[ok] * w).sum() / w.sum()) if w.sum() > 0 else None


def factors_for(method: tuple, normal: dict[int, float] | None = None):
    """(flow id, level, {id: factor}) of the table a method was written from (its metadata ``lca_wrench_units``), and
    of a loaded AWARE table for a water use method with AWARE's world factor (normal: the method's normal factors)."""
    import bw2data as bd

    from . import layer_methods

    link = (bd.methods.get(tuple(method)) or {}).get("lca_wrench_units")
    e = _entry(link["table"]) if isinstance(link, dict) and link.get("table") else None
    table = _load(e) if e else None
    if table:
        for fid, ref in link.get("flows", {}).items():
            if table["kind"] == "pm":
                yield int(fid), "unit", table["arrays"][int(ref)]
            elif table["kind"] == "landuse":
                habitat, col, sign = ref
                eco = table["ecoregions"].get(habitat, {}).get(col)
                if eco:
                    yield int(fid), "ecoregion", Values(eco, float(sign))
            elif table["kind"] == layer_methods.KIND:  # LC-IMPACT 1.3, AWARE 2.0: by unit, country, zone
                yield from layer_methods.factors_for(table, link, int(fid), ref)
            elif table["kind"] == "aware":  # AWARE's own method: withdrawal +, release -, kilograms per 1000
                home = (link.get("homes") or {}).get(fid)
                yield int(fid), "watershed", Values(table["factors"], float(ref), table["consumption"], home)
            else:
                for level, values in table["flows"].get(ref, {}).get("levels", {}).items():
                    yield int(fid), level, values
        return
    aware = _entry("aware")
    if aware is None or not normal:
        return
    from . import overview

    if overview.topic(tuple(method)) != "water":
        return
    table = _load(aware)
    if not table:
        return
    for fid, cf in normal.items():  # EF 3.1: withdrawals +42.95, releases -42.95
        if _world(cf):
            yield int(fid), "watershed", Values(table["factors"], 1.0 if cf > 0 else -1.0, table["consumption"])


def info() -> dict:
    """The loaded tables, each with the number of its methods in the open project, and their sum."""
    import bw2data as bd

    per_table: dict = {}
    for m in bd.methods:
        link = (bd.methods.get(m) or {}).get("lca_wrench_units")
        if link:
            k = link.get("table") if isinstance(link, dict) else None
            per_table[k] = per_table.get(k, 0) + 1
    return {"files": [{**e, "methods": per_table.get(e["id"], 0)} for e in files()], "methods": sum(per_table.values())}
