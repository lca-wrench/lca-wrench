"""LC-IMPACT 1.3 and AWARE 2.0 per unit of the layer (layer_methods.py) on the stand-in layer of test_spatial.py.

A zip of the site data's shape with made-up numbers for the stand-in's seven units (OBJECTID 1..7): site_factors.parquet
(every column the methods read), site_meta.json (global and country factors, the toxicity zones of countries and
regions) and site_tox.parquet (three substances by compartment and zone). The expected factors are written out here a
second time from the same numbers: a unit's at a point, the method's own country factor (not the area mean), a
region's mean of its countries, the global factor; toxicity by the zone of a unit, a country or a region.
"""

import io
import json
import zipfile

import bw2calc as bc
import bw2data as bd
import numpy as np
import pandas as pd
import pytest

from conftest import TEST_PROJECT
from lca_wrench import layer_methods as lm
from lca_wrench import models, opendata, regional, regions, unit_tables
from test_opendata import served, stand_in
from test_regional import BIO
from test_spatial import area_of, layer  # noqa: F401 - the fixture

MODEL_DB = "zz-layer-model"
FLOW_DB = "zz-layer-flows"
EF_DB = lm.EF_DB
# the stand-in's units: OBJECTID -> (country, watershed); 6 and 7 at sea
UNITS = {1: ("CH", 100), 2: ("CH", 200), 3: ("DE", 200), 4: ("GR", None), 5: ("GR", 300), 6: (None, None), 7: (None, None)}
NO_UNIT_FACTOR = {("lci_acid_nh3", 2)}  # unit 2 has no acidification factor: its country's applies there
COUNTRIES = {"CH": 10.0, "DE": 20.0, "ES": 30.0, "US": 40.0}  # times the global factor; GR has none
AWARE_ONLY = {"RER": 50.0, "US-TX": 45.0}  # AWARE 2.0 also has ecoinvent regions and parts of countries
# toxicity: zones of the units (unit 2 lies in another zone than its country), of the countries and of RER
UNIT_ZONE = {1: "W13", 2: "W12", 3: "W13", 4: "W13", 5: "W13"}
ZONES = {"GLO": 1.0, "EUR": 2.0, "W10": 3.0, "W12": 4.0, "W13": 5.0, "OCE": 6.0}
COMPS = {"rural_air": 1.0, "urban_air": 10.0, "ind_indoor": 100.0, "hh_indoor": 1000.0, "freshwater": 0.5,
         "sea_water": 0.25, "agr_soil": 0.1, "nat_soil": 0.01}
SUBSTANCES = {"71-43-2": ("BENZENE", 7.0, 3.0), "23713-49-7": ("Zn(II)", 0.0, 11.0), "22537-48-0": ("Cd(II)", 13.0, 17.0)}


def glo(col):
    return 1.0 + lm.COLUMNS.index(col)


def unit_value(col, oid):
    if UNITS[oid][0] is None or (col, oid) in NO_UNIT_FACTOR:
        return None
    return glo(col) * (1.0 + 0.1 * oid)


def country_value(col, code):
    k = COUNTRIES.get(code) or (AWARE_ONLY.get(code) if col.startswith("aware20") else None)
    return None if k is None else glo(col) * k


def tox_value(ind, key, comp, zone):
    name, hh, fw = SUBSTANCES[key]
    base = hh if ind == "hh_lt" else fw
    return None if not base else base * COMPS[comp] * ZONES[zone]


def site_zip(drop=(), watersheds=None) -> bytes:
    sheds = watersheds or {o: w for o, (_c, w) in UNITS.items()}
    units = pd.DataFrame({"unit_id": list(UNITS), "bas34s_id": pd.array([sheds[o] for o in UNITS], dtype="Int64"),
                          "tox_zone": [UNIT_ZONE.get(o) for o in UNITS], "iso2": [c for c, _w in UNITS.values()],
                          "glam_x": 1.0})  # a column of another source: not read
    for col in lm.COLUMNS:
        units[col] = [np.nan if (v := unit_value(col, o)) is None else v for o in UNITS]
    rows = [{"key": k, "name": n, "compartment": c, "zone": z,
             **{ind: np.nan if (v := tox_value(ind, k, c, z)) is None else v for ind in ("hh_lt", "fw_lt")},
             "hh_100": 1.0, "fw_100": 1.0}
            for k, (n, _h, _f) in SUBSTANCES.items() for c in COMPS for z in ZONES]
    tox = pd.DataFrame(rows).astype({"hh_lt": "float32", "fw_lt": "float32"})
    meta = {"globals": {c: glo(c) for c in lm.COLUMNS}, "version": 2, "built": "2026-12-01",
            "countries": {"by_location": {c: {k: country_value(c, k) for k in [*COUNTRIES, *AWARE_ONLY]
                                              if country_value(c, k) is not None} for c in lm.COLUMNS}},
            "tox": {"location": {"CH": "W13", "DE": "W13", "GR": "W13", "ES": "W13", "US": "W10"},
                    "regions": {"RER": "EUR", "OCE": "OCE"}, "zones": list(ZONES)},
            "layer": "Sonderegger et al. (2020)", "aware20": "AWARE 2.0"}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in (("site_factors.parquet", units.to_parquet()), ("site_tox.parquet", tox.to_parquet()),
                           ("site_meta.json", json.dumps(meta).encode()), ("README.md", b"stand-in")):
            if name not in drop:
                z.writestr(name, data)
    return out.getvalue()


@pytest.fixture
def cleanup():
    bd.projects.set_current(TEST_PROJECT)
    yield
    bd.projects.set_current(TEST_PROJECT)
    for e in unit_tables.files():
        unit_tables.unload(e["id"])
    for m in [m for m in bd.methods if (bd.methods.get(m) or {}).get("lca_wrench_units")]:
        bd.Method(m).deregister()
    for db in (MODEL_DB, FLOW_DB, EF_DB):
        if db in bd.databases:
            if db == MODEL_DB:
                models.delete_database(db)
            else:
                del bd.databases[db]


def load(tmp_path, data=None):
    path = tmp_path / "lca-wrench-site-data-2.zip"
    path.write_bytes(data or site_zip())
    entry = unit_tables.store(unit_tables.read(path), path.name)
    return entry, unit_tables.write_methods(entry["id"])


ACID = (lm.LCI, "Terrestrial acidification", "Ecosystem quality")
FWEU = (lm.LCI, "Freshwater eutrophication", "Ecosystem quality")
MEU = (lm.LCI, "Marine eutrophication", "Ecosystem quality")
PM = (lm.LCI, "Particulate matter formation", "Human health")
OCC = (lm.LCI, "Land stress", "Occupation, marginal")
TR100 = (lm.LCI, "Land stress", "Occupation and transformation, marginal, 100 years")
WATER_HH = (lm.LCI, "Water consumption", "Human health, marginal")
HTOX = (lm.LCI, "Human toxicity", "All effects, long-term")
ETOX = (lm.LCI, "Freshwater ecotoxicity", "All effects, long-term")
AWARE = (lm.AWARE, "Water scarcity", "Annual, unspecified use")
POF = (lm.LCI, "Photochemical ozone formation", "Human health")


def bafu_flow(name, cats):
    return next(f.id for f in bd.Database(BIO) if f["name"] == name and tuple(f["categories"]) == tuple(cats))


# ---------- flows: names and compartments ----------

def test_names_and_compartments():
    f = lm.ecoinvent_form
    assert f("Ammonia", ("Emissions", "Emissions to air", "Emissions to urban air close to ground")) == (
        "ammonia", ["air", "urban air close to ground"])
    assert f("Particles (PM2.5)", ("Emissions", "Emissions to air", "Emissions to air, unspecified")) == (
        "particulate matter, < 2.5 um", ["air", "unspecified"])
    assert f("Nitrogen dioxide", ("Emissions", "Emissions to air", "Emissions to air, indoor"))[1] == ["air", "indoor"]
    assert f("Phosphate", ("Emissions", "Emissions to water", "Emissions to fresh water")) == ("phosphate", ["water", "surface water"])
    assert f("Ammonia", ("emissions to air", "high. pop.")) == ("ammonia", ["air", "urban air close to ground"])  # BAFU 2025
    assert f("Zinc", ("emissions to water", "groundwater, long-term"))[1] == ["water", "ground-, long-term"]
    assert f("Water", ("Water",), EF_DB) == ("water", ["water", "no sub-compartment"])  # BAFU 2026: returns to the sea
    spec = lm.METHODS
    assert lm.term(spec[ACID], "ammonia", ["air", "low population density, long-term"]) == ("lci_acid_nh3", 1.0)
    assert lm.term(spec[ACID], "ammonia", ["air", "indoor"]) is None
    assert lm.term(spec[PM], "particulate matter, < 2.5 um", ["air"]) == ("lci_pm_pm25", 1.0)
    assert lm.term(spec[FWEU], "phosphate", ["water", "ground-"]) == ("lci_fweu_p_towater", 0.326)
    assert lm.term(spec[FWEU], "phosphorus", ["soil", "agricultural"]) == ("lci_fweu_p_tosoilfertilizer", 1.0)
    assert lm.term(spec[FWEU], "phosphate", ["water", "ocean"]) is None
    assert lm.term(spec[MEU], "nitrate", ["soil", "forestry"]) == ("lci_meu_soil", 0.226)
    assert lm.term(spec[MEU], "nitrate", ["soil", "industrial"]) is None
    assert lm.tox_compartment(["air", "urban air close to ground"]) == "urban_air"
    assert lm.tox_compartment(["air", "low population density, long-term"]) == "rural_air"
    assert lm.tox_compartment(["air", "indoor"]) == "ind_indoor"
    assert lm.tox_compartment(["water", "ocean"]) == "sea_water"
    assert lm.tox_compartment(["water"]) == "freshwater"
    assert lm.tox_compartment(["water", "fossil well"]) is lm.tox_compartment(["water", "ground-, long-term"]) is None
    assert lm.tox_compartment(["soil", "industrial"]) == "nat_soil"
    assert lm.metal_ions("zinc ii") == ["Zn(II)"] and lm.metal_ions("chromium vi") == ["Cr(VI)", "Cr(III)"]
    assert lm.metal_ions("copper, ion") == ["Cu(II)"] and lm.metal_ions("zinc-65") == [] and lm.metal_ions("benzene") == []
    assert lm.cas("007440-66-6") == "7440-66-6" and lm.cas(None) is None
    # LC-IMPACT's land types: a type GLAM knows without an LC-IMPACT type stays without one, also with qualifiers
    types = lm._land_types()
    assert unit_tables._land_by_name("Occupation, annual crop, non-irrigated, intensive", types) == ("annual_crops", "occ", 1.0)
    assert unit_tables._land_by_name("Transformation, from forest, intensive", types) == ("intensive_forestry", "tra", -1.0)
    assert unit_tables._land_by_name("Occupation, annual crop, non-irrigated, fallow", types) is None  # not arable
    assert unit_tables._land_by_name("Occupation, annual crop, non-irrigated, fallow")[0] == "Cropland_Minimal"
    assert unit_tables._land_by_name("Occupation, forest, natural", types) is None


@pytest.fixture
def flows(cleanup):
    """Flows of EF 3.1 (in its database, as BAFU 2026 has them) and of ecoinvent 3, besides BAFU 2025's."""
    ef = {"nh3": ("Ammonia", ("Emissions", "Emissions to air", "Emissions to urban air close to ground")),
          "pm": ("Particles (PM0.2 - PM2.5)", ("Emissions", "Emissions to air", "Emissions to non-urban air close to ground")),
          "no2 indoor": ("Nitrogen dioxide", ("Emissions", "Emissions to air", "Emissions to air, indoor")),
          "po4": ("Phosphate", ("Emissions", "Emissions to water", "Emissions to fresh water")),
          "po4 sea": ("Phosphate", ("Emissions", "Emissions to water", "Emissions to sea water")),
          "zn": ("Zinc II", ("Emissions", "Emissions to water", "Emissions to fresh water"), "23713-49-7"),
          "arable": ("Arable", ("Land use", "Land occupation")), "to arable": ("To Arable", ("Land use", "Land transformation")),
          "from forest": ("From Forest, Used", ("Land use", "Land transformation")),
          "fallow": ("Arable, Fallow", ("Land use", "Land occupation")),
          "water back": ("Water", ("Water",))}
    ei = {"nh3": ("Ammonia", ("air", "urban air close to ground")),
          "pm indoor": ("Particulates, < 2.5 um", ("air", "indoor")),
          "po4 ground": ("Phosphate", ("water", "ground-")),
          "cd": ("Cadmium", ("air", "urban air close to ground"), "007440-43-9"),
          "benzene": ("Benzene", ("air", "non-urban air or from high stacks"), "000071-43-2"),
          "benzene sea": ("Benzene", ("water", "ocean"), "000071-43-2")}
    for db, spec in ((EF_DB, ef), (FLOW_DB, ei)):
        if db in bd.databases:
            del bd.databases[db]
        bd.Database(db).write({(db, k): {"name": v[0], "categories": v[1], "CAS number": v[2] if len(v) > 2 else None,
                                         "unit": "kilogram" if v[1][0] != "Land use" else "square meter",
                                         "type": "natural resource" if v[1][0] == "Land use" else "emission"}
                               for k, v in spec.items()})
    out = {f"ef {k}": bd.get_node(database=EF_DB, code=k).id for k in ef}
    out.update({f"ei {k}": bd.get_node(database=FLOW_DB, code=k).id for k in ei})
    out.update({"bafu nh3": bafu_flow("Ammonia", ("emissions to air", "low. pop.")),
                "bafu po4": bafu_flow("Phosphate", ("emissions to water", "river")),
                "bafu occ": bafu_flow("Occupation, annual crop", ("resources", "land")),
                "bafu zn": bafu_flow("Zinc", ("emissions to water", "river")),
                "bafu cd": bafu_flow("Cadmium", ("emissions to air", "low. pop.")),
                "river": bafu_flow("Water, river", ("resources", "in water")),
                "water ES": bafu_flow("Water, unspecified natural origin, ES", ("resources", "in water")),
                "release kg": bafu_flow("Water", ("emissions to water", "river"))})
    return out


def test_read_and_methods(layer, tmp_path, flows):  # noqa: F811
    with pytest.raises(ValueError, match="site_tox.parquet"):
        lm.read(_zip(tmp_path, site_zip(drop=("site_tox.parquet",))))
    assert not lm.is_release(_zip(tmp_path, b"PK not a zip")) and unit_tables.read(_zip(tmp_path, site_zip()))["kind"] == "sitedata"
    entry, w = load(tmp_path)
    assert entry["id"] == "site-data" and entry["units"] == 7 and entry["columns"] == len(lm.COLUMNS) == 39
    assert [tuple(m) for m in w["methods"]] == list(lm.METHODS)
    f = flows
    rows = {m: {r[0]: r[1] for r in bd.Method(m).load()} for m in lm.METHODS}
    # normal factors: the global factor times the flow's factor (kg P per kg phosphate; a release -1 ...)
    assert {k: rows[ACID].get(f[k]) for k in ("ef nh3", "ei nh3", "bafu nh3")} == dict.fromkeys(
        ("ef nh3", "ei nh3", "bafu nh3"), glo("lci_acid_nh3"))
    assert rows[PM][f["ef pm"]] == glo("lci_pm_pm25") and f["ei pm indoor"] not in rows[PM]
    assert f["ef no2 indoor"] not in rows[POF]  # indoor air: none
    assert rows[FWEU][f["ef po4"]] == rows[FWEU][f["bafu po4"]] == pytest.approx(0.326 * glo("lci_fweu_p_towater"))
    assert rows[FWEU][f["ei po4 ground"]] == pytest.approx(0.326 * glo("lci_fweu_p_towater")) and f["ef po4 sea"] not in rows[FWEU]
    occ, tr = glo("lci_land_mar_occ_annual_crops"), glo("lci_land_mar_tr100_annual_crops")
    assert rows[OCC][f["ef arable"]] == rows[OCC][f["bafu occ"]] == occ and f["ef to arable"] not in rows[OCC]
    assert rows[TR100][f["ef to arable"]] == tr and rows[TR100][f["ef from forest"]] == -glo("lci_land_mar_tr100_intensive_forestry")
    assert f["ef fallow"] not in rows[OCC]
    assert rows[AWARE][f["river"]] == glo("aware20_annual_unspecified") and rows[AWARE][f["release kg"]] == pytest.approx(
        -1e-3 * glo("aware20_annual_unspecified"))
    assert rows[AWARE][f["water ES"]] == 30.0 * glo("aware20_annual_unspecified")  # Spain's water: Spain's factor
    # toxicity: by CAS number (leading zeros left out), metals by element and valence; the global zone's factor
    assert rows[HTOX][f["ei benzene"]] == pytest.approx(tox_value("hh_lt", "71-43-2", "rural_air", "GLO"))
    assert rows[ETOX][f["ei benzene sea"]] == pytest.approx(tox_value("fw_lt", "71-43-2", "sea_water", "GLO"))
    assert rows[ETOX][f["ef zn"]] == rows[ETOX][f["bafu zn"]] == pytest.approx(tox_value("fw_lt", "23713-49-7", "freshwater", "GLO"))
    assert f["ef zn"] not in rows[HTOX]  # zinc has no human toxicity factor here
    assert rows[HTOX][f["ei cd"]] == pytest.approx(tox_value("hh_lt", "22537-48-0", "urban_air", "GLO"))
    assert rows[HTOX][f["bafu cd"]] == pytest.approx(tox_value("hh_lt", "22537-48-0", "rural_air", "GLO"))
    meta = bd.methods[WATER_HH]
    assert meta["unit"] == "DALY" and meta["lca_wrench_caution"]["level"] == "caution" and "1.86e-6" in meta["lca_wrench_caution"]["reason"]
    assert bd.methods[ETOX]["unit"] == "PDF·m3·d" and "lca_wrench_caution" in bd.methods[HTOX]
    assert "lca_wrench_caution" not in bd.methods[ACID] and bd.methods[ACID]["lca_wrench_units"]["table"] == "site-data"
    assert regional.table_rows(ACID) == []  # a table over all units and countries is not listed row by row


def _zip(tmp_path, data):
    p = tmp_path / "data.zip"
    p.write_bytes(data)
    return p


def test_not_the_layers_units(layer, tmp_path, cleanup):  # noqa: F811
    """With the layer loaded, the table's units must be its units: their watersheds agree."""
    other = {o: w for o, (_c, w) in UNITS.items()} | {1: 999, 2: 998}
    with pytest.raises(ValueError):
        lm.read(_zip(tmp_path, site_zip(watersheds=other)))
    assert lm.read(_zip(tmp_path, site_zip()))["objectid"].tolist() == list(UNITS)


# ---------- resolution: unit, country, region, global ----------

def proc(label, loc, flow, amount=1.0, point=None):
    p = int(models.create_process(MODEL_DB, label, "kilogram", loc))
    models.add_exchange(p, flow, amount)
    if point:
        models.update_process(p, {"lca_wrench_lat": point[0], "lca_wrench_lon": point[1]})
    return p


def region_mean(col, code):
    """A region without a factor of its own: the mean of its countries (equal weights in a model), the global factor
    for one without; GR has no country factor, but units: its area mean."""
    vals = []
    for c in sorted(regions.members(code)):
        v = country_value(col, c)
        if v is None and c == "GR":
            v = area_mean_gr(col)
        vals.append(glo(col) if v is None else v)
    return float(np.mean(vals))


def area_mean_gr(col):
    a = [area_of(3), area_of(4)]
    return (a[0] * unit_value(col, 4) + a[1] * unit_value(col, 5)) / sum(a)


def test_unit_country_region_global(layer, tmp_path, flows):  # noqa: F811
    load(tmp_path)
    models.create_database(MODEL_DB)
    f = flows
    acid, aware, occ = "lci_acid_nh3", "aware20_annual_unspecified", "lci_land_mar_occ_annual_crops"
    cases = {
        ACID: {proc("NH3 at a point in unit 1", "CH", f["bafu nh3"], point=(46.5, 7.0)): unit_value(acid, 1),
               proc("NH3 at a point in unit 2 (none there)", "CH", f["ei nh3"], point=(46.5, 9.0)): country_value(acid, "CH"),
               proc("NH3 in CH", "CH", f["ef nh3"]): country_value(acid, "CH"),  # the method's own, not the area mean
               proc("NH3 in DE", "DE", f["bafu nh3"]): country_value(acid, "DE"),
               proc("NH3 in GR", "GR", f["bafu nh3"]): area_mean_gr(acid),  # no own factor: the area mean of the units
               proc("NH3 in FR", "FR", f["bafu nh3"]): glo(acid),  # neither: the global factor
               proc("NH3 in US-TX", "US-TX", f["bafu nh3"]): country_value(acid, "US"),  # its country's
               proc("NH3 in RER", "RER", f["bafu nh3"]): region_mean(acid, "RER"),
               proc("NH3, GLO", "GLO", f["bafu nh3"]): glo(acid)},
        AWARE: {proc("water at a point in unit 5", "GR", f["river"], point=(40.0, 22.0)): unit_value(aware, 5),
                proc("water in RER", "RER", f["river"]): country_value(aware, "RER"),  # AWARE's own for RER
                proc("water in US-TX", "US-TX", f["river"]): country_value(aware, "US-TX"),
                proc("release in DE", "DE", f["release kg"], 1000.0): -country_value(aware, "DE"),
                proc("Spanish water in CH", "CH", f["water ES"]): country_value(aware, "ES"),
                proc("Spanish water at a point in CH", "CH", f["water ES"], point=(46.5, 7.0)): country_value(aware, "ES")},
        OCC: {proc("arable at a point in unit 3", "DE", f["ef arable"], point=(47.5, 9.0)): unit_value(occ, 3),
              proc("arable in ES (no unit)", "ES", f["bafu occ"]): country_value(occ, "ES")},
    }
    S = models.system()
    for m, by in cases.items():
        for p, want in by.items():  # the normal factors reach the matrices as float32 (Brightway's processed data)
            assert S.score({p: 1.0}, m) == pytest.approx(want, rel=1e-7), bd.get_node(id=p)["name"]


def test_toxicity_by_zone(layer, tmp_path, flows):  # noqa: F811
    """A unit takes its zone (unit 2 lies in W12, Switzerland in W13), a country its zone, a part of a country its
    country's, an ecoinvent region LC-IMPACT names its continent (not OCE, BAFU's oceans), other regions the mean of
    their countries' zones."""
    load(tmp_path)
    models.create_database(MODEL_DB)
    f = flows

    def hh(zone):
        return tox_value("hh_lt", "22537-48-0", "rural_air", zone)

    cases = {proc("Cd at a point in unit 2", "CH", f["bafu cd"], point=(46.5, 9.0)): hh("W12"),
             proc("Cd at a point in unit 1", "CH", f["bafu cd"], point=(46.5, 7.0)): hh("W13"),
             proc("Cd in CH", "CH", f["bafu cd"]): hh("W13"), proc("Cd in US-TX", "US-TX", f["bafu cd"]): hh("W10"),
             proc("Cd in RER", "RER", f["bafu cd"]): hh("EUR"), proc("Cd in FR", "FR", f["bafu cd"]): hh("GLO"),
             proc("Cd, GLO", "GLO", f["bafu cd"]): hh("GLO"),
             proc("Cd, OCE (BAFU: the oceans)", "OCE", f["bafu cd"]): hh("GLO"),  # not Oceania
             proc("Cd in NAFTA", "NAFTA", f["bafu cd"]): np.mean([hh("W10"), hh("GLO"), hh("GLO")])}  # US, CA, MX
    assert regions.members("NAFTA") == {"US", "CA", "MX"}
    S = models.system()
    for p, want in cases.items():
        assert S.score({p: 1.0}, HTOX) == pytest.approx(want, rel=1e-6), bd.get_node(id=p)["name"]
    T = regional.table(HTOX)
    assert T.units() == {"unit": 5 * len(T.spatial)} and {"CH", "RER", "US"} <= T.locations()


def test_score_matches_independent_calculation(layer, tmp_path, flows):  # noqa: F811
    """A small model, processes at points, in countries and in a region, linked: the score against bw2calc's inventory
    with each entry's factor worked out from the numbers above."""
    load(tmp_path)
    models.create_database(MODEL_DB)
    f = flows
    a = proc("A at a point in unit 3", "DE", f["bafu nh3"], 2.0, (47.5, 9.0))
    b = proc("B in CH", "CH", f["ef nh3"], 3.0)
    c = proc("C in RER", "RER", f["bafu nh3"], 5.0)
    d = proc("D in GR", "GR", f["bafu nh3"], 7.0)
    models.add_exchange(a, b, 0.5)
    models.add_exchange(a, c, 0.25)
    models.add_exchange(b, d, 2.0)
    col = "lci_acid_nh3"
    factor = {a: unit_value(col, 3), b: country_value(col, "CH"), c: region_mean(col, "RER"), d: area_mean_gr(col)}
    lca = bc.LCA({bd.get_node(id=a): 1.0}, ACID)
    lca.lci()
    lca.lcia()
    acts = {i: k for k, i in lca.dicts.activity.items()}
    B, x = lca.biosphere_matrix.tocoo(), lca.supply_array
    want = sum(factor[acts[j]] * v * x[j] for _r, j, v in zip(B.row, B.col, B.data) if acts[j] in factor)
    got = models.system().score({a: 1.0}, ACID)
    assert got == pytest.approx(want, rel=1e-7)
    assert lca.score == pytest.approx(glo(col) * (2.0 + 0.5 * 3.0 + 0.25 * 5.0 + 1.0 * 7.0), rel=1e-6)  # bw2calc: global


def test_download(tmp_path, cleanup, monkeypatch):
    """The release downloaded (served from a stand-in), read and written into the open project."""
    files = {"lca-wrench-site-data-2.zip": site_zip()}
    src = stand_in("sitedata", "units", files)
    served(monkeypatch, {x.url: files[x.name] for x in src.files})
    monkeypatch.setattr(opendata, "SOURCES", (src,))
    job = opendata.Job(src.id)
    opendata.run(job, src)
    assert job.state == "fertig", job.error
    assert len(job.result["written"]["methods"]) == len(lm.METHODS)
    assert [(s["id"], s["loaded"]) for s in opendata.catalogue()["sources"]] == [("sitedata", True)]
    assert not list(opendata.downloads().glob("*"))
