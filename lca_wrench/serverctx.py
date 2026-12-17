"""What a worker process of the multi-user server knows about its place (lca_wrench/server/).

In desktop mode (start.sh, the Mac and Windows packages) none of this is set and everything here is a no-op:
the app runs on 127.0.0.1 for one person, as before.

The gateway starts every worker with its own BRIGHTWAY2_DIR and these environment variables:

- LCA_WRENCH_WORKER_TOKEN: a secret per worker. Only requests carrying it are answered; they come from the gateway,
  which has checked the login, the session and the origin of the request.
- LCA_WRENCH_FIXED_PROJECT: a team project. The worker serves only this project (no switching, copying or importing:
  every team member sees the same current project).
- LCA_WRENCH_TEMPLATES: the shared, read-only Brightway folder with the background projects (BAFU, ecoinvent) that new
  projects are copied from.
- LCA_WRENCH_IMPORTS: "none" (default) or "account": BAFU 2026, ecoinvent with the user's own ecoinvent account, and
  EXIOBASE, REX and HESTIA downloaded by the server or from a file the user uploads. Imports from paths on the server
  are never offered (a path typed in the browser would read the server's disk), nor premise (its own environment
  next to the app's code, imports.py).

The gateway passes the user and their role in the team (viewer, editor) with every request.
"""

from __future__ import annotations

import contextvars
import os

TOKEN = os.environ.get("LCA_WRENCH_WORKER_TOKEN") or None
FIXED_PROJECT = os.environ.get("LCA_WRENCH_FIXED_PROJECT") or None
TEMPLATES = os.environ.get("LCA_WRENCH_TEMPLATES") or None
# server mode knows only "account" and "none" (anything else, even "all", is "none"): server-path imports stay off
IMPORTS = ("account" if os.environ.get("LCA_WRENCH_IMPORTS") == "account" else "none") if TOKEN else "all"

USER: contextvars.ContextVar[str | None] = contextvars.ContextVar("lca_wrench_user", default=None)
ROLE: contextvars.ContextVar[str | None] = contextvars.ContextVar("lca_wrench_role", default=None)
WORKSPACE: contextvars.ContextVar[str | None] = contextvars.ContextVar("lca_wrench_workspace", default=None)

# Requests that only read, also for a viewer of a team project. Every other POST changes something: a new endpoint
# counts as a change until it is listed here (tests/test_server.py checks every POST of api.py is classified).
READ_ONLY_POSTS = frozenset({
    "/api/project", "/api/activity", "/api/calc", "/api/graph", "/api/sankey", "/api/inventory", "/api/results",
    "/api/verify", "/api/mc/start", "/api/mc/sensitivity", "/api/why", "/api/versions", "/api/crosswalk",
    "/api/crosswalk/trace", "/api/crosswalk/search", "/api/compare",
    "/api/categories", "/api/export/result", "/api/export/setup", "/api/singlescore", "/api/methods/resolution",
    "/api/methods/factors", "/api/methods/export", "/api/map", "/api/climate-time", "/api/models/reproject/plan",
    "/api/crosswalk/move/plan", "/api/completion/factors", "/api/regional/factors", "/api/allocation/compare",
})
# sources a user may import in server mode with LCA_WRENCH_IMPORTS=account (none of them reads a path on the server)
ACCOUNT_SOURCES = ("bafu2026", "ecoinvent-account", "exiobase", "rex", "hestia")


def server() -> bool:
    return TOKEN is not None


def changes_data(method: str, path: str) -> bool:
    return method not in ("GET", "HEAD", "OPTIONS") and path not in READ_ONLY_POSTS


def read_only() -> bool:
    return ROLE.get() == "viewer"


def imports_allowed(source: str) -> bool:
    if IMPORTS == "all":
        return True
    if FIXED_PROJECT or read_only():
        return False
    return IMPORTS == "account" and source in ACCOUNT_SOURCES


# Writes per user in a team project: another member's change counts for the UI like a change from outside,
# so the open pages of the others reload (service.external_count).
WRITES: dict = {"total": 0, "by": {}}


def note_write() -> None:
    user = USER.get()
    WRITES["total"] += 1
    WRITES["by"][user] = WRITES["by"].get(user, 0) + 1


def writes_by_others() -> int:
    return WRITES["total"] - WRITES["by"].get(USER.get(), 0)
