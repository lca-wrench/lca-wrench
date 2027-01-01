"""REX, the resolved EXIOBASE, as a background database: 189 countries × 163 industries, in million euro, with nine
indicators per sector.

REX (Cabernard & Pfister 2021, doi:10.1016/j.scitotenv.2020.142587) resolves EXIOBASE 3 from 44 countries and 5
rest-of-the-world regions into 189 countries (with Eora26 and FAOSTAT), keeping EXIOBASE's 163 industries. Instead of
EXIOBASE's emissions each sector carries nine indicators: material extraction, climate change (kg CO2-eq),
particulate matter health impacts (DALY), water stress (m3 H2O-eq), land-use related biodiversity loss (global PDF),
value added, workforce, blue water consumption and land use. Source: Year_<year>_RMRIO.zip on Zenodo
(doi:10.5281/zenodo.3993659, CC BY 4.0, the years 2006 to 2015; 2015 is about 4.9 GB), MATLAB files (HDF5, read with
h5py). The labels (countries with their ISO codes, industries) are in data/rex/rex.json.

The table is nearly dense (2015: 587 million coefficients, 62 % of all), too large to be calculated as EXIOBASE is (a
full matrix needs 3.8 GB in single precision, 7.6 GB in double; EXIOBASE 0.8 GB). So the import does the matrix work
once, in its own process, and stores the result as an ordinary process database:

- Footprints: m = s (I - A)^-1 for every sector and indicator (s: the sector's own indicators per million euro of
  output), as a series in the trade between countries (footprints()) with the table in single precision (2015: 2.9 GB of memory during
  the import, about 2.5 minutes from the unpacked folder).
- Each sector with output becomes a process: 1 million euro of its output, its own indicators, its main inputs from
  other sectors (each at least 1 % of one of its footprints, at most 50), and the rest of its supply chain as one
  flow per indicator ("…, rest of the supply chain": the footprint minus its own indicators minus the main inputs'
  footprints). With that remainder each sector's result is REX's footprint (to the 7 digits in which Brightway stores
  its matrices), while the supply chain can still be followed along the main inputs (contribution analysis, Sankey).
- Blue water and land by origin country: the rest of their supply chain comes from processes by country ("Blue water
  consumption, rest of the supply chain" in ES, …), each country with at least ORIGIN (0.1 %) of a sector's rest on
  its own, the others together from "other countries" (GLO). The split comes from the footprints of what arises in
  each country, in the same series (2 × 189 more rows; _origins). With a flow list of the project chosen in the
  import, the sectors and these processes also carry blue water and land as that list's elementary flows (ecoinvent's
  names, EF 3.1 through the mapping), so methods with factors by location (regional.py: AWARE, EF 3.1 water use,
  LC-IMPACT, GLAM) value them where they arise. The millions of inputs from these processes do not slow the
  factorization: engine.LeafLU solves columns without inputs apart.

The indicators are flows of a biosphere database of its own (`<name> biosphere`), with one method per indicator
(family "REX"). The climate flows also count 1 in every method in kg CO2-eq (as EXIOBASE's PFC and HFC flows,
exiobase.py), so a model that combines process data and REX gets its whole climate result in any climate method.

Sectors whose inputs are worth more than their output (REX 2015: about 4'500 small sectors, sums of the input
coefficients up to several hundred) get a note: their footprint per euro is inflated.

REX3 (Cabernard & Pfister, doi:10.5281/zenodo.10354283, CC BY 4.0, the years 1995 to 2022; 2022 is about 4.4 GB)
is read the same way: REX3_<year>.zip holds T_REX3.mat (the transactions, dense, 7.6 GB unpacked), Y_REX3.mat (final
demand) and Q_REX3.mat (18 satellites, of which the nine indicators are taken: Q3_ROWS). REX3 orders its countries and
industries differently from REX (data/rex/rex3.json). x = T 1 + Y 1, A = T diag(1/x).

The open LCI extension (REX3 2022 only, extension=True), version 3: 2,608 elementary flows of EF 3.1 per sector (BAFU
2026 inventories and HESTIA's on-farm emissions, anchored on EXIOBASE's and REX3's own accounts - on the account of
the same compartment and impact category where EXIOBASE does not report the flow itself, or on an explicit activity
such as metal mined, kWh of nuclear power or kg of an active ingredient; CC BY-SA 4.0, because EXIOBASE is in it,
from the public folder of github.com/stephan-pfister/mrio-browser at a pinned commit, each file checked against its
sha256) and the social indicators from ILOSTAT (workers, injuries, informal employment, hours, child labour and the
ILO-based social risk factor, CC BY 4.0). Version 3 publishes the flows as two factors,
F = R B (read_extension), which is why the download is 11 MB for a 70 MB matrix. The elementary flows are the
project's own (ef-3.1-biosphere and bafu-2026-residual of BAFU 2026, so the project needs BAFU 2026): each sector
carries its own flows and the rest of its supply chain per flow (the footprint minus its own minus its main inputs',
as for the indicators), so every method on these flows gives the sector's whole footprint. That is about 71 million
entries (dense supply chains): written straight as arrays. The social indicators are indicators like REX's (own and
rest flows, one method each, family "REX social (ILO)"). With the extension REX's climate flows are not added to the
other climate methods, and blue water and land are not linked to the project's flows: the extension has them as
elementary flows already, so nothing counts twice.

Runs as a separate process (python -m lca_wrench.rex, task as JSON on stdin), so the app stays usable.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback
import zipfile
from functools import lru_cache
from pathlib import Path

import numpy as np

DATA = Path(__file__).parent / "data" / "rex" / "rex.json"
YEARS = list(range(2006, 2016))  # the years of the Zenodo record, all with the same files and labels
URL = "https://zenodo.org/records/3993659/files/Year_{year}_RMRIO.zip?download=1"
SIZE = {2006: 4_106_261_933, 2007: 4_123_791_018, 2008: 4_140_975_712, 2009: 4_533_018_544, 2010: 4_812_031_471,
        2011: 4_859_822_419, 2012: 4_909_311_143, 2013: 4_900_855_766, 2014: 4_910_849_280, 2015: 4_912_625_032}
MD5 = {2006: "1742eeed40a224089dfb40c2d0a9389d", 2007: "ccffe9d8ec843fe38a2ee12952f52a46",
       2008: "a4706c43fb4c25f4200f959c0dcf4e77", 2009: "b2a18d07010c094c24552ff5da85ef9e",
       2010: "82132f3e3fa5e274003e7af07044d5f5", 2011: "8e749e9ee7202798092e47ddd1ad0a6a",
       2012: "2929f632d7c5513de0963cbaacc3dc04", 2013: "275d30c7ae790e44f3100abead6da383",
       2014: "f4b4f553e0c89bfe0d3e23318c5480ba", 2015: "a15df454d77101d22fbd789fd4eea14f"}
UNIT = "M.EUR"  # as bw2io gives EXIOBASE's sectors: sectors.money() knows it
SHARE = 0.01  # a main input makes at least this share of one of the sector's footprints
MOST = 50  # main inputs per sector, at most
TOL = 1e-10  # the series of the footprints stops when a term adds less than this (relative, every indicator)

# REX's indicators in the order of Ext_RMRIO: key, flow name, unit, factor from REX's unit, node type, method
INDICATORS = [
    ("material", "Material extraction", "kg", 1e6, "natural resource", ("REX", "Material footprint", "kg")),
    ("climate", "Greenhouse gas emissions", "kg CO2-Eq", 1.0, "emission", ("REX", "Climate change", "kg CO2-Eq")),
    ("pm", "Particulate matter health impacts", "DALY", 1.0, "emission",
     ("REX", "Particulate matter health impacts", "DALY")),
    ("water_stress", "Water stress", "m3 H2O-Eq", 1e6, "natural resource", ("REX", "Water stress", "m3 H2O-Eq")),
    ("biodiversity", "Land-use related biodiversity loss", "PDF (global)", 1.0, "natural resource",
     ("REX", "Biodiversity loss, land use", "PDF (global)")),
    ("value_added", "Value added", "EUR", 1e6, "economic", ("REX", "Value added", "EUR")),
    ("workforce", "Workforce", "FTE", 1e3, "social", ("REX", "Workforce", "FTE")),
    ("blue_water", "Blue water consumption", "m3", 1e6, "natural resource", ("REX", "Blue water consumption", "m3")),
    ("land", "Land use", "m2*year", 1e6, "natural resource", ("REX", "Land use", "m2*year")),
]
REST = ", rest of the supply chain"
# the rest of the supply chain by origin country, for methods with factors by location (regional.py): blue water and
# land use, which the project's flow lists have as elementary flows (ecoinvent's names; EF 3.1 through the mapping)
BY_ORIGIN = {"blue_water": ("Water, unspecified natural origin", ("natural resource", "in water"), "m3"),
             "land": ("Occupation, unspecified", ("natural resource", "land"), "m2*year")}
ORIGIN = 0.001  # a country with at least this share of a sector's rest gets an input of its own; the others together
OTHER = "GLO"  # … come from the process "other countries", valued with a method's global factor

# REX3: Resolved EXIOBASE version 3, its labels in its own order
DATA3 = Path(__file__).parent / "data" / "rex" / "rex3.json"
YEARS3 = list(range(1995, 2023))
URL3 = "https://zenodo.org/records/10354283/files/REX3_{year}.zip?download=1"
SIZE3 = {1995: 3_343_977_032, 1996: 3_451_256_597, 1997: 3_545_568_017, 1998: 3_619_170_732, 1999: 3_533_279_038,
         2000: 3_493_866_181, 2001: 3_551_038_144, 2002: 3_949_069_237, 2003: 3_617_698_454, 2004: 3_677_034_670,
         2005: 4_161_575_761, 2006: 3_684_056_000, 2007: 3_698_438_226, 2008: 3_689_872_333, 2009: 4_177_755_796,
         2010: 4_318_179_542, 2011: 4_332_852_047, 2012: 4_342_340_540, 2013: 4_323_602_005, 2014: 4_323_134_183,
         2015: 4_334_002_185, 2016: 4_336_917_335, 2017: 4_340_257_659, 2018: 4_344_541_873, 2019: 4_347_360_352,
         2020: 4_334_314_353, 2021: 4_343_111_544, 2022: 4_355_179_774}
MD5_3 = {1995: "3ef90114e67126f3c5910fb2993b8a38", 1996: "8191a9b899d9665f87e4cd64ee21a64c",
         1997: "3d5c67a063e374ee105f21097251f24f", 1998: "7755ac9f84f88237775b3a667fa9957b",
         1999: "10eb962023aa4d00711cc64e91917671", 2000: "dfda8ac89b832884606e5fcabdb92887",
         2001: "8477120e6f3246d8a6b8f934a2c537c2", 2002: "c2306ddd5840987f35e74143af730d79",
         2003: "e8445a209f8b961a5ec494efb34efdde", 2004: "d965865f683583e0cc0932c0e2ff350f",
         2005: "8f1ac70237839f7700f118b074dfbcac", 2006: "39cf25de66079ebdc5b26ba127d39b97",
         2007: "73883062add14f96cdc82ed5ac5d7c51", 2008: "7ab9d7ca0f801964179bd65db28fd4a0",
         2009: "65a777e71f1f5d118a702e13c5ae585c", 2010: "2e58aef4f776a5ab195752a2050a55b4",
         2011: "3d5bf9e2ebccb6ec835b3a7b1a13d6ca", 2012: "ce39c1c41eded761ef7241969ce48dd5",
         2013: "661cc4f15deadd6eec4ee5f9a7303755", 2014: "db991853d43d5bb1320b2cd0e1b0a768",
         2015: "b2bc65ea3cea53e74cf9273d7a02567e", 2016: "deb625f01c9ca8b2743c1239505a7478",
         2017: "b76da446569f7f647ebaacd413f2d3cf", 2018: "d2ed390a9c3f54039c3eeec0aa101889",
         2019: "1e5290e0701c827545e068bc8f4a677a", 2020: "002b1be26d04aaa1e0a094fc2337c5ec",
         2021: "c5f6d7e3f653b5d854671070c9010172", 2022: "db55057f493cfc411289ece05bc72a86"}
# rows of Q_REX3 for INDICATORS; REX3's units are REX's, except biodiversity loss (10^12 global PDF)
Q3_ROWS = {"material": 0, "climate": 1, "pm": 2, "water_stress": 4, "biodiversity": 6, "value_added": 8,
           "workforce": 7, "blue_water": 3, "land": 5}
SCALE3 = {"biodiversity": 1e-12}

# the open LCI and social extension of REX3 2022, version 3 (public folder of mrio-browser, CC BY-SA 4.0)
EXT_YEAR = 2022
EXT_VERSION = 3
EXT_COMMIT = "2f5a63aeb491c482c5771f92ad88648919bfd293"
EXT_URL = "https://raw.githubusercontent.com/stephan-pfister/mrio-browser/{commit}/public/{path}"
# version 3 publishes the flows as two factors, F = R B: the ratios R (flows x anchors, what an anchor releases) and
# the accounts B (anchors x sectors, how much of each anchor a sector accounts for); 70 MB written as 11 MB
EXT_RATIOS = "v3/extension/F_REX_v3_ratios.npz"
EXT_ACCOUNTS = "v3/extension/F_REX_v3_accounts.npz"
EXT_FLOWS = "v3/extension/flows_v3.csv"
EXT_FILES = {  # path in public/ -> sha256 of the file at EXT_COMMIT
    EXT_RATIOS: "9f82e7203b65625ef2baea0d924cb123e0442e8cd6b6152098a30cb8038f6467",
    EXT_ACCOUNTS: "d81741956422369861d07ea0d7b0d998fab46a1e8d59cd1cc9992c7af39f363c",
    EXT_FLOWS: "a9a389d255213f8de0a50ef5d483c8f4ac3ea1372e1bb8a965969cbf0aa4a405",
    "social/F_social.npz": "839043c91a8a50c475ab6325d87b5205524305950f4b1290377590ddfbf17e74",
    "social/ilo_risk/F_social_ilo_risk.npz": "13734b2a21166924488367f44fd9c6b7fc762297b996cb61d2ceae92e5ac1628",
}
EXT_DBS = ("ef-3.1-biosphere", "bafu-2026-residual")  # BAFU 2026's flow lists (bafu2026.py)
SOCIAL_FAMILY = "REX social (ILO)"
# the social indicators: as INDICATORS, from (file, row) of the extension; units of the files: 1000 persons, cases,
# million hours, 1000 children, 1000 persons x SRF_ILO
SOCIAL = [
    ("workers", "Workers", "person", 1e3, "social", (SOCIAL_FAMILY, "Workers", "person")),
    ("fatal_injuries", "Fatal occupational injuries", "case", 1.0, "social",
     (SOCIAL_FAMILY, "Fatal occupational injuries", "case")),
    ("nonfatal_injuries", "Non-fatal occupational injuries", "case", 1.0, "social",
     (SOCIAL_FAMILY, "Non-fatal occupational injuries", "case")),
    ("informal", "Informal employment", "person", 1e3, "social", (SOCIAL_FAMILY, "Informal employment", "person")),
    ("hours", "Hours worked", "hour", 1e6, "social", (SOCIAL_FAMILY, "Hours worked", "hour")),
    ("child_labour", "Child labour (5-17 years)", "person", 1e3, "social",
     (SOCIAL_FAMILY, "Child labour (5-17 years)", "person")),
    ("risk_employment", "Risk-weighted employment (SRF_ILO)", "person*SRF", 1e3, "social",
     (SOCIAL_FAMILY, "Risk-weighted employment (SRF_ILO)", "person*SRF")),
]
SOCIAL_SRC = {"workers": ("social/F_social.npz", 0), "fatal_injuries": ("social/F_social.npz", 1),
              "nonfatal_injuries": ("social/F_social.npz", 2), "informal": ("social/F_social.npz", 3),
              "hours": ("social/F_social.npz", 4), "child_labour": ("social/F_social.npz", 5),
              "risk_employment": ("social/ilo_risk/F_social_ilo_risk.npz", 1)}


def say(kind: str, text: str) -> None:
    print(f"@{kind} {text}", flush=True)


@lru_cache(maxsize=2)
def labels(version: str = "rex1") -> dict:
    """REX's labels (rex1, data/rex/rex.json) or REX3's, in REX3's own order (rex3, data/rex/rex3.json)."""
    return json.loads((DATA3 if version == "rex3" else DATA).read_text(encoding="utf-8"))


def scales(version: str, inds: list) -> np.ndarray:
    """Per indicator the factor from the file's unit to the flow's unit."""
    extra = SCALE3 if version == "rex3" else {}
    return np.array([f * extra.get(key, 1.0) for key, _n, _u, f, _t, _m in inds])


def available() -> bool:
    try:
        import h5py  # noqa: F401
    except ImportError:
        return False
    return True


def default_name(year: int | None, version: str = "rex1", extension: bool = False) -> str:
    base = "REX3" if version == "rex3" else "REX"
    return f"{base} {year}" + (" LCI" if extension else "") if year else base + (" LCI" if extension else "")


def version_of(folder: Path) -> str:
    """rex1 (A_RMRIO.mat …) or rex3 (T_REX3.mat …) by the files in an unpacked folder."""
    return "rex3" if (folder / "T_REX3.mat").is_file() else "rex1"


# ---------- reading the MATLAB files ----------

def _files(path: Path, into: Path) -> Path:
    """The folder with A_RMRIO.mat and the others (REX) or T_REX3.mat and the others (REX3): the given folder (or a
    subfolder: Year_…, REX3_…), or the zip unpacked into `into` (the HDF5 files need random access)."""
    marks = ("A_RMRIO.mat", "T_REX3.mat")
    if path.is_dir():
        for d in [path, *sorted(p for p in path.iterdir() if p.is_dir())]:
            if any((d / m).is_file() for m in marks):
                return d
        raise ValueError(f"A_RMRIO.mat (REX) or T_REX3.mat (REX3) not found in {path}")
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if (n.endswith("_RMRIO.mat") or n.endswith("_REX3.mat"))
                 and not n.startswith("__MACOSX")]
        need = sum(z.getinfo(n).file_size for n in names)
        free = shutil.disk_usage(into).free
        if free < need * 1.05:
            raise ValueError(f"not enough disk space to unpack {path.name}: {need / 1e9:.1f} GB needed, "
                             f"{free / 1e9:.1f} GB free in {into}")
        for n in names:
            target = into / Path(n).name
            with z.open(n) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 22)
    if not any((into / m).is_file() for m in marks):
        raise ValueError(f"A_RMRIO.mat (REX) or T_REX3.mat (REX3) not found in {path.name}")
    return into


def _sparse_group(h, name: str):
    g = h[name]
    if "MATLAB_sparse" not in g.attrs:
        raise ValueError(f"{name}: not a sparse MATLAB matrix")
    jc = g["jc"][()].astype(np.int64)
    return g, int(g.attrs["MATLAB_sparse"]), jc


def _small(path: Path, name: str) -> np.ndarray:
    """A small sparse MATLAB matrix (Ext_RMRIO, TotalOut_RMRIO) as a dense array."""
    import h5py

    with h5py.File(path, "r") as h:
        g, rows, jc = _sparse_group(h, name)
        out = np.zeros((rows, len(jc) - 1))
        if jc[-1]:
            data, ir = g["data"][()], g["ir"][()].astype(np.int64)
            cols = np.repeat(np.arange(len(jc) - 1), np.diff(jc))
            out[ir, cols] = data
    return out


def _table(path: Path, n: int, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """A_RMRIO among the sectors that matter: those with output or with inputs (a sector without either has no
    footprint, so what others buy from it adds nothing). (used sector numbers, dense matrix in single precision)"""
    import h5py

    with h5py.File(path, "r") as h:
        g, rows, jc = _sparse_group(h, "A_RMRIO")
        if rows != n or len(jc) - 1 != n:
            raise ValueError(f"A_RMRIO has {rows} x {len(jc) - 1} entries, the labels {n}")
        used = np.nonzero((x > 0) | (np.diff(jc) > 0))[0]
        pos = np.full(n, -1, dtype=np.int64)
        pos[used] = np.arange(len(used))
        A = np.zeros((len(used), len(used)), dtype=np.float32)
        data, ir = g["data"], g["ir"]
        step = 512
        for a in range(0, n, step):
            b = min(n, a + step)
            lo, hi = int(jc[a]), int(jc[b])
            if hi > lo:
                r = pos[ir[lo:hi].astype(np.int64)]
                c = pos[np.repeat(np.arange(a, b), np.diff(jc[a:b + 1]))]
                keep = r >= 0
                A[r[keep], c[keep]] = data[lo:hi][keep]
    return used, A


def read(folder: Path):
    """(used, A, x, E): the sectors that matter (numbers in the labels' order), their coefficients (float32), the
    total output of all sectors (million euro) and their indicators (9 x all, REX's units)."""
    n = len(labels()["countries"]) * len(labels()["sectors"])
    x = _small(folder / "TotalOut_RMRIO.mat", "TotalOut_RMRIO").ravel()
    E = _small(folder / "Ext_RMRIO.mat", "Ext_RMRIO")
    if x.size != n or E.shape != (len(INDICATORS), n):
        raise ValueError(f"unexpected sizes: TotalOut {x.size}, Ext {E.shape}, labels {n}")
    used, A = _table(folder / "A_RMRIO.mat", n, x)
    return used, A, x, E


def _h5_array(path: Path, name: str, n: int) -> np.ndarray:
    """A small MATLAB 7.3 matrix (dense or sparse) with the sectors along its second axis: (rows, n)."""
    import h5py

    with h5py.File(path, "r") as h:
        o = h[name]
        if isinstance(o, h5py.Group):
            a = _small(path, name)  # MATLAB's orientation: (rows, columns)
        else:
            a = o[()].T  # h5py gives MATLAB's matrices transposed
    if a.shape[1] != n and a.shape[0] == n:
        a = a.T
    if a.shape[1] != n:
        raise ValueError(f"{name} has shape {a.shape}, the labels {n} sectors")
    return np.asarray(a, dtype=np.float64)


def _compact(A: np.ndarray, used: np.ndarray) -> np.ndarray:
    """A[used][:, used] in place (no second copy of a 3.8 GB matrix): rows moved up, then columns moved left; a view
    of the top left corner."""
    k = len(used)
    if k == A.shape[0]:
        return A
    for t, i in enumerate(used):  # used is ascending: a row only moves up
        if t != i:
            A[t] = A[i]
    for r0 in range(0, k, 1024):
        A[r0:r0 + 1024, :k] = A[r0:r0 + 1024, used]
    return A[:k, :k]


def read3(folder: Path):
    """REX3: (used, A, x, E, y) as read() gives them, and the world's final demand per sector. T_REX3 is stored dense
    (h5py's column k is T's row k); x = T 1 + Y 1; A = T diag(1/x) in single precision, built in one pass."""
    import h5py

    lab = labels("rex3")
    n = len(lab["countries"]) * len(lab["sectors"])
    Q = _h5_array(folder / "Q_REX3.mat", "Q_REX3", n)
    y = _h5_array(folder / "Y_REX3.mat", "Y_REX3", n).sum(axis=0)
    E = np.vstack([Q[Q3_ROWS[key]] for key, *_r in INDICATORS])
    A = np.zeros((n, n), dtype=np.float32)
    with h5py.File(folder / "T_REX3.mat", "r") as h:
        d = h["T_REX3"]
        if isinstance(d, h5py.Group):  # sparse: column j of the group is T's column j
            g, rows, jc = _sparse_group(h, "T_REX3")
            data, ir = g["data"], g["ir"]
            for a in range(0, n, 512):
                b = min(n, a + 512)
                lo, hi = int(jc[a]), int(jc[b])
                if hi > lo:
                    A[ir[lo:hi].astype(np.int64), np.repeat(np.arange(a, b), np.diff(jc[a:b + 1]))] = data[lo:hi]
        else:
            if d.shape != (n, n):
                raise ValueError(f"T_REX3 has shape {d.shape}, the labels {n} sectors")
            for a in range(0, n, 512):
                A[a:a + 512] = d[:, a:a + 512].T
    x = A.sum(axis=1, dtype=np.float64) + y
    inputs = A.sum(axis=0, dtype=np.float64) > 0
    inv = np.where(x > 0, 1.0 / np.where(x > 0, x, 1.0), 0.0).astype(np.float32)
    for r0 in range(0, n, 1024):
        A[r0:r0 + 1024] *= inv[None, :]
    used = np.nonzero((x > 0) | inputs)[0]
    return used, _compact(A, used), x, E, y


def final_demand(folder: Path) -> np.ndarray | None:
    """The world's final demand per sector (sum over Y_RMRIO's columns), for the check; None without the file."""
    p = folder / "Y_RMRIO.mat"
    if not p.is_file():
        return None
    import h5py

    with h5py.File(p, "r") as h:
        g, rows, jc = _sparse_group(h, "Y_RMRIO")
        out = np.zeros(rows)
        data, ir = g["data"], g["ir"]
        for a in range(0, len(jc) - 1, 64):
            lo, hi = int(jc[a]), int(jc[min(len(jc) - 1, a + 64)])
            if hi > lo:
                np.add.at(out, ir[lo:hi].astype(np.int64), data[lo:hi])
    return out


# ---------- footprints and main inputs ----------

def footprints(A: np.ndarray, s: np.ndarray, country: np.ndarray, tol: float = TOL,
               limit: int = 2000) -> tuple[np.ndarray, int]:
    """m = s (I - A)^-1, summed in double precision. (m, terms)

    `country`: the country of each sector, whose sectors follow each other. With D the part of A within the countries,
    R = A - D and B = (I - D)^-1, m is the series sB + sBRB + sBRBRB + …: only trade between countries is left to it.
    It takes about 20 terms for REX3, where the plain series s + sA + sA² + … needs some 3,000: one small sector there
    uses 99 % of its own output. A is changed during the calculation and is as before afterwards."""
    cut = [0, *(np.nonzero(np.diff(country))[0] + 1).tolist(), len(country)]
    blocks = [slice(a, b) for a, b in zip(cut, cut[1:])]
    home = [A[b, b].copy() for b in blocks]
    inner = [np.linalg.inv(np.eye(len(d)) - d.astype(np.float64)) for d in home]
    m = s.astype(np.float64)
    for b, i in zip(blocks, inner):
        m[:, b] = m[:, b] @ i
    t = m.astype(np.float32)
    inner = [i.astype(np.float32) for i in inner]
    try:
        for b in blocks:
            A[b, b] = 0.0
        for k in range(1, limit + 1):
            t = t @ A
            for b, i in zip(blocks, inner):
                t[:, b] = t[:, b] @ i
            m += t
            rel = np.abs(t).sum(axis=1) / np.maximum(np.abs(m).sum(axis=1), 1e-300)
            if rel.max() < tol:
                return m, k
    finally:
        for b, d in zip(blocks, home):
            A[b, b] = d
    raise ValueError(f"the footprints did not converge after {limit} terms (largest change {rel.max():.1e})")


def main_inputs(A: np.ndarray, m: np.ndarray, active: np.ndarray, share: float = SHARE, most: int = MOST):
    """Per active sector j (one with output): the active inputs i that make at least `share` of one of its positive
    footprints, a_ij m_i / m_j, at most `most` (largest first), not its own output. Yields (j, inputs, coefficients),
    in the numbering of A."""
    k = m.shape[0]
    cols = np.nonzero(active)[0]
    mp = np.where(active[None, :], np.maximum(m, 0), 0)  # inputs from sectors without output: in the remainder
    for a in range(0, len(cols), 256):
        J = cols[a:a + 256]
        Ab = A[:, J].astype(np.float64)
        best = np.zeros(Ab.shape)
        for q in range(k):
            mj = m[q, J]
            pos = mj > 0
            if pos.any():
                best[:, pos] = np.maximum(best[:, pos], Ab[:, pos] * mp[q][:, None] / mj[pos][None, :])
        for c, j in enumerate(J):
            col = best[:, c]
            idx = np.nonzero(col >= share)[0]
            idx = idx[idx != j]  # its own output: part of the remainder
            if len(idx) > most:
                idx = idx[np.argsort(-col[idx], kind="stable")[:most]]
            yield int(j), idx, Ab[idx, c]


def _origins(M, s, rest, origin_rows, country, nc, rows, cols, coef, active, k_ind: int = len(INDICATORS)) -> dict:
    """The rest of the supply chain of blue water and land by origin country.

    With M_c the footprint of the indicator arising in country c alone (s kept in c only, through the whole table),
    the part of sector j's rest from c is R_cj = M_cj - s_j [c is j's country] - sum over the kept inputs a_ij M_ci: the
    decomposition of the rest itself, country by country, so sum_c R_cj is the rest (to the rounding of the series).
    Each sector's rest is split in the shares R_cj / sum_c R_cj: a country with at least ORIGIN of it gets an input of
    its own, the others together one from OTHER, so the amounts add up to the rest exactly. {indicator key: {country,
    sector, amount (REX's units per million euro), other, routed}}; a sector whose rest is not positive keeps it as a
    flow (none of blue water or land in REX 2015)."""
    import scipy.sparse as sps

    n = len(country)
    K = sps.csr_matrix((coef, (rows, cols)), shape=(n, n))  # the kept inputs a_ij, of i into j
    out = {}
    for q, k in enumerate(origin_rows):
        Mc = M[k_ind + q * nc: k_ind + (q + 1) * nc]
        R = Mc - np.asarray(K.T @ Mc.T).T
        R[country, np.arange(n)] -= s[k]
        np.maximum(R, 0.0, out=R)  # rounding: the decomposition is not negative
        tot = R.sum(axis=0)
        go = active & (rest[k] > 0)
        p = np.where(go & (tot > 0), R / np.where(tot > 0, tot, 1.0), 0.0)
        del R
        keep = p >= ORIGIN
        c_idx, j_idx = np.nonzero(keep)
        amount = rest[k, j_idx] * p[c_idx, j_idx]
        other = np.where(go, rest[k] * np.clip(1.0 - np.where(keep, p, 0.0).sum(axis=0), 0.0, None), 0.0)
        other[other < 1e-12 * np.abs(rest[k])] = 0.0
        out[INDICATORS[k][0]] = {"country": c_idx, "sector": j_idx, "amount": amount, "other": other, "routed": go}
    return out


# ---------- the database ----------

def extension_files(into: Path, source: Path | None = None) -> Path:
    """The folder with the extension's files in the layout of the repository's public/ folder: `source` (a checkout's
    public/ folder), or the files downloaded into `into` from the pinned commit (about 13.3 MB), each checked against
    its sha256."""
    import hashlib
    import urllib.error
    import urllib.request

    if source is not None:
        missing = [f for f in EXT_FILES if not (Path(source) / f).is_file()]
        if missing:
            raise ValueError(f"not in {source}: {', '.join(missing)}")
        return Path(source)
    say("phase", "rex-extension")
    for rel, sha in EXT_FILES.items():
        target = into / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(EXT_URL.format(commit=EXT_COMMIT, path=rel), headers={"User-Agent": "LCA Wrench"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
        except urllib.error.URLError as e:  # the repository may be private: a checkout of it does just as well
            raise ValueError(f"the extension file {rel} cannot be downloaded ({e}). Give the public/ folder of a "
                             f"checkout of github.com/stephan-pfister/mrio-browser instead.") from e
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError(f"the download of the extension file {rel} is damaged (checksum differs)")
        target.write_bytes(data)
    return into


def read_extension(base: Path, n: int, folder: str | None = None) -> dict:
    """The extension in REX3's order: F (flows x sectors, sparse, per year) multiplied out of its two published
    factors, the ratios R and the accounts B (F = R B), its flows (database, code, name, unit) and the social
    indicators' rows (SOCIAL_SRC). `folder`: where the files were read from when they were not downloaded, and so
    not checked against the pinned commit; the database records it in place of that commit."""
    import csv

    import scipy.sparse as sps

    R = sps.load_npz(base / EXT_RATIOS).tocsr()
    B = sps.load_npz(base / EXT_ACCOUNTS).tocsr()
    if R.shape[1] != B.shape[0]:
        raise ValueError(f"the extension's factors do not fit each other: {R.shape} and {B.shape}")
    F = (R @ B).tocsr()
    del R, B
    with open(base / EXT_FLOWS, encoding="utf-8", newline="") as f:
        flows = [(r["database"], r["code"], r["name"], r["unit"]) for r in csv.DictReader(f)]
    if F.shape != (len(flows), n):
        raise ValueError(f"the extension has {F.shape}, expected ({len(flows)}, {n})")
    social, cache = {}, {}
    for key, (rel, row) in SOCIAL_SRC.items():
        if rel not in cache:
            cache[rel] = sps.load_npz(base / rel).tocsr()
        if cache[rel].shape[1] != n:
            raise ValueError(f"{rel} has {cache[rel].shape[1]} sectors, expected {n}")
        social[key] = cache[rel][row].toarray().ravel()
    return {"F": F, "flows": flows, "social": social, "folder": folder}


def build(folder: Path, ext: dict | None = None) -> dict:
    """Everything the database needs, computed from the files: sectors, footprints, main inputs, remainders; with
    `ext` (read_extension, REX3 only) also the social indicators and the elementary flows of the extension."""
    say("phase", "rex-read")
    version = version_of(folder)
    if version == "rex3":
        used, A, x, E, y = read3(folder)
    else:
        if ext is not None:
            raise ValueError("the extension is for REX3 (2022); these are REX's files")
        used, A, x, E = read(folder)
        y = final_demand(folder)
    lab = labels(version)
    inds = list(INDICATORS)
    if ext is not None:
        E = np.vstack([E, *[ext["social"][key][None, :] for key, *_r in SOCIAL]])
        inds += SOCIAL
    xs = x[used]
    active = xs > 0
    inv = np.where(active, 1.0 / np.where(active, xs, 1.0), 0.0)
    s = E[:, used] * inv[None, :]
    say("phase", "rex-footprints")
    k_ind = len(inds)
    country = used // len(lab["sectors"])  # REX numbers its sectors country by country
    nc = len(lab["countries"])
    origin_rows = [k for k, (key, *_r) in enumerate(INDICATORS) if key in BY_ORIGIN]
    n_ext = ext["F"].shape[0] if ext is not None else 0
    # one series for all: the indicators, blue water and land of each country alone (where a footprint arises), and
    # the extension's elementary flows
    S = np.zeros((k_ind + nc * len(origin_rows) + n_ext, len(used)))
    S[:k_ind] = s
    cols_all = np.arange(len(used))
    for q, k in enumerate(origin_rows):
        S[k_ind + q * nc + country, cols_all] = s[k]
    if n_ext:
        S[k_ind + nc * len(origin_rows):] = ext["F"][:, used].toarray()  # scaled in place below: with 2,608 flows
        S[k_ind + nc * len(origin_rows):] *= inv[None, :]                # each dense copy is half a gigabyte
    M, terms = footprints(A, S, country)
    s_ext = S[k_ind + nc * len(origin_rows):] if n_ext else None
    del S
    m = M[:k_ind]
    m_ext = M[k_ind + nc * len(origin_rows):] if n_ext else None
    inflated = A.sum(axis=0, dtype=np.float64) > 1.0  # inputs worth more than the output
    say("phase", "rex-inputs")
    cols, rows, coef = [], [], []
    rest = m - s
    rest_ext = m_ext - s_ext if n_ext else None
    for j, idx, a in main_inputs(A, m[:len(INDICATORS)], active):  # chosen by REX's own indicators, as without ext
        cols.append(np.full(len(idx), j))
        rows.append(idx)
        coef.append(a)
        rest[:, j] -= m[:, idx] @ a
        if n_ext:
            rest_ext[:, j] -= m_ext[:, idx] @ a
    del A
    cols, rows, coef = (np.concatenate(v) if v else np.zeros(0) for v in (cols, rows, coef))
    pos = [k for k, (key, *_r) in enumerate(inds) if key != "value_added"]  # value added may be negative
    rest[(rest < 0) & (rest > -1e-9 * np.abs(m))] = 0.0  # rounding of the single-precision table
    ext_check = None
    if n_ext:
        # the noise of the single-precision series (and of taking the main inputs' footprints off) is set to 0
        rest_ext[np.abs(rest_ext) <= 1e-7 * np.abs(m_ext)] = 0.0
        if y is not None:
            total = np.asarray(ext["F"][:, used].sum(axis=1)).ravel()
            ok = total != 0
            r = (m_ext[ok] @ y[used]) / total[ok]
            ext_check = {"flows": int(ok.sum()), "median": float(np.median(r)), "min": float(r.min()),
                         "max": float(r.max())}
    origins = _origins(M, s, rest, origin_rows, country, nc, rows, cols, coef, active, k_ind)
    m = m.copy()
    del M, m_ext
    check = None
    if y is not None:
        total = E[:, used] @ np.ones(len(used))
        check = {key: float((m[k] @ y[used]) / total[k]) if total[k] else None for k, (key, *_r) in enumerate(inds)}
    share_rest = np.median(np.where(m[:, active] > 0, rest[:, active] / np.where(m[:, active] > 0, m[:, active], 1), 0),
                           axis=1)
    return {"version": version, "inds": inds, "used": used, "x": xs, "active": active, "s": s, "m": m, "rest": rest,
            "inflated": inflated, "country": country, "origins": origins,
            "rows": rows.astype(np.int64), "cols": cols.astype(np.int64), "coef": coef, "terms": terms,
            "check": check, "rest_median": {inds[k][0]: float(share_rest[k]) for k in range(len(inds))},
            "negative_rest": int((rest[pos][:, active] < 0).sum()),
            "s_ext": s_ext, "rest_ext": rest_ext, "ext_flows": ext["flows"] if ext is not None else None,
            "ext_check": ext_check}


def _biosphere(name: str, source: str, inds: list = INDICATORS) -> str:
    import bw2data as bd

    bio = name + " biosphere"
    data = {}
    for key, flow, unit, _f, kind, _m in inds:
        for code, label, note in ((key, flow, "the sector's own"),
                                  (key + "-rest", flow + REST, "the sector's supply chain beyond its main inputs")):
            data[(bio, code)] = {"name": label, "unit": unit, "categories": ("REX",), "type": kind,
                                 "comment": (f"{'Social indicator (ILOSTAT)' if key in SOCIAL_SRC else 'REX indicator'}"
                                             f" ({note}), per million euro of the sector's output."),
                                 "exchanges": []}
    db = bd.Database(bio)
    if bio not in bd.databases:
        db.register(format="REX indicators", filepath=source)
    db.write(data)
    return bio


def ext_flow_ids(flows: list) -> np.ndarray:
    """The ids of the extension's flows in the open project (BAFU 2026's ef-3.1-biosphere and bafu-2026-residual);
    a ValueError naming what is missing."""
    from bw2data.backends import ActivityDataset as AD

    have = dict(((d, c), i) for d, c, i in AD.select(AD.database, AD.code, AD.id).where(AD.database.in_(EXT_DBS)).tuples())
    missing = [f for f in flows if (f[0], f[1]) not in have]
    if missing:
        raise ValueError(f"the project lacks {len(missing)} of the extension's {len(flows)} elementary flows (e.g. "
                         f"{missing[0][2]} in {missing[0][0]}): the extension needs BAFU 2026 in the project")
    return np.array([have[(f[0], f[1])] for f in flows], dtype=np.int64)


def write(folder: Path, name: str, year: int | None, source: str, biosphere: str | None = None,
          ext: dict | None = None) -> dict:
    """Import the REX files in `folder` as database `name` (and `<name> biosphere`), with the REX methods.

    The rest of the supply chain of blue water and land comes from processes by origin country ("Blue water
    consumption, rest of the supply chain" in ES, …; _origins), each with one unit of REX's rest flow. With
    `biosphere` (a flow list of the project) the sectors and these processes also have blue water and land as that
    list's elementary flows (BY_ORIGIN; EF 3.1 through the mapping): methods with factors by location value them where
    they arise, the sector's own in its country and the rest in each origin country. REX's own methods count REX's
    flows only, the project's methods only the list's, so nothing counts twice.

    With `ext` (read_extension; REX3 2022) the sectors also carry the extension's elementary flows of the project
    (own and rest of the supply chain, summed: one value per flow and sector) and the social indicators; REX's climate
    flows are then not added to other methods and `biosphere` is not linked (the extension has these flows)."""
    import bw2data as bd
    from bw2data.backends import ActivityDataset as AD
    from bw2data.backends.iotable import IOTableBackend

    from .exiobase import counterpart

    ext_ids = ext_flow_ids(ext["flows"]) if ext is not None else None  # before the long part: fails early
    b = build(folder, ext)
    say("phase", "rex-write")
    version, inds = b["version"], b["inds"]
    lab = labels(version)
    sectors, countries = lab["sectors"], lab["countries"]
    label = ("REX3" if version == "rex3" else "REX") + (f" {year}" if year else "")
    bd.databases.load()  # the app may have added databases meanwhile
    bio = _biosphere(name, source, inds)
    link = {}
    if biosphere and ext is None:
        link = {key: f for key, spec in BY_ORIGIN.items() if (f := counterpart(biosphere, *spec)) is not None}
    nodes, keys = {}, {}
    for i in np.nonzero(b["active"])[0]:
        num = int(b["used"][i])
        country, iso = countries[num // len(sectors)]
        sector = sectors[num % len(sectors)]
        code = f"{sector}|{iso}"
        keys[int(i)] = code
        nodes[(name, code)] = {
            "name": sector, "reference product": sector, "location": iso, "unit": UNIT,
            "production volume": float(b["x"][i]), "REX country": country, "exchanges": [],
            "comment": (f"{label}: {country}, {sector}. Main inputs: those that make at least "
                        f"{SHARE:.0%} of one of the sector's footprints (at most {MOST}); the rest of the supply chain "
                        "is in the flows '…" + REST + "', for blue water and land from the processes of that name "
                        "by origin country." + (" With the open LCI extension: the sector's elementary flows of EF "
                                                "3.1 (its own and the rest of its supply chain, summed) and ILOSTAT's "
                                                "social indicators." if ext is not None else "")).replace("  ", " "),
        }
        if b["inflated"][i]:
            nodes[(name, code)]["comment"] = ("Inputs worth more than the output in REX: the footprint per euro is "
                                              "inflated. " + nodes[(name, code)]["comment"])
    okeys = {}  # (indicator key, country number or OTHER) -> code of the origin process
    for key, flow, unit, *_r in INDICATORS:
        o = b["origins"].get(key)
        if o is None:
            continue
        for c in [*sorted(set(o["country"].tolist())), *([OTHER] if o["other"].any() else [])]:
            cname, iso = ("other countries", OTHER) if c == OTHER else countries[c]
            code = f"{key}-rest|{iso}"
            okeys[(key, c)] = code
            nodes[(name, code)] = {
                "name": flow + REST, "reference product": flow + REST, "location": iso, "unit": unit,
                "REX country": cname, "exchanges": [],
                "comment": (f"{label}: {flow.lower()} in {cname}, in the supply chains of REX's sectors "
                            f"beyond their main inputs, per {unit}. A sector takes from here what arises in this "
                            f"country, if at least {ORIGIN:.1%} of its rest" + (
                                "; the countries below that together come from 'other countries'" if c != OTHER
                                else " comes from none of them") + ". With factors by location a method values it "
                            "where it arises.").replace("  ", " "),
            }
    db = IOTableBackend(name)
    if name not in bd.databases:
        db.register(format="REX", filepath=source)
    db.write(nodes)
    by_code = dict(AD.select(AD.code, AD.id).where(AD.database == name).tuples())
    ids = {i: by_code[c] for i, c in keys.items()}
    oids = {k: by_code[c] for k, c in okeys.items()}
    flows = {a["code"]: a.id for a in bd.Database(bio)}
    scale = scales(version, inds)
    kix = {key: k for k, (key, *_r) in enumerate(inds)}

    def technosphere():
        for nid in by_code.values():
            yield {"row": nid, "col": nid, "amount": 1.0, "flip": False, "uncertainty_type": 0}
        for r, c, a in zip(b["rows"], b["cols"], b["coef"]):
            if a and int(r) in ids:
                yield {"row": ids[int(r)], "col": ids[int(c)], "amount": float(a), "flip": True, "uncertainty_type": 0}
        for key, o in b["origins"].items():
            f = scale[kix[key]]
            for c, j, a in zip(o["country"], o["sector"], o["amount"]):
                yield {"row": oids[(key, int(c))], "col": ids[int(j)], "amount": float(a * f), "flip": True,
                       "uncertainty_type": 0}
            for j in np.nonzero(o["other"])[0]:
                yield {"row": oids[(key, OTHER)], "col": ids[int(j)], "amount": float(o["other"][j] * f),
                       "flip": True, "uncertainty_type": 0}

    def biosphere_rows():
        for i, nid in ids.items():
            for k, (key, *_r) in enumerate(inds):
                routed = key in b["origins"] and b["origins"][key]["routed"][i]
                for code, v in ((key, b["s"][k, i]), (key + "-rest", 0.0 if routed else b["rest"][k, i])):
                    if v:
                        yield {"row": flows[code], "col": nid, "amount": float(v * scale[k]), "flip": False,
                               "uncertainty_type": 0}
                if key in link and b["s"][k, i]:
                    yield {"row": link[key], "col": nid, "amount": float(b["s"][k, i] * scale[k]), "flip": False,
                           "uncertainty_type": 0}
        for (key, _c), nid in oids.items():
            yield {"row": flows[key + "-rest"], "col": nid, "amount": 1.0, "flip": False, "uncertainty_type": 0}
            if key in link:
                yield {"row": link[key], "col": nid, "amount": 1.0, "flip": False, "uncertainty_type": 0}

    if ext is None:
        db.write_exchanges(technosphere(), biosphere_rows(), [bio, *([biosphere] if link else [])])
        n_bio = None
    else:
        bio_arrays = _biosphere_arrays(biosphere_rows(), b, ids, ext_ids)
        n_bio = len(bio_arrays["data_array"])
        db.write_exchanges(technosphere(), bio_arrays, [bio, *EXT_DBS])
    bd.databases.load()
    meta = dict(bd.databases[name])
    meta["lca_wrench"] = {"kind": "mrio", "source": source,
                          "rex": {"version": version, "year": year, "share": SHARE, "most": MOST, "origin": ORIGIN,
                                  "linked": {key: biosphere for key in link},
                                  # read from a folder: that folder, because its files are not the pinned commit
                                  **({"extension": {"version": EXT_VERSION, "flows": len(ext["flows"]),
                                                    "social": [key for key, *_r in SOCIAL],
                                                    **({"folder": ext["folder"]} if ext.get("folder")
                                                       else {"commit": EXT_COMMIT})}} if ext is not None else {})}}
    bd.databases[name] = meta
    bd.databases.flush()
    say("phase", "rex-methods")
    bd.methods.load()
    methods = _write_methods(bio, year, inds, version)
    patched = _patch_methods(bio) if ext is None else 0  # the extension's own climate flows count already
    origin_inputs = {key: int(len(o["amount"]) + np.count_nonzero(o["other"])) for key, o in b["origins"].items()}
    return {"database": name, "biosphere": bio, "sectors": len(ids), "countries": len({c.rsplit("|", 1)[1]
                                                                                       for c in keys.values()}),
            "inputs": int(len(b["rows"])), "origin_inputs": origin_inputs, "origin_processes": len(oids),
            "linked": {key: biosphere for key in link}, "terms": b["terms"],
            "inflated": int(b["inflated"][b["active"]].sum()), "rest_median": b["rest_median"], "check": b["check"],
            "methods": methods, "patched_methods": patched, "version": version,
            "extension_flows": len(ext["flows"]) if ext is not None else 0, "biosphere_entries": n_bio,
            "ext_check": b["ext_check"]}


def _biosphere_arrays(indicator_rows, b: dict, ids: dict, ext_ids: np.ndarray) -> dict:
    """The biosphere matrix as arrays (bw_processing): the indicators' entries (from `indicator_rows`) and, per
    active sector and extension flow, its own plus the rest of its supply chain (tens of millions of entries, too many
    for one dictionary each)."""
    from bw_processing import INDICES_DTYPE

    r0, c0, v0 = [], [], []
    for e in indicator_rows:
        r0.append(e["row"])
        c0.append(e["col"])
        v0.append(e["amount"])
    rows, cols, vals = [np.array(r0, dtype=np.int64)], [np.array(c0, dtype=np.int64)], [np.array(v0)]
    act = np.array(sorted(ids))
    nid = np.array([ids[int(i)] for i in act], dtype=np.int64)
    for a in range(0, len(act), 2048):
        J = act[a:a + 2048]
        block = b["s_ext"][:, J] + b["rest_ext"][:, J]
        fr, jc = np.nonzero(block)
        rows.append(ext_ids[fr])
        cols.append(nid[a:a + 2048][jc])
        vals.append(block[fr, jc])
    idx = np.empty(sum(len(r) for r in rows), dtype=INDICES_DTYPE)
    idx["row"] = np.concatenate(rows)
    idx["col"] = np.concatenate(cols)
    data = np.concatenate(vals).astype(np.float64, copy=False)  # already float64: copy=False saves half a gigabyte
    return {"indices_array": idx, "data_array": data, "flip_array": np.zeros(len(data), dtype=bool)}


_ADDED: list = []  # methods this import registered
_BACKUP: dict = {}  # methods it changed, with their factors before


METHOD_NOTE = {
    "rex1": ("REX, the resolved EXIOBASE (Cabernard & Pfister 2021, doi:10.1016/j.scitotenv.2020.142587): the "
             "indicator as REX gives it, per million euro of output of each sector."),
    "rex3": ("REX3, the resolved EXIOBASE version 3 (Cabernard & Pfister, doi:10.5281/zenodo.10354283): the indicator "
             "as REX3 gives it, per million euro of output of each sector."),
    "social": ("Social indicator of the open extension of REX3 2022 (ILOSTAT, CC BY 4.0, split over REX's sectors by "
               "REX's workforce; github.com/stephan-pfister/mrio-browser, public/social), per million euro of output "
               "of each sector."),
}


def _write_methods(bio: str, year: int | None, inds: list = INDICATORS, version: str = "rex1") -> int:
    """One method per indicator (family REX, or REX social (ILO)): its two flows (own, rest of the supply chain)
    count 1. A method that exists already (another year of REX) gets the new flows as well."""
    import bw2data as bd

    n = 0
    for key, _flow, unit, _f, _t, mt in inds:
        add = [((bio, key), 1.0), ((bio, key + "-rest"), 1.0)]
        m = bd.Method(mt)
        if mt in bd.methods:
            data = m.load()
            _BACKUP[mt] = list(data)
            m.write(list(data) + add)
        else:
            m.register(unit=unit, description=METHOD_NOTE["social" if key in SOCIAL_SRC else version])
            _ADDED.append(mt)
            m.write(add)
        n += 1
    return n


def _patch_methods(bio: str) -> int:
    """REX's climate flows count 1 in every other method in kg CO2-eq (as EXIOBASE's PFC and HFC, exiobase.py), any
    spelling of the unit; not in the parts of climate change (fossil, biogenic, land use): REX's flow is the total."""
    from .exiobase import add_factors, climate_methods

    add = [((bio, "climate"), 1.0), ((bio, "climate-rest"), 1.0)]
    n = 0
    for mt in climate_methods(skip=("biogenic", "land use", "land-use", "luluc", "fossil")):
        if mt[0] != "REX" and (data := add_factors(mt, add)) is not None:
            _BACKUP.setdefault(mt, data)
            n += 1
    return n


def _undo_methods() -> None:
    import bw2data as bd

    for mt in _ADDED:
        if mt in bd.methods:
            bd.Method(mt).deregister()
    for mt, data in _BACKUP.items():
        if mt in bd.methods:
            bd.Method(mt).write(data)


def _download(year: int, into: Path, version: str = "rex1") -> Path:
    import hashlib
    import urllib.request

    say("phase", "rex3-download" if version == "rex3" else "rex-download")
    rex3 = version == "rex3"
    target = into / (f"REX3_{year}.zip" if rex3 else f"Year_{year}_RMRIO.zip")
    # the zip and its unpacked files (REX3: T_REX3.mat alone 7.6 GB unpacked)
    need = (SIZE3.get(year, 4.4e9) * 2.9) if rex3 else SIZE.get(year, 5e9) * 2.2
    free = shutil.disk_usage(into).free
    if free < need:
        raise ValueError(f"not enough disk space for {'REX3' if rex3 else 'REX'} {year}: about {need / 1e9:.0f} GB "
                         f"needed, {free / 1e9:.1f} GB free in {into}")
    md5 = hashlib.md5()
    req = urllib.request.Request((URL3 if rex3 else URL).format(year=year), headers={"User-Agent": "LCA Wrench"})
    with urllib.request.urlopen(req, timeout=60) as r, open(target, "wb") as f:
        while chunk := r.read(1 << 22):
            md5.update(chunk)
            f.write(chunk)
    sums = MD5_3 if rex3 else MD5
    if year in sums and md5.hexdigest() != sums[year]:
        raise ValueError(f"the download of {'REX3' if rex3 else 'REX'} {year} is damaged (checksum differs); "
                         "please try again")
    return target


def main() -> int:
    cfg = json.loads(sys.stdin.read())
    parent = os.getppid()

    def watch():
        while True:
            time.sleep(5)
            if os.getppid() != parent:
                os._exit(1)

    threading.Thread(target=watch, daemon=True).start()
    import bw2data as bd

    bd.projects.set_current(cfg["project"], update=False)
    before = set(bd.databases)
    tmp = Path(tempfile.mkdtemp(prefix="lca-wrench-rex-"))
    version = cfg.get("version") or "rex1"
    try:
        ext = None
        if cfg.get("extension"):  # first, small and quick: a project without BAFU 2026 fails before the download
            lab = labels("rex3")
            base = extension_files(tmp / "extension", Path(cfg["extension_path"]).expanduser()
                                   if cfg.get("extension_path") else None)
            ext = read_extension(base, len(lab["countries"]) * len(lab["sectors"]),
                                 str(base) if cfg.get("extension_path") else None)
            ext_flow_ids(ext["flows"])
        if cfg.get("path"):
            src = Path(cfg["path"]).expanduser()
        else:
            src = _download(int(cfg["year"]), tmp, version)
        say("phase", "rex-unpack")
        (tmp / "files").mkdir()
        folder = _files(src, tmp / "files")
        if not cfg.get("path"):
            src.unlink(missing_ok=True)  # unpacked: the zip is not needed any more (4.4 to 4.9 GB)
        url = (URL3 if version == "rex3" else URL).format(year=cfg.get("year"))
        info = write(folder, cfg["name"], cfg.get("year"), str(cfg.get("path") or url), cfg.get("biosphere"), ext)
        say("done", json.dumps(info))
        return 0
    except BaseException as e:  # noqa: BLE001 - reported to the app, then cleaned up
        traceback.print_exc(file=sys.stdout)
        try:
            bd.methods.load()
            _undo_methods()
            bd.databases.load()  # the app may have added databases meanwhile: keep them
            for name in {cfg["name"], cfg["name"] + " biosphere"} - before:
                if name in bd.databases:
                    del bd.databases[name]
        except Exception:
            traceback.print_exc(file=sys.stdout)
        say("error", f"{type(e).__name__}: {e}".replace("\n", " ")[:2000])
        return 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
