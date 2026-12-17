"""FastAPI layer: thin JSON wrapper around the service modules plus the static UI.

Desktop mode: runs only on 127.0.0.1. Requests with a foreign Host header are
rejected so that websites in the browser cannot talk to the local API (DNS
rebinding), and so are requests another website sends from the browser
(cross-site: Origin or Sec-Fetch-Site), which could otherwise trigger simple
POSTs such as a copy.

Server mode (a worker of lca_wrench/server/, see serverctx.py): listens on a
Unix socket only the gateway reaches, and answers only requests that carry the
worker's secret. The gateway checks login, session, CSRF token and origin.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import threading
import uuid
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote, urlsplit

import bw2data as bd
from bw2data.backends.schema import ExchangeDataset
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from . import (beispiel, crosswalk, ecoinvent, excel, factor_files, glam, hestia, i18n, imports, lcia_methods, method_editor,
               montecarlo, opendata, overview, params, relink, reproject, serverctx, spatial, unit_tables, versions)
from .server import templates
from . import models as mdl
from . import service as s
from . import setups as cs
from .i18n import _

STATIC = Path(__file__).parent / "static"
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}

START_PROJECT = os.environ.get("LCA_WRENCH_PROJECT")

# LCA_WRENCH_LOG: a file for errors (the Mac start script sets it), so a problem on someone else's computer can be sent along
if os.environ.get("LCA_WRENCH_LOG"):
    _handler = logging.FileHandler(os.environ["LCA_WRENCH_LOG"], encoding="utf-8")
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    for _name in ("lca_wrench", "uvicorn.error"):
        logging.getLogger(_name).addHandler(_handler)
    logging.getLogger("lca_wrench").setLevel(logging.INFO)
log = logging.getLogger("lca_wrench")


def _warm_up():
    """Open the start project and build the matrix cache so the first click is fast."""
    with s.LOCK:
        version = Path(__file__).parent.parent / "VERSION"
        log.info("Start, version %s, Brightway folder %s, bw2data %s, bw2calc %s",
                 version.read_text().strip() if version.is_file() else "?", bd.projects._base_data_dir,
                 bd.__version__, getattr(__import__("bw2calc"), "__version__", "?"))
        start = s.open_start_project(START_PROJECT)
        if not start:
            return  # the user chooses a project on the start page
        try:
            st = s.state()
            if st["default_method"]:
                mdl.system().bg.unit_scores(tuple(st["default_method"]))
        except ValueError:
            pass
        except Exception:  # state() reports it to the UI; here only the log
            log.exception("Preparing %s failed", start)
        s.acknowledge()


@asynccontextmanager
async def lifespan(_app):
    threading.Thread(target=_warm_up, daemon=True).start()
    yield


app = FastAPI(title="LCA Wrench", docs_url=None, redoc_url=None, lifespan=lifespan)


@app.middleware("http")
async def local_only(request: Request, call_next):
    if serverctx.TOKEN:
        return await from_gateway(request, call_next)
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
    if host not in ALLOWED_HOSTS:
        return JSONResponse({"detail": _("Nur lokal erreichbar.")}, status_code=403)
    origin = request.headers.get("origin")
    unsafe = request.method not in ("GET", "HEAD", "OPTIONS")
    # Origin must be this server itself (scheme, host and port): another local port, e.g. a dev server or another
    # tool on 127.0.0.1, is another site. "null" (sandboxed frames, file:// pages) may not change anything.
    foreign = origin and (origin == "null" and unsafe or origin != "null" and (
        urlsplit(origin).hostname not in ALLOWED_HOSTS or urlsplit(origin).netloc != request.headers.get("host")))
    # Changes need the UI's own header: a page elsewhere cannot set it without a CORS preflight, which this server
    # never answers. Covers browsers that send neither Origin nor Sec-Fetch-Site (e.g. Safari before 16.4).
    if request.headers.get("sec-fetch-site") == "cross-site" or foreign or (
            unsafe and request.headers.get("x-lca-wrench") != "1"):
        return JSONResponse({"detail": _("Nur lokal erreichbar.")}, status_code=403)
    return await call_next(request)


async def from_gateway(request: Request, call_next):
    """Server mode: only the gateway, with this worker's secret; it says who is asking and in which role."""
    if not hmac.compare_digest(request.headers.get("x-lca-wrench-worker", "").encode("utf-8", "surrogateescape"),
                               serverctx.TOKEN.encode("utf-8")):
        return JSONResponse({"detail": _("Nur über die Anmeldung des Servers erreichbar.")}, status_code=403)
    role = request.headers.get("x-lca-wrench-role") or "owner"
    serverctx.USER.set(request.headers.get("x-lca-wrench-user"))
    serverctx.ROLE.set(role)
    serverctx.WORKSPACE.set(request.headers.get("x-lca-wrench-workspace"))
    writes = serverctx.changes_data(request.method, request.url.path)
    if writes and role == "viewer":  # the gateway refuses these already; this is the second lock
        return JSONResponse({"detail": _("Du kannst dieses Teamprojekt nur ansehen, nicht ändern.")}, status_code=403)
    response = await call_next(request)
    if writes and serverctx.FIXED_PROJECT and response.status_code < 400:
        serverctx.note_write()
    return response


@app.middleware("http")
async def revalidate_ui(request: Request, call_next):
    """The UI files are checked with the server on every load (cheap: 304 when unchanged), so that after an
    update the browser never mixes old and new JavaScript modules from its cache."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"  # the versioned /ui/ files set their own (immutable)
    return response


@app.middleware("http")
async def language(request: Request, call_next):
    """Messages in the language of the UI (registered last, so it runs first)."""
    lang = request.headers.get("x-lang") or request.query_params.get("lang")
    i18n.LANG.set(lang if lang in ("de", "en") else i18n.DEFAULT)
    return await call_next(request)


# what works before a project is open: the state, choosing a project, copying one
_WITHOUT_PROJECT = {s.state, s.poll, s.set_project, s.copy_project_files, s.copy_older_project, imports.create_project,
                    imports.start, templates.install}


def run(fn, *args, **kwargs):
    with s.LOCK:
        try:
            s.sync_external()
            if fn not in _WITHOUT_PROJECT and not s.project_open():
                raise HTTPException(409, _("Bitte zuerst oben ein Projekt wählen."))
            try:
                out = fn(*args, **kwargs)
                return _viewer(fn, out) if serverctx.read_only() else out
            finally:
                s.acknowledge()
        except s.ReadOnlyError as e:
            raise HTTPException(409, str(e))
        except montecarlo.Busy as e:
            raise HTTPException(429, str(e))
        except (KeyError, bd.errors.UnknownObject, ExchangeDataset.DoesNotExist) as e:
            raise HTTPException(404, str(e).strip("'\"") or _("Nicht gefunden."))
        except ValueError as e:
            raise HTTPException(400, str(e))


def _viewer(fn, out):
    """A viewer of a team project gets the same answers with nothing marked as editable, so the page offers no edits."""
    if fn is s.state and isinstance(out, dict):
        out = {**out, "databases": [{**d, "writable": False} for d in out.get("databases", [])], "example_available": False}
    elif fn is s.activity and isinstance(out, dict):
        out = {**out, "editable": False, "edit_mode": None}
    return out


# ---------- request bodies ----------

class ProjectIn(BaseModel):
    name: str
    rebuild: bool = False  # open it even though Brightway converts it on opening


class ActIn(BaseModel):
    id: str  # Brightway ids are 64-bit, too large for JavaScript numbers
    method: list[str]


class CalcIn(ActIn):
    amount: float = Field(1.0, gt=0)


class SingleScoreIn(BaseModel):
    id: str
    amount: float = Field(1.0, gt=0)
    set: str  # an id from /api/singlescore/sets
    weighting: str | None = None  # ReCiPe: another weighting set than the perspective's default


class GraphIn(CalcIn):
    cutoff: float = Field(0.01, ge=0, le=0.5)
    depth: int = Field(4, ge=1, le=8)
    root: str | None = None  # a process in the product's tree: the tree starts there
    root_amount: float = 1.0  # its amount on that branch (negative for a credit)


class SankeyIn(CalcIn):
    cutoff: float = Field(0.02, ge=0.001, le=0.5)
    max_nodes: int = Field(40, ge=2, le=150)


class InvIn(BaseModel):
    id: str
    amount: float = Field(1.0, gt=0)
    method: list[str] | None = None


class ClimateTimeIn(CalcIn):
    horizon: int = Field(100, ge=1, le=500)  # years
    fixed: bool = True  # one end year for all emissions (Levasseur), else the horizon counts from each emission
    start_year: int | None = Field(None, ge=1800, le=2500)


class FuIn(BaseModel):
    id: str
    amount: float


class ResultsIn(BaseModel):
    fus: list[FuIn] = Field(..., min_length=1, max_length=60)
    methods: list[list[str]] = Field(..., min_length=1, max_length=200)


BigId = int | str  # Brightway ids are 64-bit; JavaScript sends them as strings


class EditIn(BaseModel):
    exchange: BigId
    amount: float


class UndoIn(BaseModel):
    exchange: BigId


class CompareItem(BaseModel):
    project: str
    id: str
    amount: float = Field(1.0, gt=0)
    background: list[str] | None = None  # background databases to calculate it with (None: as chosen in the project)


class BackgroundIn(BaseModel):
    mode: str
    databases: list[str] = []


class CompareIn(BaseModel):
    items: list[CompareItem]
    method: list[str]


class FlowmapIn(BaseModel):
    enabled: bool


class ResolutionIn(BaseModel):
    methods: list[list[str]] = Field(default_factory=list, max_length=5000)


class NameIn(BaseModel):
    name: str


class DbIn(NameIn):
    several_products: bool = False  # stored as in the Activity Browser 3


class ProductIn(BaseModel):
    id: str  # the process
    name: str
    unit: str = "unit"
    amount: float = 1.0


class PropertyIn(BaseModel):
    id: str  # a product (set) or the process (add, delete)
    label: str
    amount: float = 1.0
    unit: str = ""
    normalize: bool = True


class ProcessIn(BaseModel):
    database: str
    name: str
    unit: str = "unit"
    location: str = "CH"
    product: str | None = None
    comment: str = ""
    lat: float | None = None  # the point set on the map (WGS84)
    lon: float | None = None


class CopyIn(BaseModel):
    id: str
    database: str


class ProcessUpdateIn(BaseModel):
    id: str
    fields: dict[str, str | float | None]  # coordinates as numbers, or None to remove them


class IdIn(BaseModel):
    id: str


class AllocationIn(BaseModel):
    id: str
    strategy: str
    manual: dict[str, float] | None = None  # {product id: share}, for "manual"


class ExchangeAddIn(BaseModel):
    id: str
    input: str
    amount: float = 1.0
    kind: str | None = None


class ExchangeUpdateIn(BaseModel):
    exchange: BigId
    amount: float | None = None
    kind: str | None = None


class UncertaintyIn(BaseModel):
    exchange: BigId
    spec: dict | None = None


class TimingIn(BaseModel):
    exchange: BigId
    delay: float | None = 0  # years after the process
    spread: float | None = 0  # years over which it is spread evenly


class ExchangeIn(BaseModel):
    exchange: BigId


class JournalUndoIn(BaseModel):
    n: int | None = None


class ReprojectIn(BaseModel):
    database: str
    location: str = Field(..., min_length=1, max_length=80)
    scope: str = Field("electricity", pattern="^(electricity|all)$")
    name: str | None = Field(None, max_length=120)
    databases: list[str] | None = Field(None, max_length=200)  # several models moved together
    lat: float | None = Field(None, ge=-90, le=90)  # a point for the processes of the copy (picked on the map)
    lon: float | None = Field(None, ge=-180, le=180)


class CategoriesIn(BaseModel):
    id: str
    amount: float = Field(1.0, gt=0)
    families: list[str] = Field(..., min_length=1, max_length=2)  # ["*"]: all methods
    topic: str | None = Field(None, max_length=40)


class ExportResultIn(CalcIn):
    families: list[str] | None = Field(None, max_length=4)
    topic: str | None = Field(None, max_length=40)
    format: str = Field("xlsx", pattern="^(csv|xlsx)$")


class ExportSetupIn(ResultsIn):
    name: str = Field("LCA Wrench", max_length=120)
    format: str = Field("xlsx", pattern="^(csv|xlsx)$")


class MonteCarloIn(ResultsIn):
    n: int = Field(500, ge=1, le=10000)
    seed: int | None = None
    workers: int | None = Field(None, ge=1, le=16)


class SensitivityIn(BaseModel):
    id: str
    amount: float = Field(1.0, gt=0)
    method: list[str]
    n: int = Field(300, ge=20, le=5000)
    seed: int | None = None
    workers: int | None = Field(None, ge=1, le=16)


class SetupIn(BaseModel):
    name: str
    old_name: str | None = None
    fus: list[FuIn] = Field(default_factory=list, max_length=60)
    methods: list[list[str]] = Field(default_factory=list, max_length=200)


class MethodIn(BaseModel):
    method: list[str] = Field(..., min_length=1, max_length=12)


class MethodFactorsIn(MethodIn):
    q: str = Field("", max_length=200)
    offset: int = Field(0, ge=0)
    limit: int = Field(method_editor.LIMIT, ge=1, le=5000)
    fu: FuIn | None = None  # a product: its score with this method comes along


Location = str | list[str | int] | None  # a code, or a spatial unit [geocollection, id]; None: the normal factor


class MethodFactorIn(MethodIn):
    flow: str
    location: Location = None
    factor: float


class MethodFactorDeleteIn(MethodIn):
    flow: str
    location: Location = None
    whole: bool = False  # the flow with its factors by location


class MethodUpdateIn(MethodIn):
    name: list[str] | None = Field(None, max_length=12)
    unit: str | None = Field(None, max_length=120)


class MethodExportIn(MethodIn):
    format: str = Field("csv", pattern="^(csv|xlsx)$")


def _method(m: list[str]) -> tuple:
    t = tuple(m)
    if t not in bd.methods:
        raise HTTPException(404, _("Diese Wirkungsmethode gibt es in diesem Projekt nicht."))
    return t


# ---------- project and data ----------

@app.get("/api/poll")
def get_poll():
    return run(s.poll)


@app.get("/api/state")
def get_state():
    return run(s.state)


@app.post("/api/project")
def post_project(body: ProjectIn):
    run(s.set_project, body.name, body.rebuild)
    return run(s.state)


@app.post("/api/project/copy")
def post_project_copy(body: ProjectIn):
    """A test copy of a project (any format): the original is only read. Can take minutes (ecoinvent)."""
    return {"project": run(s.copy_project_files, body.name), "state": run(s.state)}


@app.post("/api/project/copy-older")
def post_project_copy_older(body: ProjectIn):
    """A Brightway 2 project (Activity Browser 2): copy it and convert only the copy. Can take minutes (ecoinvent)."""
    return {"project": run(s.copy_older_project, body.name), "state": run(s.state)}


@app.post("/api/project/new")
def post_project_new(body: ProjectIn):
    """A new, empty project, then opened."""
    return {"project": run(imports.create_project, body.name), "state": run(s.state)}


# ---------- importing data: BAFU 2026, ecoinvent (background jobs) ----------

class ImportIn(BaseModel):
    name: str = Field(max_length=100)
    source: str
    version: str = ""
    system_model: str = ""
    username: str | None = Field(default=None, max_length=200)
    password: str | None = Field(default=None, max_length=200)
    remember: bool = False
    lci_path: str | None = Field(default=None, max_length=1000)
    lcia_path: str | None = Field(default=None, max_length=1000)
    add: bool = False  # one more database in the open project
    # premise
    source_db: str | None = None
    model: str | None = None
    pathway: str | None = None
    years: list[int] = []
    key: str | None = Field(default=None, max_length=200)
    # EXIOBASE, REX, HESTIA
    path: str | None = Field(default=None, max_length=1000)
    link: str | None = Field(default=None, max_length=200)  # HESTIA onto this background, by a shipped link table
    variant: str | None = Field(default=None, max_length=40)  # HESTIA: "pef" or "original", the published file chosen
    download: bool = False  # HESTIA: the prepared file LCA Wrench publishes, downloaded, instead of `path`
    biosphere: str | None = None
    db_name: str | None = Field(default=None, max_length=200)
    system: str = "pxp"
    year: int | None = None


class LoginIn(BaseModel):
    username: str | None = Field(default=None, max_length=200)
    password: str | None = Field(default=None, max_length=200)


@app.get("/api/import/options")
def get_import_options():
    return imports.options()  # takes the lock itself, briefly: an import may hold it for long


@app.post("/api/import/start")
def post_import_start(body: ImportIn):
    """Starts the import into a new or empty project; follow it with /api/import/status. ecoinvent takes 10-30 min."""
    return run(imports.start, body.name, body.source, body.model_dump(exclude={"name", "source"}))


@app.post("/api/import/upload")
async def post_import_upload(request: Request, name: str = "", source: str = ""):
    """An EXIOBASE file IOT_….zip or a REX file Year_….zip chosen in the browser, as the body; with source=hestia a
    prepared HESTIA file (….json.gz). A web page does not get the file's path, so it is streamed into a temporary
    folder (EXIOBASE 0.6 to 1 GB, REX 4.9 GB) and imported from there: the answer's path goes to /api/import/start
    (imports.upload_folder)."""
    fname = Path(name.replace("\\", "/")).name
    prepared = source == "hestia"
    if prepared and not fname.lower().endswith((".json.gz", ".json", ".gz")):
        raise HTTPException(400, _("Bitte die vorbereitete HESTIA-Datei wählen (….json.gz)."))
    if not prepared and not fname.lower().endswith(".zip"):
        raise HTTPException(400, _("Bitte die zip-Datei wählen (EXIOBASE: IOT_….zip, REX: Year_….zip), oder den Pfad "
                                   "des ausgepackten Ordners eingeben."))
    try:
        folder = imports.upload_folder()
    except ValueError as e:
        raise HTTPException(409, str(e))
    target, size = folder / fname, 0
    try:
        with open(target, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > imports.MAX_UPLOAD:
                    raise HTTPException(413, _("Die Datei ist zu gross (höchstens {n} MB).",
                                               n=imports.MAX_UPLOAD // (1024 * 1024)))
                f.write(chunk)
        if prepared and not await run_in_threadpool(hestia.looks_like_file, target):
            raise HTTPException(400, _("«{name}» ist weder gzip noch JSON.", name=fname))
        if not prepared and not await run_in_threadpool(zipfile.is_zipfile, target):
            raise HTTPException(400, _("«{name}» ist keine zip-Datei.", name=fname))
    except BaseException:
        imports.drop_upload(str(target))
        raise
    return {"path": str(target), "name": fname, "size": size}


@app.get("/api/import/status")
def get_import_status(id: str | None = None):
    """No lock: answers while the import holds it. Without id: the running import, if any (after a page reload)."""
    try:
        return {"job": imports.status(id)}
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\""))


@app.post("/api/ecoinvent/versions")
def post_ecoinvent_versions(body: LoginIn):
    """Log in at ecoinvent with the user's account and list the releases it may download. Touches no project."""
    if not serverctx.imports_allowed("ecoinvent-account"):
        raise HTTPException(403, _("Auf diesem Server importiert nur die Administration Daten. Neue Projekte entstehen "
                                   "aus den Vorlagen auf der Startseite des Servers."))
    if not ecoinvent.available():
        raise HTTPException(400, _("Für den Import von ecoinvent fehlt das Paket ecoinvent_interface. Installiere "
                                   "LCA Wrench neu (Installationsskript), dann ist es dabei."))
    try:
        return {"versions": ecoinvent.versions(body.username, body.password)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/ecoinvent/guess")
def get_ecoinvent_guess(path: str = ""):
    """Version and system model from the name of a file downloaded from ecoinvent.org."""
    return ecoinvent.guess_from_filename(path)


@app.get("/api/search")
def get_search(q: str = "", loc: str | None = None, limit: int = 60, db: str | None = None, kind: str = "process",
               unit: str | None = None, comp: str | None = None):
    return run(s.search, q, loc or None, min(max(limit, 1), 200), db or None, "flow" if kind == "flow" else "process",
               unit or None, comp or None)


@app.get("/api/search/options")
def get_search_options():
    return run(s.search_options)


@app.post("/api/models/reproject/plan")
def post_reproject_plan(body: ReprojectIn):
    p = run(reproject.plan, body.database, body.location, body.scope)
    return {"target": p["target"], "near": p["near"], "missing": p["missing"],
            "swaps": [{k: v for k, v in x.items() if k != "to"} for x in p["swaps"].values()]}


@app.post("/api/models/reproject")
def post_reproject(body: ReprojectIn):
    point = (body.lat, body.lon) if body.lat is not None and body.lon is not None else None
    if body.databases:
        made = run(reproject.reproject_many, body.databases, body.location, body.scope, point)
        return {**made[0], "made": made, "state": run(s.state)}
    r = run(reproject.reproject, body.database, body.location, body.scope, body.name, None, point)
    return {**r, "made": [r], "state": run(s.state)}


@app.post("/api/categories")
def post_categories(body: CategoriesIn):
    return run(overview.categories, body.id, body.amount, body.families, body.topic or None)


def _download(data: bytes, filename: str, media: str) -> Response:
    return Response(data, media_type=media, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})


@app.post("/api/export/result")
def post_export_result(body: ExportResultIn):
    return _download(*run(overview.export_result, body.id, body.amount, _method(body.method), body.families, body.format,
                            body.topic or None))


@app.post("/api/export/setup")
def post_export_setup(body: ExportSetupIn):
    methods = [_method(m) for m in body.methods]
    return _download(*run(overview.export_setup, body.name, [f.model_dump() for f in body.fus], methods, body.format))


@app.post("/api/activity")
def post_activity(body: ActIn):
    return run(s.activity, body.id, _method(body.method))


# ---------- results ----------

@app.get("/api/singlescore/sets")
def get_singlescore_sets(id: str | None = None):  # noqa: A002 - with a product: does each set cover its flows?
    return run(s.single_score_sets, id)


@app.post("/api/singlescore")
def post_singlescore(body: SingleScoreIn):
    return run(s.single_score, body.id, body.amount, body.set, body.weighting)


@app.post("/api/calc")
def post_calc(body: CalcIn):
    return run(s.calculate, body.id, body.amount, _method(body.method))


@app.post("/api/graph")
def post_graph(body: GraphIn):
    return run(s.graph, body.id, body.amount, _method(body.method), body.cutoff, body.depth, root=body.root,
               root_amount=body.root_amount)


@app.post("/api/sankey")
def post_sankey(body: SankeyIn):
    return run(s.sankey, body.id, body.amount, _method(body.method), body.cutoff, body.max_nodes)


@app.post("/api/methods/resolution")
def post_methods_resolution(body: ResolutionIn):
    """The spatial resolution of methods' factors: global, by country, or by spatial unit (regional.resolution)."""
    return run(s.method_resolutions, [tuple(m) for m in body.methods])


# ---------- own impact methods (method_editor.py) ----------

@app.post("/api/methods/factors")
def post_method_factors(body: MethodFactorsIn):
    """The factors of a method, filtered and a page of them, with a product's score if asked."""
    return run(method_editor.factors, _method(body.method), body.q, body.offset, body.limit,
               body.fu.model_dump() if body.fu else None)


@app.post("/api/methods/copy")
def post_method_copy(body: MethodIn):
    new = run(method_editor.copy, _method(body.method))
    return {"method": new, "state": run(s.state)}


@app.post("/api/methods/factor")
def post_method_factor(body: MethodFactorIn):
    r = run(method_editor.set_factor, _method(body.method), body.flow, body.location, body.factor)
    return {**r, "state": run(s.state)}


@app.post("/api/methods/factor/delete")
def post_method_factor_delete(body: MethodFactorDeleteIn):
    r = run(method_editor.remove_factor, _method(body.method), body.flow, body.location, body.whole)
    return {**r, "state": run(s.state)}


@app.post("/api/methods/update")
def post_method_update(body: MethodUpdateIn):
    r = run(method_editor.update, _method(body.method), body.name, body.unit)
    return {**r, "state": run(s.state)}


@app.post("/api/methods/delete")
def post_method_delete(body: MethodIn):
    r = run(method_editor.delete, _method(body.method))
    return {**r, "state": run(s.state)}


@app.post("/api/methods/export")
def post_method_export(body: MethodExportIn):
    return _download(*run(method_editor.export, _method(body.method), body.format))


@app.post("/api/methods/import")
async def post_method_import(request: Request, method: str, mode: str = "replace", name: str = ""):
    """A factor list (CSV or Excel, the file as the body) into an own method; `method` as JSON."""
    if int(request.headers.get("content-length") or 0) > method_editor.MAX_BYTES:
        raise HTTPException(413, _("Die Datei ist zu gross (höchstens 25 MB)."))
    try:
        m = json.loads(method)
    except ValueError:
        raise HTTPException(400, _("Unbekannte Wirkungsmethode.")) from None
    if not isinstance(m, list) or not all(isinstance(x, str) for x in m):
        raise HTTPException(400, _("Unbekannte Wirkungsmethode."))
    data = await request.body()
    r = await run_in_threadpool(run, method_editor.import_table, _method(m), data, name, mode)
    return {**r, "state": await run_in_threadpool(run, s.state)}


@app.post("/api/map")
def post_map(body: CalcIn):
    """Where the impact of a product arises, by country, for the map of its result (analysis.on_map)."""
    return run(s.result_map, body.id, body.amount, _method(body.method))


@app.post("/api/inventory")
def post_inventory(body: InvIn):
    return run(s.inventory, body.id, body.amount, tuple(body.method) if body.method else None)


@app.post("/api/climate-time")
def post_climate_time(body: ClimateTimeIn):
    """Radiative forcing over the years and dynamic GWP, with the timing of the models' exchanges (climate_time.py)."""
    return run(s.climate_over_time, body.id, body.amount, _method(body.method), body.horizon, body.fixed,
               body.start_year)


@app.post("/api/results")
def post_results(body: ResultsIn):
    methods = [_method(m) for m in body.methods]
    return run(cs.calculate, [f.model_dump() for f in body.fus], methods)


@app.post("/api/verify")
def post_verify(body: ResultsIn):
    methods = [_method(m) for m in body.methods]
    return run(s.verify, [f.model_dump() for f in body.fus], methods)


@app.post("/api/mc/start")
def post_mc_start(body: MonteCarloIn):
    methods = [_method(m) for m in body.methods]
    return run(s.monte_carlo_start, [f.model_dump() for f in body.fus], methods, body.n, body.seed, body.workers)


@app.post("/api/mc/sensitivity")
def post_mc_sensitivity(body: SensitivityIn):
    return run(s.sensitivity_start, {"id": body.id, "amount": body.amount}, _method(body.method), body.n, body.seed, body.workers)


@app.get("/api/mc/status")
def get_mc_status(id: str):
    return run(s.monte_carlo_status, id)


# ---------- working copies and comparison ----------

@app.post("/api/copy")
def post_copy():
    run(s.make_working_copy)
    return run(s.state)


@app.post("/api/edit")
def post_edit(body: EditIn):
    run(s.edit_exchange, int(body.exchange), body.amount)
    return run(s.state)


@app.post("/api/undo")
def post_undo(body: UndoIn):
    run(s.undo_change, int(body.exchange))
    return run(s.state)


@app.post("/api/why")
def post_why(body: CalcIn):
    return run(s.explain_difference, body.id, body.amount, _method(body.method))


class ParamIn(BaseModel):
    scope: str = Field(pattern="^(project|database|activity)$")
    name: str = Field(max_length=80)
    value: str = Field("", max_length=1000)
    database: str | None = None
    activity: str | None = None
    old_name: str | None = None
    view: str | None = None  # the model shown in the Parameter view


class FormulaIn(BaseModel):
    exchange: str
    formula: str = Field("", max_length=1000)


@app.get("/api/params")
def get_params(db: str | None = None):
    return run(params.overview, db or None)


@app.post("/api/params/set")
def post_params_set(body: ParamIn):
    run(params.set_parameter, body.scope, body.name, body.value, body.database, body.activity, body.old_name)
    return {"overview": run(params.overview, body.view or body.database), "state": run(s.state)}


@app.post("/api/params/delete")
def post_params_delete(body: ParamIn):
    run(params.delete_parameter, body.scope, body.name, body.database, body.activity)
    return {"overview": run(params.overview, body.view or body.database), "state": run(s.state)}


@app.post("/api/models/exchange/formula")
def post_exchange_formula(body: FormulaIn):
    run(params.set_exchange_formula, int(body.exchange), body.formula)
    return run(s.state)


class VersionsIn(BaseModel):
    id: str
    amount: float = Field(1.0, gt=0)
    method: list[str]
    project: str
    database: str


@app.get("/api/versions/targets")
def get_versions_targets(project: str):
    return run(versions.targets, project)


@app.post("/api/versions")
def post_versions(body: VersionsIn):
    return run(versions.compare, int(body.id), body.amount, _method(body.method), body.project, body.database)


@app.get("/api/versions/detail")
def get_versions_detail(k: int):
    return run(versions.detail, k)


# ---------- the same product with another background database (BAFU <-> ecoinvent) ----------

class CrosswalkIn(VersionsIn):
    target_method: list[str] | None = None


class CrosswalkTraceIn(BaseModel):
    source_id: str
    target_code: str
    scale_a: float
    scale_b: float
    method: list[str]
    project: str
    database: str
    target_method: list[str]


class CrosswalkSearchIn(BaseModel):
    project: str
    database: str
    q: str = Field(max_length=200)
    unit: str | None = None
    location: str | None = Field(None, max_length=80)


class CrosswalkChoiceIn(BaseModel):
    source_database: str
    source_code: str
    target_database: str
    target_code: str | None = None
    reset: bool = False
    price: float | None = None  # euro per unit of the product, for a sector of an input-output table


class CrosswalkConfirmIn(BaseModel):
    source_database: str
    target_database: str
    pairs: list[dict]


class MoveIn(BaseModel):
    """A model moved to another background database (relink.py): the product's model, with the models it uses."""
    model: str
    target: str
    project: str | None = None  # the project of the comparison: the target must be in the current one
    together: bool = True
    id: BigId | None = None  # the product of the comparison, to check the copy against it
    amount: float = Field(1.0, gt=0)
    method: list[str] | None = None
    target_method: list[str] | None = None


@app.get("/api/crosswalk/targets")
def get_crosswalk_targets(project: str):
    return run(crosswalk.targets, project)


@app.post("/api/crosswalk")
def post_crosswalk(body: CrosswalkIn):
    return run(crosswalk.compare, int(body.id), body.amount, _method(body.method), body.project, body.database,
               body.target_method)


@app.post("/api/crosswalk/trace")
def post_crosswalk_trace(body: CrosswalkTraceIn):
    return run(crosswalk.trace, int(body.source_id), body.target_code, body.scale_a, body.scale_b, _method(body.method),
               body.project, body.database, body.target_method)


@app.post("/api/crosswalk/search")
def post_crosswalk_search(body: CrosswalkSearchIn):
    return run(crosswalk.search, body.project, body.database, body.q, body.unit, body.location or None)


@app.post("/api/crosswalk/choose")
def post_crosswalk_choose(body: CrosswalkChoiceIn):
    run(crosswalk.choose, body.source_database, body.source_code, body.target_database, body.target_code, body.reset,
        body.price)
    return {"ok": True}


@app.post("/api/crosswalk/confirm")
def post_crosswalk_confirm(body: CrosswalkConfirmIn):
    return {"saved": run(crosswalk.confirm_all, body.source_database, body.target_database, body.pairs)}


@app.post("/api/crosswalk/move/plan")
def post_crosswalk_move_plan(body: MoveIn):
    return run(relink.plan, body.model, body.target, body.project, body.together)


@app.post("/api/crosswalk/move")
def post_crosswalk_move(body: MoveIn):
    method = _method(body.method) if body.method else None
    r = run(relink.move, body.model, body.target, body.project, body.together,
            int(body.id) if body.id is not None else None, body.amount, method, body.target_method)
    return {**r, "state": run(s.state)}


@app.get("/api/crosswalk/export")
def get_crosswalk_export(source_database: str, target_database: str):
    data = run(crosswalk.export_mapping, source_database, target_database)
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", data["name"]) + ".json"
    return Response(json.dumps(data, indent=1, ensure_ascii=False), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.post("/api/crosswalk/import")
async def post_crosswalk_import(request: Request, source_database: str, target_database: str):
    if int(request.headers.get("content-length") or 0) > excel.MAX_BYTES:
        raise HTTPException(413, _("Die Datei ist zu gross (höchstens 25 MB)."))
    data = await request.body()
    return {"saved": run(crosswalk.import_mapping, source_database, target_database, data)}


@app.post("/api/background")
def post_background(body: BackgroundIn):
    return run(s.set_background, body.mode, body.databases)


@app.post("/api/background/remove")
def post_background_remove(body: NameIn):
    return run(s.remove_background, body.name)


@app.post("/api/completion")
def post_completion(body: FlowmapIn):
    """Completed factors for sub-compartments (completion.py): on or off."""
    return run(s.set_completion, body.enabled)


class MethodIn(BaseModel):
    method: list[str]


@app.post("/api/completion/factors")
def post_completion_factors(body: MethodIn):
    return run(s.completed_factors, tuple(body.method))


@app.post("/api/regional")
def post_regional(body: FlowmapIn):
    """Factors that depend on the location of the activity (regional.py): on or off."""
    return run(s.set_regional, body.enabled)


@app.post("/api/regional/factors")
def post_regional_factors(body: MethodIn):
    """Every factor by location of a method: flow, location, factor, normal factor, source."""
    return run(s.regional_factors, tuple(body.method))


@app.post("/api/regional/load")
async def post_regional_load(request: Request, name: str = ""):
    """Load the JRC's EF 3.1 workbook (the user's own copy, sent as the body) and keep its factors by location."""
    if int(request.headers.get("content-length") or 0) > factor_files.MAX_BYTES:
        raise HTTPException(413, _("Die Datei ist zu gross (höchstens {n} MB).", n=factor_files.MAX_BYTES // (1024 * 1024)))
    data = await request.body()
    try:  # reading the workbook takes a minute and needs no project: outside the lock, so the app stays usable
        table = await run_in_threadpool(factor_files.read_ef, data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    entry = run(factor_files.store, table, name or "EF", hashlib.sha256(data).hexdigest())
    return {**entry, "state": run(s.state)}


@app.post("/api/regional/unload")
def post_regional_unload(body: NameIn):
    """Remove a loaded file with factors by location."""
    return run(s.unload_factor_file, body.name)


@app.post("/api/regional/layer")
async def post_regional_layer(request: Request, name: str = ""):
    """Load a file of the universal regionalization layer (the user's copy, as the body): the shapefile zip, the
    description workbook, or the whole dataset as one zip (spatial.py)."""
    if int(request.headers.get("content-length") or 0) > spatial.MAX_BYTES:
        raise HTTPException(413, _("Die Datei ist zu gross (höchstens {n} MB).", n=spatial.MAX_BYTES // (1024 * 1024)))
    data = await request.body()
    try:  # reading takes up to half a minute and needs no project: outside the lock
        parts = await run_in_threadpool(spatial.read, data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {**run(s.store_layer, parts, name or "layer", hashlib.sha256(data).hexdigest()), "state": run(s.state)}


@app.post("/api/glam/load")
async def post_glam_load(request: Request, name: str = ""):
    """Load a GLAM workbook of toxicity (public or researcher; the user's copy, as the body) and write the GLAM
    methods into the open project (glam.py)."""
    if int(request.headers.get("content-length") or 0) > glam.MAX_BYTES:
        raise HTTPException(413, _("Die Datei ist zu gross (höchstens {n} MB).", n=glam.MAX_BYTES // (1024 * 1024)))
    data = await request.body()
    try:  # reading takes one to two minutes and needs no project: outside the lock
        table = await run_in_threadpool(glam.read, data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {**run(s.store_glam, table, name or "GLAM", hashlib.sha256(data).hexdigest()), "state": run(s.state)}


@app.post("/api/units/load")
async def post_units_load(request: Request, name: str = ""):
    """Load a table of factors by spatial unit (the user's file, as the body; streamed to disk, as the PM table of
    the universal layer is some 600 MB) and write its methods into the open project (unit_tables.py)."""
    unit_tables.folder().mkdir(parents=True, exist_ok=True)
    tmp = unit_tables.folder() / f"upload-{uuid.uuid4().hex}{Path(name).suffix.lower() or '.tmp'}"
    digest, size = hashlib.sha256(), 0
    try:
        with open(tmp, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > unit_tables.MAX_BYTES:
                    raise HTTPException(413, _("Die Datei ist zu gross (höchstens {n} MB).",
                                               n=unit_tables.MAX_BYTES // (1024 * 1024)))
                digest.update(chunk)
                f.write(chunk)
        try:  # reading needs no project: outside the lock
            table = await run_in_threadpool(unit_tables.read, tmp, name)
        except ValueError as e:
            raise HTTPException(400, str(e))
    finally:
        tmp.unlink(missing_ok=True)
    return {**run(s.store_units, table, name or "table", digest.hexdigest()), "state": run(s.state)}


@app.post("/api/units/write")
def post_units_write():
    return {**run(s.write_units), "state": run(s.state)}


@app.post("/api/units/unload")
def post_units_unload(body: NameIn):
    return run(s.unload_units, body.name)


@app.get("/api/opendata")
def get_opendata():
    """The open data for regionalized assessment LCA Wrench can download, with their state (opendata.py)."""
    return opendata.catalogue()


@app.post("/api/opendata/download")
def post_opendata_download(body: NameIn):
    """Download a source from its repository and load it, in the background; follow it with /api/opendata/status.
    Not under the lock: the download stores and writes into the open project under it when it gets there."""
    try:
        return {"job": opendata.start(body.name)}
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\""))
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.post("/api/opendata/download-all")
def post_opendata_download_all():
    """Download and load every source not loaded yet, one after the other (the layer first), as one job."""
    try:
        return {"job": opendata.start_all()}
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.get("/api/opendata/status")
def get_opendata_status():
    return {"job": opendata.status()}


@app.post("/api/glam/write")
def post_glam_write():
    return {**run(s.write_glam), "state": run(s.state)}


# ---------- the common methods of ecoinvent's LCIA implementation, as bw2io ships it (lcia_methods.py) ----------

class FamiliesIn(BaseModel):
    families: list[str] = Field(..., min_length=1, max_length=100)


@app.get("/api/lcia-methods")
def get_lcia_methods():
    return run(lcia_methods.catalog)


@app.post("/api/lcia-methods/write")
def post_lcia_methods_write(body: FamiliesIn):
    return {"written": run(lcia_methods.write, body.families), "state": run(s.state)}


@app.post("/api/lcia-methods/remove")
def post_lcia_methods_remove(body: FamiliesIn):
    return {"removed": run(lcia_methods.remove, body.families), "state": run(s.state)}


@app.post("/api/glam/unload")
def post_glam_unload(body: NameIn):
    return run(s.unload_glam, body.name)


@app.post("/api/regional/layer/unload")
def post_regional_layer_unload():
    return run(s.unload_layer)


@app.post("/api/regional/points")
def post_regional_points(body: FlowmapIn):
    """Processes with coordinates: factors of their spatial unit (on) or of their location code (off)."""
    return run(s.set_points, body.enabled)


@app.get("/api/regional/unit")
def get_regional_unit(lat: float, lon: float, outline: bool = False):
    """The spatial unit at a point (WGS84) with its country, ecoregion, watershed, marine ecoregion, fishing area; with
    outline=true also its rings ([lon, lat]), for the map."""
    return run(s.unit_at, lat, lon, outline)


@app.get("/api/regional/map")
def get_regional_map(west: float, south: float, east: float, north: float, width: int = 960, height: int = 480):
    """The land units of the regionalization layer in a view, as SVG paths in pixels, one per country."""
    return run(s.layer_map, west, south, east, north, width, height)


@app.get("/api/places/search")
def get_places_search(q: str = Query("", max_length=200)):
    """Places for a name, an address or a postcode, from OpenStreetMap's Nominatim, once allowed (geocode.py)."""
    return run(s.places_search, q)


@app.get("/api/places/reverse")
def get_places_reverse(lat: float, lon: float):
    """The address at a point (municipality, postcode, state, country), from Nominatim, once allowed."""
    return run(s.places_reverse, lat, lon)


@app.post("/api/places/online")
def post_places_online(body: FlowmapIn):
    """Allow or forbid the place search at OpenStreetMap."""
    return run(s.set_places_online, body.enabled)


@app.get("/api/regional/bounds")
def get_regional_bounds(code: str):
    return run(s.layer_bounds, code)


@app.post("/api/compare")
def post_compare(body: CompareIn):
    return run(s.compare, [i.model_dump() for i in body.items], tuple(body.method))


@app.post("/api/flowmap")
def post_flowmap(body: FlowmapIn):
    """Factors across flow lists through the flow mapping (flowmap.py): on or off."""
    return run(s.set_flowmap, body.enabled)


# ---------- own models ----------

@app.get("/api/models/processes")
def get_model_processes(db: str):
    return run(mdl.list_processes, db)


@app.post("/api/models/db")
def post_model_db(body: DbIn):
    run(mdl.create_database, body.name, body.several_products)
    return run(s.state)


@app.get("/api/models/export")
def get_model_export(db: str):
    data, filename = run(excel.export_model, db)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})


@app.post("/api/models/import")
async def post_model_import(request: Request, name: str | None = None):
    if int(request.headers.get("content-length") or 0) > excel.MAX_BYTES:  # before reading it all into memory
        raise HTTPException(413, _("Die Datei ist zu gross (höchstens 25 MB)."))
    data = await request.body()
    r = run(excel.import_model, data, name)
    return {**r, "state": run(s.state)}


@app.post("/api/models/db/delete")
def post_model_db_delete(body: NameIn):
    run(mdl.delete_database, body.name)
    return run(s.state)


@app.post("/api/models/db/copy")
def post_model_db_copy(body: NameIn):
    """A model as an own model, e.g. one made in the Activity Browser that LCA Wrench only reads."""
    new = run(mdl.copy_database, body.name)
    return {"database": new, "state": run(s.state)}


@app.post("/api/models/process")
def post_model_process(body: ProcessIn):
    return {"id": run(mdl.create_process, body.database, body.name, body.unit, body.location, body.product, body.comment,
                      body.lat, body.lon)}


@app.post("/api/models/copy")
def post_model_copy(body: CopyIn):
    return {"id": run(mdl.copy_process, body.id, body.database)}


@app.post("/api/models/process/update")
def post_model_process_update(body: ProcessUpdateIn):
    return {"ok": True, **(run(mdl.update_process, body.id, body.fields) or {})}


@app.post("/api/models/product/add")
def post_product_add(body: ProductIn):
    return {"id": run(mdl.add_product, body.id, body.name, body.unit, body.amount)}


@app.post("/api/models/product/delete")
def post_product_delete(body: IdIn):
    run(mdl.delete_product, body.id)
    return {"ok": True}


@app.post("/api/models/property/set")
def post_property_set(body: PropertyIn):
    run(mdl.set_property, body.id, body.label, body.amount)
    return {"ok": True}


@app.post("/api/models/property/add")
def post_property_add(body: PropertyIn):
    run(mdl.add_property, body.id, body.label, body.unit, body.normalize)
    return {"ok": True}


@app.post("/api/models/property/delete")
def post_property_delete(body: PropertyIn):
    run(mdl.remove_property, body.id, body.label)
    return {"ok": True}


@app.post("/api/models/allocation")
def post_model_allocation(body: AllocationIn):
    return run(mdl.set_allocation, body.id, body.strategy, body.manual)


@app.post("/api/allocation/compare")
def post_allocation_compare(body: ActIn):
    return run(s.allocation_compare, body.id, _method(body.method))


@app.post("/api/models/process/delete")
def post_model_process_delete(body: IdIn):
    run(mdl.delete_process, body.id)
    return {"ok": True}


@app.post("/api/models/exchange/add")
def post_exchange_add(body: ExchangeAddIn):
    return {"exchange": run(mdl.add_exchange, body.id, body.input, body.amount, body.kind)}


@app.post("/api/models/exchange/update")
def post_exchange_update(body: ExchangeUpdateIn):
    run(mdl.update_exchange, int(body.exchange), body.amount, body.kind)
    return {"ok": True}


@app.post("/api/models/exchange/uncertainty")
def post_exchange_uncertainty(body: UncertaintyIn):
    run(mdl.set_uncertainty, int(body.exchange), body.spec)
    return {"ok": True}


@app.post("/api/models/exchange/timing")
def post_exchange_timing(body: TimingIn):
    """When an exchange of an own model happens (climate over time): delay and spread in years."""
    run(mdl.set_timing, int(body.exchange), body.delay, body.spread)
    return {"ok": True}


@app.post("/api/models/exchange/delete")
def post_exchange_delete(body: ExchangeIn):
    run(mdl.delete_exchange, int(body.exchange))
    return {"ok": True}


@app.post("/api/models/undo")
def post_model_undo(body: JournalUndoIn):
    method_editor.take_undone()  # what an earlier, failed undo left
    label = run(mdl.undo, body.n)
    method = method_editor.take_undone()  # an own method's step: the method it left, for the interface to show
    return {"undone": label, "state": run(s.state), **({"method": method} if method else {})}


@app.post("/api/beispiel")
def post_beispiel():
    r = run(beispiel.create)
    return {**r, "state": run(s.state)}


# ---------- calculation setups ----------

@app.get("/api/setups/get")
def get_setup(name: str):
    return run(cs.get, name)


@app.post("/api/setups/save")
def post_setup_save(body: SetupIn):
    name = run(cs.save, body.name, [f.model_dump() for f in body.fus], body.methods, body.old_name)
    return {"name": name, "state": run(s.state)}


@app.post("/api/setups/delete")
def post_setup_delete(body: NameIn):
    run(cs.delete, body.name)
    return run(s.state)


# ---------- server mode: health for the gateway, new projects from the shared background templates ----------

@app.get("/api/health")
def get_health():
    """No lock: answers while a long calculation runs. "busy": a job is running, the gateway does not stop this worker."""
    download = opendata.status()
    busy = (imports.running() is not None or (download or {}).get("state") == "läuft"
            or any(j.state == "läuft" for j in list(montecarlo.JOBS.values())))
    return {"ok": True, "busy": busy, "project": s.OPEN["project"]}


class TemplateIn(BaseModel):
    template: str = Field(max_length=200)
    name: str = Field(max_length=100)


def _templates_dir() -> str:
    if not serverctx.TEMPLATES or serverctx.FIXED_PROJECT:
        raise HTTPException(404, _("Nicht gefunden."))
    return serverctx.TEMPLATES


@app.get("/api/server/templates")
def get_server_templates():
    return {"templates": templates.list_templates(_templates_dir())}


@app.post("/api/server/from-template")
def post_server_from_template(body: TemplateIn):
    """A new private project as a copy of a background project the administration installed (BAFU, ecoinvent)."""
    folder = _templates_dir()
    if serverctx.read_only():
        raise HTTPException(403, _("Du kannst dieses Teamprojekt nur ansehen, nicht ändern."))
    name = run(templates.install, folder, body.template, body.name)
    run(s.set_project, name)
    return {"project": name, "state": run(s.state)}


def ui_version() -> str:
    """Changes whenever any UI file changes. The page loads its files under /ui/<version>/, so a browser never
    combines a cached old module with a new one (relative imports stay inside the same versioned path)."""
    h = hashlib.sha1()
    for p in sorted(STATIC.rglob("*")):
        if p.is_file():
            st = p.stat()
            h.update(f"{p.relative_to(STATIC)}:{st.st_mtime_ns}:{st.st_size}".encode())
    return h.hexdigest()[:12]


@app.get("/")
def index():
    # server mode: relative, so the page works below the gateway's path prefix /w/<workspace>/
    base = "ui" if serverctx.TOKEN else "/ui"
    html = (STATIC / "index.html").read_text(encoding="utf-8").replace('"/static/', f'"{base}/{ui_version()}/')
    return Response(html, media_type="text/html; charset=utf-8")


@app.get("/ui/{version}/{path:path}")
def ui_file(version: str, path: str):
    f = (STATIC / path).resolve()
    if STATIC.resolve() not in f.parents or not f.is_file():
        raise HTTPException(404, _("Nicht gefunden."))
    return FileResponse(f, headers={"Cache-Control": "public, max-age=31536000, immutable"})


app.mount("/static", StaticFiles(directory=STATIC), name="static")
