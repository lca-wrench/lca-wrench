"""Disk space and backups of the server's data folder (accounts, users' and teams' projects).

`backup` copies the data folder consistently while the server runs: every SQLite file (accounts, Brightway projects)
through SQLite's online backup, everything else as a file. A file unchanged since the previous backup becomes a hard
link to its copy there, so a nightly backup of projects nobody touched costs almost no space.

`Backups` runs it once a day (LCA_WRENCH_BACKUP_DIR, _HOUR, _KEEP; see SERVER.md) and keeps the last few. The backup
folder must not lie inside the data folder; copy it off the server too (restic, borg, the institution's backup).
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import sqlite3
import time
from pathlib import Path

log = logging.getLogger("lca_wrench.server")

SKIP_TOP = ("run", "trash")             # sockets and locks; folders of deleted accounts and teams being removed
SIDE_FILES = ("-wal", "-shm", "-journal")
NAME = re.compile(r"^backup-(\d{4}-\d{2}-\d{2})(?:-\d+)?$")


def folder_size(path: Path) -> int:
    """Bytes on disk (allocated blocks) below `path`; files shared by copy-on-write are counted in full."""
    total = 0
    stack = [path]
    while stack:
        p = stack.pop()
        try:
            with os.scandir(p) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(Path(e.path))
                        elif e.is_file(follow_symlinks=False):
                            st = e.stat(follow_symlinks=False)
                            total += getattr(st, "st_blocks", 0) * 512 or st.st_size
                    except OSError:
                        pass
        except OSError:
            pass
    return total


def _children(folder: Path) -> dict[str, int]:
    if not folder.is_dir():
        return {}
    return {p.name: folder_size(p) for p in folder.iterdir() if p.is_dir() and p.name.isdigit()}


def usage(data: Path, backup_dir: Path | None = None) -> dict:
    """Disk space of the data folder's disk, and per user and per team folder (bytes)."""
    disk = shutil.disk_usage(data)
    out = {"disk": {"total": disk.total, "used": disk.used, "free": disk.free},
           "users": _children(data / "users"), "teams": _children(data / "teams"), "backups": None}
    if backup_dir and backup_dir.is_dir():
        # hard links within the backup folder count once
        seen, total = set(), 0
        for root, _dirs, files in os.walk(backup_dir):
            for n in files:
                try:
                    st = os.stat(os.path.join(root, n), follow_symlinks=False)
                except OSError:
                    continue
                if (st.st_dev, st.st_ino) not in seen:
                    seen.add((st.st_dev, st.st_ino))
                    total += getattr(st, "st_blocks", 0) * 512 or st.st_size
        out["backups"] = total
    return out


def backup(src: Path, dest: Path, previous: Path | None = None) -> int:
    """Copy the data folder `src` into the new folder `dest`. With `previous` (an earlier backup made by this
    function), files not modified since it started become hard links into it. Returns the number of files."""
    if dest.exists() and any(dest.iterdir()):
        raise ValueError(f"{dest} is not empty.")
    if src.resolve() in dest.resolve().parents:
        raise ValueError("The backup must not go into the data folder (the next backup would copy it again).")
    since = None
    if previous is not None:
        try:
            since = float((previous / ".started").read_text())
        except (OSError, ValueError):
            previous = None
    dest.mkdir(parents=True, exist_ok=True)
    started = time.time()
    n = 0
    for path in sorted(src.rglob("*")):
        rel = path.relative_to(src)
        if rel.parts[0] in SKIP_TOP or path.is_socket() or path.name.endswith(SIDE_FILES) or dest in path.parents \
                or path == dest:
            continue
        target = dest / rel
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        old = previous / rel if previous is not None else None
        if old is not None and old.is_file() and since is not None and _quiet(path, since):
            try:
                os.link(old, target)
                n += 1
                continue
            except OSError:
                pass  # another disk, or links not supported: copy
        if path.suffix == ".db":
            a = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            b = sqlite3.connect(target)
            try:
                a.backup(b)
            finally:
                a.close()
                b.close()
        else:
            shutil.copy2(path, target)
        n += 1
    (dest / ".started").write_text(repr(started))
    return n


def _quiet(path: Path, since: float) -> bool:
    """Not written since `since` (for a SQLite file: neither the file nor its write-ahead log)."""
    for p in (path, *(path.with_name(path.name + s) for s in SIDE_FILES)):
        try:
            if p.stat().st_mtime >= since - 2:  # file systems with coarse time stamps
                return False
        except FileNotFoundError:
            continue
    return True


class Backups:
    """Once a day after `hour` (server time) a backup into `folder`/backup-YYYY-MM-DD; the last `keep` stay."""

    def __init__(self, data: Path, folder: Path | None, hour: int = 3, keep: int = 7):
        self.data, self.folder, self.hour, self.keep = data, folder, hour, max(1, keep)
        self.running = False
        self.last_error: str | None = None
        self.last_seconds: float | None = None
        self._tried: str | None = None  # the day of the last automatic try: a failing backup is not repeated all day
        if folder is not None:
            d, f = data.resolve(), folder.resolve()
            if f == d or d in f.parents:
                raise ValueError("LCA_WRENCH_BACKUP_DIR must not lie inside LCA_WRENCH_DATA.")

    @property
    def enabled(self) -> bool:
        return self.folder is not None

    def done(self) -> list[Path]:
        """Finished backups, newest first."""
        if not self.enabled or not self.folder.is_dir():
            return []
        return sorted((p for p in self.folder.iterdir() if p.is_dir() and NAME.match(p.name) and (p / ".started").exists()),
                      key=lambda p: p.name, reverse=True)

    def status(self) -> dict:
        backups = self.done()
        last = None
        if backups:
            try:
                last = float((backups[0] / ".started").read_text())
            except (OSError, ValueError):
                pass
        return {"enabled": self.enabled, "folder": str(self.folder) if self.folder else None, "hour": self.hour,
                "keep": self.keep, "count": len(backups), "last": last, "last_name": backups[0].name if backups else None,
                "running": self.running, "error": self.last_error, "seconds": self.last_seconds}

    def run(self) -> str:
        """One backup now (blocking). Returns its folder name."""
        if not self.enabled:
            raise ValueError("Backups are not set up (LCA_WRENCH_BACKUP_DIR).")
        if self.running:
            raise ValueError("A backup is running already.")
        self.running = True
        t0 = time.time()
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            day = time.strftime("%Y-%m-%d")
            name, i = f"backup-{day}", 1
            while (self.folder / name).exists():
                i += 1
                name = f"backup-{day}-{i}"
            previous = (self.done() or [None])[0]
            tmp = self.folder / f".partial-{name}"
            shutil.rmtree(tmp, ignore_errors=True)
            backup(self.data, tmp, previous)
            tmp.rename(self.folder / name)
            for old in self.done()[self.keep:]:
                shutil.rmtree(old, ignore_errors=True)
            self.last_error = None
            log.info("backup %s finished in %.0f s", name, time.time() - t0)
            return name
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            log.exception("backup failed")
            raise
        finally:
            self.last_seconds = time.time() - t0
            self.running = False

    def due(self, now: float | None = None) -> bool:
        if not self.enabled or self.running:
            return False
        t = time.localtime(now)
        if t.tm_hour < self.hour:
            return False
        today = time.strftime("%Y-%m-%d", t)
        if self._tried == today:
            return False
        return not any(NAME.match(p.name).group(1) == today for p in self.done())

    async def loop(self, every: float = 600) -> None:
        while True:
            try:
                if self.due():
                    self._tried = time.strftime("%Y-%m-%d")
                    await asyncio.to_thread(self.run)
            except Exception:
                pass  # logged in run(); tried again at the next check
            await asyncio.sleep(every)
