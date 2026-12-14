"""Open data for regionalized impact assessment, downloaded on request from where it is published.

LCA Wrench bundles none of it. Start → Impact methods → **Download open data …** lists the sources a regionalized
assessment can use. These are downloaded from where they are published when the user asks, one by one or all missing
ones in turn ("Download all", the layer first), each file checked against the size and checksum published with it
(AWARE 1.2: those of the file WULCA serves), and loaded as a file the user chose would be:

- the universal regionalization layer (Sonderegger, Pfister, Oberschelp 2020; Mendeley Data): the spatial units of
  every factor by watershed, ecoregion or unit (spatial.py);
- PM health impacts per unit of the layer (Oberschelp, Pfister, Hellweg 2020; Mendeley Data): three methods
  (unit_tables.py);
- land use per ecoregion (Scherer et al. 2023, version 1.0.1, which corrects the transformation factors; Zenodo): four
  methods (unit_tables.py);
- GLAM's public workbooks of all impact categories with elementary flows (UNEP Life Cycle Initiative, beta 1.1;
  Zenodo): the GLAM methods, by country where GLAM regionalizes (glam.py). Aquatic microplastics, nutrition and the
  work environment have no EF 3.1 flows and are left out;
- LC-IMPACT 1.3 and AWARE 2.0 per unit of the layer (the LCA Wrench site data, release 2; GitHub): 17 methods with
  the methods' own country factors and LC-IMPACT's toxicity by sub-continental zone (layer_methods.py). The zip also
  holds AWARE 1.2 and GLAM columns whose licences are not stated: they are neither read nor kept;
- AWARE 1.2 per watershed (WULCA; Boulay et al. 2018), from WULCA's own server: the method "AWARE 1.2 · Water
  scarcity" and the factors per watershed for EF 3.1 water use (unit_tables.py). WULCA's page names no licence; the
  maintainer decided on 2 December 2026 that LCA Wrench downloads it like the others. It is not redistributed: each
  computer fetches it from WULCA.

The others are named with a link and loaded from the user's own copy (MANUAL): the JRC's EF 3.1 workbook (whether the
reference package may be redistributed is not stated) and GLAM's researcher workbooks (given on request).

Nothing is sent but the request for each file, with a fixed User-Agent naming the application. A file is kept in
lca-wrench-regional/downloads until it is read, then removed: what was read is kept as for a file the user chose.
One job at a time (one source, or all missing ones in turn), in a thread of its own; a source of several that fails
is said, and the next one still comes. Reading happens outside the lock of the open project, storing and writing the
methods inside it. Without an open project the data are kept and the methods written later (Start: Add the methods …
to this project).
"""

from __future__ import annotations

import datetime
import hashlib
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

from .i18n import _, msg, render

USER_AGENT = "LCA-Wrench (https://github.com/lca-wrench/lca-wrench)"
CHUNK = 1 << 20
_MENDELEY = "https://data.mendeley.com/public-files/datasets/{dataset}/files/{file}/file_downloaded"
_ZENODO = "https://zenodo.org/api/records/{record}/files/{name}/content"


@dataclass(frozen=True)
class File:
    name: str
    url: str
    size: int
    checksum: str  # "sha256:…" (Mendeley Data) or "md5:…" (Zenodo), as the repository publishes it


@dataclass(frozen=True)
class Source:
    id: str
    title: str  # as published
    cite: str
    doi: str
    licence: str
    kind: str  # how it is loaded: "layer", "units" or "glam"
    files: tuple[File, ...]
    url: str = ""  # the page of a source without a DOI

    def public(self) -> dict:
        return {"id": self.id, "title": self.title, "cite": self.cite, "doi": self.doi, "licence": self.licence,
                "url": self.url, "files": [{"name": f.name, "size": f.size} for f in self.files],
                "size": sum(f.size for f in self.files)}


def _mendeley(dataset: str, file_id: str, name: str, size: int, sha256: str) -> File:
    return File(name, _MENDELEY.format(dataset=dataset, file=file_id), size, "sha256:" + sha256)


def _zenodo(record: str, name: str, size: int, md5: str) -> File:
    return File(name, _ZENODO.format(record=record, name=quote(name)), size, "md5:" + md5)


GLAM_RECORD = "20630461"
# GLAM's public workbooks with elementary flows (beta 1.1 of 24 June 2026): name, size, md5 as Zenodo gives them
GLAM_FILES = (
    ("GLAM_HH_Human_Toxicity.xlsx", 52017365, "8ca7cd7fd2eaf817a9b2e794a0857823"),
    ("GLAM_EQ_FW_Ecotoxicity.xlsx", 26006401, "5269ec45401b3e6329ef6a6a994935b2"),
    ("GLAM_HH_Fine_Particulate_Matter_Impacts.xlsx", 3002354, "d1017a18feb3185b8b44b1b56f473e25"),
    ("GLAM_EQ_TR_Terrestrial_Acidification.xlsx", 264469, "b8f31e7bab4203b06af61f9a02fd70b6"),
    ("GLAM_EQ_FW_Freshwater_Eutrophication.xlsx", 1674692, "4fe1542036cf5acedb0209f3a44ddb07"),
    ("GLAM_EQ_MA_Marine_Eutrophication.xlsx", 1701327, "f3b87e4da92ec7a45150be3fd59273b0"),
    ("GLAM_HH_Water_Scarcity.xlsx", 406446, "d38856a940d8c726be83b4cf7b04b1a1"),
    ("GLAM_EQ_FW_Water_Consumption.xlsx", 5677902, "254a28680fc094fefecf8763356a0baf"),
    ("GLAM_EQ_TR_Land_Use.xlsx", 4792755, "5073269e158aaf7cae80d44c3170a4fd"),
    ("GLAM_SEA_Land_Use_Erosion_Resistance.xlsx", 4357003, "b53abd69ffd0ebebdb1d280ecdd76cea"),
    ("GLAM_SEA_Land_Use_Groundwater_Regeneration.xlsx", 4202506, "050cf8944dd4dd316cc7cfb90b256dcb"),
    ("GLAM_SEA_Land_Use_Mechanical_Filtration.xlsx", 4205416, "836e2584cfa660eb1b89173e6114e703"),
    ("GLAM_SEA_Land_Use_Physicochemical_Filtration_Reduction_Potential.xlsx", 2123446,
     "599c34f000c45f1efaa3e1b3d8c89641"),
    ("GLAM_SEA_Land_Use_Soil_Organic_Carbon.xlsx", 3800788, "2fa67791189344e2f96b703f5f6154bf"),
    ("GLAM_HH_Climate_Change.xlsx", 84986, "707924a5669e75c89576a05dafb0d796"),
    ("GLAM_HH_Climate_Change (incl. CO2 uptake).xlsx", 75407, "2d8597cbb013883ff50ebf3206fbae33"),
    ("GLAM_EQ_TR_Climate_Change.xlsx", 4072265, "eda7c22ea426e4e887eac2383cfe7029"),
    ("GLAM_EQ_TR_Climate_Change (incl. CO2 uptake).xlsx", 4072264, "f526d7850c472068fed04e39faac99af"),
    ("GLAM_EQ_FW_Climate_Change.xlsx", 4071578, "563e1e386e5d9da848097d64bca19a8a"),
    ("GLAM_EQ_FW_Climate_Change (incl. CO2 uptake).xlsx", 4071571, "e7c3ae72305990ed3cda8d807ad2aa5c"),
    ("GLAM_EQ_MA_Climate_Change.xlsx", 5307233, "a1a54ce1175355610ba12d5f23704216"),
    ("GLAM_EQ_MA_Climate_Change (incl. CO2 uptake).xlsx", 4072239, "81fdeb5c2a0e97c1850e7c238138e775"),
    ("GLAM_HH_Ionizing_Radiation.xlsx", 169601, "d809dda9879aba2ffcc8a8d55b915349"),
    ("GLAM_SEA_Minerals_Resources.xlsx", 26940, "332f72a0a6d3ff8b28c63d8a9ca7525e"),
    ("GLAM_SEA_Fossils_Resources.xlsx", 12477, "ed164d2a9aa9f73e5290a5f49ace79f5"),
    ("GLAM_HH_Lifestyle_Impacts_Physical_activity.xlsx", 389740, "54247b2f78ca2b281133c7c69cca320b"),
)

SITE_DATA = "https://github.com/stephan-pfister/lca-wrench-site-data/releases"

SOURCES: tuple[Source, ...] = (
    Source("layer", "Layer for regionalized LCA data (LCI) and characterization factors (LCIA)",
           "Sonderegger, T., Pfister, S., Oberschelp, C. (2020), Mendeley Data, v2", "10.17632/8zxc3kzwxj.2",
           "CC BY 4.0", "layer", (
               _mendeley("8zxc3kzwxj", "8b7032fb-c3ab-4565-a6c2-d7247970982a", "Regionalization shapefile.zip",
                         100316072, "475518dcc441c8c1d8b69cd4b1104d98288c3a389850df80b1e46f4bc2a2e8c2"),
               _mendeley("8zxc3kzwxj", "266ea4a5-94ac-48b7-8fb7-3a9abb9e5f66", "Description shapefile layer.xlsx",
                         16365083, "a87f7b5964ec8ebae014657f58800a2428f78c514856d158d40166d8629fc74d"))),
    Source("pm", "Global particulate matter life cycle impact assessment maps (factors per unit of the layer)",
           "Oberschelp, C., Pfister, S., Hellweg, S. (2020), Mendeley Data, v1", "10.17632/8jnj4vzbh6.1",
           "CC BY 4.0", "units", (
               _mendeley("8jnj4vzbh6", "3af4fc67-6313-4c98-9c7c-1a4cc60b8f11",
                         "6_CFs_LCI-LCIA_universal_matching_polygons.csv", 587300355,
                         "00c62a91211662caf8c526f461eb526da13d14875d19e638ae71bf8c91a17fce"),)),
    Source("landuse", "Biodiversity impact assessment considering land use intensities and fragmentation",
           "Scherer, L., Rosa, F., Sun, Z. et al. (2023), Zenodo, v1.0.1", "10.5281/zenodo.20617889",
           "CC BY 4.0", "units", (
               _zenodo("20617889", "CF_domain.csv", 3308286, "106b722885cce38c88f99db008ded10d"),
               _zenodo("20617889", "CF_domain_global.csv", 16764, "48f331eccf786fd9bcff7889d3dde423"))),
    Source("glam", "GLAM – The Global Impact Assessment Method (public workbooks of all impact categories)",
           "UNEP Life Cycle Initiative, beta 1.1 of 24 June 2026, Zenodo", "10.5281/zenodo.20630461",
           "CC BY 4.0", "glam", tuple(_zenodo(GLAM_RECORD, n, s, m) for n, s, m in GLAM_FILES)),
    # what is read of it: LC-IMPACT 1.3 (Zenodo 6200606), AWARE 2.0 (Zenodo 15133241) and the layer, all CC BY 4.0
    Source("sitedata", "LC-IMPACT 1.3 and AWARE 2.0 per unit of the regionalization layer (LCA Wrench site data, "
           "release 2)", "Verones et al. (2020), LC-IMPACT 1.3; Seitfudem et al. (2025), AWARE 2.0; on the layer of "
           "Sonderegger et al. (2020)", "", "CC BY 4.0", "units", (
               File("lca-wrench-site-data-2.zip", f"{SITE_DATA}/download/v2/lca-wrench-site-data-2.zip", 40653453,
                    "sha256:bca7a10e3607e9fb7d35148e1134fe491bb360ce3d89b18a9f44744d37045d2c"),),
           url=f"{SITE_DATA}/tag/v2"),
    # the file WULCA has served since 3 June 2024 (size and SHA-256 of it): a newer one is refused until listed here
    Source("aware", "AWARE 1.2 per watershed", "WULCA; Boulay, A.-M. et al. (2018)", "", "free download from WULCA",
           "units", (
               File("AWARE_watersheds_v12_20240531.xlsx",
                    "https://wulca-waterlca.org/wordpress/wp-content/uploads/AWARE_watersheds_v12_20240531.xlsx",
                    2565961, "sha256:44a28c3c8d8812e72c63af3453fd88bd7411c85f858796d75f230928f8bb08a1"),),
           url="https://wulca-waterlca.org/what-is-aware/download-aware-factors/"),
)

# named with a link, loaded from the user's own copy: why ("unclear", "on-request") and with which button
MANUAL = (
    {"id": "jrc", "title": "EF 3.1 characterization factors with factors by country", "cite": "European Commission, JRC",
     "url": "https://eplca.jrc.ec.europa.eu/LCDN/developerEF.xhtml", "file": "EF-LCIAMethod_CF(EF-v3.1).xlsx",
     "why": "unclear", "load": "regional"},
    {"id": "glam-researcher", "title": "GLAM researcher workbooks (metal ions by freshwater type)",
     "cite": "UNEP Life Cycle Initiative", "url": "https://doi.org/10.5281/zenodo.20630461",
     "file": "GLAM_researcher_HH_Human_Toxicity.xlsx, GLAM_researcher_EQ_FW_Ecotoxicity.xlsx", "why": "on-request",
     "load": "glam"},
)


def downloads() -> Path:
    from . import factor_files

    return factor_files.folder() / "downloads"


def _source(source_id: str) -> Source:
    for src in SOURCES:
        if src.id == source_id:
            return src
    raise KeyError(_("Diese Datenquelle gibt es nicht."))


# ---------- the state of each source ----------

def _loaded(source_id: str) -> bool:
    """Whether what the source gives is loaded on this computer (downloaded here or from the user's own file)."""
    from . import glam, spatial, unit_tables

    if source_id == "layer":
        return spatial.ready()
    if source_id == "pm":
        return any(e["kind"] == "pm" for e in unit_tables.files())
    if source_id == "landuse":
        return any(e["kind"] == "landuse" and e.get("global") for e in unit_tables.files())
    if source_id == "glam":
        return any(e["kind"] == "public" for e in glam.files())
    if source_id == "sitedata":
        return any(e["kind"] == "sitedata" for e in unit_tables.files())
    if source_id == "aware":
        return any(e["kind"] == "aware" for e in unit_tables.files())
    return False


def missing() -> list[str]:
    """The sources not loaded on this computer yet, in the order of the catalogue: the layer first, which the tables
    by unit and the map need."""
    return [src.id for src in SOURCES if not _loaded(src.id)]


def catalogue() -> dict:
    """The sources with their state, the ones to get by hand, and the download running or done last."""
    from . import registry

    done = registry.load().get("opendata", {})
    return {"sources": [{**src.public(), "loaded": _loaded(src.id), "downloaded": (done.get(src.id) or {}).get("date")}
                        for src in SOURCES],
            "manual": list(MANUAL), "job": status()}


# ---------- downloading ----------

@dataclass
class Job:
    source: str  # of several, the one being downloaded
    total: int = 0  # its bytes
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    state: str = "läuft"  # läuft, fertig, fehler
    phase: tuple = field(default_factory=lambda: msg("Vorbereiten …"))
    done: int = 0
    started: float = field(default_factory=time.time)
    seconds: float = 0.0
    result: dict | None = None
    error: str | None = None
    queue: list = field(default_factory=list)  # "Download all": the sources of the job, in order
    all_total: int = 0  # their bytes
    all_done: int = 0  # bytes of those before the current one
    finished: list = field(default_factory=list)  # loaded so far
    failed: list = field(default_factory=list)  # {"id", "error"} so far

    def public(self) -> dict:
        out = {"id": self.id, "source": self.source, "state": self.state, "phase": render(self.phase),
               "done": self.done, "total": self.total, "result": self.result, "error": self.error,
               "seconds": round(time.time() - self.started if self.state == "läuft" else self.seconds)}
        if self.queue:
            out.update(queue=self.queue, finished=self.finished, failed=self.failed, all_total=self.all_total,
                       all_done=self.all_done + self.done)
        return out


_lock = threading.Lock()
_job: Job | None = None


def status() -> dict | None:
    return _job.public() if _job else None


def _size(src: Source) -> int:
    return sum(f.size for f in src.files)


def _begin(job: Job) -> Job:
    global _job
    with _lock:
        if _job is not None and _job.state == "läuft":
            raise ValueError(_("Es läuft schon ein Download."))
        _job = job
    return job


def start(source_id: str) -> dict:
    """Download a source and load it, in a thread of its own; follow it with status()."""
    src = _source(source_id)
    job = _begin(Job(src.id, total=_size(src)))
    out = job.public()  # the job as it starts, before the thread moves it on
    threading.Thread(target=run, args=(job, src), daemon=True, name=f"opendata-{src.id}").start()
    return out


def start_all() -> dict:
    """Download and load every source not loaded yet, one after the other, as one job ("Download all")."""
    srcs = [_source(i) for i in missing()]
    if not srcs:
        raise ValueError(_("Alle Daten sind schon geladen."))
    job = _begin(Job(srcs[0].id, total=_size(srcs[0]), queue=[s.id for s in srcs],
                     all_total=sum(_size(s) for s in srcs)))
    out = job.public()  # the job as it starts: the first source, nothing done yet
    threading.Thread(target=run_all, args=(job, srcs), daemon=True, name="opendata-all").start()
    return out


def run(job: Job, src: Source) -> None:
    """Download each file of the source, check it, load what it gives; the files are removed afterwards."""
    try:
        job.result = _get(job, src)
        job.state = "fertig"
    except Exception as e:  # noqa: BLE001 - said to the user
        job.error = str(e) or type(e).__name__
        job.state = "fehler"
    finally:
        job.seconds = time.time() - job.started


def run_all(job: Job, srcs: list[Source]) -> None:
    """Several sources one after the other: one that fails is said, the next one still comes."""
    results: dict = {}
    try:
        for src in srcs:
            job.source, job.total, job.done = src.id, _size(src), 0
            try:
                results[src.id] = _get(job, src)
                job.finished.append(src.id)
            except Exception as e:  # noqa: BLE001 - said to the user
                job.failed.append({"id": src.id, "error": str(e) or type(e).__name__})
            job.all_done += job.total
            job.done = 0
        written = [r["written"] for r in results.values() if (r or {}).get("written") is not None]
        job.result = {"sources": results, "written": written[0] if written else None}
        titles = {s.id: s.title for s in srcs}
        job.error = "; ".join(f"«{titles[x['id']]}»: {x['error']}" for x in job.failed) or None
        job.state = "fehler" if job.failed else "fertig"
    except Exception as e:  # noqa: BLE001 - said to the user
        job.error, job.state = str(e) or type(e).__name__, "fehler"
    finally:
        job.seconds = time.time() - job.started


def _get(job: Job, src: Source) -> dict:
    """Download the source's files, check them, load what they give; the files are removed afterwards."""
    paths: list[Path] = []
    try:
        folder = downloads()
        folder.mkdir(parents=True, exist_ok=True)
        for f in src.files:
            job.phase = msg("Lade «{name}» herunter …", name=f.name)
            paths.append(_fetch(f, folder, job))
        result = LOADERS[src.kind](paths, job)
        _remember(src)
        return result
    finally:
        for p in paths:
            p.unlink(missing_ok=True)


def _chunks(url: str):
    """The file at `url`, in chunks; nothing is sent but the request and a User-Agent naming the application."""
    import requests

    with requests.get(url, stream=True, timeout=(15, 120), headers={"User-Agent": USER_AGENT}) as r:
        r.raise_for_status()
        yield from r.iter_content(CHUNK)


def _fetch(f: File, folder: Path, job: Job) -> Path:
    """Download one file into `folder`, checked against its published size and checksum."""
    algo, want = f.checksum.split(":", 1)
    h = hashlib.new(algo)
    path = folder / f.name
    tmp = path.with_name(path.name + ".part")
    n = 0
    try:
        with open(tmp, "wb") as out:
            for chunk in _chunks(f.url):
                out.write(chunk)
                h.update(chunk)
                n += len(chunk)
                job.done += len(chunk)
    except Exception as e:  # noqa: BLE001 - network, HTTP or disk: said to the user
        tmp.unlink(missing_ok=True)
        raise ValueError(_("Das Herunterladen von «{name}» ist fehlgeschlagen: {error}", name=f.name,
                           error=str(e) or type(e).__name__)) from e
    if n != f.size or h.hexdigest() != want:
        tmp.unlink(missing_ok=True)
        what = _("{n} statt {size} Bytes", n=n, size=f.size) if n != f.size else _("andere Prüfsumme")
        raise ValueError(_("«{name}» ist nicht die veröffentlichte Datei ({what}). Nichts geladen.", name=f.name,
                           what=what))
    tmp.replace(path)
    return path


def fetch(f: File, folder: Path) -> Path:
    """One file downloaded into `folder` outside a download of this module (an import's: HESTIA's prepared file),
    checked against its published size and checksum like a source's files; nothing is kept if it is not that file."""
    folder.mkdir(parents=True, exist_ok=True)
    return _fetch(f, folder, Job(f.name, total=f.size))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def _project(fn):
    """Run `fn` on the open project under its lock, as a request would; None (nothing) without an open project."""
    from . import service as s

    with s.LOCK:
        if not s.project_open():
            return None
        s.sync_external()
        try:
            return fn()
        finally:
            s.acknowledge()


def _stored(fn, *args):
    from . import service as s

    with s.LOCK:
        return fn(*args)


def _load_layer(paths: list[Path], job: Job) -> dict:
    from . import spatial

    for p in paths:
        job.phase = msg("Lese «{name}» …", name=p.name)
        data = p.read_bytes()
        _stored(spatial.store, spatial.read(data), p.name, hashlib.sha256(data).hexdigest())
    return {"layer": spatial.info()}


def _load_units(paths: list[Path], job: Job) -> dict:
    from . import unit_tables

    entry = None
    for p in paths:
        job.phase = msg("Lese «{name}» …", name=p.name)
        table = unit_tables.read(p, p.name)
        entry = _stored(unit_tables.store, table, p.name, _sha256(p))
    job.phase = msg("Schreibe die Methoden …")
    written = _project(lambda: unit_tables.write_methods(entry["id"]))
    return {"entry": entry, "written": written}


def _load_glam(paths: list[Path], job: Job) -> dict:
    from . import glam

    categories, skipped = [], []
    for p in paths:
        job.phase = msg("Lese «{name}» …", name=p.name)
        data = p.read_bytes()
        try:
            table = glam.read(data)
        except ValueError as e:  # a workbook GLAM changed: the others still count
            skipped.append({"file": p.name, "error": str(e)})
            continue
        entry = _stored(glam.store, table, p.name, hashlib.sha256(data).hexdigest())
        categories.append(entry["category"])
    job.phase = msg("Schreibe die Methoden …")
    written = _project(glam.write_methods)
    return {"categories": categories, "skipped": skipped, "written": written}


LOADERS = {"layer": _load_layer, "units": _load_units, "glam": _load_glam}


def _remember(src: Source) -> None:
    from . import registry

    def save():
        reg = registry.load()
        reg["opendata"] = {**reg.get("opendata", {}), src.id: {
            "date": datetime.date.today().isoformat(), "doi": src.doi, "files": [f.name for f in src.files]}}
        registry.save(reg)

    _stored(save)
