"""New projects, and data imported into them as background jobs: BAFU 2026 (sentier-brightway), ecoinvent (bw2io,
like the Activity Browser), future scenarios of ecoinvent (premise, scenarios.py), EXIOBASE (exiobase.py), REX (rex.py)
and HESTIA's crops on BAFU 2026 (hestia.py, a prepared file added to a project with BAFU 2026).

Target of an import: a new project, an existing one that has no databases yet (e.g. one just created empty, as in
the Activity Browser: new project, then import), or, with "add", the open project, which then gets one more
database next to the ones it has. Adding never overwrites: a database that exists already is refused, and ecoinvent's
methods are only written when the project does not have them yet. A failed import removes what it made: the whole
project if it created it, otherwise the databases and methods it added. Then Brightway is back on the project that
was open before.

premise and EXIOBASE run as separate processes and do not hold the lock: the app stays usable while they work
(10 to 60 minutes), and the new databases appear when they are done. Which background databases a calculation uses
is chosen separately (backgrounds.py); new scenarios and EXIOBASE are not used until chosen.

A job holds the service lock while it runs (Brightway has one current project per process); requests wait for it.
The UI follows it through `status`, which does not need the lock.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import bw2data as bd
from bw2data.project import ProjectDataset

from . import bafu2026, ecoinvent, exiobase, hestia, rex, scenarios
from . import service as s
from .i18n import _, msg, render

log = logging.getLogger("lca_wrench")

SOURCES = ("bafu2026", "ecoinvent-account", "ecoinvent-files", "premise", "premise-setup", "exiobase", "rex", "hestia")
EXTERNAL = ("premise", "premise-setup", "exiobase", "rex")
ADD_ONLY = (*EXTERNAL, "hestia")  # only ever added to the open project


@dataclass
class Job:
    project: str
    source: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    state: str = "läuft"  # läuft, fertig, fehler
    phase: tuple = field(default_factory=lambda: msg("Vorbereiten …"))
    started: float = field(default_factory=time.time)
    seconds: float = 0.0
    result: dict | None = None
    error: str | None = None

    def public(self) -> dict:
        return {"id": self.id, "project": self.project, "source": self.source, "state": self.state,
                "phase": render(self.phase), "result": self.result, "error": self.error,
                "seconds": round(time.time() - self.started if self.state == "läuft" else self.seconds)}


JOBS: dict[str, Job] = {}


def running() -> Job | None:
    return next((j for j in JOBS.values() if j.state == "läuft"), None)


# An EXIOBASE, REX or HESTIA file chosen in the browser: a web page does not get the path of a file, so the file
# (EXIOBASE 0.6 to 1 GB, REX 4.9 GB, HESTIA a few MB) is copied into a temporary folder of its own and imported from
# there (api.post_import_upload). HESTIA's published file is downloaded into such a folder too.
# The folder goes once its import has worked, when another file is chosen, or after a day; until then a failed import
# can be retried.
UPLOAD_PREFIX = "lca-wrench-exiobase-upload-"
MAX_UPLOAD = 8 * 1024**3
_uploads: list[Path] = []


def upload_folder() -> Path:
    """A new temporary folder for a chosen EXIOBASE or REX file; earlier ones of this app go first, as do stale ones."""
    if running():  # an import may be reading one of them
        raise ValueError(_("Es läuft schon ein Import. Bitte warten, bis er fertig ist."))
    for d in _uploads:
        shutil.rmtree(d, ignore_errors=True)
    _uploads.clear()
    for d in Path(tempfile.gettempdir()).glob(UPLOAD_PREFIX + "*"):  # e.g. of an app that was stopped meanwhile
        try:
            if time.time() - d.stat().st_mtime > 86400:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass
    folder = Path(tempfile.mkdtemp(prefix=UPLOAD_PREFIX))
    _uploads.append(folder)
    return folder


def drop_upload(path: str) -> None:
    """The temporary folder that holds `path`, if it is a chosen file's (never a file of the user's own)."""
    try:
        target = Path(path).expanduser().resolve()
    except OSError:
        return
    for d in list(_uploads):
        if target.is_relative_to(d.resolve()):
            shutil.rmtree(d, ignore_errors=True)
            _uploads.remove(d)


def status(job_id: str | None = None) -> dict | None:
    job = JOBS.get(job_id) if job_id else running()
    if job_id and job is None:
        raise KeyError(_("Diesen Auftrag gibt es nicht (mehr)."))
    return job.public() if job else None


def options() -> dict:
    """What the dialog for a new project (or a database added to the open one) can offer on this computer."""
    out = {"bafu2026": bafu2026.available(), "ecoinvent": ecoinvent.available(),
           "ecoinvent_login": ecoinvent.saved_login(), "system_models": list(ecoinvent.SYSTEM_MODELS),
           "exiobase_versions": list(exiobase.VERSIONS), "exiobase_years": exiobase.YEARS,
           "rex": rex.available(), "rex_years": rex.YEARS, "rex_sizes": rex.SIZE,
           "rex3_years": rex.YEARS3, "rex3_sizes": rex.SIZE3, "rex_extension_year": rex.EXT_YEAR,
           "hestia_download": hestia.offered()}
    c = scenarios.constants()  # a separate process, the first time a few seconds: outside the lock
    av = scenarios.offered(c)  # asks Zenodo which scenario files there are: outside the lock too
    if not s.LOCK.acquire(timeout=1.0):  # an import holds it: the basic options are enough to show its progress
        return out
    try:
        if not s.project_open():
            return out
        roles = s.models.roles()
        out.update({
            "premise": c, "premise_available": av, "premise_sources": scenarios.sources(roles),
            "premise_key": bool(scenarios.saved_key()),
            "premise_setup": scenarios.uv() is not None,
            "biospheres": sorted((n for n, r in roles.items() if r == "biosphere"), key=lambda n: -len(bd.Database(n))),
            "databases": sorted(bd.databases),
            "hestia": hestia.ready(),  # BAFU 2026 in the open project, which HESTIA's crops build on
            "hestia_links": hestia.link_targets()})  # or a background HESTIA can be linked to instead (ecoinvent)
    finally:
        s.LOCK.release()
    return out


def _name(name: str) -> str:
    name = (name or "").strip()
    if not name or len(name) > 100:
        raise ValueError(_("Bitte einen Projektnamen angeben (höchstens 100 Zeichen)."))
    return name


def _project_has_data(name: str) -> bool:
    ds = ProjectDataset.get(ProjectDataset.name == name)
    try:
        return bool(json.loads((Path(bd.projects._project_dir(ds)) / "databases.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return False


def check_target(name: str, add: bool = False) -> str:
    name = _name(name)
    if add:  # one more database in the open project
        if not s.project_open() or name != bd.projects.current:
            raise ValueError(_("Datenbanken lassen sich nur dem offenen Projekt hinzufügen."))
        return name
    if name in bd.projects:
        if not s.project_is_25(name):
            raise ValueError(_("«{name}» ist ein Projekt des Activity Browsers 2. Importiere in ein neues Projekt.",
                               name=name))
        if _project_has_data(name):
            raise ValueError(_("Das Projekt «{name}» hat schon Daten. Importiert wird nur in ein neues oder leeres "
                               "Projekt; wähle einen anderen Namen.", name=name))
    return name


def create_project(name: str) -> str:
    """A new, empty Brightway 2.5 project, then opened (like «New project» in the Activity Browser)."""
    name = _name(name)
    if name in bd.projects:
        raise ValueError(_("Das Projekt «{name}» gibt es schon.", name=name))
    bd.projects.create_project(name)
    s.set_project(name)
    return name


def start(name: str, source: str, opts: dict) -> dict:
    """Check everything that can be checked at once, then run the import in a background thread."""
    if running():
        raise ValueError(_("Es läuft schon ein Import. Bitte warten, bis er fertig ist."))
    if source not in SOURCES:
        raise ValueError(_("Unbekannte Datenquelle."))
    add = bool(opts.get("add")) or source in ADD_ONLY
    name = check_target(name, add)
    if source in EXTERNAL:
        return _start_external(name, source, opts)
    if source == "hestia":
        variant = (opts.get("variant") or "pef").strip()
        if variant not in hestia.PUBLISHED:
            raise ValueError(_("Diese Fassung von HESTIA gibt es nicht: {name}.", name=variant))
        opts = {**opts, "variant": variant, "path": _hestia_path({**opts, "variant": variant}),
                "link": (opts.get("link") or "").strip() or None}
    if add and source.startswith("ecoinvent"):
        db = ecoinvent.database_name(opts.get("version", ""), opts.get("system_model", ""))
        if db in bd.databases:
            raise ValueError(_("Eine Datenbank «{name}» gibt es schon.", name=db))
    if add and source == "bafu2026" and any(n.startswith("bafu-2026") for n in bd.databases):
        raise ValueError(_("Das Projekt «{name}» hat schon Daten von BAFU 2026.", name=name))
    if source == "bafu2026" and not bafu2026.available():
        raise ValueError(_("Für den Import von BAFU 2026 fehlt das Paket sentier-brightway. Installiere LCA Wrench "
                           "neu (Installationsskript), dann ist es dabei."))
    if source.startswith("ecoinvent"):
        if not ecoinvent.available():
            raise ValueError(_("Für den Import von ecoinvent fehlt das Paket ecoinvent_interface. Installiere "
                               "LCA Wrench neu (Installationsskript), dann ist es dabei."))
        ecoinvent.check(opts.get("version", ""), opts.get("system_model", ""))
        if source == "ecoinvent-files" and not opts.get("lci_path"):
            raise ValueError(_("Bitte den Pfad zur ecoSpold02-Datei von ecoinvent angeben."))
        if source == "ecoinvent-account" and not (opts.get("username") and opts.get("password")) \
                and not ecoinvent.saved_login():
            raise ValueError(_("Bitte Benutzername und Passwort von ecoinvent angeben."))
    job = Job(project=name, source=source)
    for old in [j for j in JOBS.values() if j.state != "läuft" and time.time() - j.started > 3600]:
        JOBS.pop(old.id, None)
    JOBS[job.id] = job
    threading.Thread(target=contextvars.copy_context().run, args=(_run, job, dict(opts)), daemon=True).start()
    return job.public()


def _set_phase(job: Job):
    def phase(m: tuple) -> None:
        job.phase = m
    return phase


def _run(job: Job, opts: dict) -> None:
    with s.LOCK:
        before = s.OPEN["project"]
        name = job.project
        created = name not in bd.projects
        dbs0: set = set()
        methods0: set = set()
        state = "fehler"
        try:
            phase = _set_phase(job)
            if created:
                bd.projects.create_project(name)
            bd.projects.set_current(name)
            dbs0, methods0 = set(bd.databases), set(bd.methods)
            if job.source == "bafu2026":
                phase(msg("BAFU 2026 laden und schreiben (etwa eine Minute) …"))
                info = bafu2026.install(name)
            elif job.source == "hestia":
                if opts.get("download"):  # into the folder kept for it (_hestia_path), checked before it is read
                    phase(msg("Die vorbereitete Datei von HESTIA herunterladen ({mb} MB) …",
                              mb=round(hestia.PUBLISHED[opts["variant"]].size / 1e6, 1)))
                    hestia.download(Path(opts["path"]).parent, opts["variant"])
                info = hestia.install(opts["path"], phase, opts.get("link"))
            elif job.source == "ecoinvent-account":
                info = ecoinvent.install_remote(opts["version"], opts["system_model"], opts.get("username"),
                                                opts.get("password"), bool(opts.get("remember")), phase,
                                                lcia=None if not _has_ei_methods(opts["version"]) else False)
            else:
                info = ecoinvent.install_local(opts["version"], opts["system_model"], opts["lci_path"],
                                               None if _has_ei_methods(opts["version"]) else opts.get("lcia_path"), phase)
            phase(msg("Projekt öffnen und die Rechnung vorbereiten …"))
            s.set_project(name)
            st = s.state()
            if st["default_method"]:  # the matrix is factorized here, not on the first click
                s.models.system().bg.unit_scores(tuple(st["default_method"]))
            job.result = {**{k: v for k, v in info.items() if isinstance(v, (str, int, float, bool))},
                          "processes": sum(d["count"] for d in st["databases"] if d["role"] == "background"),
                          "methods": len(st["methods"])}
            state = "fertig"
            if job.source == "hestia":
                drop_upload(opts["path"])  # imported: the copy of a chosen file is not needed any more
        except Exception as e:
            log.exception("Import of %s into %s failed", job.source, name)
            job.error, state = str(e) or e.__class__.__name__, "fehler"
            _undo(name, created, before, dbs0, methods0)
        finally:
            if job.source == "hestia" and opts.get("download"):
                drop_upload(opts["path"])  # downloaded: nothing to retry from, a new try downloads it again
            s.acknowledge()
            # the state last: whoever waits for the job sees the project cleaned up (or opened) and the lock free soon
            job.seconds = time.time() - job.started
            job.state = state


def _hestia_path(opts: dict) -> str:
    """The prepared HESTIA file to add to the open project, checked as far as it can be at once: it exists, and the
    project has BAFU 2026, which HESTIA builds on, or (with "link") the background a shipped link table puts it onto
    (the links themselves are checked by the job, hestia.check). With "download": where the published file of the
    chosen variant (PEF rules, or as HESTIA reports it) will be downloaded to, a temporary folder of its own like a
    chosen file's."""
    link = (opts.get("link") or "").strip()
    if opts.get("download"):
        if link:
            hestia.require_target(link)
        else:
            hestia.require_base()
        return str(upload_folder() / hestia.PUBLISHED[opts.get("variant") or "pef"].name)
    # a path copied with its quotes (Windows "Copy as path", or by hand) is still the path
    path = (opts.get("path") or "").strip().strip("\"'").strip()
    if not path:
        raise ValueError(_("Bitte die vorbereitete HESTIA-Datei wählen oder ihren Pfad eingeben (….json.gz)."))
    if not Path(path).expanduser().is_file():
        raise ValueError(_("Datei nicht gefunden: {path}", path=path))
    if link:
        hestia.require_target(link)
    else:
        hestia.require_base()
    return path


def _has_ei_methods(version: str) -> bool:
    return any(m[0] == f"ecoinvent-{version}" for m in bd.methods)


# ---------- premise and EXIOBASE: separate processes ----------

_PHASES = {
    "load": msg("premise starten und ecoinvent lesen (mehrere Minuten) …"),
    "update": msg("Szenario anwenden: Strom, Stahl, Zement, Treibstoffe, Verkehr … (10 bis 40 Minuten)"),
    "write": msg("Szenario-Datenbanken schreiben …"),
    "download": msg("EXIOBASE herunterladen (Zenodo, 0.6 bis 1 GB) …"),
    "read": msg("EXIOBASE lesen (mehrere Minuten) …"),
    "methods": msg("Wirkungsmethoden um die EXIOBASE-Flüsse ergänzen …"),
    "rex-download": msg("REX herunterladen (Zenodo, 4.9 GB, 5 bis 20 Minuten) …"),
    "rex3-download": msg("REX3 herunterladen (Zenodo, 4.4 GB, 5 bis 20 Minuten) …"),
    "rex-extension": msg("Offene LCI- und Sozial-Erweiterung herunterladen (github.com, 13.3 MB) …"),
    "rex-unpack": msg("REX auspacken (5.6 GB) …"),
    "rex-read": msg("REX lesen: die Tabelle mit 30'807 Sektoren (etwa eine Minute) …"),
    "rex-footprints": msg("Fussabdrücke aller Sektoren berechnen (1 bis 2 Minuten) …"),
    "rex-inputs": msg("Die wichtigsten Inputs jedes Sektors bestimmen (etwa eine Minute) …"),
    "rex-write": msg("REX-Datenbank schreiben …"),
    "rex-methods": msg("REX-Methoden schreiben, Klimamethoden um die REX-Flüsse ergänzen …"),
}


def _start_external(name: str, source: str, opts: dict) -> dict:
    """Check the request, then run premise (or its setup) or the EXIOBASE import as a separate process."""
    roles = s.models.roles()
    prep, phase = [], None  # commands before the job's own, without its task: premise's environment brought up to date
    if source == "premise-setup":
        cmds = scenarios.setup_command()
        task, env = None, None
    elif source == "rex":
        task = _rex_task(name, opts, roles)
        cmds = [[sys.executable, "-m", "lca_wrench.rex"]]
        env = None
    elif source == "premise":
        task = scenarios.plan(opts, roles)
        if opts.get("remember") and opts.get("key"):
            scenarios.remember_key(opts["key"])
        cmds = [[str(scenarios.env_python()), str(scenarios.WORKER)]]
        env = scenarios._env()
        if old := scenarios.outdated():  # set up by an earlier LCA Wrench, e.g. bw2data 4.7 with deepdiff 7.0.1
            log.info("premise environment to update: %s", ", ".join(old))
            prep, phase = [scenarios.update_command()], msg("premise-Umgebung aktualisieren ({what}) …",
                                                             what=", ".join(old))
    else:
        task = _exiobase_task(name, opts, roles)
        cmds = [[sys.executable, "-m", "lca_wrench.exiobase"]]
        env = None
    job = Job(project=name, source=source)
    JOBS[job.id] = job
    threading.Thread(target=contextvars.copy_context().run, args=(_run_external, job, cmds, task, env, prep, phase),
                     daemon=True).start()
    return job.public()


def _exiobase_task(name: str, opts: dict, roles: dict) -> dict:
    bio = opts.get("biosphere") or ""
    if roles.get(bio) != "biosphere":
        raise ValueError(_("Bitte die Datenbank der Stoffflüsse wählen, mit der EXIOBASE verknüpft wird."))
    # a path copied with its quotes (Windows "Copy as path", or by hand) is still the path
    path = (opts.get("path") or "").strip().strip("\"'").strip()
    system = "pxp" if opts.get("system", "pxp") == "pxp" else "ixi"
    if path:
        if not Path(path).expanduser().exists():
            raise ValueError(_("Datei oder Ordner nicht gefunden: {path}", path=path))
        version, year = None, None
        # Zenodo's names give the year and the table (IOT_2022_pxp.zip): for the database's name
        if m := re.match(r"IOT_(\d{4})_(pxp|ixi)\b", Path(path).expanduser().name, re.I):
            year, system = int(m[1]), m[2].lower()
    else:
        version, year = opts.get("version") or "", int(opts.get("year") or 0)
        if version not in exiobase.VERSIONS or year not in exiobase.YEARS:
            raise ValueError(_("Bitte eine Version und ein Jahr von EXIOBASE wählen, oder eine Datei angeben."))
    db = (opts.get("db_name") or "").strip() or exiobase.default_name(version, year, system)
    for n in (db, db + " biosphere"):
        if n in bd.databases:
            raise ValueError(_("Eine Datenbank «{name}» gibt es schon.", name=n))
    return {"project": name, "path": path or None, "version": version, "year": year, "system": system, "name": db,
            "biosphere": bio}


def _memory_gb() -> float | None:
    try:
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1024**3
    except (AttributeError, ValueError, OSError):  # Windows: no sysconf
        return None


def _extension_folder(opts: dict) -> str | None:
    """The folder the extension is read from instead of downloading it: what was given, or its public/ subfolder when
    the checkout's root was chosen. None if nothing was given. Every file of rex.EXT_FILES has to be there."""
    given = (opts.get("extension_path") or "").strip().strip("\"'").strip()
    if not given:
        return None
    p = Path(given).expanduser()
    if p.is_file():
        raise ValueError(_("«{path}» ist eine Datei. Gib den Ordner public/ eines Checkouts von "
                           "github.com/stephan-pfister/mrio-browser an.", path=given))
    if not p.is_dir():
        raise ValueError(_("Datei oder Ordner nicht gefunden: {path}", path=given))
    # the import runs in a folder of its own, so the answer is absolute; public/ comes second and is what is reported
    for folder in [p] + ([p / "public"] if (p / "public").is_dir() else []):
        missing = [f for f in rex.EXT_FILES if not (folder / f).is_file()]
        if not missing:
            return str(folder.resolve())
    raise ValueError(_("Im Ordner «{path}» fehlen Dateien der Erweiterung, zum Beispiel {file}. Gib den Ordner "
                       "public/ eines Checkouts von github.com/stephan-pfister/mrio-browser an.",
                       path=str(folder), file=missing[0]))


def _rex_task(name: str, opts: dict, roles: dict | None = None) -> dict:
    """REX (2006 to 2015) or REX3 (1995 to 2022, `rex_version` "rex3") from Zenodo, or from a file Year_….zip /
    REX3_….zip or its unpacked folder; checks memory and disk first. Blue water and land are linked to the flow list
    `biosphere` if one is chosen (rex.BY_ORIGIN). `extension`: the open LCI and social extension (REX3 2022 only;
    the project needs BAFU 2026's flow lists)."""
    if not rex.available():
        raise ValueError(_("Für REX fehlt das Paket h5py. Installiere LCA Wrench neu (Installationsskript), dann ist "
                           "es dabei."))
    version = "rex3" if opts.get("rex_version") == "rex3" else "rex1"
    extension = bool(opts.get("extension"))
    gb = _memory_gb()
    # REX 2015 needed 2.9 GB (resident) at its peak, with its origins; REX3 2022 with version 2 of the extension about
    # 9 GB (the table, the footprints of 1,602 flows and the 38 million biosphere entries). Version 3 has 2,608 flows
    # and about 71 million entries, which is 1.4 GB more in the arrays that grow with them; next to the app and system
    need_gb, have_gb = (14, 11) if extension else (6, 3)
    if gb is not None and gb < need_gb:
        raise ValueError(_("REX braucht beim Import etwa {need} GB Arbeitsspeicher; dieser Computer hat {n} GB.",
                           need=have_gb, n=round(gb)))
    if extension:
        if not set(rex.EXT_DBS) <= set(bd.databases):
            raise ValueError(_("Die offene LCI-Erweiterung nutzt die Stoffflüsse von BAFU 2026 (ef-3.1-biosphere). "
                               "Füge REX3 mit Erweiterung einem Projekt mit BAFU 2026 hinzu."))
    ext_path = _extension_folder(opts) if extension else None
    path = (opts.get("path") or "").strip().strip("\"'").strip()
    if path:
        p = Path(path).expanduser()
        if not p.exists():
            raise ValueError(_("Datei oder Ordner nicht gefunden: {path}", path=path))
        m = re.search(r"Year_(\d{4})_RMRIO", str(p))
        if m3 := re.search(r"REX3_(\d{4})", str(p)):
            version = "rex3"
        year = int(m[1]) if m else int(m3[1]) if m3 else None
        need = 0.0
        if p.is_file():  # unpacked into a temporary folder (the HDF5 files need random access)
            try:
                with zipfile.ZipFile(p) as z:
                    need = sum(i.file_size for i in z.infolist() if i.filename.endswith(".mat")) * 1.05 / 1e9
            except (zipfile.BadZipFile, OSError):
                raise ValueError(_("«{name}» ist keine zip-Datei.", name=p.name))
    else:
        year = int(opts.get("year") or 0)
        if year not in (rex.YEARS3 if version == "rex3" else rex.YEARS):
            raise ValueError(_("Bitte ein Jahr von REX wählen, oder eine Datei angeben."))
        need = 13.0 if version == "rex3" else 11.0
    if extension and (version != "rex3" or (year is not None and year != rex.EXT_YEAR)):
        raise ValueError(_("Die offene LCI-Erweiterung gibt es für REX3 {year}.", year=rex.EXT_YEAR))
    free = shutil.disk_usage(tempfile.gettempdir()).free / 1e9
    if free < need:
        raise ValueError(_("REX braucht beim Import etwa {need} GB freien Speicherplatz; frei sind {free} GB.",
                           need=round(need, 1), free=round(free, 1)))
    db = (opts.get("db_name") or "").strip() or rex.default_name(year, version, extension)
    for n in (db, db + " biosphere"):
        if n in bd.databases:
            raise ValueError(_("Eine Datenbank «{name}» gibt es schon.", name=n))
    bio = opts.get("biosphere") or None
    if bio and (roles or {}).get(bio) != "biosphere":
        raise ValueError(_("Unbekannte Datenbank der Stoffflüsse: {name}", name=bio))
    return {"project": name, "path": path or None, "year": year, "name": db, "biosphere": None if extension else bio,
            "version": version, "extension": extension, "extension_path": ext_path}


def _run_external(job: Job, cmds: list[list[str]], task: dict | None, env: dict | None,
                  prep: list[list[str]] = (), phase: tuple | None = None) -> None:
    """Run `prep` (without the task, shown as `phase`), then `cmds`, each given the task on stdin."""
    from pathlib import Path as _P

    with s.LOCK:
        before = set(bd.databases) if s.project_open() else set()
    tail: deque = deque(maxlen=60)
    result, error = None, None
    try:
        for cmd, given in [*((c, None) for c in prep), *((c, task) for c in cmds)]:
            updating = given is None and phase is not None  # one of `prep`
            if job.source == "premise-setup":
                job.phase = msg("premise einrichten: eigene Python-Umgebung mit premise (einmalig, etwa 1 GB) …")
            elif updating:
                job.phase = phase
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, env=env, cwd=str(_P(__file__).resolve().parent.parent), bufsize=1)
            if given is not None:
                proc.stdin.write(json.dumps(given))
            proc.stdin.close()
            for line in proc.stdout:
                line = line.rstrip()
                if line.startswith("@phase "):
                    job.phase = _PHASES.get(line[7:].strip(), job.phase)
                elif line.startswith("@done "):
                    result = json.loads(line[6:])
                elif line.startswith("@error "):
                    error = line[7:]
                elif line:
                    tail.append(line)
            if proc.wait() != 0:
                error = error or (tail[-1] if tail else _("Abgebrochen."))
                if updating:
                    error = _("Die premise-Umgebung liess sich nicht aktualisieren: {e}", e=error)
                break
        if job.source == "premise-setup" and not error:
            scenarios.forget_constants()
            if scenarios.constants() is None:
                error = _("premise liess sich nicht starten. Einzelheiten in lca-wrench.log.")
            else:
                result = {"premise": scenarios.constants().get("version")}
        elif prep:
            scenarios.forget_constants()  # premise itself may be another version now
    except Exception as e:
        error = str(e) or e.__class__.__name__
    if error:
        log.error("%s failed: %s\n%s", job.source, error, "\n".join(tail))
        if job.source == "premise":
            error = scenarios.explain(error)
    with s.LOCK:
        try:
            if task is not None:
                s.sync_external()  # the worker wrote into the project: read it again
                if error and s.project_open() and bd.projects.current == task["project"]:
                    # only the job's own databases: others made meanwhile are the user's (the job adds no methods)
                    own = task.get("names") or [task["name"], task["name"] + " biosphere"]
                    for n in set(own) - before:
                        if n in bd.databases:
                            del bd.databases[n]
                s.acknowledge()
        except Exception:
            log.exception("Cleaning up after %s failed", job.source)
        if job.source in ("exiobase", "rex") and not error and task and task.get("path"):
            drop_upload(task["path"])  # imported: the copy of a chosen file is not needed any more
        job.result = result if not error else None
        job.error = error
        job.seconds = time.time() - job.started
        job.state = "fehler" if error else "fertig"


def _undo(name: str, created: bool, before: str | None, dbs0: set, methods0: set) -> None:
    """Remove what a failed import made and go back to the project that was open before."""
    try:
        if name not in bd.projects:
            pass
        elif created:
            if bd.projects.current == name:
                # leave it first: deleting the current project would switch to "default" with its automatic updates
                back = before if before and before in bd.projects and before != name else "default"
                bd.projects.set_current(back, update=False)
            s.remove_project(name)  # closes what keeps its files open (Windows)
        else:
            bd.projects.set_current(name)
            for db in set(bd.databases) - dbs0:
                del bd.databases[db]
            for m in set(bd.methods) - methods0:
                bd.Method(m).deregister()
        if before and before in bd.projects:
            bd.projects.set_current(before)
        s.OPEN["project"] = before if before in bd.projects else None
    except Exception:
        log.exception("Cleaning up after the import into %s failed", name)
