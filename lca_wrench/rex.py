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
  output), as the power series s + sA + sA² + … with the table in single precision (2015: 2.8 GB of memory during
  the import, under 2 minutes from the unpacked folder).
- Each sector with output becomes a process: 1 million euro of its output, its own indicators, its main inputs from
  other sectors (each at least 1 % of one of its footprints, at most 50), and the rest of its supply chain as one
  flow per indicator ("…, rest of the supply chain": the footprint minus its own indicators minus the main inputs'
  footprints). With that remainder each sector's result is REX's footprint (to the 7 digits in which Brightway stores
  its matrices), while the supply chain can still be followed along the main inputs (contribution analysis, Sankey).

The indicators are flows of a biosphere database of its own (`<name> biosphere`), with one method per indicator
(family "REX"). The climate flows also count 1 in every method in kg CO2-eq (as EXIOBASE's PFC and HFC flows,
exiobase.py), so a model that combines process data and REX gets its whole climate result in any climate method.

Sectors whose inputs are worth more than their output (REX 2015: about 4'500 small sectors, sums of the input
coefficients up to several hundred) get a note: their footprint per euro is inflated.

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
TOL = 1e-10  # the power series stops when a term adds less than this (relative, every indicator)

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


def say(kind: str, text: str) -> None:
    print(f"@{kind} {text}", flush=True)


@lru_cache(maxsize=1)
def labels() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


def available() -> bool:
    try:
        import h5py  # noqa: F401
    except ImportError:
        return False
    return True


def default_name(year: int | None) -> str:
    return f"REX {year}" if year else "REX"


# ---------- reading the MATLAB files ----------

def _files(path: Path, into: Path) -> Path:
    """The folder with A_RMRIO.mat and the others: the given folder (or its Year_… subfolder), or the zip unpacked
    into `into` (the HDF5 files need random access)."""
    if path.is_dir():
        for d in [path, *sorted(p for p in path.iterdir() if p.is_dir())]:
            if (d / "A_RMRIO.mat").is_file():
                return d
        raise ValueError(f"A_RMRIO.mat not found in {path}")
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if n.endswith("_RMRIO.mat") and not n.startswith("__MACOSX")]
        need = sum(z.getinfo(n).file_size for n in names)
        free = shutil.disk_usage(into).free
        if free < need * 1.05:
            raise ValueError(f"not enough disk space to unpack {path.name}: {need / 1e9:.1f} GB needed, "
                             f"{free / 1e9:.1f} GB free in {into}")
        for n in names:
            target = into / Path(n).name
            with z.open(n) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 22)
    if not (into / "A_RMRIO.mat").is_file():
        raise ValueError(f"A_RMRIO.mat not found in {path.name}")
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

def footprints(A: np.ndarray, s: np.ndarray, tol: float = TOL, limit: int = 2000) -> tuple[np.ndarray, int]:
    """m = s (I - A)^-1 as the power series s + sA + sA² + …, summed in double precision. (m, terms)"""
    m = s.astype(np.float64).copy()
    t = s.astype(np.float32)
    for k in range(1, limit + 1):
        t = t @ A
        m += t
        rel = np.abs(t).sum(axis=1) / np.maximum(np.abs(m).sum(axis=1), 1e-300)
        if rel.max() < tol:
            return m, k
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


# ---------- the database ----------

def build(folder: Path) -> dict:
    """Everything the database needs, computed from the files: sectors, footprints, main inputs, remainders."""
    say("phase", "rex-read")
    used, A, x, E = read(folder)
    xs = x[used]
    active = xs > 0
    s = np.zeros((len(INDICATORS), len(used)))
    s[:, active] = E[:, used][:, active] / xs[active]
    say("phase", "rex-footprints")
    m, terms = footprints(A, s)
    inflated = A.sum(axis=0, dtype=np.float64) > 1.0  # inputs worth more than the output
    say("phase", "rex-inputs")
    cols, rows, coef = [], [], []
    rest = m - s
    for j, idx, a in main_inputs(A, m, active):
        cols.append(np.full(len(idx), j))
        rows.append(idx)
        coef.append(a)
        rest[:, j] -= m[:, idx] @ a
    del A
    cols, rows, coef = (np.concatenate(v) if v else np.zeros(0) for v in (cols, rows, coef))
    pos = [k for k, (key, *_r) in enumerate(INDICATORS) if key != "value_added"]  # value added may be negative
    rest[(rest < 0) & (rest > -1e-9 * np.abs(m))] = 0.0  # rounding of the single-precision table
    y = final_demand(folder)
    check = None
    if y is not None:
        total = E[:, used] @ np.ones(len(used))
        check = {key: float((m[k] @ y[used]) / total[k]) if total[k] else None
                 for k, (key, *_r) in enumerate(INDICATORS)}
    share_rest = np.median(np.where(m[:, active] > 0, rest[:, active] / np.where(m[:, active] > 0, m[:, active], 1), 0),
                           axis=1)
    return {"used": used, "x": xs, "active": active, "s": s, "m": m, "rest": rest, "inflated": inflated,
            "rows": rows.astype(np.int64), "cols": cols.astype(np.int64), "coef": coef, "terms": terms,
            "check": check, "rest_median": {INDICATORS[k][0]: float(share_rest[k]) for k in range(len(INDICATORS))},
            "negative_rest": int((rest[pos][:, active] < 0).sum())}


def _biosphere(name: str, source: str) -> str:
    import bw2data as bd

    bio = name + " biosphere"
    data = {}
    for key, flow, unit, _f, kind, _m in INDICATORS:
        for code, label, note in ((key, flow, "the sector's own"),
                                  (key + "-rest", flow + REST, "the sector's supply chain beyond its main inputs")):
            data[(bio, code)] = {"name": label, "unit": unit, "categories": ("REX",), "type": kind,
                                 "comment": f"REX indicator ({note}), per million euro of the sector's output.",
                                 "exchanges": []}
    db = bd.Database(bio)
    if bio not in bd.databases:
        db.register(format="REX indicators", filepath=source)
    db.write(data)
    return bio


def write(folder: Path, name: str, year: int | None, source: str) -> dict:
    """Import the REX files in `folder` as database `name` (and `<name> biosphere`), with the REX methods."""
    import bw2data as bd
    from bw2data.backends.iotable import IOTableBackend

    b = build(folder)
    say("phase", "rex-write")
    lab = labels()
    sectors, countries = lab["sectors"], lab["countries"]
    bd.databases.load()  # the app may have added databases meanwhile
    bio = _biosphere(name, source)
    nodes, keys = {}, {}
    for i in np.nonzero(b["active"])[0]:
        num = int(b["used"][i])
        country, iso = countries[num // len(sectors)]
        sector = sectors[num % len(sectors)]
        code = f"{sector}|{iso}"
        keys[int(i)] = (name, code)
        nodes[(name, code)] = {
            "name": sector, "reference product": sector, "location": iso, "unit": UNIT,
            "production volume": float(b["x"][i]), "REX country": country, "exchanges": [],
            "comment": (f"REX {year or ''}: {country}, {sector}. Main inputs: those that make at least "
                        f"{SHARE:.0%} of one of the sector's footprints (at most {MOST}); the rest of the supply chain "
                        "is in the flows '…" + REST + "'.").replace("  ", " "),
        }
        if b["inflated"][i]:
            nodes[(name, code)]["comment"] = ("Inputs worth more than the output in REX: the footprint per euro is "
                                              "inflated. " + nodes[(name, code)]["comment"])
    db = IOTableBackend(name)
    if name not in bd.databases:
        db.register(format="REX", filepath=source)
    db.write(nodes)
    ids = {i: bd.get_node(database=k[0], code=k[1]).id for i, k in keys.items()}
    flows = {a["code"]: a.id for a in bd.Database(bio)}
    scale = np.array([f for _k, _n, _u, f, _t, _m in INDICATORS])

    def technosphere():
        for i, nid in ids.items():
            yield {"row": nid, "col": nid, "amount": 1.0, "flip": False, "uncertainty_type": 0}
        for r, c, a in zip(b["rows"], b["cols"], b["coef"]):
            if a and int(r) in ids:
                yield {"row": ids[int(r)], "col": ids[int(c)], "amount": float(a), "flip": True, "uncertainty_type": 0}

    def biosphere():
        for i, nid in ids.items():
            for k, (key, *_r) in enumerate(INDICATORS):
                for code, v in ((key, b["s"][k, i]), (key + "-rest", b["rest"][k, i])):
                    if v:
                        yield {"row": flows[code], "col": nid, "amount": float(v * scale[k]), "flip": False,
                               "uncertainty_type": 0}

    db.write_exchanges(technosphere(), biosphere(), [bio])
    bd.databases.load()
    meta = dict(bd.databases[name])
    meta["lca_wrench"] = {"kind": "mrio", "source": source, "rex": {"year": year, "share": SHARE, "most": MOST}}
    bd.databases[name] = meta
    bd.databases.flush()
    say("phase", "rex-methods")
    bd.methods.load()
    methods = _write_methods(bio, year)
    patched = _patch_methods(bio)
    return {"database": name, "biosphere": bio, "sectors": len(ids), "countries": len({k[1].rsplit("|", 1)[1]
                                                                                       for k in keys.values()}),
            "inputs": int(len(b["rows"])), "terms": b["terms"], "inflated": int(b["inflated"][b["active"]].sum()),
            "rest_median": b["rest_median"], "check": b["check"], "methods": methods, "patched_methods": patched}


_ADDED: list = []  # methods this import registered
_BACKUP: dict = {}  # methods it changed, with their factors before


def _write_methods(bio: str, year: int | None) -> int:
    """One method per indicator (family REX): its two flows (own, rest of the supply chain) count 1. A method that
    exists already (another year of REX) gets the new flows as well."""
    import bw2data as bd

    n = 0
    for key, _flow, unit, _f, _t, mt in INDICATORS:
        add = [((bio, key), 1.0), ((bio, key + "-rest"), 1.0)]
        m = bd.Method(mt)
        if mt in bd.methods:
            data = m.load()
            _BACKUP[mt] = list(data)
            m.write(list(data) + add)
        else:
            m.register(unit=unit, description=("REX, the resolved EXIOBASE (Cabernard & Pfister 2021, "
                                               "doi:10.1016/j.scitotenv.2020.142587): the indicator as REX gives it, "
                                               "per million euro of output of each sector."))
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


def _download(year: int, into: Path) -> Path:
    import hashlib
    import urllib.request

    say("phase", "rex-download")
    target = into / f"Year_{year}_RMRIO.zip"
    need = SIZE.get(year, 5e9) * 2.2  # the zip and its unpacked files
    free = shutil.disk_usage(into).free
    if free < need:
        raise ValueError(f"not enough disk space for REX {year}: about {need / 1e9:.0f} GB needed, "
                         f"{free / 1e9:.1f} GB free in {into}")
    md5 = hashlib.md5()
    req = urllib.request.Request(URL.format(year=year), headers={"User-Agent": "LCA Wrench"})
    with urllib.request.urlopen(req, timeout=60) as r, open(target, "wb") as f:
        while chunk := r.read(1 << 22):
            md5.update(chunk)
            f.write(chunk)
    if year in MD5 and md5.hexdigest() != MD5[year]:
        raise ValueError(f"the download of REX {year} is damaged (checksum differs); please try again")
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
    try:
        if cfg.get("path"):
            src = Path(cfg["path"]).expanduser()
        else:
            src = _download(int(cfg["year"]), tmp)
        say("phase", "rex-unpack")
        (tmp / "files").mkdir()
        folder = _files(src, tmp / "files")
        if not cfg.get("path"):
            src.unlink(missing_ok=True)  # unpacked: the zip is not needed any more (4.9 GB)
        info = write(folder, cfg["name"], cfg.get("year"), str(cfg.get("path") or URL.format(year=cfg["year"])))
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
