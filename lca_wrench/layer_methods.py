"""LC-IMPACT 1.3 and AWARE 2.0 per unit of the universal regionalization layer, from the LCA Wrench site data.

The site data (release 2, "lca-wrench-site-data-2.zip", github.com/stephan-pfister/lca-wrench-site-data) give the
factors of LC-IMPACT 1.3 (Verones et al. 2020, doi 10.1111/jiec.13018, data Zenodo 6200606, CC BY 4.0) and AWARE 2.0
(Seitfudem, Berger, Müller Schmied, Boulay 2025, doi 10.1111/jiec.70023, data Zenodo 15133241, CC BY 4.0) for every
unit of the layer (spatial.py), each source's native map (WWF ecoregions, WaterGAP watersheds, TM5-FASST regions, a
2.5° or 0.05° grid, freshwater ecoregions, river basins) brought to the units by id or by area-weighted overlay. Three
files of the zip are read, and of those only what these methods need (COLUMNS):

- "site_factors.parquet": one row per unit, keyed by unit_id, which is the layer's OBJECTID (both are the OBJECTID of
  the layer's shapefile; with the layer loaded, reading checks that the units' watersheds agree);
- "site_meta.json": each method's global factor ("globals") and its own factors per country ("countries",
  "by_location": ISO codes; AWARE 2.0 also ecoinvent regions and parts of countries), and the toxicity zones of the
  countries and ecoinvent regions ("tox");
- "site_tox.parquet": LC-IMPACT's toxicity (USEtox 2.1, all effects, long-term) per substance (CAS number),
  compartment and sub-continental zone (Kounina et al. 2014: 16 zones, 8 continents, the global default).

The zip also holds AWARE 1.2 and GLAM columns, whose licences are not stated; they are neither read nor kept, and the
zip is removed after reading. What is kept (next to lca-wrench.json, unit_tables.folder()) is one compressed file.

The methods (METHODS) are written into the project like the other tables by spatial unit (unit_tables.py, metadata
``lca_wrench_units``); bw2calc uses their global factors. A flow's factor at a process, the first that applies:

1. a process with coordinates: the factor of its unit (toxicity: of the unit's zone);
2. the method's own factor for the process's location or its country (toxicity: the country's zone; an ecoinvent
   region the site data name, RER, RAS, ...: its continent; not OCE, BAFU's oceans);
3. a region without one: the mean of its countries (regional.py, weighted by production volume);
4. the global factor.

Flows by name and compartment, as LCA Wrench's site methods matched them: ecoinvent 3's names (biosphere3), EF 3.1's
(BAFU 2026, translated to ecoinvent's form by `ecoinvent_form`), and BAFU 2025's (ecoinvent 2's compartments in
ecoinvent 3's words, flowmap.EI2_SUB). Land use and water use as the other tables by spatial unit find them
(unit_tables._land_flows, unit_tables._water_flows): the same flows as Scherer et al.'s land use and AWARE 1.2.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

import numpy as np

from .i18n import _

KIND, FID = "sitedata", "site-data"
FILES = ("site_factors.parquet", "site_meta.json", "site_tox.parquet")
LCI, AWARE = "LC-IMPACT 1.3", "AWARE 2.0"
PDF = "PDF·yr"
LAND = ("annual_crops", "permanent_crops", "pasture", "urban", "extensive_forestry", "intensive_forestry")
TOX = ("hh_lt", "fw_lt")  # long-term only: LC-IMPACT's 100-year factors are not regional (docs, finding 10)
CAUTION_TOX = ("Toxicity by sub-continental zone: LC-IMPACT publishes no map of its zones; their borders were derived "
               "for LCA Wrench from the zones' names and areas.")


def _spec(rule, unit, columns=None, native="", caution=None, **kw):
    return {"rule": rule, "unit": unit, "columns": columns or {}, "native": native, "caution": caution, **kw}


# (family, category, variant) -> how its flows get factors: rule, columns (by role), unit, native resolution
METHODS: dict[tuple, dict] = {
    (LCI, "Land stress", "Occupation, marginal"): _spec(
        "land", PDF, {"occ": "lci_land_mar_occ_{}"}, "WWF ecoregion"),
    (LCI, "Land stress", "Occupation and transformation, marginal, 100 years"): _spec(
        "land", PDF, {"occ": "lci_land_mar_occ_{}", "tra": "lci_land_mar_tr100_{}"}, "WWF ecoregion"),
    (LCI, "Land stress", "Occupation and transformation, marginal, infinite"): _spec(
        "land", PDF, {"occ": "lci_land_mar_occ_{}", "tra": "lci_land_mar_trinf_{}"}, "WWF ecoregion"),
    (LCI, "Terrestrial acidification", "Ecosystem quality"): _spec(
        "air", PDF, {"nh3": "lci_acid_nh3", "nox": "lci_acid_nox", "so2": "lci_acid_sox"}, "2.5° grid"),
    (LCI, "Freshwater eutrophication", "Ecosystem quality"): _spec(
        "fweu", PDF, {"water": "lci_fweu_p_towater", "soil": "lci_fweu_p_tosoilfertilizer"}, "freshwater ecoregion"),
    (LCI, "Marine eutrophication", "Ecosystem quality"): _spec(
        "meu", PDF, {"water": "lci_meu_river", "soil": "lci_meu_soil"}, "river basin"),
    (LCI, "Particulate matter formation", "Human health"): _spec(
        "air", "DALY", {"pm25": "lci_pm_pm25", "nh3": "lci_pm_nh3", "nox": "lci_pm_nox", "so2": "lci_pm_so2"},
        "TM5-FASST region"),
    (LCI, "Photochemical ozone formation", "Human health"): _spec(
        "air", "DALY", {"nox": "lci_pof_hh_nox", "nmvoc": "lci_pof_hh_nmvoc"}, "TM5-FASST region"),
    (LCI, "Photochemical ozone formation", "Ecosystem quality"): _spec(
        "air", PDF, {"nox": "lci_pof_eq_nox", "nmvoc": "lci_pof_eq_nmvoc"}, "TM5-FASST region"),
    (LCI, "Water consumption", "Ecosystem quality, all effects"): _spec(
        "water", PDF, {"water": "lci_water_eq_all"}, "0.05° grid"),
    (LCI, "Water consumption", "Ecosystem quality, certain effects"): _spec(
        "water", PDF, {"water": "lci_water_eq_certain"}, "0.05° grid"),
    (LCI, "Water consumption", "Human health, marginal"): _spec(
        "water", "DALY", {"water": "lci_water_hh_marginal"}, "WaterGAP watershed", caution={
            "level": "caution", "reason": "LC-IMPACT publishes no global factor for this category: the one used "
            "outside the countries with a factor (1.86e-6 DALY/m3) is LCA Wrench's own, LC-IMPACT's country factors "
            "weighted by each country's human water consumption (AWARE 2.0, WaterGAP 2.2e)."}),
    (LCI, "Human toxicity", "All effects, long-term"): _spec(
        "tox", "DALY", native="sub-continental zone", tox="hh_lt", caution={"level": "caution", "reason": CAUTION_TOX}),
    (LCI, "Freshwater ecotoxicity", "All effects, long-term"): _spec(
        "tox", "PDF·m3·d", native="sub-continental zone", tox="fw_lt", caution={
            "level": "caution", "reason": CAUTION_TOX + " In PDF·m3·d: not to be added to the PDF·yr of the other "
            "ecosystem quality methods."}),
    (AWARE, "Water scarcity", "Annual, unspecified use"): _spec(
        "water", "m3 world eq. deprived", {"water": "aware20_annual_unspecified"}, "AWARE 2.0 watershed"),
    (AWARE, "Water scarcity", "Annual, agricultural use"): _spec(
        "water", "m3 world eq. deprived", {"water": "aware20_annual_agri"}, "AWARE 2.0 watershed"),
    (AWARE, "Water scarcity", "Annual, non-agricultural use"): _spec(
        "water", "m3 world eq. deprived", {"water": "aware20_annual_nonagri"}, "AWARE 2.0 watershed"),
}
COLUMNS = sorted({c.format(t) if "{}" in c else c for s in METHODS.values() for c in s["columns"].values()
                  for t in (LAND if "{}" in c else (None,))})
SOURCES = {LCI: "LC-IMPACT 1.3 (Verones et al. 2020, doi 10.1111/jiec.13018; data doi 10.5281/zenodo.6200606)",
           AWARE: "AWARE 2.0 (Seitfudem, Berger, Müller Schmied, Boulay 2025, doi 10.1111/jiec.70023; data doi "
                  "10.5281/zenodo.15133241)"}

# ---------- flows: names and compartments in ecoinvent 3's form ----------

N = {"nitrogen, organic bound": 1.0, "nitrogen": 1.0, "ammonium": 0.777, "ammonium, ion": 0.777, "nitrate": 0.226,
     "nitric acid": 0.222, "nitrite": 0.304}  # kg N per kg (GLAM's conversion factors)
P = {"phosphorus": 1.0, "phosphate": 0.326, "phosphoric acid": 0.316}  # kg P per kg
AIR = {"ammonia": "nh3", "nitrogen oxides": "nox", "nitrogen monoxide": "nox", "sulfur dioxide": "so2",
       "sulfur oxides": "so2", "particulate matter, < 2.5 um": "pm25", "particulates, < 2.5 um": "pm25",
       "nmvoc, non-methane volatile organic compounds": "nmvoc",
       "nmvoc, non-methane volatile organic compounds, unspecified origin": "nmvoc"}
_EF_NAMES = {"particles (pm2.5)": "particulate matter, < 2.5 um", "particles (pm0.2 - pm2.5)": "particulate matter, < 2.5 um",
             "particles (pm0.2)": "particulate matter, < 2.5 um", "nitrogen dioxide": "nitrogen oxides",
             "nitric oxide": "nitrogen monoxide",
             "non-methane volatile organic compounds": "nmvoc, non-methane volatile organic compounds",
             "nitrogen, total (excluding n2)": "nitrogen", "nitrogenous matter (unspecified, as n)": "nitrogen",
             "phosphorus, total": "phosphorus"}
_EF_SUB = {"emissions to air, unspecified": "unspecified",
           "emissions to air, unspecified (long-term)": "low population density, long-term",
           "emissions to lower stratosphere and upper troposphere": "lower stratosphere + upper troposphere",
           "emissions to air, indoor": "indoor", "emissions to fresh water": "surface water",
           "emissions to water, unspecified": "unspecified", "emissions to water, unspecified (long-term)": "ground-, long-term",
           "emissions to sea water": "ocean", "emissions to agricultural soil": "agricultural",
           "emissions to non-agricultural soil": "industrial", "emissions to soil, unspecified": "unspecified"}
EF_DB = "ef-3.1-biosphere"  # sentier-brightway's EF 3.1 flows (BAFU 2026)

# EF 3.1's land use types (unit_tables.LAND_TYPES, GLAM's matching) to LC-IMPACT's six; None: no factor (forest
# without use, fallow, green areas, "unspecified", plantations ...). Every type GLAM knows is listed, so a name with
# qualifiers is not cut back to a type it is not ("arable, fallow" is no arable land).
LCI_LAND: dict[str, str | None] = {}


def _land_types() -> dict[str, str | None]:
    from . import unit_tables

    if not LCI_LAND:
        LCI_LAND.update({t: None for t in unit_tables.LAND_TYPES})
        LCI_LAND.update({t: "annual_crops" for t in (
            "agriculture", "agriculture, mosaic", "arable", "arable, flooded crops", "arable, irrigated",
            "arable, irrigated, extensive", "arable, irrigated, intensive", "arable, non-irrigated",
            "arable, non-irrigated, extensive", "arable, non-irrigated, intensive")})
        LCI_LAND.update({t: "permanent_crops" for t in (
            "permanent crops", "permanent crops, irrigated", "permanent crops, irrigated, extensive",
            "permanent crops, irrigated, intensive", "permanent crops, non-irrigated",
            "permanent crops, non-irrigated, extensive", "permanent crops, non-irrigated, intensive")})
        LCI_LAND.update({t: "pasture" for t in (
            "pasture/meadow", "pasture/meadow, extensive", "pasture/meadow, intensive", "grassland/pasture/meadow",
            "grassland, for livestock grazing")})
        LCI_LAND.update({t: "urban" for t in (
            "artificial areas", "construction site", "dump site", "industrial area", "mineral extraction site",
            "traffic area", "traffic area, rail network", "traffic area, road network",
            "traffic area, rail/road embankment", "urban", "urban, continuously built", "urban, discontinuously built",
            "arable, greenhouse")})
        LCI_LAND.update({"forest, extensive": "extensive_forestry", "forest, intensive": "intensive_forestry",
                         "forest, used": "intensive_forestry"})
    return LCI_LAND


def ecoinvent_form(name: str, categories, database: str | None = None) -> tuple[str, list[str]]:
    """A flow's name and compartment as ecoinvent 3 writes them, lower case: EF 3.1's ("Emissions", "Emissions to air",
    "Emissions to urban air close to ground") to ("air", "urban air close to ground"), its names that differ
    ("Particles (PM2.5)", "Nitrogen dioxide" ...) to ecoinvent's; ecoinvent 2's compartments (BAFU 2025: "emissions
    to air", "high. pop.") in ecoinvent 3's words. EF's "Water" to water without a sub-compartment holds only water
    returned to the sea in BAFU 2026: it gets no sub-compartment, and no factor."""
    from .flowmap import EI2_SUB, EI2_TOP

    n = (name or "").strip().lower()
    c = [str(x).strip().lower() for x in (categories or ())]
    if database == EF_DB and c == ["water"] and n == "water":
        return n, ["water", "no sub-compartment"]
    if c and c[0] in EI2_TOP:
        top = EI2_TOP[c[0]]
        return n, [top, *([EI2_SUB.get((top, c[1]), c[1])] if len(c) > 1 else [])]
    if not c or c[0] != "emissions":
        return n, c
    comp = c[1].removeprefix("emissions to ") if len(c) > 1 else ""
    sub = _EF_SUB.get(c[2], c[2].removeprefix("emissions to ")) if len(c) > 2 else None
    return _EF_NAMES.get(n, n), [comp, *([sub] if sub else [])]


def _medium(c: list[str]) -> str | None:
    """Nutrients reach fresh water from surface water, unspecified water and groundwater (nitrate in groundwater
    reaches rivers), and from agricultural, forestry and unspecified soil."""
    if c and c[0] == "water" and (len(c) < 2 or c[1] in ("surface water", "unspecified", "ground-")):
        return "water"
    if c and c[0] == "soil" and (len(c) < 2 or c[1] in ("agricultural", "unspecified", "forestry")):
        return "soil"
    return None


def term(spec: dict, n: str, c: list[str]) -> tuple[str, float] | None:
    """(column, factor) of a flow (ecoinvent form) for an air or nutrient method, None if it has none."""
    rule = spec["rule"]
    if rule == "air":  # every air compartment but indoor
        col = spec["columns"].get(AIR.get(n)) if c and c[0] == "air" and (len(c) < 2 or c[1] != "indoor") else None
        return (col, 1.0) if col else None
    if rule in ("fweu", "meu"):
        m, table = _medium(c), (P if rule == "fweu" else N)
        return (spec["columns"][m], table[n]) if m and n in table else None
    return None


def tox_compartment(c: list[str]) -> str | None:
    """LC-IMPACT's emission compartment of a flow (ecoinvent form): urban air (close to ground, high population),
    industrial indoor air, rural air (every other air, long-term included), fresh water (surface, unspecified,
    ground water), sea water, agricultural and natural soil; none for water long-term and fossil water."""
    if not c:
        return None
    sub = c[1] if len(c) > 1 else "unspecified"
    if c[0] == "air":
        return ("urban_air" if sub in ("urban air close to ground", "high population density") else
                "ind_indoor" if sub == "indoor" else "rural_air")
    if c[0] == "water":
        if sub == "ocean":
            return "sea_water"
        return None if "long-term" in sub or sub.startswith("fossil") or sub == "no sub-compartment" else "freshwater"
    if c[0] == "soil":
        return "agr_soil" if sub == "agricultural" else "nat_soil"
    return None


# element -> (symbol, the valence an emission without one takes), for LC-IMPACT's 27 metal ions
_ELEMENTS = {"silver": ("Ag", "I"), "aluminium": ("Al", "III"), "aluminum": ("Al", "III"), "arsenic": ("As", "V"),
             "barium": ("Ba", "II"), "beryllium": ("Be", "II"), "cadmium": ("Cd", "II"), "cobalt": ("Co", "II"),
             "chromium": ("Cr", "III"), "caesium": ("Cs", "I"), "cesium": ("Cs", "I"), "copper": ("Cu", "II"),
             "iron": ("Fe", "III"), "mercury": ("Hg", "II"), "manganese": ("Mn", "II"), "molybdenum": ("Mo", "VI"),
             "nickel": ("Ni", "II"), "lead": ("Pb", "II"), "antimony": ("Sb", "V"), "selenium": ("Se", "IV"),
             "tin": ("Sn", "II"), "strontium": ("Sr", "II"), "thallium": ("Tl", "I"), "vanadium": ("V", "V"),
             "zinc": ("Zn", "II")}
_METAL = re.compile(r"^([a-z]+)[ ,]*(?:\(?\s*(i{1,3}|iv|v|vi)\s*\)?)?(?:[ ,]*ion)?$")


def metal_ions(n: str) -> list[str]:
    """LC-IMPACT's ions for a metal's name ("zinc ii", "copper, ion", "chromium (vi)", "lead"): the valence named
    first, then the element's usual one; [] for anything else (radionuclides such as "zinc-65" included)."""
    m = _METAL.match(n.strip())
    if not m or m.group(1) not in _ELEMENTS:
        return []
    sym, usual = _ELEMENTS[m.group(1)]
    named = m.group(2).upper() if m.group(2) else None
    return [f"{sym}({v})" for v in dict.fromkeys(x for x in (named, usual) if x)]


def cas(value) -> str | None:
    """A CAS number without leading zeros ("007440-66-6" is "7440-66-6"), as the toxicity table keys them."""
    s = str(value or "").strip().lstrip("0")
    return s or None


# ---------- reading the release ----------

def is_release(path: str | Path) -> bool:
    """Whether a file is a zip of the site data (it has site_factors.parquet)."""
    try:
        with zipfile.ZipFile(path) as z:
            return any(n.rsplit("/", 1)[-1] == "site_factors.parquet" for n in z.namelist())
    except (zipfile.BadZipFile, OSError):
        return False


def read(path: str | Path) -> dict:
    """The columns, global and country factors and toxicity tables these methods need, from the site data zip."""
    import pandas as pd

    with zipfile.ZipFile(path) as z:
        names = {n.rsplit("/", 1)[-1]: n for n in z.namelist() if not n.endswith("/")}
        missing = [f for f in FILES if f not in names]
        if missing:
            raise ValueError(_("Im Zip der Standortdaten fehlen Dateien ({files}).", files=", ".join(missing)))
        try:
            units = pd.read_parquet(io.BytesIO(z.read(names["site_factors.parquet"])),
                                    columns=["unit_id", "bas34s_id", "tox_zone", *COLUMNS])
            meta = json.loads(z.read(names["site_meta.json"]))
            tox = pd.read_parquet(io.BytesIO(z.read(names["site_tox.parquet"])),
                                  columns=["key", "name", "compartment", "zone", *TOX])
        except (KeyError, ValueError, OSError) as e:  # a column missing, or not Parquet/JSON
            raise ValueError(_("Die Standortdaten lassen sich nicht lesen ({error}).", error=str(e)[:200])) from e
    glo = meta.get("globals") or {}
    by = (meta.get("countries") or {}).get("by_location") or {}
    lack = [c for c in COLUMNS if c not in glo]
    if lack or not (meta.get("tox") or {}).get("location"):
        raise ValueError(_("Die Standortdaten lassen sich nicht lesen ({error}).",
                           error="site_meta.json: " + ", ".join(lack[:5] or ["tox"])))
    oid = units["unit_id"].to_numpy(dtype=np.int64)
    if not len(oid) or oid.min() < 0 or len(np.unique(oid)) != len(oid):
        raise ValueError(_("Die Standortdaten lassen sich nicht lesen ({error}).", error="unit_id"))
    ws = [None if pd.isna(v) or int(v) <= 0 else str(int(v)) for v in units["bas34s_id"]]
    _check_layer(oid, ws)
    zones = sorted(str(z) for z in tox["zone"].dropna().unique())
    if "GLO" not in zones:
        raise ValueError(_("Die Standortdaten lassen sich nicht lesen ({error}).", error="site_tox.parquet: GLO"))
    zi = {z: i for i, z in enumerate(zones)}
    unit_zone = np.array([zi.get(z, -1) if isinstance(z, str) else -1 for z in units["tox_zone"]], dtype=np.int16)
    tables = {}
    for col in TOX:
        w = tox.pivot_table(index=["key", "compartment"], columns="zone", values=col, aggfunc="first")
        w = w.reindex(columns=zones)
        tables[col] = {"keys": np.array([str(k) for k, _c in w.index]), "comps": np.array([str(c) for _k, c in w.index]),
                       "values": w.to_numpy(dtype=np.float32)}
    ions = {str(n): str(k) for n, k in zip(tox["name"], tox["key"]) if re.fullmatch(r"[A-Z][a-z]?\([IV]+\)", str(n))}
    return {"kind": KIND, "objectid": oid, "columns": list(COLUMNS),
            "values": units[COLUMNS].to_numpy(dtype=np.float64), "unit_zone": unit_zone, "tox": tables,
            "meta": {"globals": {c: float(glo[c]) for c in COLUMNS},
                     "countries": {c: {str(k): float(v) for k, v in (by.get(c) or {}).items()} for c in COLUMNS},
                     "zones": zones, "tox_location": dict(meta["tox"]["location"]),
                     "tox_regions": dict(meta["tox"].get("regions") or {}), "ions": ions,
                     "version": meta.get("version"), "built": meta.get("built"),
                     "sources": {k: meta[k] for k in ("layer", "aware20") if k in meta}}}


def _check_layer(oid: np.ndarray, watersheds: list[str | None]) -> None:
    """With the layer loaded: the table's units must be its units, by OBJECTID, their watersheds agreeing."""
    from . import spatial

    L = spatial.layer()
    if L is None:
        return
    unit_of = {int(o): u for u, o in enumerate(L.objectid)}
    same = [L.id("watershed", unit_of[int(o)]) == w for o, w in zip(oid, watersheds) if int(o) in unit_of]
    if len(same) < 0.99 * len(oid) or sum(same) < 0.99 * len(same):
        raise ValueError(_("Die Tabelle passt nicht zur geladenen Regionalisierungsschicht (andere Einheiten)."))


# ---------- keeping it on this computer (unit_tables.store, unit_tables._load) ----------

def save(table: dict, path: Path) -> dict:
    """Write the table to `path` (.npz, no pickles); what the registry notes about it."""
    arrays = {"objectid": table["objectid"], "values": table["values"], "unit_zone": table["unit_zone"],
              "columns": np.array(table["columns"]), "meta": np.array(json.dumps(table["meta"], ensure_ascii=False))}
    for col, t in table["tox"].items():
        arrays.update({f"{col}_keys": t["keys"], f"{col}_comps": t["comps"], f"{col}_values": t["values"]})
    np.savez_compressed(path, **arrays)
    return {"units": int(len(table["objectid"])), "columns": len(table["columns"]),
            "substances": int(len(set(table["tox"]["fw_lt"]["keys"]) | set(table["tox"]["hh_lt"]["keys"]))),
            "built": table["meta"].get("built")}


class ToxTable:
    """LC-IMPACT's toxicity factors of one indicator: (substance key, compartment) -> factors by zone."""

    def __init__(self, keys, comps, values):
        self.values = values.astype(np.float64)
        self.index = {(str(k), str(c)): i for i, (k, c) in enumerate(zip(keys, comps))}
        self.keys = {k for k, _c in self.index}

    def row(self, key: str, comp: str) -> np.ndarray | None:
        i = self.index.get((key, comp))
        return None if i is None else self.values[i]


def load(path: Path) -> dict:
    with np.load(path, allow_pickle=False) as z:
        oid, values, zone = z["objectid"], z["values"], z["unit_zone"]
        columns = [str(c) for c in z["columns"]]
        meta = json.loads(str(z["meta"]))
        tox = {col: ToxTable(z[f"{col}_keys"], z[f"{col}_comps"], z[f"{col}_values"]) for col in TOX}
    size = int(oid.max()) + 1 if len(oid) else 0
    unit = {}
    for k, col in enumerate(columns):  # indexed by OBJECTID
        a = np.full(size, np.nan)
        a[oid] = values[:, k]
        unit[col] = a
    zone_of_unit = np.full(size, -1, dtype=np.int16)
    zone_of_unit[oid] = zone
    zi = {z: i for i, z in enumerate(meta["zones"])}
    # a country's zone, an ecoinvent region's continent; not OCE, which BAFU uses for the oceans (regional.py)
    zone_of_place = {c: zi[z] for c, z in {**meta["tox_location"], **meta["tox_regions"]}.items()
                     if z in zi and c != "OCE"}
    return {"kind": KIND, "unit": unit, "zone_of_unit": zone_of_unit, "zone_of_place": zone_of_place,
            "glo": zi["GLO"], "tox": tox, **meta}


# ---------- factors by unit, by country, by zone (regional.py reads them through unit_tables.factors_for) ----------

class UnitColumn:
    """A column of factors by unit, indexed by OBJECTID, times a number (a release of water: -1, a transformation
    from a type: -1, kilograms of a nutrient: kg N or P per kg); with the place the flow is of, if any."""
    bulk = True

    def __init__(self, values: np.ndarray, scale: float = 1.0, home: str | None = None):
        self.values, self.scale, self.home = values, float(scale), home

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
        return self.scale * float(self.values[i])

    def get(self, key, default=None):
        i = self._i(key)
        return default if i is None else self.scale * float(self.values[i])

    def __len__(self) -> int:
        return int(np.count_nonzero(~np.isnan(self.values)))

    def __iter__(self):
        return (str(int(i)) for i in np.flatnonzero(~np.isnan(self.values)))

    def items(self):
        return ((k, self[k]) for k in self)

    def at(self, objectids: np.ndarray) -> np.ndarray:
        ids = np.asarray(objectids, dtype=np.int64)
        out = np.full(len(ids), np.nan)
        ok = (ids >= 0) & (ids < len(self.values))
        out[ok] = self.scale * self.values[ids[ok]]
        return out


class Zones:
    """Toxicity factors of one flow by zone (row: one factor per zone), as a mapping of units (OBJECTID -> the unit's
    zone) or of places (country or ecoinvent region -> its zone)."""
    bulk = True

    def __init__(self, row: np.ndarray, zone_of: np.ndarray | dict):
        self.row, self.zone_of = row, zone_of
        self._any = bool((~np.isnan(row)).any())

    def __bool__(self) -> bool:  # asked for each place and flow (regional.Table.lookup): without counting
        return self._any

    def _z(self, key) -> int:
        if isinstance(self.zone_of, dict):
            z = self.zone_of.get(key, -1)
        else:
            try:
                i = int(key)
            except (TypeError, ValueError):
                return -1
            z = int(self.zone_of[i]) if 0 <= i < len(self.zone_of) else -1
        return z if z >= 0 and not np.isnan(self.row[z]) else -1

    def __contains__(self, key) -> bool:
        return self._z(key) >= 0

    def __getitem__(self, key) -> float:
        z = self._z(key)
        if z < 0:
            raise KeyError(key)
        return float(self.row[z])

    def get(self, key, default=None):
        z = self._z(key)
        return default if z < 0 else float(self.row[z])

    def __iter__(self):
        if isinstance(self.zone_of, dict):
            return (k for k in self.zone_of if k in self)
        return (str(int(i)) for i in np.flatnonzero(self.zone_of >= 0) if str(int(i)) in self)

    def __len__(self) -> int:
        if isinstance(self.zone_of, dict):
            return sum(1 for _k in self)
        z = self.zone_of[self.zone_of >= 0]
        return int(np.count_nonzero(~np.isnan(self.row[z])))

    def items(self):
        return ((k, self[k]) for k in self)

    def at(self, objectids: np.ndarray) -> np.ndarray:
        ids = np.asarray(objectids, dtype=np.int64)
        out = np.full(len(ids), np.nan)
        ok = (ids >= 0) & (ids < len(self.zone_of))
        z = np.full(len(ids), -1, dtype=np.int64)
        z[ok] = self.zone_of[ids[ok]]
        has = z >= 0
        out[has] = self.row[z[has]]
        return out


def factors_for(table: dict, link: dict, fid: int, ref):
    """(flow id, level, mapping) of a flow of a method written from the site data: its factors by unit ("unit") and
    by country ("country": the method's own; regional.py treats them as rows with a location). A flow of a place of
    its own (link "homes") has its place's factor as normal factor: no country's, and a point refines it only inside
    that place."""
    from .unit_tables import Values

    if link.get("tox"):
        row = table["tox"][link["tox"]].row(*ref)
        if row is not None:
            yield fid, "unit", Zones(row, table["zone_of_unit"])
            yield fid, "country", Zones(row, table["zone_of_place"])
        return
    col, k = ref
    home = (link.get("homes") or {}).get(str(fid))
    if col in table["unit"]:
        yield fid, "unit", UnitColumn(table["unit"][col], k, home)
    if home is None and table["countries"].get(col):
        yield fid, "country", Values(table["countries"][col], float(k))


# ---------- the methods in the project ----------

def _place_factor(table: dict, col: str, code: str) -> float:
    """A method's factor for the water of a place: its own for the place (also under an old or new code), else the
    mean over a region's countries (one without a factor at the global factor), else the global factor."""
    from . import regional, regions

    own, glo = table["countries"].get(col) or {}, table["globals"][col]

    def country(c):
        return next((own[a] for a in (c, *regional.ALIASES.get(c, ())) if a in own), None)

    v = country(code)
    if v is not None:
        return v
    vals = [country(c) for c in regions.members(code) or ()]
    if any(x is not None for x in vals):
        return float(np.mean([glo if x is None else x for x in vals]))
    return glo


def _flows(table: dict) -> dict[tuple, dict[int, tuple]]:
    """For each air, nutrient and toxicity method: {flow id: (column, factor)} or, for toxicity, {flow id: (substance
    key, compartment)}; by name and compartment (ecoinvent_form), toxicity by CAS number, metals by element and
    valence (metal_ions)."""
    from bw2data.backends import ActivityDataset as AD

    from .engine import BIOSPHERE_NODE_TYPES

    out: dict[tuple, dict[int, tuple]] = {m: {} for m, s in METHODS.items() if s["rule"] in ("air", "fweu", "meu", "tox")}
    tox = table["tox"]
    ions = table.get("ions") or {}
    for i, name, db, data in (AD.select(AD.id, AD.name, AD.database, AD.data)
                              .where(AD.type << list(BIOSPHERE_NODE_TYPES)).tuples().iterator()):
        data = data or {}
        n, c = ecoinvent_form(name, data.get("categories"), db)
        comp = tox_compartment(c)
        key = cas(data.get("CAS number")) if comp else None
        for m in out:
            spec = METHODS[m]
            if spec["rule"] != "tox":
                t = term(spec, n, c)
                if t:
                    out[m][int(i)] = t
                continue
            if not comp:
                continue
            T = tox[spec["tox"]]
            k = key if key in T.keys else next((ions[x] for x in metal_ions(n) if x in ions), None)
            if k and T.row(k, comp) is not None:
                out[m][int(i)] = (k, comp)
    return out


def write_methods(e: dict, table: dict) -> list[tuple]:
    """Write the methods (METHODS) into the open project, each linked to the table: on each flow its normal factor,
    the method's global factor (a flow of a place of its own: that place's factor)."""
    import bw2data as bd

    from . import unit_tables

    named = _flows(table)
    land = unit_tables._land_flows(_land_types())  # (id, LC-IMPACT type, "occ" or "tra", sign)
    water_source, water = unit_tables._water_flows()  # {id: (+1 withdrawn, -1 released, per m3; place or None)}
    glo = table["globals"]
    written = []
    for name, spec in METHODS.items():
        data, link, homes = [], {}, {}
        if spec["rule"] == "tox":
            for i, (key, comp) in sorted(named[name].items()):
                v = table["tox"][spec["tox"]].row(key, comp)[table["glo"]]
                if not np.isnan(v):
                    data.append((i, float(v)))
                    link[str(i)] = [key, comp]
        elif spec["rule"] == "land":
            for i, typ, kind, sign in land:
                pattern = spec["columns"].get(kind)
                if typ and pattern:
                    col = pattern.format(typ)
                    data.append((i, sign * glo[col]))
                    link[str(i)] = [col, sign]
        elif spec["rule"] == "water":
            col = spec["columns"]["water"]
            for i, (k, home) in sorted(water.items()):
                data.append((i, k * (glo[col] if home is None else _place_factor(table, col, home))))
                link[str(i)] = [col, k]
                if home is not None:
                    homes[str(i)] = home
        else:
            for i, (col, k) in sorted(named[name].items()):
                data.append((i, k * glo[col]))
                link[str(i)] = [col, k]
        if not data:
            continue
        family = name[0]
        how = ""
        if spec["rule"] == "water":
            how = (f" Flows and signs as in {'; '.join(' · '.join(m) for m in water_source)}." if water_source else
                   " Flows by name and compartment, as for AWARE 1.2: water withdrawn minus water released to "
                   "freshwater, per m3.")
        if spec["rule"] == "tox":
            how = (" Toxicity (USEtox 2.1, all effects, long-term) by the sub-continental zones of Kounina et al. 2014 "
                   "(doi 10.1016/j.envint.2014.04.004); a unit takes its zone, a country its zone, an ecoinvent region "
                   "its continent.")
        unit_tables._register(name, spec["unit"], {"table": e["id"], "flows": link, "homes": homes, "native": spec["native"],
                                                   **({"tox": spec["tox"]} if spec["rule"] == "tox" else {})},
                              f"{name[1]}, {name[2]}: {SOURCES[family]}, native resolution {spec['native']}, per unit "
                              f"of the universal regionalization layer (Sonderegger, Pfister, Oberschelp 2020), from "
                              f"{e['file']}. Normal factor: the method's global factor; a country: the method's own "
                              f"country factor; a process with coordinates: its unit's.{how}", spec["caution"])
        bd.Method(name).write(data)
        written.append(name)
    return written
