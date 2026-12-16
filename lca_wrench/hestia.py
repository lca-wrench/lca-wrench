"""HESTIA's aggregated crop data as background data next to BAFU 2026.

HESTIA (https://www.hestia.earth, University of Oxford) publishes aggregated agri-food life cycle data under CC BY 4.0
in the public bucket s3://hestia-aggregated-data (https://registry.opendata.aws/hestia-aggregated-data). A prepared
file makes one release a Brightway database: a dataset per crop or processed crop and country, its on-farm emissions
as EF 3.1 elementary flows (`ef-3.1-biosphere`), its inputs (fertilisers, fuels, electricity, machinery, pesticides …)
from BAFU 2026 (`bafu-2026`), multi-output cycles split by economic allocation. The file is JSON (gzipped or not) in
Brightway's write format, {"<database>|<code>": dataset}; its links to BAFU 2026 carry name, product, unit and location
besides the key. It is prepared outside LCA Wrench (docs/data.md); LCA Wrench publishes the files of the release
2026-04-30 with its site data and downloads the one chosen, checked against its size and checksum (`PUBLISHED`). There
are two, the same HESTIA cycles made by the same script (`CODE`): `hestia-2026-04-30` with PEF rules on the farm, and
`hestia-2026-04-30-original` with the on-farm emissions as HESTIA reports them (`VARIANTS`: what each changed, and a
caution, in the database's metadata).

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

Linked to another background instead (`link`): a link table LCA Wrench ships (`data/hestia/links-<target>.json`, for one
prepared file, known by its sha256) names, by code only, the dataset of the target that stands for each BAFU input
where the HESTIA dataset is (its country, else the smallest region around it, else RoW or GLO), with the factor
between their units, and the target's elementary flow for each EF 3.1 flow. The import writes the file with those
links into a project that has the target (the user's own ecoinvent, say): `<database> [<target>]`, also background
data. Flows without a counterpart are left out and counted. A table can book a flow once more as other flows of the
target, times a factor (`also`): ecoinvent books water use by its water balance and its water use methods count water
to air, so the on-farm water taken also counts 60 % as evaporation and 40 % as return (an assumption the table names,
`also_note`). The tables hold no data of the target, only its codes.
"""

from __future__ import annotations

import copy
import gzip
import hashlib
import json
import math
import re
import time
import zlib
from pathlib import Path

import bw2data as bd
from bw2data.backends.schema import ActivityDataset as AD

from . import engine, models, opendata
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
    "654768f514af39dd1c21d49a4651a6bf0d37a608dbd27f137a623a6e0f2dd6c3": "2026-12-11",  # hestia-2026-04-30-original.json.gz, from the same cycles
}
# the prepared files of the release 2026-04-30 as LCA Wrench publishes them with its site data (a GitHub release, CC BY
# 4.0, each with a README on how it was made): "Add a database → HESTIA" downloads the variant chosen, checked against
# its size and checksum. The same files as ACCESSED's and the link tables' (their sha256).
DOWNLOAD_PAGE = f"{opendata.SITE_DATA}/tag/hestia-2026-04-30"
PUBLISHED = {
    "pef": opendata.File(
        "hestia-2026-04-30.json.gz", f"{opendata.SITE_DATA}/download/hestia-2026-04-30/hestia-2026-04-30.json.gz",
        3180082, "sha256:996cfcf100610f0cbfdf81500dfd67cc73310282c401762bb8ca5d67fbf8d7b3"),
    "original": opendata.File(
        "hestia-2026-04-30-original.json.gz",
        f"{opendata.SITE_DATA}/download/hestia-2026-04-30/hestia-2026-04-30-original.json.gz",
        3195302, "sha256:654768f514af39dd1c21d49a4651a6bf0d37a608dbd27f137a623a6e0f2dd6c3"),
}
DOWNLOAD = PUBLISHED["pef"]  # offered first
# the authors' script that made both files from HESTIA's cycles (pef_pipeline/hestia_db.py, public), at the commit used
CODE = "https://github.com/stephan-pfister/mrio-browser/tree/74a4e6af5bb83f0f9a222409bfac0453decad8d5/pef_pipeline"
# what each variant is, in its database's metadata (format, changes, caution, code)
VARIANTS = {
    "pef": {
        "format": "HESTIA aggregated data, prepared for BAFU 2026 with PEF rules",
        "changes": ("Prepared for BAFU 2026 from HESTIA's aggregated cycles: on-farm emissions as EF 3.1 elementary "
                    "flows, inputs linked to bafu-2026, multi-output cycles split by economic allocation (PEF). PEF rules "
                    "on the farm: pesticides 90 % to agricultural soil, 9 % to air, 1 % to fresh water; no credit for "
                    "carbon gains from land-use change; N to water as nitrate leaching only, not with eroded soil."),
        "caution": ("PEF rules applied by the authors, not an official EF-compliant dataset: its BAFU 2026 background "
                    "is not EF-compliant, so a PEF study on it needs the usual disclaimer. Neither HESTIA nor BAFU has "
                    "reviewed this preparation."),
        "command": "python hestia_db.py --rules pef",
    },
    "original": {
        "format": "HESTIA aggregated data as HESTIA reports it, prepared for BAFU 2026",
        "changes": ("Prepared for BAFU 2026 from HESTIA's aggregated cycles: on-farm emissions as HESTIA reports them, as "
                    "EF 3.1 elementary flows (carbon gains from land-use and management change credited as negative CO2; "
                    "N lost with eroded soil as total N to fresh water; pesticides as HESTIA reports them, its PEFCR 2017 "
                    "split, unidentified active ingredients left out), inputs linked to bafu-2026, multi-output cycles "
                    "split by economic allocation."),
        "caution": ("Not PEF-compliant: carbon gains from land-use and management change are credited (44 of 367 "
                    "cycles), and N lost with eroded soil counts as total N to fresh water (169 cycles, up to thousands "
                    "of kg N per cycle), which can dominate marine eutrophication. For PEF or EF studies use "
                    "hestia-2026-04-30 (PEF rules). Neither HESTIA nor BAFU has reviewed this preparation."),
        "command": "python hestia_db.py --rules hestia",
    },
}
CHANGES = VARIANTS["pef"]["changes"]
ORIGINAL = re.compile(r"-original\b", re.I)  # in the name of the variant as HESTIA reports it (and of its copies)
MAX_BYTES = 2 * 1024**3  # unpacked; the release of 2026-04-30 is 24 MB
TYPES = ("production", "technosphere", "biosphere", "substitution")
EXAMPLES = 4  # links named in the refusal
LINKS = Path(__file__).resolve().parent / "data" / "hestia"  # link tables onto other backgrounds (codes only)
LINK_FORMAT = "lca-wrench hestia links 1"
MARK = "lca_wrench_background"  # the database's mark ("lca_wrench" in its metadata) on each of its datasets: repair.py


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


def offered() -> list[dict]:
    """The published prepared files, for the dialog: each variant's name, size, release and the page it is on."""
    return [{"variant": v, "name": f.name, "size": f.size, "release": release(f.name), "url": DOWNLOAD_PAGE,
             "code": CODE} for v, f in PUBLISHED.items()]


def download(folder: str | Path, variant: str = "pef") -> Path:
    """The published prepared file of `variant` downloaded into `folder`, checked against its size and checksum."""
    return opendata.fetch(PUBLISHED[variant], Path(folder))


def variant_of(name: str, file: dict | None = None) -> str:
    """Which variant a HESTIA database is: by its file's checksum where LCA Wrench published it, else by its name
    ("…-original", also in the names of its linked or moved copies); the PEF one otherwise."""
    sha = (file or {}).get("sha256")
    for v, f in PUBLISHED.items():
        if sha and f.checksum == f"sha256:{sha}":
            return v
    return "original" if ORIGINAL.search(name or "") else "pef"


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


def metadata(name: str, file: dict | None = None, linked: dict | None = None) -> dict:
    """The database's metadata: what it is (its variant's format, changes and caution, and the code that made it), its
    licence and citation, and LCA Wrench's mark (background data it added, which it may remove again); `linked`: the
    link table that put it onto another background."""
    rel = release(name)
    v = VARIANTS[variant_of(name, file)]
    changes = v["changes"]
    if linked:
        changes += (f" Linked to {linked['target']} by LCA Wrench's link table: each input to the dataset there for the "
                    f"HESTIA dataset's country or region, emissions to its elementary flows; {linked['left_out_flows']} "
                    "flows without a counterpart left out." + (f" {linked['note']}" if linked.get("note") else ""))
    return {
        "format": v["format"] + (f", linked to {linked['target']}" if linked else ""),
        "source": "HESTIA, https://www.hestia.earth" + (f", aggregated data release {rel}" if rel else "")
                  + ", s3://hestia-aggregated-data",
        "license": LICENCE,
        "license_url": LICENCE_URL,
        "citation": citation(file),
        "changes": changes,
        "caution": v["caution"],
        "code": f"{CODE} ({v['command']})",
        "lca_wrench": {"kind": "lci", "background": True, "source": "hestia", **({"release": rel} if rel else {}),
                       **({"file": file} if file else {}), **({"linked": linked} if linked else {})},
    }


def moved(meta: dict, source: str, target: str) -> dict:
    """The metadata of a copy of HESTIA moved onto another background (relink.py), from those of the original `source`:
    its licence and citation, what the original was made from (its file and link table, under "moved"), and what the
    move changed."""
    meta = copy.deepcopy(meta)
    tag = meta.setdefault("lca_wrench", {})
    before = {k: tag.pop(k) for k in ("file", "linked", "moved") if k in tag}  # the original's, not the copy's
    tag["moved"] = {"from": source, "to": target, **before}
    meta["description"] = f"{source}, moved to {target} in LCA Wrench"
    meta["format"] = f"{meta.get('format') or 'HESTIA aggregated data'}, moved to {target} in LCA Wrench"
    if meta.get("changes"):
        meta["changes"] += f" Moved to {target} in LCA Wrench: inputs relinked to their counterparts there."
    return meta


def restored(name: str, tag: dict) -> dict:
    """The metadata of a HESTIA database once more, from the mark on its datasets (MARK), as its import or its move
    onto another background wrote them (repair.py, when the project's list of databases is lost)."""
    mv = tag.get("moved")
    if mv:
        original = {**{k: v for k, v in tag.items() if k != "moved"},
                    **{k: v for k, v in mv.items() if k not in ("from", "to")}}
        meta = moved(restored(mv["from"], original), mv["from"], mv["to"])
    else:
        meta = metadata(name, tag.get("file"), tag.get("linked"))
    meta["lca_wrench"] = copy.deepcopy(tag)
    return meta


def link_tables() -> list[dict]:
    """The link tables LCA Wrench ships: a prepared file (its sha256) onto another background, by codes only."""
    out = []
    for p in sorted(LINKS.glob("links-*.json")):
        try:
            t = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(t, dict) and t.get("format") == LINK_FORMAT:
            out.append({**t, "table": p.name})
    return out


def link_targets() -> list[str]:
    """The backgrounds of this project a shipped link table puts HESTIA onto (its database and flow list are here)."""
    return sorted({t["target"]["database"] for t in link_tables()
                   if t["target"]["database"] in bd.databases and t["target"]["biosphere"] in bd.databases})


def require_target(target: str) -> None:
    """Refuse a target no shipped table leads to, or one this project lacks."""
    tables = [t for t in link_tables() if t["target"]["database"] == target]
    if not tables:
        raise ValueError(_("LCA Wrench hat keine Verknüpfung von HESTIA mit «{target}».", target=target))
    missing = [d for d in (target, tables[0]["target"]["biosphere"]) if d not in bd.databases]
    if missing:
        raise ValueError(_("Diesem Projekt fehlt {missing}, worauf die Verknüpfung zeigt.", missing=", ".join(missing)))


def link_to(name: str, data: dict, file: dict, target: str) -> tuple[str, dict, dict]:
    """The prepared file's datasets onto `target`, by its link table: (database name, datasets, what was linked).
    Inputs go to the target's dataset for the HESTIA dataset's place, amounts times the table's factor (and their
    spread with them); EF 3.1 flows to the target's flows, and once more to the flows the table adds (`also`, times
    their factor); flows without a counterpart are left out and counted."""
    tables = [t for t in link_tables() if t["target"]["database"] == target]
    table = next((t for t in tables if t.get("file_sha256") == file["sha256"]), None)
    if table is None:
        raise ValueError(_("Die Verknüpfung mit «{target}» gilt für die vorbereitete Datei, für die sie gemacht wurde (nach "
                           "ihrer Prüfsumme); «{name}» ist eine andere Datei.", target=target, name=file["name"]))
    src, src_bio = table["source"]["database"], table["source"]["biosphere"]
    bio = table["target"]["biosphere"]
    new = f"{name} [{target}]"
    out, left, left_flows, added = {}, 0, set(), 0
    also = table.get("also") or {}
    for (_db, code), ds in data.items():
        place = ds.get("location") or "GLO"
        exchanges = []
        for e in ds["exchanges"]:
            idb, icode = e["input"]
            if idb == name:
                exchanges.append({**e, "input": (new, icode)})
            elif idb == src:
                spec = table["inputs"].get(icode)
                to = spec and (spec["by_location"].get(place) or spec["by_location"].get("GLO"))
                if not to:
                    raise ValueError(_("Die Verknüpfung mit «{target}» kennt den Input {code} für {place} nicht.",
                                       target=target, code=icode, place=place))
                x = {k: v for k, v in e.items() if k not in ("name", "product", "unit", "location")}
                x["input"], x["amount"] = (target, to), e["amount"] * spec["factor"]
                models.rescale_uncertainty(x, e["amount"], x["amount"])
                exchanges.append(x)
            elif idb == src_bio:
                to = table["flows"].get(icode)
                if to is None:
                    left += 1
                    left_flows.add(icode)
                    continue
                exchanges.append({**e, "input": (bio, to)})
                for more in also.get(icode, ()):  # the same exchange once more as another flow, times a factor
                    x = {**e, "input": (bio, more["flow"]), "amount": e["amount"] * more["factor"]}
                    if more.get("comment"):
                        x["comment"] = more["comment"]
                    models.rescale_uncertainty(x, e["amount"], x["amount"])
                    exchanges.append(x)
                    added += 1
            else:
                raise ValueError(_("Die Verknüpfung mit «{target}» kennt die Datenbank «{name}» nicht.", target=target,
                                   name=idb))
        out[(new, code)] = {**ds, "database": new, "exchanges": exchanges}
    return new, out, {"target": target, "table": table["table"], "left_out_flows": len(left_flows),
                      "left_out_exchanges": left, "added_exchanges": added,
                      **({"note": table["also_note"]} if added and table.get("also_note") else {})}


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
    except (OSError, EOFError, zlib.error) as e:  # gzip.BadGzipFile is an OSError; a damaged stream a zlib.error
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
    if not NAME.fullmatch(name):
        raise bad(f"database {name[:80]!r}")
    return name, out


def check(name: str, data: dict, base: bool = True, target: str | None = None) -> dict:
    """Refuse the datasets if they do not fit the open project (nothing is written here); else how many links go
    where. base: the project needs BAFU 2026 (the prepared file as it is; not when linked elsewhere); target: the
    background a link table put them onto, named in the refusal."""
    if name in bd.databases:
        raise ValueError(_("Eine Datenbank «{name}» gibt es schon.", name=name))
    if base:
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
    if problems and target:
        raise ValueError(_("{n} Verknüpfungen mit «{target}» passen nicht zu diesem Projekt, zum Beispiel {examples}. "
                           "Die Verknüpfungstabelle nennt Datensätze und Flüsse, die das «{target}» dieses Projekts "
                           "nicht hat (anders importiert oder geändert). Es wurde nichts geschrieben.", n=problems,
                           target=target, examples="; ".join(examples)))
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


def write(name: str, data: dict, file: dict | None = None, linked: dict | None = None) -> None:
    """Write the checked datasets as database `name`, marked as background data, with HESTIA's licence and citation.
    Each dataset carries the mark too (MARK): repair.py knows HESTIA by it, not by a name."""
    info = metadata(name, file, linked)
    for ds in data.values():
        ds[MARK] = info["lca_wrench"]
    db = bd.Database(name)
    db.register()
    db.write(data)
    meta = dict(bd.databases[name])
    meta.update(info)
    bd.databases[name] = meta
    bd.databases.flush()


def install(path: str | Path, phase=lambda m: None, link: str | None = None) -> dict:
    """Read, check and write a prepared file into the open project (imports.py runs it as a job); with `link`, onto that
    background by its link table instead of BAFU 2026. Returns what was written; refuses, writing nothing, if the file
    does not fit the project."""
    start = time.time()
    phase(msg("HESTIA lesen und die Verknüpfungen prüfen …"))
    name, data, file = read(path)
    linked = None
    if link:
        require_target(link)
        name, data, linked = link_to(name, data, file, link)
    report = check(name, data, base=not link, target=link)
    phase(msg("HESTIA schreiben: {n} Datensätze …", n=len(data)))
    write(name, data, file, linked)
    links = report["links"]
    flows = {t["target"]["biosphere"] for t in link_tables() if t["target"]["database"] == link} if link else {"ef-3.1-biosphere"}
    return {"database": name, "datasets": len(data), "release": release(name) or "",
            "links_bafu": sum(n for d, n in links.items() if d != name and d not in flows),
            "links_flows": sum(n for d, n in links.items() if d in flows), "links_own": links.get(name, 0),
            **({"linked_to": link, "left_out_flows": linked["left_out_flows"],
                "left_out_exchanges": linked["left_out_exchanges"], "added_exchanges": linked["added_exchanges"]}
               if linked else {}),
            "file": file["name"], "sha256": file["sha256"], "seconds": round(time.time() - start, 1)}
