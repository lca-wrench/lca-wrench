"""The gateway of the multi-user server: login, sessions, admin page, and the route to each user's worker.

URLs:
  /login, /logout          login page and logout
  /                        the user's workspaces: own projects, team projects; new project from a template
  /admin                   accounts and teams (administrators)
  /w/me/...                LCA Wrench with the user's private projects (their worker)
  /w/team-<id>/...         LCA Wrench with a team project (the team's worker); viewers cannot change anything
  /gw/api/...              JSON for the gateway pages

Security, in this order for every request: the Host must be the configured one, a request that changes something
must come from this site (Origin, Sec-Fetch-Site) and carry the session's CSRF token, the session must be valid, and
the user must have the workspace's role. Only then is the request passed to the worker, with the worker's secret.
Meant to run behind the institution's HTTPS reverse proxy (SERVER.md).
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from .. import serverctx
from . import storage, templates
from .accounts import TEAM_ROLES, AccountError, Accounts, Throttled, find_emails
from .messages import translate
from .workers import Busy, Pool, Workspace

log = logging.getLogger("lca_wrench.server")
STATIC = Path(__file__).parent / "static"

SESSION_COOKIE = "lcaw_session"
CSRF_COOKIE = "lcaw_csrf"
CSRF_HEADER = "x-csrf-token"

# request headers passed on to a worker; everything else (cookies, the proxy's headers) stays at the gateway
_FORWARD = ("content-type", "accept", "x-lang", "if-none-match", "if-modified-since")
_BACK = ("content-type", "content-disposition", "cache-control", "etag", "last-modified")

# no inline scripts or event handlers anywhere (an injected one would act in another user's session); the UI's own
# files, its API and the IBM Plex fonts only
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src 'self' https://fonts.gstatic.com; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; "
       "base-uri 'self'; form-action 'self'; frame-ancestors 'none'")

# placeholders from examples and docs that must never become a real administrator's password
_EXAMPLE_PASSWORDS = {"change-me-at-first-login", "change-me-now", "changeme", "change-me"}


def _same(a: str | None, b: str) -> bool:
    """compare_digest on bytes: a header with non-ASCII characters is simply wrong, not an error."""
    return hmac.compare_digest((a or "").encode("utf-8", "surrogateescape"), b.encode("utf-8"))


@dataclass
class Config:
    data: Path                         # /data: gateway.db, users/, teams/
    templates: str | None = None       # the read-only Brightway folder with the background projects
    public_url: str | None = None      # e.g. https://lca.example.org (Host and Origin are checked against it)
    secure_cookies: bool = True        # off only for plain http on localhost (tests, trying it out)
    trust_proxy: bool = False          # take the client address from X-Forwarded-For (behind the reverse proxy)
    max_workers: int = 4
    idle_minutes: float = 30
    run_dir: Path | None = None        # the workers' Unix sockets
    max_body_mb: float = 32            # largest request body passed to a worker (Excel and mapping files up to 25 MB)
    backup_dir: Path | None = None     # nightly backups of the data folder (outside it); None: no automatic backups
    backup_hour: int = 3               # after this hour (server time)
    backup_keep: int = 7               # the newest backups kept
    lang: str = "en"                   # language of messages when the browser does not say (LCA_WRENCH_LANG)

    @classmethod
    def from_env(cls) -> Config:
        e = os.environ
        data = Path(e.get("LCA_WRENCH_DATA", "/data"))
        return cls(data=data, templates=e.get("LCA_WRENCH_TEMPLATES") or None, public_url=e.get("LCA_WRENCH_PUBLIC_URL") or None,
                   secure_cookies=e.get("LCA_WRENCH_SECURE_COOKIES", "1") != "0", trust_proxy=e.get("LCA_WRENCH_TRUST_PROXY") == "1",
                   max_workers=int(e.get("LCA_WRENCH_MAX_WORKERS", "4")), idle_minutes=float(e.get("LCA_WRENCH_IDLE_MINUTES", "30")),
                   run_dir=Path(e["LCA_WRENCH_RUN_DIR"]) if e.get("LCA_WRENCH_RUN_DIR") else None,
                   max_body_mb=float(e.get("LCA_WRENCH_MAX_BODY_MB", "32")),
                   backup_dir=Path(e["LCA_WRENCH_BACKUP_DIR"]) if e.get("LCA_WRENCH_BACKUP_DIR") else None,
                   backup_hour=int(e.get("LCA_WRENCH_BACKUP_HOUR", "3")), backup_keep=int(e.get("LCA_WRENCH_BACKUP_KEEP", "7")),
                   lang="de" if e.get("LCA_WRENCH_LANG") == "de" else "en")


class LoginIn(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=1024)


class PasswordIn(BaseModel):
    old: str = Field(max_length=1024)
    new: str = Field(max_length=1024)


class UserIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=1024)
    role: str = "user"


class UsersListIn(BaseModel):
    text: str = Field("", max_length=2_000_000)    # pasted from Excel, a CSV or a distribution list
    xlsx: str = Field("", max_length=12_000_000)   # or an Excel file, base64


class UsersImportIn(BaseModel):
    names: list[str] = Field(..., max_length=2000)
    role: str = "user"
    team: int | None = None                         # also add everyone (new and existing accounts) to this team
    team_role: str = "viewer"


class UserUpdateIn(BaseModel):
    id: int
    role: str | None = None
    disabled: bool | None = None


class ResetIn(BaseModel):
    id: int
    password: str = Field(max_length=1024)


class TeamIn(BaseModel):
    name: str = Field(max_length=80)
    template: str = Field("", max_length=200)


class MemberIn(BaseModel):
    team: int
    user: int
    role: str | None = None


class TeamIdIn(BaseModel):
    id: int


class UserIdIn(BaseModel):
    id: int


class TokenIn(BaseModel):
    name: str = Field(..., max_length=200)


class TokenIdIn(BaseModel):
    id: int


def create_app(cfg: Config | None = None) -> FastAPI:
    cfg = cfg or Config.from_env()
    cfg.data.mkdir(parents=True, exist_ok=True)
    accounts = Accounts(cfg.data / "gateway.db")
    pool = Pool(cfg.run_dir or cfg.data / "run", cfg.templates, cfg.max_workers, cfg.idle_minutes * 60)
    backups = storage.Backups(cfg.data, cfg.backup_dir, cfg.backup_hour, cfg.backup_keep)
    public = urlsplit(cfg.public_url) if cfg.public_url else None
    if public is None:
        log.warning("LCA_WRENCH_PUBLIC_URL is not set: the Host header is not checked, origins are compared with it")
    _bootstrap_admin(accounts)

    @asynccontextmanager
    async def lifespan(_app):
        reaper = asyncio.create_task(pool.reaper())
        nightly = asyncio.create_task(backups.loop()) if backups.enabled else None
        try:
            yield
        finally:
            reaper.cancel()
            if nightly:
                nightly.cancel()
            await pool.stop_all()

    app = FastAPI(title="LCA Wrench server", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.accounts, app.state.pool, app.state.cfg, app.state.backups = accounts, pool, cfg, backups

    def lang(request: Request) -> str:
        """The page's language (X-Lang from the gateway pages and the app), else the browser's, else the server's."""
        x = (request.headers.get("x-lang") or "").lower()
        if x in ("de", "en"):
            return x
        accept = (request.headers.get("accept-language") or "").lower()
        if accept:
            return "de" if accept.startswith("de") else "en"
        return cfg.lang

    def error(request: Request, detail: str, status: int) -> JSONResponse:
        return JSONResponse({"detail": translate(detail, lang(request))}, status_code=status)

    @app.exception_handler(HTTPException)
    async def translated(request: Request, exc: HTTPException):
        detail = translate(exc.detail, lang(request)) if isinstance(exc.detail, str) else exc.detail
        return JSONResponse({"detail": detail}, status_code=exc.status_code, headers=exc.headers)

    # ---------- checks for every request ----------

    def own_origin(request: Request) -> tuple[str, str]:
        if public:
            return public.scheme, public.netloc
        proto = request.headers.get("x-forwarded-proto", request.url.scheme) if cfg.trust_proxy else request.url.scheme
        return proto, request.headers.get("host", "")

    def client_ip(request: Request) -> str:
        if cfg.trust_proxy and request.headers.get("x-forwarded-for"):
            return request.headers["x-forwarded-for"].split(",")[-1].strip()  # the address our proxy saw
        return request.client.host if request.client else "?"

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if public and request.headers.get("host", "") != public.netloc and request.url.path != "/gw/health":
            return error(request, "Unknown host.", 421)
        unsafe = request.method not in ("GET", "HEAD", "OPTIONS")
        site = request.headers.get("sec-fetch-site")
        if unsafe or (site == "cross-site" and request.headers.get("sec-fetch-mode") != "navigate"):
            origin = request.headers.get("origin")
            scheme, netloc = own_origin(request)
            if site in ("cross-site", "same-site") or (
                    origin and (origin == "null" or urlsplit(origin).netloc != netloc or urlsplit(origin).scheme != scheme)):
                return error(request, "Requests from other websites are not accepted.", 403)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Content-Security-Policy", CSP)
        return response

    def current(request: Request) -> tuple[dict, str | None] | None:
        """(user, the session's CSRF token) from the session cookie, or (user, None) from an access token in the
        Authorization header (programs such as the MCP server; no cookie, so no CSRF to fear)."""
        s = accounts.session(request.cookies.get(SESSION_COOKIE))
        if s is not None:
            return s
        auth = request.headers.get("authorization", "")
        if auth[:7].lower() == "bearer ":
            user = accounts.token_user(auth[7:].strip())
            if user is not None:
                return user, None
        return None

    def require(request: Request, admin: bool = False, first_login: bool = False, token_ok: bool = False) -> dict:
        """The logged-in user; requests that change something need the session's CSRF token in a header.
        Until a temporary password is replaced, only the password change (first_login) is open. Access tokens are
        accepted only where `token_ok` (the workspaces and the list of them)."""
        s = current(request)
        if s is None:
            raise HTTPException(401, "Please log in.")
        user, token = s
        if token is None:
            if not token_ok:
                raise HTTPException(403, "Access tokens work only for the workspaces.")
        elif request.method not in ("GET", "HEAD") and not _same(request.headers.get(CSRF_HEADER), token):
            raise HTTPException(403, "The page is out of date (CSRF token). Reload it.")
        if user["must_change"] and not first_login:
            raise HTTPException(403, "Please choose a new password first.")
        if admin and user["role"] != "admin":
            raise HTTPException(403, "Only administrators can do this.")
        return user

    def set_cookies(response: Response, token: str, csrf: str) -> None:
        kw = {"secure": cfg.secure_cookies, "samesite": "lax", "path": "/"}
        response.set_cookie(SESSION_COOKIE, token, httponly=True, max_age=int(accounts.session_max), **kw)
        response.set_cookie(CSRF_COOKIE, csrf, httponly=False, max_age=int(accounts.session_max), **kw)

    # ---------- pages ----------

    def page(name: str) -> FileResponse:
        return FileResponse(STATIC / name, headers={"Cache-Control": "no-cache"}, media_type="text/html")

    @app.get("/login")
    def login_page():
        return page("login.html")

    @app.get("/")
    def home(request: Request):
        if current(request) is None:
            return RedirectResponse("/login", status_code=303)
        return page("home.html")

    @app.get("/admin")
    def admin_page(request: Request):
        s = current(request)
        if s is None:
            return RedirectResponse("/login", status_code=303)
        if s[0]["role"] != "admin":
            return RedirectResponse("/", status_code=303)
        return page("admin.html")

    @app.get("/gw/static/{name}")
    def gw_static(name: str):
        f = STATIC / name
        if not re.fullmatch(r"[a-z]+\.(css|js)", name) or not f.is_file():
            raise HTTPException(404, "Not found.")
        return FileResponse(f, headers={"Cache-Control": "no-cache"})

    @app.get("/gw/health")
    def health():
        return {"ok": True}

    # ---------- login ----------

    @app.post("/gw/api/login")
    def login(body: LoginIn, request: Request):
        try:
            user, token, csrf = accounts.login(body.username, body.password, client_ip(request))
        except Throttled as e:
            raise HTTPException(429, str(e))
        except AccountError as e:
            raise HTTPException(401, str(e))
        r = JSONResponse({"user": user})
        set_cookies(r, token, csrf)
        return r

    @app.post("/gw/api/logout")
    async def logout(request: Request):
        s = current(request)
        if s is not None:
            require(request, first_login=True)
            accounts.logout(request.cookies.get(SESSION_COOKIE))
        r = JSONResponse({"ok": True})
        r.delete_cookie(SESSION_COOKIE, path="/")
        r.delete_cookie(CSRF_COOKIE, path="/")
        return r

    @app.get("/gw/api/me")
    def me(request: Request):
        user = require(request, first_login=True, token_ok=True)
        out = {"user": user, "teams": accounts.memberships(user["id"]), "templates": templates.list_templates(cfg.templates),
               "storage": storage.folder_size(cfg.data / "users" / str(user["id"])), "extension": extension().is_file()}
        if user["role"] == "admin":  # with an admin's access token a script or Claude can see how a deploy went
            out["deploy"] = deploy_status()
        return out

    def extension() -> Path:
        """The Claude Desktop extension, if the administration put it there (SERVER.md)."""
        return cfg.data / "downloads" / "lca-wrench.mcpb"

    @app.get("/gw/download/lca-wrench.mcpb")
    def download_extension(request: Request):
        require(request)
        if not extension().is_file():
            raise HTTPException(404, "Not found.")
        return FileResponse(extension(), media_type="application/octet-stream", filename="lca-wrench.mcpb")

    @app.post("/gw/api/password")
    def change_password(body: PasswordIn, request: Request):
        user = require(request, first_login=True)
        try:
            accounts.change_own_password(user["id"], body.old, body.new, request.cookies.get(SESSION_COOKIE))
        except AccountError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    # ---------- access tokens (for the MCP server) ----------

    @app.get("/gw/api/tokens")
    def list_tokens(request: Request):
        user = require(request)
        return {"tokens": accounts.tokens(user["id"])}

    @app.post("/gw/api/tokens")
    def create_token(body: TokenIn, request: Request):
        user = require(request)
        try:
            entry, token = accounts.create_token(user["id"], body.name)
        except AccountError as e:
            raise HTTPException(400, str(e))
        return {"token": token, "entry": entry, "tokens": accounts.tokens(user["id"])}

    @app.post("/gw/api/tokens/delete")
    def delete_token(body: TokenIdIn, request: Request):
        user = require(request)
        try:
            accounts.delete_token(user["id"], body.id)
        except AccountError as e:
            raise HTTPException(400, str(e))
        return {"tokens": accounts.tokens(user["id"])}

    # ---------- administration ----------

    def admin_call(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except AccountError as e:
            raise HTTPException(400, str(e))

    @app.get("/gw/api/admin")
    def admin_overview(request: Request):
        require(request, admin=True)
        return {"users": accounts.users(), "tokens": {str(k): v for k, v in accounts.token_counts().items()}, "teams": accounts.teams(), "templates": templates.list_templates(cfg.templates),
                "workers": pool.status(), "max_workers": pool.max_workers, "audit": accounts.recent_audit(50),
                "storage": storage_usage(), "backup": backups.status(), "deploy": deploy_status()}

    def deploy_status() -> dict | None:
        """What scripts/server-autodeploy.sh last did (data/deploy-status.json); None without it."""
        try:
            d = json.loads((cfg.data / "deploy-status.json").read_text())
        except (OSError, ValueError):
            return None
        keys = ("state", "commit", "subject", "author", "branch", "time", "message", "log")
        return {k: str(d[k])[:4000] for k in keys if d.get(k) is not None} if isinstance(d, dict) else None

    usage_cache: dict = {}

    def storage_usage() -> dict:
        """Disk space per user and team (walking every folder: kept for a minute)."""
        if time.time() - usage_cache.get("time", 0) > 60:
            usage_cache.update(time=time.time(), value=storage.usage(cfg.data, cfg.backup_dir))
        return usage_cache["value"]

    @app.post("/gw/api/admin/user")
    def admin_create_user(body: UserIn, request: Request):
        actor = require(request, admin=True)
        # the user chooses their own password at the first login
        user = admin_call(accounts.create_user, body.username, body.password, body.role, True, actor["username"])
        fresh_folder(user)
        usage_cache.clear()
        return user

    def fresh_folder(user: dict) -> None:
        # SQLite may give a new account the id of a deleted one: never hand it what was left of the other's files
        left = cfg.data / "users" / str(user["id"])
        if left.exists():
            _trash(cfg, left)

    @app.post("/gw/api/admin/users/check")
    def admin_check_users(body: UsersListIn, request: Request):
        """The email addresses in a pasted list or an Excel file: which would be new accounts, which exist already."""
        require(request, admin=True)
        text = body.text
        if body.xlsx:
            text += "\n" + _xlsx_text(body.xlsx)
        names = find_emails(text)
        if not names:
            raise HTTPException(400, "No email addresses found.")
        return accounts.sort_names(names)

    @app.post("/gw/api/admin/users/import")
    def admin_import_users(body: UsersImportIn, request: Request):
        """Accounts for a whole group; the temporary passwords are in the answer, once, for the admin to pass on."""
        actor = require(request, admin=True)
        if body.team is not None:
            if accounts.team(body.team) is None:
                raise HTTPException(400, "Unknown team.")
            if body.team_role not in TEAM_ROLES:
                raise HTTPException(400, "Team roles are viewer and editor.")
        out = admin_call(accounts.import_users, [n.lower() for n in body.names], body.role, actor["username"])
        for user in out["created"]:
            fresh_folder(user)
        if body.team is not None:
            for name in [u["username"] for u in out["created"]] + out["existing"]:
                u = accounts.user_by_name(name)
                if u and accounts.team_role(body.team, u["id"]) != "editor":  # never take away an editor's rights
                    accounts.set_member(body.team, u["id"], body.team_role, actor["username"])
        usage_cache.clear()
        return out

    @app.post("/gw/api/admin/user/delete")
    async def admin_delete_user(body: UserIdIn, request: Request):
        """The account, its sessions and memberships, and its private projects (users/<id>); not undoable."""
        actor = require(request, admin=True)
        if body.id == actor["id"]:
            raise HTTPException(400, "You cannot delete your own account.")
        admin_call(accounts.delete_user, body.id, actor["username"])  # first: its sessions end, no new requests
        await pool.stop(f"u{body.id}")
        folder = cfg.data / "users" / str(body.id)
        if folder.exists():
            await asyncio.to_thread(_trash, cfg, folder)
        usage_cache.clear()
        return {"ok": True}

    @app.post("/gw/api/admin/user/update")
    async def admin_update_user(body: UserUpdateIn, request: Request):
        actor = require(request, admin=True)
        if body.id == actor["id"] and (body.disabled or (body.role and body.role != "admin")):
            raise HTTPException(400, "You cannot disable yourself or take away your own administrator role.")
        u = admin_call(accounts.update_user, body.id, body.role, body.disabled, actor["username"])
        if body.disabled:
            await pool.stop(f"u{body.id}")
        return u

    @app.post("/gw/api/admin/user/password")
    def admin_reset_password(body: ResetIn, request: Request):
        actor = require(request, admin=True)
        admin_call(accounts.set_password, body.id, body.password, True, actor["username"])
        return {"ok": True}

    @app.post("/gw/api/admin/team")
    async def admin_create_team(body: TeamIn, request: Request):
        actor = require(request, admin=True)
        name = body.name.strip()
        if accounts.team_by_name(name):
            raise HTTPException(400, f"The team {name} exists already.")
        if body.template and body.template not in {t["name"] for t in templates.list_templates(cfg.templates)}:
            raise HTTPException(400, "Unknown template.")
        team = admin_call(accounts.create_team, name, name, body.template or None, actor["username"])
        folder = _team_folder(cfg, team["id"])
        existed = folder.exists()
        try:
            if existed:  # e.g. the accounts database was replaced: never take over or remove someone's data
                raise RuntimeError(f"the folder {folder} exists already")
            await asyncio.to_thread(_install_team_project, cfg, team, body.template)
        except Exception as e:
            accounts.delete_team(team["id"], actor["username"])
            if not existed:
                shutil.rmtree(folder, ignore_errors=True)
            raise HTTPException(500, f"The team project could not be created: {e}")
        return team

    @app.post("/gw/api/admin/team/member")
    async def admin_member(body: MemberIn, request: Request):
        actor = require(request, admin=True)
        admin_call(accounts.set_member, body.team, body.user, body.role, actor["username"])
        return {"ok": True}

    @app.post("/gw/api/admin/team/delete")
    async def admin_delete_team(body: TeamIdIn, request: Request):
        """Removes the team, its access and its project (teams/<id>); not undoable. Team ids are never reused."""
        actor = require(request, admin=True)
        admin_call(accounts.delete_team, body.id, actor["username"])
        await pool.stop(f"t{body.id}")
        folder = _team_folder(cfg, body.id)
        if folder.exists():
            await asyncio.to_thread(_trash, cfg, folder)
        usage_cache.clear()
        return {"ok": True}

    @app.post("/gw/api/admin/backup")
    async def admin_backup(request: Request):
        """A backup now, in the background; the admin page shows when it is done."""
        actor = require(request, admin=True)
        if not backups.enabled:
            raise HTTPException(400, "Backups are not set up (LCA_WRENCH_BACKUP_DIR).")
        if backups.running:
            raise HTTPException(409, "A backup is running already.")
        accounts.audit(actor["username"], "backup", "started by hand")

        async def run():
            try:
                await asyncio.to_thread(backups.run)
            except Exception:
                pass  # logged; the admin page shows the error
            usage_cache.clear()

        asyncio.get_running_loop().create_task(run())
        return {**backups.status(), "running": True}

    @app.post("/gw/api/admin/worker/stop")
    async def admin_stop_worker(request: Request, workspace: str):
        require(request, admin=True)
        await pool.stop(workspace)
        return {"ok": True}

    # ---------- the workspaces: proxy to the workers ----------

    def workspace(user: dict, name: str) -> tuple[Workspace, str]:
        """The workspace /w/<name>/ and the user's role in it; 404 for teams the user does not belong to."""
        if name == "me":
            return Workspace(f"u{user['id']}", cfg.data / "users" / str(user["id"])), "owner"
        m = re.fullmatch(r"team-(\d+)", name)
        team = accounts.team(int(m.group(1))) if m else None
        role = accounts.team_role(team["id"], user["id"]) if team else None
        if role is None:
            raise HTTPException(404, "Not found.")
        return Workspace(f"t{team['id']}", _team_folder(cfg, team["id"]), fixed_project=team["project"]), role

    @app.api_route("/w/{name}", methods=["GET"])
    def workspace_slash(name: str):
        return RedirectResponse(f"/w/{name}/", status_code=308)

    @app.api_route("/w/{name}/{path:path}", methods=["GET", "POST", "HEAD"])
    async def proxy(name: str, path: str, request: Request):
        s = current(request)
        if s is None:
            if request.method == "GET" and not path.startswith("api/"):
                return RedirectResponse("/login", status_code=303)
            raise HTTPException(401, "Please log in.")
        if s[0]["must_change"] and request.method == "GET" and not path.startswith("api/"):
            return RedirectResponse("/", status_code=303)
        user = require(request, token_ok=True)
        ws, role = workspace(user, name)
        target = "/" + path
        if role == "viewer" and serverctx.changes_data(request.method, target):
            raise HTTPException(403, "You can only view this team project, not change it.")
        limit = int(cfg.max_body_mb * 2**20)
        if int(request.headers.get("content-length") or 0) > limit:
            raise HTTPException(413, "The upload is too large.")
        try:
            w = await pool.get(ws)
        except Busy:
            raise HTTPException(503, "The server is busy: all calculation places are taken. Try again in a few minutes.")
        w.inflight += 1  # at once, with no await before it: from here on the pool does not stop this worker
        headers = {k: v for k, v in request.headers.items() if k in _FORWARD}
        headers.update({"x-lca-wrench-worker": w.token, "x-lca-wrench-user": user["username"],
                        "x-lca-wrench-role": role, "x-lca-wrench-workspace": name})
        try:
            body = None
            if request.method == "POST":
                body = bytearray()
                async for chunk in request.stream():
                    body += chunk
                    if len(body) > limit:
                        raise HTTPException(413, "The upload is too large.")
                body = bytes(body)
            r = await w.client.request(request.method, target, params=request.url.query, headers=headers, content=body)
        except httpx.TransportError:
            await pool.stop(ws.key, only=w)  # not a worker started meanwhile by another request
            raise HTTPException(502, "The calculation process ended unexpectedly. Reload the page to start it again.")
        finally:
            w.inflight -= 1
            w.last_used = time.time()
        return Response(r.content, status_code=r.status_code, headers={k: v for k, v in r.headers.items() if k in _BACK})

    return app


def _xlsx_text(data: str) -> str:
    """All cell values of all sheets of an Excel file (base64), one line per row."""
    import base64
    import io

    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(base64.b64decode(data, validate=True)), read_only=True, data_only=True)
        try:
            return "\n".join("\t".join(str(v) for v in row if v is not None)
                             for ws in wb.worksheets for row in ws.iter_rows(values_only=True))
        finally:
            wb.close()
    except Exception:
        raise HTTPException(400, "The Excel file could not be read.")


def _team_folder(cfg: Config, team_id: int) -> Path:
    return cfg.data / "teams" / str(team_id)


def _trash(cfg: Config, folder: Path) -> None:
    """Delete a user's or team's folder: first moved aside in one step (nothing can open it under its old name any
    more), then removed. What cannot be removed stays in trash/ (left out of backups); the log says so."""
    trash = cfg.data / "trash"
    trash.mkdir(exist_ok=True)
    target = trash / f"{folder.parent.name}-{folder.name}-{int(time.time() * 1000)}"
    try:
        folder.rename(target)
    except OSError:
        log.exception("could not move %s aside, removing it in place", folder)
        target = folder
    shutil.rmtree(target, ignore_errors=True)
    if target.exists():
        log.error("could not remove all of %s; delete it by hand", target)


def _install_team_project(cfg: Config, team: dict, template: str) -> None:
    """The team project in the team's own Brightway folder: a copy of the template, or an empty project."""
    folder = _team_folder(cfg, team["id"])
    (folder / "bw").mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "LC_ALL", "TZ", "SYSTEMROOT")}
    env.update({"BRIGHTWAY2_DIR": str(folder / "bw"), "HOME": str(folder / "home"),
                "PYTHONPATH": str(Path(__file__).resolve().parent.parent.parent), "PYTHONWARNINGS": "ignore"})
    r = subprocess.run([sys.executable, "-m", "lca_wrench.server.templates", cfg.templates or "", template, team["project"]],
                       env=env, capture_output=True, text=True, timeout=3600)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else "failed")


def _bootstrap_admin(accounts: Accounts) -> None:
    """First start: an administrator from LCA_WRENCH_ADMIN_USER / LCA_WRENCH_ADMIN_PASSWORD, if no account exists yet."""
    user, pw = os.environ.get("LCA_WRENCH_ADMIN_USER"), os.environ.get("LCA_WRENCH_ADMIN_PASSWORD")
    if not user or accounts.count_users() > 0:
        return
    if pw and pw.strip().lower() in _EXAMPLE_PASSWORDS:
        # whoever logged in first with a password from the docs would own the server
        log.error("LCA_WRENCH_ADMIN_PASSWORD is the example value; no administrator created. Leave it empty for a "
                  "random password, or choose your own.")
        return
    generated = not pw
    if generated:
        pw = secrets.token_urlsafe(15)
    accounts.create_user(user, pw, "admin", must_change=True, actor="bootstrap")
    if generated:
        log.warning("administrator %s created with the temporary password %s (shown only now; it must be changed at "
                    "the first login)", user, pw)
    else:
        log.warning("administrator %s created; the password must be changed at the first login", user)
