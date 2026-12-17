"""One LCA Wrench process per user (private projects) and per team project.

Brightway keeps the current project as global state of the process, and LCA Wrench serializes all Brightway access
behind one lock. So every workspace gets its own process with its own Brightway folder; within it requests are
served one after the other, as on the desktop. Two editors of a team project share one process.

A worker listens on a Unix socket in a folder only this server's user can read, and answers only requests that carry
its secret (serverctx.py). Workers start on the first request and stop when idle; at most `max_workers` run at once
(a worker with ecoinvent factorized holds 1-2 GB). A worker running a job (import, Monte Carlo) is not stopped.
"""

from __future__ import annotations

import asyncio
import logging
import os
import secrets
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

log = logging.getLogger("lca_wrench.server")

ROOT = Path(__file__).resolve().parent.parent.parent  # the folder with the lca_wrench package

# environment a worker inherits from the gateway; nothing else (no secrets of the gateway)
_PASS_ENV = ("PATH", "LANG", "LC_ALL", "TZ", "PYTHONPATH", "PYTHONWARNINGS", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS",
             "MKL_NUM_THREADS", "LCA_WRENCH_LANG", "LCA_WRENCH_MC_MAX_WORKERS", "LCA_WRENCH_MC_JOBS", "LCA_WRENCH_IMPORTS",
             "SYSTEMROOT")


class Busy(Exception):
    """All worker places are taken by workers that are working."""


@dataclass
class Workspace:
    """Where a worker keeps its data and what it serves."""
    key: str                       # "u<id>" (a user's private projects) or "t<id>" (a team project)
    folder: Path                   # holds bw/ (BRIGHTWAY2_DIR), home/ and worker.log
    fixed_project: str | None = None


@dataclass
class Worker:
    ws: Workspace
    proc: subprocess.Popen
    sock: Path
    token: str
    client: httpx.AsyncClient
    started: float = field(default_factory=time.time)
    last_used: float = field(default_factory=time.time)
    inflight: int = 0

    def alive(self) -> bool:
        return self.proc.poll() is None


class Pool:
    def __init__(self, run_dir: Path, templates: str | None, max_workers: int = 4, idle_seconds: float = 1800,
                 start_timeout: float = 120, python: str = sys.executable):
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.run_dir.chmod(0o700)
        (self.run_dir / "mc").mkdir(exist_ok=True)  # the server's Monte Carlo job slots (montecarlo._admit)
        self.templates = templates
        self.max_workers, self.idle_seconds, self.start_timeout = max_workers, idle_seconds, start_timeout
        self.python = python
        self.workers: dict[str, Worker] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._spawn_lock = asyncio.Lock()

    # ---------- starting ----------

    def _env(self, ws: Workspace, token: str) -> dict:
        env = {k: os.environ[k] for k in _PASS_ENV if k in os.environ}
        home = ws.folder / "home"
        env.update({
            "BRIGHTWAY2_DIR": str(ws.folder / "bw"), "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_CACHE_HOME": str(home / ".cache"), "XDG_DATA_HOME": str(home / ".local" / "share"),
            # uploads (imports.upload_folder) and other temporary files stay in the workspace, not in the shared /tmp
            "TMPDIR": str(ws.folder / "tmp"),
            "LCA_WRENCH_WORKER_TOKEN": token, "LCA_WRENCH_LOG": str(ws.folder / "worker.log"),
            "PYTHONPATH": os.pathsep.join(p for p in (str(ROOT), env.get("PYTHONPATH")) if p),
            "LCA_WRENCH_MC_SLOTS": str(self.run_dir / "mc"),
        })
        if self.templates:
            env["LCA_WRENCH_TEMPLATES"] = str(self.templates)
        if ws.fixed_project:
            env["LCA_WRENCH_FIXED_PROJECT"] = ws.fixed_project
            env["LCA_WRENCH_PROJECT"] = ws.fixed_project
        env.setdefault("PYTHONWARNINGS", "ignore::UserWarning,ignore::DeprecationWarning")
        return env

    async def _start(self, ws: Workspace) -> Worker:
        for sub in ("bw", "home", "tmp"):
            (ws.folder / sub).mkdir(parents=True, exist_ok=True)
        sock = self.run_dir / f"{ws.key}.sock"
        sock.unlink(missing_ok=True)
        token = secrets.token_urlsafe(32)
        cmd = [self.python, "-m", "uvicorn", "lca_wrench.api:app", "--uds", str(sock), "--log-level", "warning",
               "--no-access-log", "--timeout-keep-alive", "30"]
        out = open(ws.folder / "worker.out", "ab")
        try:
            # its own process group: stopping it also stops the processes of a Monte Carlo run
            proc = subprocess.Popen(cmd, cwd=str(ROOT), env=self._env(ws, token), stdout=out, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, start_new_session=True)
        finally:
            out.close()
        client = httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(uds=str(sock)), base_url="http://worker",
                                   timeout=httpx.Timeout(None, connect=10))
        w = Worker(ws, proc, sock, token, client)
        deadline = time.time() + self.start_timeout
        while time.time() < deadline:
            if not w.alive():
                await client.aclose()
                raise RuntimeError(f"The worker for {ws.key} ended at start (see {ws.folder / 'worker.out'}).")
            if sock.exists():
                try:
                    r = await client.get("/api/health", headers={"x-lca-wrench-worker": token}, timeout=5)
                    if r.status_code == 200:
                        log.info("worker %s started (pid %s)", ws.key, proc.pid)
                        return w
                except httpx.TransportError:
                    pass
            await asyncio.sleep(0.2)
        await self._kill(w)
        raise RuntimeError(f"The worker for {ws.key} did not start within {self.start_timeout:.0f} s.")

    async def get(self, ws: Workspace) -> Worker:
        """The running worker of this workspace, started if needed."""
        lock = self._locks.setdefault(ws.key, asyncio.Lock())
        async with lock:
            w = self.workers.get(ws.key)
            if w and w.alive():
                w.last_used = time.time()
                return w
            if w:
                await self._drop(w)
            async with self._spawn_lock:
                await self._make_room()
                w = await self._start(ws)
                self.workers[ws.key] = w
            return w

    async def _make_room(self) -> None:
        while len(self.workers) >= self.max_workers:
            candidates = sorted((w for w in self.workers.values() if w.inflight == 0), key=lambda w: w.last_used)
            for w in candidates:
                if not await self.busy(w):
                    await self.stop(w.ws.key)
                    break
            else:
                raise Busy()

    # ---------- stopping ----------

    async def busy(self, w: Worker) -> bool:
        """Answering a request, or running a job. A living worker that does not answer counts as busy: stopping it
        might end an import; an administrator can stop it on the admin page."""
        if w.inflight:
            return True
        try:
            r = await w.client.get("/api/health", headers={"x-lca-wrench-worker": w.token}, timeout=5)
            return bool(r.json().get("busy"))
        except Exception:
            return w.alive()

    async def _kill(self, w: Worker) -> None:
        if w.alive():
            try:
                os.killpg(w.proc.pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                w.proc.terminate()
            for _ in range(50):
                if not w.alive():
                    break
                await asyncio.sleep(0.2)
            if w.alive():
                try:
                    os.killpg(w.proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    w.proc.kill()
        await w.client.aclose()
        w.sock.unlink(missing_ok=True)

    async def _drop(self, w: Worker) -> None:
        self.workers.pop(w.ws.key, None)
        await self._kill(w)

    async def stop(self, key: str, only: Worker | None = None) -> None:
        """Stop the workspace's worker; with `only`, just when that is still the running one."""
        w = self.workers.get(key)
        if w and (only is None or w is only):
            log.info("worker %s stopped", key)
            await self._drop(w)

    async def stop_all(self) -> None:
        for key in list(self.workers):
            await self.stop(key)

    async def reap(self) -> None:
        """Stop workers idle for longer than idle_seconds (unless a job runs) and remove those that ended."""
        now = time.time()
        for w in list(self.workers.values()):
            if not w.alive():
                await self._drop(w)
            elif now - w.last_used > self.idle_seconds and not await self.busy(w):
                await self.stop(w.ws.key)

    async def reaper(self, every: float = 60) -> None:
        while True:
            await asyncio.sleep(every)
            try:
                await self.reap()
            except Exception:
                log.exception("stopping idle workers failed")

    def status(self) -> list[dict]:
        now = time.time()
        return [{"workspace": k, "pid": w.proc.pid, "running_s": round(now - w.started), "idle_s": round(now - w.last_used),
                 "inflight": w.inflight, "rss_mb": _rss_mb(w.proc.pid)} for k, w in self.workers.items()]


def _rss_mb(pid: int) -> float | None:
    try:
        import psutil

        p = psutil.Process(pid)
        return round(sum(c.memory_info().rss for c in [p, *p.children(recursive=True)]) / 2**20)
    except Exception:
        return None
