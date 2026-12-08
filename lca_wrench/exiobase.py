"""EXIOBASE 3 (multi-regional input-output table) as a background database, with bw2io's importer.

EXIOBASE describes the world economy as about 200 products (or 163 industries) in 49 regions: 9'800 sectors in
million euro, each with its emissions and resource use. In LCA Wrench it is a background database like ecoinvent:
calculated alone (single), or next to process data (combined), e.g. a model that buys services in euro from
EXIOBASE and materials in kg from ecoinvent (hybrid LCA). The table is dense (about a third of all entries are not
zero), so the engine solves it with a dense LU (engine.BlockSolver), about 0.8 GB of memory.

Source: the zip from Zenodo (IOT_<year>_pxp.zip or _ixi.zip, 0.6 to 1 GB), a downloaded file, or the unpacked
folder. bw2io links the emissions to the chosen flow list by ecoinvent's name and compartment. A list with other
names (the EF 3.1 reference flows of BAFU 2026, ef-3.1-biosphere: "Carbon Dioxide (fossil)") is reached through the
flow mapping ecoinvent ↔ EF 3.1 (flowmap.py, `_link`). Flows without a counterpart there go into a biosphere database
of their own (`<name> biosphere`), in EXIOBASE's units. An emission that is not in bw2io's table at all is left out
and counted instead of breaking the import. As bw2io, two EXIOBASE flows (PFC and HFC, given in CO2-eq) count 1 in
every method in kg CO2-eq (any spelling, `climate_methods`), except the parts biogenic and land use; this happens
last, and is undone if the import fails.

Runs as a separate process (python -m lca_wrench.exiobase, task as JSON on stdin), so the app stays usable.
"""

from __future__ import annotations

import itertools
import json
import os
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

VERSIONS = {  # bw2io's Zenodo records
    "3.8.2": "https://zenodo.org/record/5589597/files/IOT_{year}_{system}.zip?download=1",
    "3.8.1": "https://zenodo.org/record/4588235/files/IOT_{year}_{system}.zip?download=1",
    "3.8": "https://zenodo.org/record/4277368/files/IOT_{year}_{system}.zip?download=1",
}
YEARS = list(range(1995, 2023))


def say(kind: str, text: str) -> None:
    print(f"@{kind} {text}", flush=True)


def default_name(version: str | None, year: int | None, system: str) -> str:
    return f"EXIOBASE {version or '3'} {year or ''} {'products' if system == 'pxp' else 'industries'}".replace("  ", " ")


def write(path, name: str, biosphere: str) -> dict:
    """Import the table at `path` (zip or folder) as database `name`, emissions linked to `biosphere`."""
    import bw2data as bd
    from bw2data.backends.iotable import IOTableBackend
    from bw2io.importers.exiobase3_monetary import Exiobase3MonetaryImporter
    from bw2io.strategies.exiobase import add_biosphere_ids, add_product_ids

    say("phase", "read")
    ex = Exiobase3MonetaryImporter(path, name)
    ex.apply_strategies()
    # re-read the metadata before writing: the app may have added databases while this process read the table
    bd.databases.load()
    new_bio = _new_biosphere(ex, name)
    add_biosphere_ids(ex.biosphere_correspondence, [new_bio, biosphere])
    linked = _link(ex.biosphere_correspondence, new_bio, biosphere)
    ex.write_activities_as_database()
    add_product_ids(ex.products, name)
    products = {(o["name"], o["location"]): o["id"] for o in ex.products}
    flows = {o["exiobase name"]: o["id"] for o in ex.biosphere_correspondence if "id" in o}
    scales = {o["exiobase name"]: float(o["scale factor"]) for o in ex.biosphere_correspondence if "id" in o}
    left_out: dict[str, int] = {}

    renamed = {"PFC - air": "PFC (CO2-eq)", "HFC - air": "HFC (CO2-eq)"}  # as bw2io renames them in its table

    def biosphere_rows():
        for flow, col, amount in ex.biosphere_iterator:
            flow = renamed.get(flow, flow)
            if flow not in flows:
                left_out[flow] = left_out.get(flow, 0) + 1
                continue
            yield {"row": flows[flow], "col": products[col], "amount": amount * scales[flow], "flip": False,
                   "uncertainty_type": 0}

    technosphere = itertools.chain(
        ({"row": products[x], "col": products[y], "amount": z, "flip": True, "uncertainty_type": 0}
         for x, y, z in ex.techosphere_iterator),
        ({"row": i, "col": i, "amount": 1, "flip": False, "uncertainty_type": 0} for i in products.values()))
    say("phase", "write")
    IOTableBackend(name).write_exchanges(technosphere, biosphere_rows(), [new_bio, biosphere])
    bd.databases.load()
    meta = dict(bd.databases[name])
    meta["lca_wrench"] = {"kind": "mrio", "source": str(path)}
    bd.databases[name] = meta
    bd.databases.flush()
    say("phase", "methods")
    bd.methods.load()
    patched = _patch_methods(new_bio)
    return {"database": name, "biosphere": new_bio, "sectors": len(products), "flows": len(flows), **linked,
            "left_out": sorted(left_out), "patched_methods": patched}


def _new_biosphere(ex, name: str) -> str:
    """bw2io's database for the EXIOBASE flows ecoinvent does not have, with the node type set (emission), so that
    Brightway (and LCA Wrench) see it as a biosphere database."""
    import bw2data as bd

    bio = name + " biosphere"
    data = {(bio, o["exiobase name"]): {"name": o["exiobase name"], "unit": o["exiobase unit"],
                                        "categories": (o["ecoinvent category"],), "comment": o["comment"],
                                        "type": "emission", "exchanges": []}
            for o in ex.biosphere_correspondence if o["new flow"]}  # as bw2io: every flow of its table
    db = bd.Database(bio)
    if bio not in bd.databases:
        db.register(format="EXIOBASE 3 New Biosphere", filepath=str(ex.dirpath))
    db.write(data)
    return bio


def _link(correspondence, new_bio: str, biosphere: str) -> dict:
    """Completes bw2io's linking (add_biosphere_ids: ecoinvent's name and compartment in the chosen list, else the
    EXIOBASE name in its own list, without sub-compartment only).

    In a list with other names than ecoinvent's (ef-3.1-biosphere) bw2io finds nothing: the emissions end on EXIOBASE's
    own flows, which no method knows, or, with a sub-compartment, nowhere. Every flow bw2io has given an ecoinvent name
    but did not find in the chosen list goes through the flow mapping ecoinvent ↔ EF 3.1 instead: ecoinvent's name,
    compartment and unit lead to an EF 3.1 flow, found in the chosen list by its UUID (same unit, so bw2io's scale
    factor stays). What is still without a counterpart goes on its own flow, in EXIOBASE's unit (scale 1: bw2io
    scales those to ecoinvent's unit, e.g. land in km² by 10⁶, while the flow keeps km²).
    Returns {"linked": flows in the chosen list, "mapped": of them through the mapping, "own": on own flows}."""
    from bw2data.backends import ActivityDataset as AD
    from bw2io.strategies.exiobase import get_categories

    from .flowmap import UNITS, _by_source

    own = dict(AD.select(AD.code, AD.id).where(AD.database == new_bio).tuples())
    own_ids = set(own.values())
    by, _contexts = _by_source()
    uuid = {}
    for o in correspondence:
        name = (o.get("ecoinvent name") or "").strip().lower()
        if not name or o.get("id") not in (None, *own_ids):
            continue
        cats = tuple(str(c).strip().lower() for c in get_categories(o))
        contexts = [cats] if len(cats) > 1 else [(cats[0], "unspecified"), cats]
        unit = "m2*year" if name.startswith("occupation, ") else UNITS.get(o["ecoinvent unit"].lower(),
                                                                             o["ecoinvent unit"])
        hit = next((by[(name, c, unit)] for c in contexts if (name, c, unit) in by), None)
        if hit:
            uuid[o["exiobase name"]] = hit["uuid"]
    found = dict(AD.select(AD.code, AD.id).where((AD.database == biosphere) & (AD.code << sorted(set(uuid.values()))))
                 .tuples()) if uuid else {}
    mapped = 0
    for o in correspondence:
        if found.get(uuid.get(o["exiobase name"])):
            o["id"] = found[uuid[o["exiobase name"]]]
            mapped += 1
        elif o.get("id") is None and o["exiobase name"] in own:
            o["id"] = own[o["exiobase name"]]
        if o.get("id") in own_ids:
            o["scale factor"] = 1
    ids = {o["id"] for o in correspondence if o.get("id") is not None} - own_ids
    in_list = set(AD.select(AD.id).where((AD.database == biosphere) & (AD.id << sorted(ids))).tuples()) if ids else set()
    return {"linked": sum((o.get("id"),) in in_list for o in correspondence), "mapped": mapped,
            "own": sum(o.get("id") in own_ids for o in correspondence)}


def counterpart(biosphere: str, name: str, categories: tuple, unit: str) -> int | None:
    """The flow of list `biosphere` for one of ecoinvent's flows: the same name and compartment, else (EF 3.1's list)
    the flow the mapping ecoinvent ↔ EF 3.1 leads to, by UUID. None if the list has neither."""
    from bw2data.backends import ActivityDataset as AD

    from .flowmap import _by_source

    for i, data in AD.select(AD.id, AD.data).where((AD.database == biosphere) & (AD.name == name)).tuples():
        if tuple((data or {}).get("categories") or ()) == tuple(categories):
            return int(i)
    by, _contexts = _by_source()
    cats = tuple(c.lower() for c in categories)
    for c in ([cats] if len(cats) > 1 else [(cats[0], "unspecified"), cats]):
        hit = by.get((name.lower(), c, unit))
        if hit:
            i = AD.select(AD.id).where((AD.database == biosphere) & (AD.code == hit["uuid"])).scalar()
            if i is not None:
                return int(i)
    return None


def climate_methods(skip=("biogenic", "land use", "land-use", "luluc")) -> list[tuple]:
    """The methods in kg CO2-eq, in any spelling ("kg CO2-Eq" in ecoinvent's methods, "kg CO2 eq" in sentier's EF
    3.1), except those for a part of the climate impact that a flow of total greenhouse gases does not belong to
    (`skip` in the method's name)."""
    import re

    import bw2data as bd

    return [mt for mt, meta in bd.methods.items()
            if re.sub(r"[\s\-_.]+", "", str(meta.get("unit") or "").lower()) == "kgco2eq"
            and not any(w in " ".join(map(str, mt)).lower() for w in skip)]


_BACKUP: dict = {}


def _patch_methods(new_bio: str) -> int:
    """bw2io's step: the PFC and HFC flows of EXIOBASE (in kg CO2-eq) count 1 in every method in kg CO2-eq
    (climate_methods: not in its biogenic and land use parts, which bw2io patches too)."""
    import bw2data as bd

    have = {a["code"] for a in bd.Database(new_bio)}
    add = [((new_bio, f), 1) for f in ("PFC (CO2-eq)", "HFC (CO2-eq)") if f in have]
    n = 0
    for mt in climate_methods() if add else []:
        data = add_factors(mt, add)
        if data is not None:
            _BACKUP[mt] = data
            n += 1
    return n


def _flows_exist(rows) -> bool:
    """Whether every flow a method's rows name exists (by id or by (database, code)), in a few queries."""
    from numbers import Integral

    from bw2data.backends import ActivityDataset as AD

    ids, codes = set(), {}
    for r in rows:
        f = r[0]
        if isinstance(f, Integral):
            ids.add(int(f))
        elif isinstance(f, (tuple, list)) and len(f) == 2:
            codes.setdefault(f[0], set()).add(f[1])
        else:
            return False
    ids_l = sorted(ids)
    for a in range(0, len(ids_l), 900):
        part = ids_l[a:a + 900]
        if AD.select(AD.id).where(AD.id << part).count() != len(part):
            return False
    for db, cs in codes.items():
        cs_l = sorted(cs)
        for a in range(0, len(cs_l), 900):
            part = cs_l[a:a + 900]
            if AD.select(AD.id).where((AD.database == db) & (AD.code << part)).count() != len(part):
                return False
    return True


def add_factors(method: tuple, add: list) -> list | None:
    """Adds rows to a method; returns its earlier rows, or None, leaving the method as it was, when Brightway cannot
    write it because it names a flow that is gone (a database deleted after the method was made). Checked before
    writing: a failed write leaves the method's processed file empty (bw2data replaces it before it fails), and every
    calculation with the method would fail. Should the write still fail, the earlier rows and processed file go back."""
    import shutil

    import bw2data as bd
    from bw2data.errors import UnknownObject

    m = bd.Method(method)
    data = list(m.load())
    if not _flows_exist(data + add):
        return None
    processed = Path(m.filepath_processed())
    backup = processed.with_name(processed.name + ".bak")
    if processed.is_file():
        shutil.copy2(processed, backup)
    try:
        m.write(data + add)
    except UnknownObject:
        m.write(data, process=False)
        if backup.is_file():
            shutil.copy2(backup, processed)
        return None
    finally:
        backup.unlink(missing_ok=True)
    return data


def _undo_methods() -> None:
    import bw2data as bd

    for mt, data in _BACKUP.items():
        if mt in bd.methods:
            bd.Method(mt).write(data)


def _download(version: str, year: int, system: str, into: Path) -> Path:
    from bw2io.download_utils import download_with_progressbar

    say("phase", "download")
    url = VERSIONS[version].format(year=year, system=system)
    return Path(download_with_progressbar(url, dirpath=into))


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
    tmp = Path(tempfile.mkdtemp(prefix="lca-wrench-exiobase-"))
    try:
        path = Path(cfg["path"]).expanduser() if cfg.get("path") else _download(cfg["version"], int(cfg["year"]),
                                                                                  cfg["system"], tmp)
        info = write(path, cfg["name"], cfg["biosphere"])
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
        import shutil

        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
