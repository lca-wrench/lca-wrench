"""Which Brightway folder LCA Wrench works in: the standard one, or another chosen in the app (Start, "Brightway folder"),
e.g. on an external drive.

Brightway keeps all projects in one folder and decides which when bw2data is imported (the environment variable
BRIGHTWAY2_DIR, else its standard folder). So **import this module before bw2data**: importing it sets BRIGHTWAY2_DIR to
the folder chosen in the app. Where bw2data is imported already (tests, a notebook) it changes nothing.

- The choice is kept per user, outside the Brightway folders (settings_path), as LCA Wrench has to know it first.
- BRIGHTWAY2_DIR set to something else than when the choice was made wins over the choice: whoever starts LCA Wrench with
  a folder of its own (a script, the tests, a server) gets that folder. A BRIGHTWAY2_DIR that was there already, e.g. in
  a shell profile, does not: otherwise choosing in the app would do nothing.
- A folder that is not there (the drive is not connected) is never made anew and never replaced by the standard one:
  LCA Wrench then works in an empty temporary folder, opens no project and says so on Start (gone, service.state).
- Changing the folder restarts the server (restart). Brightway and this app keep much by the name of a project, and two
  folders may well have projects of the same name (a copy on a drive): a new process mixes nothing.
"""

from __future__ import annotations

import atexit
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path

from platformdirs import PlatformDirs  # bw2data needs it too

from .i18n import _

log = logging.getLogger("lca_wrench")

VARIABLE = "BRIGHTWAY2_DIR"
NEW_NAME = "Brightway3"  # the name Brightway gives its standard folder
RECENT = 6
# The exit code that asks whoever started the server to start it again ("Start LCA Wrench.cmd", or _supervise)
RESTART_CODE = 75
SUPERVISED = "LCA_WRENCH_SUPERVISED"
# Each worker of a multi-user server has its own folder, given by the server: nothing to choose there
FIXED = bool(os.environ.get("LCA_WRENCH_WORKER_TOKEN"))
# A process of its own per folder: the page knows by this that the server has started again
BOOT = uuid.uuid4().hex

ENV = os.environ.get(VARIABLE) or None  # as LCA Wrench was started, before apply() sets it
MISSING: str | None = None  # the folder this process should work in, and which was not there at its start
RESTART = False  # asked for: the server starts again once it has shut down (api.lifespan)
_lost = False  # the folder was there at the start and has gone since (drive disconnected)
_choosing = threading.Lock()


# ---------- the choice, kept per user ----------

def settings_path() -> Path:
    override = os.environ.get("LCA_WRENCH_SETTINGS")  # tests use their own file, never the user's
    return Path(override) if override else Path(PlatformDirs("LCA Wrench", appauthor=False).user_config_dir) / "settings.json"


def _load() -> dict:
    try:
        d = json.loads(settings_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    p = settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def standard() -> str:
    """Brightway's own folder, as bw2data finds it without BRIGHTWAY2_DIR."""
    return PlatformDirs("Brightway3", "pylca").user_data_dir


def _same(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return not a and not b
    norm = lambda x: os.path.normcase(os.path.realpath(os.path.expanduser(x)))  # noqa: E731
    return norm(a) == norm(b)


def resolve(env: str | None, saved: dict) -> str | None:
    """The folder to work in; None is Brightway's standard folder."""
    if "folder" in saved and (not env or _same(env, saved.get("env"))):
        return saved["folder"] or None
    return env or None


def has_projects(path: str) -> bool:
    return os.path.isfile(os.path.join(path, "projects.db"))


def apply() -> None:
    """Set BRIGHTWAY2_DIR for this process and those it starts (Monte Carlo, premise)."""
    global MISSING
    if FIXED or "bw2data" in sys.modules:
        return
    saved = _load()
    want = resolve(ENV, saved)
    if want is None:
        os.environ.pop(VARIABLE, None)
        return
    # a folder chosen in the app had projects.db then: without it, it is the empty mount point of a drive (Linux)
    chosen = _same(want, saved.get("folder"))
    if os.path.isdir(want) and (has_projects(want) or not chosen):
        os.environ[VARIABLE] = want
        return
    MISSING = want
    empty = tempfile.mkdtemp(prefix="lca-wrench-no-folder-")
    atexit.register(shutil.rmtree, empty, ignore_errors=True)
    os.environ[VARIABLE] = empty


# ---------- the folder of this process ----------

def current() -> str:
    """The folder LCA Wrench works in, or should (it is not there)."""
    if MISSING:
        return MISSING
    import bw2data as bd

    return str(bd.projects._base_data_dir)


def gone() -> bool:
    """The folder is not there, or was not once since the start: files Brightway had open on a drive stay unusable when
    the drive is back, so only a new start (choose, "Try again") ends it."""
    global _lost
    if not _lost and not MISSING and not has_projects(current()):
        _lost = True
        log.warning("The Brightway folder %s is not there any more", current())
    return bool(MISSING) or _lost


def gone_text() -> str:
    return _("Der Brightway-Ordner «{path}» ist nicht erreichbar. Ist die Festplatte verbunden?", path=current())


def info() -> dict:
    """For the page. On a multi-user server the folder is the server's business: not named."""
    if FIXED:
        return {"path": None, "missing": gone(), "standard": False, "changeable": False, "boot": BOOT}
    path = current()
    return {"path": path, "missing": gone(), "standard": _same(path, standard()), "changeable": True, "boot": BOOT}


# ---------- looking at folders, without opening them in Brightway ----------

def _rows(db: str) -> list[str]:
    """The names of the projects in a projects.db, only reading it."""
    uri = Path(os.path.abspath(db)).as_uri()
    for mode in ("mode=ro", "immutable=1"):  # the second for a drive that cannot be written to
        try:
            con = sqlite3.connect(f"{uri}?{mode}", uri=True, timeout=5)
            try:
                return [r[0] for r in con.execute("SELECT name FROM projectdataset")]
            finally:
                con.close()
        except sqlite3.Error as e:
            error = e
    raise error


def count(path: str) -> int | None:
    """How many projects a Brightway folder has ("default", which Brightway makes on its own, left out); None: it is no
    Brightway folder, or cannot be read."""
    if not has_projects(path):
        return None
    try:
        return sum(1 for n in _rows(os.path.join(path, "projects.db")) if n != "default")
    except sqlite3.Error:
        return None


def is_project(path: str) -> bool:
    """The folder of a single project (it is inside a Brightway folder)."""
    return os.path.isfile(os.path.join(path, "lci", "databases.db"))


def _describe(path: str) -> dict:
    return {"path": path, "name": os.path.basename(path.rstrip("/\\")) or path, "there": os.path.isdir(path), "projects": count(path)}


def _drives() -> list[str]:
    if sys.platform == "win32":
        return [d for d in os.listdrives() if os.path.isdir(d)]
    roots = ["/Volumes"] if sys.platform == "darwin" else [f"/run/media/{Path.home().name}", f"/media/{Path.home().name}", "/mnt"]
    out = []
    for root in roots:
        try:
            out += sorted(e.path for e in os.scandir(root) if e.is_dir() and not e.name.startswith(".")
                          and os.path.realpath(e.path) != "/")  # macOS lists its own disk there too
        except OSError:
            continue
    return out


def overview() -> dict:
    """What the dialog offers: the folder in use, the ones used before, the standard one, and where to look for others."""
    now, std = current(), standard()
    others = [p for p in _load().get("recent", []) if isinstance(p, str) and not _same(p, now) and not _same(p, std)]
    return {**info(), "current": _describe(now), "recent": [_describe(p) for p in others],
            "standard_folder": None if _same(now, std) else _describe(std),
            "places": [{"path": str(Path.home()), "kind": "home"}, *({"path": d, "kind": "drive"} for d in _drives())]}


# macOS asks the user before a program looks into these: not merely to mark the ones with projects
_PRIVATE = {"Desktop", "Documents", "Downloads", "Movies", "Music", "Pictures", "Library"} if sys.platform == "darwin" else set()


def _clean(path: str) -> str:
    """A path as typed or pasted: with quotes around it, or ~ for the home folder."""
    p = path.strip()
    if len(p) > 1 and p[0] == p[-1] and p[0] in "\"'":
        p = p[1:-1]
    p = os.path.expanduser(p)
    if not p or not os.path.isabs(p):
        raise ValueError(_("Bitte den ganzen Pfad des Ordners angeben, z.B. {example}.",
                           example=r"E:\Brightway3" if sys.platform == "win32" else "/Volumes/Disk/Brightway3"
                           if sys.platform == "darwin" else "/media/disk/Brightway3"))
    return os.path.abspath(p)


def listing(path: str) -> dict:
    """The folders in a folder, those with Brightway projects marked."""
    p = _clean(path)
    home = _same(p, str(Path.home()))
    try:
        names = sorted((e.name for e in os.scandir(p) if not e.name.startswith((".", "$")) and _is_dir(e)), key=str.casefold)
    except PermissionError:
        raise ValueError(_("LCA Wrench darf den Ordner «{path}» nicht lesen.", path=p))
    except OSError:
        raise ValueError(_("Den Ordner «{path}» gibt es nicht. Ist die Festplatte verbunden?", path=p))
    parent = os.path.dirname(p)
    here = _describe(p)
    # in a Brightway folder each folder is a project: nothing to go into
    inside = [] if here["projects"] is not None else names[:500]
    return {**here, "parent": None if parent == p else parent, "is_project": is_project(p),
            "folders": [{"path": os.path.join(p, n), "name": n,
                         "projects": None if home and n in _PRIVATE else count(os.path.join(p, n))} for n in inside]}


def _is_dir(entry: os.DirEntry) -> bool:
    try:
        return entry.is_dir()
    except OSError:
        return False


# ---------- choosing another folder ----------

def _check(path: str) -> None:
    """Say what is wrong with a folder before anything changes."""
    if not os.path.isdir(path):
        raise ValueError(_("Den Ordner «{path}» gibt es nicht. Ist die Festplatte verbunden?", path=path))
    if not has_projects(path):
        parent, inner = os.path.dirname(path), os.path.join(path, NEW_NAME)
        if is_project(path) and has_projects(parent):
            raise ValueError(_("«{name}» ist ein einzelnes Projekt. Wähle den Ordner darüber: {path}",
                               name=os.path.basename(path), path=parent))
        if has_projects(inner):
            raise ValueError(_("Die Projekte liegen eine Ebene tiefer. Wähle diesen Ordner: {path}", path=inner))
        raise ValueError(_("In «{path}» liegt kein Brightway-Ordner: Die Datei projects.db fehlt. Beim Kopieren gehört der "
                           "ganze Ordner «Brightway3» dazu, nicht nur einzelne Projekte.", path=path))
    if count(path) is None:
        raise ValueError(_("Die Projektliste in «{path}» (projects.db) lässt sich nicht lesen.", path=path))
    _check_writable(path)


def _check_writable(path: str) -> None:
    try:
        with tempfile.TemporaryFile(dir=path):
            pass
    except OSError:
        raise ValueError(_("In «{path}» kann LCA Wrench nicht schreiben. Brightway braucht das auch zum Lesen von Projekten. "
                           "Festplatten im Windows-Format NTFS sind auf dem Mac schreibgeschützt.", path=path))


def _new_folder(path: str) -> str:
    """Where a new Brightway folder goes: into the folder itself when it is empty, else into a new one in it."""
    if not os.path.isdir(path):
        raise ValueError(_("Den Ordner «{path}» gibt es nicht. Ist die Festplatte verbunden?", path=path))
    if has_projects(path) or is_project(path):
        raise ValueError(_("In «{path}» liegen schon Brightway-Projekte.", path=path))
    target = path if not os.listdir(path) else os.path.join(path, NEW_NAME)
    if os.path.exists(target) and (not os.path.isdir(target) or os.listdir(target)):
        raise ValueError(_("«{path}» gibt es schon.", path=target))
    _check_writable(path)
    return target


def _opens(path: str) -> None:
    """Let Brightway open the folder in a process of its own, before the choice is kept: a folder it cannot open would
    otherwise keep LCA Wrench from starting. Brightway also brings an older project list up to date here."""
    env = {k: v for k, v in os.environ.items() if k != VARIABLE}
    if not _same(path, standard()):
        env[VARIABLE] = path
    try:
        r = subprocess.run([sys.executable, "-c", "import bw2data"], env=env, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=120, errors="replace")
    except subprocess.TimeoutExpired:
        raise ValueError(_("Brightway kann den Ordner «{path}» nicht öffnen: {error}", path=path, error="timeout"))
    if r.returncode:
        lines = [x for x in r.stderr.splitlines() if x.strip()]
        log.warning("Brightway cannot open %s:\n%s", path, r.stderr)
        raise ValueError(_("Brightway kann den Ordner «{path}» nicht öffnen: {error}", path=path,
                           error=lines[-1].strip() if lines else r.returncode))


def choose(path: str, create: bool = False, busy=lambda: None) -> str:
    """Check a folder and keep it as the one to work in from the next start on (restart). create: make a new, empty
    Brightway folder there. The same folder again is right when it had gone ("Try again"). busy says what would be lost
    with this server; asked before and after the check, which takes a few seconds."""
    if FIXED:
        raise ValueError(_("Auf diesem Server ist der Brightway-Ordner fest."))
    if not _choosing.acquire(blocking=False):
        raise ValueError(_("LCA Wrench wechselt den Ordner schon."))
    try:
        if why := busy():
            raise ValueError(why)
        p = _clean(path)
        if create:
            p = _new_folder(p)
            made = not os.path.isdir(p)
            os.makedirs(p, exist_ok=True)
            try:
                _opens(p)
            except ValueError:
                if made:
                    shutil.rmtree(p, ignore_errors=True)
                raise
        else:
            if _same(p, current()) and not gone():
                raise ValueError(_("LCA Wrench arbeitet schon in diesem Ordner."))
            if not _same(p, standard()):  # the standard folder may not be there yet: Brightway makes it
                _check(p)
            _opens(p)
        if why := busy():
            raise ValueError(why)
        saved = _load()
        recent = [x for x in (p, current(), *saved.get("recent", [])) if isinstance(x, str)]
        kept: list[str] = []
        for x in recent:
            if not _same(x, standard()) and not any(_same(x, k) for k in kept):
                kept.append(x)
        _save({**saved, "folder": None if _same(p, standard()) else p, "env": ENV, "recent": kept[:RECENT]})
        log.info("Brightway folder chosen: %s", p)
        return p
    finally:
        _choosing.release()


# ---------- starting again ----------

def restart() -> None:
    """Start the server again, as it was started; called once it has shut down and its port is free. Never returns."""
    env = {k: v for k, v in os.environ.items() if k != VARIABLE}
    if ENV:
        env[VARIABLE] = ENV  # as given at the first start: the new process decides afresh (apply)
    env["LCA_WRENCH_RESTARTED"] = "1"  # the page is open already (__main__)
    if MISSING:
        shutil.rmtree(os.environ[VARIABLE], ignore_errors=True)  # the temporary folder: exec runs no atexit
    logging.shutdown()
    cmd = [sys.executable, *sys.orig_argv[1:]]
    if os.environ.get(SUPERVISED):
        os._exit(RESTART_CODE)
    if sys.platform == "win32":
        os._exit(_supervise(cmd, env))
    os.execve(sys.executable, cmd, env)  # the same process and window, a new program


def _supervise(cmd: list[str], env: dict) -> int:
    """Windows cannot replace a running program: this process stays, starts the new one and waits for it. Only for a
    server not started with "Start LCA Wrench.cmd", which starts it again itself."""
    while True:
        code = subprocess.run(cmd, env={**env, SUPERVISED: "1"}).returncode
        if code != RESTART_CODE:
            return code


apply()
