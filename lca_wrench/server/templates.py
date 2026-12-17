"""Background projects installed once for everyone, and new projects copied from them.

The administration installs BAFU 2025/2026 or ecoinvent into one Brightway folder (the templates folder, see
SERVER.md). The server mounts it read-only. A user's new project is a copy of one of these projects in the user's own
Brightway folder: all databases of a Brightway project live in one SQLite file together with the user's models, so a
project cannot share them with others while it runs; the copy is what keeps everyone's background data unchanged.
The copy uses copy-on-write where the file system has it (XFS, btrfs, APFS), then it costs almost no disk space.

`list_templates` reads the templates folder without Brightway (the gateway uses it). `install` runs in the process
whose Brightway folder (BRIGHTWAY2_DIR) is the destination: a worker, or `python -m lca_wrench.server.templates`.
"""

from __future__ import annotations

import hashlib
import json
import os
import pickle
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import unicodedata
from pathlib import Path

from ..i18n import _

TEST_PREFIX = "lca-wrench-test"


def _safe_filename(name: str, full: bool) -> str:
    """The folder name Brightway gives a project (bw_processing.safe_filename), without importing Brightway."""
    safe = re.sub(r"[-\s]+", "-", re.sub(r"[^\w\s-]", "", unicodedata.normalize("NFKD", name)).strip())
    digest = hashlib.md5(name.encode("utf8")).hexdigest()
    return f"{safe}.{digest if full else digest[:8]}"


def _rows(folder: str | Path) -> list[tuple[str, dict, bool]]:
    db = Path(folder) / "projects.db"
    if not db.is_file():
        return []
    # immutable: the folder is mounted read-only, SQLite must not try to write a journal or lock file there
    con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    try:
        rows = con.execute("SELECT name, data, full_hash FROM projectdataset ORDER BY name").fetchall()
    finally:
        con.close()
    out = []
    for name, data, full in rows:
        try:
            meta = pickle.loads(data) if data else {}  # written by the administration's Brightway, not by users
        except Exception:
            meta = {}
        out.append((name, meta if isinstance(meta, dict) else {}, bool(full if full is not None else True)))
    return out


def _databases(folder: str | Path, name: str, full: bool) -> list[str]:
    try:
        return sorted(json.loads((Path(folder) / _safe_filename(name, full) / "databases.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return []


def list_templates(folder: str | Path | None) -> list[dict]:
    """Projects in the templates folder that hold data and have the Brightway 2.5 format."""
    if not folder:
        return []
    out = []
    for name, meta, full in _rows(folder):
        if name.startswith(TEST_PREFIX) or not meta.get("25"):
            continue
        dbs = _databases(folder, name, full)
        if dbs:
            out.append({"name": name, "databases": dbs})
    return out


def _writable(path: Path) -> None:
    """Files copied from a read-only mount may be read-only themselves; the copy belongs to the user."""
    for root, dirs, files in os.walk(path):
        for n in dirs + files:
            p = Path(root) / n
            if not p.is_symlink():
                p.chmod(p.stat().st_mode | stat.S_IWUSR)
    path.chmod(path.stat().st_mode | stat.S_IWUSR)


def copy_tree(src: Path, dst: Path) -> None:
    """Copy-on-write where possible (cp --reflink=auto on Linux, clonefile on macOS), else a plain copy."""
    if sys.platform.startswith("linux"):
        cmd = ["cp", "-a", "--reflink=auto", str(src), str(dst)]
    elif sys.platform == "darwin":
        cmd = ["cp", "-c", "-R", str(src), str(dst)]
    else:
        cmd = None
    if cmd and shutil.which("cp"):
        if subprocess.run(cmd, capture_output=True).returncode == 0:
            _writable(dst)
            return
        shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst)
    _writable(dst)


def install(folder: str | Path, template: str, name: str) -> str:
    """Copy the template project into the current Brightway folder under a new name; "" makes an empty project."""
    import bw2data as bd
    from bw2data.project import ProjectDataset

    name = (name or "").strip()
    if not name or len(name) > 100 or name.startswith(TEST_PREFIX):
        raise ValueError(_("Bitte einen Projektnamen angeben (höchstens 100 Zeichen)."))
    if name in bd.projects:
        raise ValueError(_("Das Projekt «{name}» gibt es schon.", name=name))
    if not template:
        bd.projects.create_project(name)
        return name
    row = next(((n, meta, full) for n, meta, full in _rows(folder) if n == template), None)
    if row is None or template not in {t["name"] for t in list_templates(folder)}:
        raise KeyError(_("Die Vorlage «{name}» gibt es nicht.", name=template))
    meta, full = row[1], row[2]
    src = Path(folder) / _safe_filename(template, full)
    dst = Path(bd.projects._base_data_dir) / _safe_filename(name, full)
    if dst.exists():
        raise ValueError(_("Der Ordner für die Kopie gibt es schon: {path}", path=dst.name))
    copy_tree(src, dst)  # files first: a failed copy leaves no half registered project
    try:
        ProjectDataset.create(data=dict(meta), name=name, full_hash=full)
    except Exception:
        shutil.rmtree(dst, ignore_errors=True)
        raise
    return name


if __name__ == "__main__":
    # python -m lca_wrench.server.templates <templates folder> <template or ""> <new name>, with BRIGHTWAY2_DIR set
    print(install(sys.argv[1], sys.argv[2], sys.argv[3]))
