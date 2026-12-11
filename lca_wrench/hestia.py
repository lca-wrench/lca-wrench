"""HESTIA's aggregated crop data as background data next to BAFU 2026.

HESTIA (https://www.hestia.earth, University of Oxford) publishes aggregated agri-food life cycle data under CC BY 4.0
in the public bucket s3://hestia-aggregated-data (https://registry.opendata.aws/hestia-aggregated-data). A prepared
file makes one release a Brightway database: a dataset per crop or processed crop and country, its on-farm emissions
as EF 3.1 elementary flows (`ef-3.1-biosphere`), its inputs (fertilisers, fuels, electricity, machinery, pesticides …)
from BAFU 2026 (`bafu-2026`), multi-output cycles split by economic allocation. The file is JSON (gzipped or not) in
Brightway's write format, {"<database>|<code>": dataset}; its links to BAFU 2026 carry name, product, unit and location
besides the key. It is prepared outside LCA Wrench (docs/data.md).

"Add database → HESTIA" (imports.py) writes it into the open project, which needs BAFU 2026 as LCA Wrench imports it
(sentier-brightway: the same database names and codes). Before anything is written:

- the file: one database `hestia…`, each dataset with a name and exchanges, each exchange an input (database, code),
  a type and a finite amount;
- the project: no database of that name yet, and every database the file links into is there;
- every link: a dataset of the project (or of the file) with that key; for a technosphere input a process with the
  name, product, unit and location the file gives, for a biosphere input an elementary flow.

The database is marked in its metadata (`lca_wrench`: kind "lci", background): LCA Wrench counts it as background data
although it links into bafu-2026 (engine.database_roles), the automatic choice and the search take it next to BAFU
2026, and Start can remove it again. Its licence and the citation the registry asks for are in its metadata too.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import re
import time
from pathlib import Path

import bw2data as bd
from bw2data.backends.schema import ActivityDataset as AD

from . import engine
from .i18n import _, msg, q

REQUIRED = ("bafu-2026", "ef-3.1-biosphere")  # what the prepared files link into, named as LCA Wrench imports BAFU 2026
NAME = re.compile(r"^hestia[\w.\- ]{0,90}$", re.I)
RELEASE = re.compile(r"(\d{4}-\d{2}-\d{2})")
LICENCE = "CC BY 4.0"
LICENCE_URL = "https://creativecommons.org/licenses/by/4.0/"
# the registry's "How to Cite", word for word; DATE is the day the release was taken from the bucket
CITATION = ("HESTIA Aggregated Agri-food Life Cycle Assessment (LCA) Data was accessed on DATE from "
            "https://registry.opendata.aws/hestia-aggregated-data.")
# prepared files whose access date is known, by their sha256: their citation gets it in place of DATE
ACCESSED = {
    "996cfcf100610f0cbfdf81500dfd67cc73310282c401762bb8ca5d67fbf8d7b3": "2026-12-11",  # hestia-2026-04-30.json.gz
}
CHANGES = ("Prepared for BAFU 2026 from HESTIA's aggregated cycles: on-farm emissions as EF 3.1 elementary flows, "
           "inputs linked to bafu-2026, multi-output cycles split by economic allocation (PEF).")
MAX_BYTES = 2 * 1024**3  # unpacked; the release of 2026-04-30 is 24 MB
TYPES = ("production", "technosphere", "biosphere", "substitution")
EXAMPLES = 4  # links named in the refusal


def ready() -> bool:
    """Does the open project have what HESTIA links into (BAFU 2026 with its EF 3.1 flows)?"""
    return all(d in bd.databases for d in REQUIRED)


def require_base() -> None:
    """Refuse a project without BAFU 2026, saying what is missing and where HESTIA can go instead."""
    missing = [d for d in REQUIRED if d not in bd.databases]
    if missing:
        raise ValueError(_("HESTIA baut auf BAFU 2026 auf: die Datensätze nehmen ihre Inputs aus bafu-2026, und ihre "
                           "Emissionen sind Flüsse von ef-3.1-biosphere. Diesem Projekt fehlt {missing}. Füge HESTIA "
                           "einem Projekt mit BAFU 2026 hinzu (Neues Projekt → BAFU 2026 mit EF 3.1).",
                           missing=", ".join(missing)))


def release(name: str) -> str | None:
    m = RELEASE.search(name or "")
    return m[1] if m else None


def looks_like_file(path: str | Path) -> bool:
    """gzip or JSON, by the first bytes (a chosen file before it is read in full)."""
    with open(path, "rb") as f:
        head = f.read(64)
    return head[:2] == b"\x1f\x8b" or head.lstrip(b"\xef\xbb\xbf \t\r\n")[:1] == b"{"


def citation(file: dict | None = None) -> str:
    """The registry's citation, with the access date of a prepared file it knows (ACCESSED); else with DATE as the
    registry writes it, for the user to fill in."""
    day = ACCESSED.get((file or {}).get("sha256"))
    return CITATION.replace("DATE", day) if day else CITATION


def metadata(name: str, file: dict | None = None) -> dict:
    """The database's metadata: what it is, its licence and citation, and LCA Wrench's mark (background data it added,
    which it may remove again)."""
    rel = release(name)
    return {
        "format": "HESTIA aggregated data, prepared for BAFU 2026",
        "source": "HESTIA, https://www.hestia.earth" + (f", aggregated data release {rel}" if rel else "")
                  + ", s3://hestia-aggregated-data",
        "license": LICENCE,
        "license_url": LICENCE_URL,
        "citation": citation(file),
        "changes": CHANGES,
        "lca_wrench": {"kind": "lci", "background": True, "source": "hestia", **({"release": rel} if rel else {}),
                       **({"file": file} if file else {})},
    }


def read(path: str | Path) -> tuple[str, dict, dict]:
    """A prepared file: (database name, {(database, code): dataset} ready for Database.write, {"name", "sha256"} of the
    file). Refused, with what is wrong, if it is not one."""
    p = Path(path).expanduser()
    try:
        digest = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                digest.update(chunk)
        with open(p, "rb") as f:
            packed = f.read(2) == b"\x1f\x8b"
        with (gzip.open(p, "rb") if packed else open(p, "rb")) as f:
            raw = f.read(MAX_BYTES + 1)
    except (OSError, EOFError) as e:  # gzip.BadGzipFile is an OSError
        raise ValueError(_("Die Datei «{name}» lässt sich nicht lesen: {error}", name=p.name, error=e)) from e
    if len(raw) > MAX_BYTES:
        raise ValueError(_("Die Datei «{name}» ist zu gross (entpackt mehr als {n} GB).", name=p.name,
                           n=MAX_BYTES // 1024**3))
    try:
        data = json.loads(raw)
    except ValueError as e:  # JSONDecodeError, UnicodeDecodeError
        raise ValueError(_("Die Datei «{name}» lässt sich nicht lesen: {error}", name=p.name, error=e)) from e
    del raw
    name, data = _form(data, p.name)
    return name, data, {"name": p.name, "sha256": digest.hexdigest()}


def _form(data, fname: str) -> tuple[str, dict]:
    """The datasets in the form Database.write takes; anything else is refused, naming the first part that is not."""
    def bad(detail: str) -> ValueError:
        return ValueError(_("«{name}» ist keine vorbereitete HESTIA-Datei ({detail}). Erwartet sind die Datensätze "
                            "einer Datenbank «hestia…» im Schreibformat von Brightway, unter «Datenbank|Code».",
                            name=fname, detail=detail))

    if not isinstance(data, dict) or not data:
        raise bad("no datasets")
    name, out = None, {}
    for key, ds in data.items():
        db, sep, code = key.partition("|")
        if not sep or not db or not code:
            raise bad(f"key {key[:80]!r}")
        if name is None:
            name = db
        elif db != name:
            raise bad(f"two databases, {name[:40]!r} and {db[:40]!r}")
        if not isinstance(ds, dict) or not isinstance(ds.get("name"), str) or not isinstance(ds.get("exchanges"), list) \
                or ds.get("database", db) != db or ds.get("code", code) != code:
            raise bad(f"dataset {key[:80]!r}")
        ds = {k: v for k, v in ds.items() if k != "id"}
        ds["database"], ds["code"] = db, code
        if ds.get("categories"):
            ds["categories"] = tuple(ds["categories"])
        else:
            ds.pop("categories", None)
        exchanges = []
        for i, e in enumerate(ds["exchanges"]):
            if not isinstance(e, dict):
                raise bad(f"dataset {key[:80]!r}, exchange {i + 1}")
            inp, amount = e.get("input"), e.get("amount")
            if not (isinstance(inp, (list, tuple)) and len(inp) == 2 and all(isinstance(x, str) and x for x in inp)) \
                    or e.get("type") not in TYPES or isinstance(amount, bool) or not isinstance(amount, (int, float)) \
                    or not math.isfinite(amount):
                raise bad(f"dataset {key[:80]!r}, exchange {i + 1}")
            exchanges.append({**{k: v for k, v in e.items() if k not in ("output", "id")}, "input": tuple(inp)})
        ds["exchanges"] = exchanges
        out[(db, code)] = ds
    if not NAME.match(name):
        raise bad(f"database {name[:80]!r}")
    return name, out


def check(name: str, data: dict) -> dict:
    """Refuse the datasets if they do not fit the open project (nothing is written here); else how many links go
    where."""
    if name in bd.databases:
        raise ValueError(_("Eine Datenbank «{name}» gibt es schon.", name=name))
    require_base()
    own = {code for _db, code in data}
    links: dict[str, int] = {}
    wanted: dict[str, dict[str, list]] = {}  # database → code → the exchanges that link there
    problems, examples = 0, []
    for ds in data.values():
        for e in ds["exchanges"]:
            idb, icode = e["input"]
            links[idb] = links.get(idb, 0) + 1
            if idb != name:
                wanted.setdefault(idb, {}).setdefault(icode, []).append(e)
            elif icode not in own:
                problems += 1
                if len(examples) < EXAMPLES:
                    examples.append(f"{idb} {q(e.get('name') or icode)}: " + _("fehlt"))
    others = sorted(d for d in wanted if d not in bd.databases)
    if others:
        raise ValueError(_("Die Datei verweist auf Datenbanken, die dieses Projekt nicht hat: {names}.",
                           names=", ".join(others)))
    for idb, by_code in sorted(wanted.items()):
        nodes, codes = {}, sorted(by_code)
        for i in range(0, len(codes), 500):
            for code, nm, product, loc, typ, d in AD.select(AD.code, AD.name, AD.product, AD.location, AD.type, AD.data) \
                    .where((AD.database == idb) & (AD.code << codes[i:i + 500])).tuples():
                nodes[code] = {"name": nm, "product": product, "location": loc, "type": typ, "unit": (d or {}).get("unit")}
        for code, exs in by_code.items():
            for e in exs:
                why = _mismatch(e, nodes.get(code))
                if why:
                    problems += 1
                    if len(examples) < EXAMPLES:
                        where = f" ({e['location']})" if e.get("location") else ""
                        examples.append(f"{idb} {q(e.get('name') or code)}{where}: {why}")
    if problems:
        raise ValueError(_("{n} Verknüpfungen der Datei passen nicht zu diesem Projekt, zum Beispiel {examples}. Die "
                           "Datei wurde für eine andere Fassung von BAFU 2026 vorbereitet, oder die Datenbanken des "
                           "Projekts wurden geändert. Es wurde nichts geschrieben.", n=problems,
                           examples="; ".join(examples)))
    return {"database": name, "datasets": len(data), "links": links}


def _mismatch(e: dict, node: dict | None) -> str | None:
    """Why this exchange does not link to `node` as the file says, or None."""
    if node is None:
        return _("fehlt")
    if e["type"] == "biosphere":
        return None if node["type"] in engine.BIOSPHERE_NODE_TYPES else _("kein Elementarfluss")
    if node["type"] not in engine.PROCESS_TYPES and node["type"] not in engine.FUNCTION_TYPES:
        return _("kein Prozess")
    for field in ("name", "product", "unit", "location"):
        if e.get(field) is not None and e[field] != node[field]:
            return _("im Projekt {field} {value}", field=field, value=q(node[field]))
    return None


def write(name: str, data: dict, file: dict | None = None) -> None:
    """Write the checked datasets as database `name`, marked as background data, with HESTIA's licence and citation."""
    db = bd.Database(name)
    db.register()
    db.write(data)
    meta = dict(bd.databases[name])
    meta.update(metadata(name, file))
    bd.databases[name] = meta
    bd.databases.flush()


def install(path: str | Path, phase=lambda m: None) -> dict:
    """Read, check and write a prepared file into the open project (imports.py runs it as a job). Returns what was
    written; refuses, writing nothing, if the file does not fit the project."""
    start = time.time()
    phase(msg("HESTIA lesen und die Verknüpfungen prüfen …"))
    name, data, file = read(path)
    report = check(name, data)
    phase(msg("HESTIA schreiben: {n} Datensätze …", n=len(data)))
    write(name, data, file)
    links = report["links"]
    return {"database": name, "datasets": len(data), "release": release(name) or "",
            "links_bafu": sum(n for d, n in links.items() if d not in (name, "ef-3.1-biosphere")),
            "links_flows": links.get("ef-3.1-biosphere", 0), "links_own": links.get(name, 0),
            "file": file["name"], "sha256": file["sha256"], "seconds": round(time.time() - start, 1)}
