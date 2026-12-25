"""The Brightway folder chosen in the app (folder.py): which folder wins at the start, what the checks say, a folder that
is not there, and the server starting again in another one. Works on empty folders of its own, needs no data."""

import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
import types
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lca_wrench import folder, montecarlo
from lca_wrench.api import app

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = sys.platform == "win32"


def brightway_folder(path: Path, *projects: str) -> str:
    """A folder with the list of projects Brightway keeps; enough for everything that only looks at it."""
    path.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path / "projects.db")
    con.execute("CREATE TABLE projectdataset (id INTEGER PRIMARY KEY, name TEXT)")
    con.executemany("INSERT INTO projectdataset (name) VALUES (?)", [(p,) for p in ("default", *projects)])
    con.commit()
    con.close()
    return str(path)


@pytest.fixture
def settings(tmp_path, monkeypatch):
    """An own settings file, and Brightway is not started on the folders (_opens, tested with the server below)."""
    p = tmp_path / "settings" / "settings.json"
    monkeypatch.setenv("LCA_WRENCH_SETTINGS", str(p))
    monkeypatch.setattr(folder, "_opens", lambda path: None)
    return p


# ---------- which folder at the start ----------

@pytest.mark.parametrize("env, saved, want", [
    (None, {}, None),                                     # Brightway's standard folder
    ("/env", {}, "/env"),
    (None, {"folder": "/drive", "env": None}, "/drive"),  # chosen in the app
    ("/env", {"folder": "/drive", "env": "/env"}, "/drive"),   # BRIGHTWAY2_DIR was there when it was chosen (shell profile)
    ("/env", {"folder": None, "env": "/env"}, None),           # … also when the standard folder was chosen
    ("/other", {"folder": "/drive", "env": "/env"}, "/other"),  # started with a folder of its own: a script, the tests
    ("/other", {"folder": "/drive", "env": None}, "/other"),
    (None, {"folder": "/drive", "env": "/env"}, "/drive"),     # the line in the shell profile is gone: the choice stays
])
def test_which_folder_wins(env, saved, want):
    assert folder.resolve(env, saved) == want


def start(settings: Path, tmp_path: Path, saved: dict, **env) -> tuple:
    """(MISSING, BRIGHTWAY2_DIR) of a new process."""
    settings.parent.mkdir(exist_ok=True)
    settings.write_text(json.dumps(saved), encoding="utf-8")
    base = {k: v for k, v in os.environ.items() if k != "BRIGHTWAY2_DIR"}
    code = ("import json, os; from lca_wrench import folder; d = os.environ.get('BRIGHTWAY2_DIR'); "
            "print(json.dumps([folder.MISSING, d, bool(d) and os.listdir(d)]))")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**base, **env}, capture_output=True, text=True, check=True)
    return tuple(json.loads(r.stdout))


def test_start_in_the_chosen_folder(settings, tmp_path):
    drive = brightway_folder(tmp_path / "drive" / "Brightway3", "lca")
    env = str(tmp_path)
    assert start(settings, tmp_path, {"folder": drive, "env": None})[:2] == (None, drive)
    assert start(settings, tmp_path, {"folder": drive, "env": env}, BRIGHTWAY2_DIR=env)[:2] == (None, drive)
    assert start(settings, tmp_path, {"folder": drive, "env": None}, BRIGHTWAY2_DIR=env)[:2] == (None, env)
    assert start(settings, tmp_path, {"folder": None, "env": env}, BRIGHTWAY2_DIR=env)[:2] == (None, None)
    # a worker of a multi-user server stays in the folder the server gave it
    assert start(settings, tmp_path, {"folder": drive, "env": env}, BRIGHTWAY2_DIR=env, LCA_WRENCH_WORKER_TOKEN="x")[:2] == (None, env)


def test_start_without_the_drive(settings, tmp_path):
    """Neither the folder nor the standard one is used or made: an empty temporary folder takes their place."""
    drive = tmp_path / "drive" / "Brightway3"
    for saved, env in (({"folder": str(drive), "env": None}, {}), ({}, {"BRIGHTWAY2_DIR": str(drive)})):
        missing, used, content = start(settings, tmp_path, saved, **env)
        assert missing == str(drive) and used != str(drive) and content == []
        assert not drive.exists() and not Path(used).exists()  # removed at the end
    # the empty mount point of a drive (Linux): the folder is there, its projects are not
    drive.mkdir(parents=True)
    assert start(settings, tmp_path, {"folder": str(drive), "env": None})[0] == str(drive)
    # an empty folder given from outside is a new one, as in a script or on a test machine
    assert start(settings, tmp_path, {}, BRIGHTWAY2_DIR=str(drive))[:2] == (None, str(drive))


# ---------- choosing ----------

def test_choose_keeps_folder_and_recent(settings, tmp_path, monkeypatch):
    std = brightway_folder(tmp_path / "standard")
    monkeypatch.setattr(folder, "standard", lambda: std)
    a, b = brightway_folder(tmp_path / "a", "one"), brightway_folder(tmp_path / "b", "one", "two")
    now = folder.current()
    assert folder.choose(f' "{a}" ') == a  # pasted with quotes
    kept = json.loads(settings.read_text(encoding="utf-8"))
    assert kept == {"folder": a, "env": folder.ENV, "recent": [a, now]}
    folder.choose(b)
    folder.choose(std)
    kept = json.loads(settings.read_text(encoding="utf-8"))
    assert kept["folder"] is None and kept["recent"] == [now, b, a]
    o = folder.overview()
    assert [(r["path"], r["projects"]) for r in o["recent"]] == [(b, 2), (a, 1)]
    assert o["standard_folder"]["projects"] == 0 and o["current"]["path"] == now


def test_choose_says_what_is_wrong(settings, tmp_path):
    drive = tmp_path / "drive"
    bw = brightway_folder(drive / "Brightway3", "lca")
    (Path(bw) / "lca.1234" / "lci").mkdir(parents=True)
    (Path(bw) / "lca.1234" / "lci" / "databases.db").touch()
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "projects.db").write_bytes(b"not a database, but long enough to be read as one" * 40)
    for path, text in ((tmp_path / "none", "gibt es nicht"), (drive, f"Wähle diesen Ordner: {bw}"),
                       (Path(bw) / "lca.1234", f"Wähle den Ordner darüber: {bw}"), (tmp_path, "projects.db fehlt"),
                       (broken, "lässt sich nicht lesen"), ("Brightway3", "den ganzen Pfad"),
                       (folder.current(), "arbeitet schon")):
        with pytest.raises(ValueError) as e:
            folder.choose(str(path))
        assert text in str(e.value), path
    with pytest.raises(ValueError, match="Import"):
        folder.choose(bw, busy=lambda: "Es läuft ein Import.")
    assert not settings.exists()


@pytest.mark.skipif(WINDOWS or not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs a folder that cannot be written to")
def test_choose_refuses_a_read_only_drive(settings, tmp_path):
    bw = brightway_folder(tmp_path / "ntfs", "lca")
    os.chmod(bw, 0o555)
    try:
        assert folder.count(bw) == 1
        with pytest.raises(ValueError, match="nicht schreiben"):
            folder.choose(bw)
    finally:
        os.chmod(bw, 0o755)


def test_new_folder(settings, tmp_path, monkeypatch):
    empty, drive = tmp_path / "empty", tmp_path / "drive"
    empty.mkdir(), drive.mkdir()
    (drive / "photos").mkdir()
    assert folder.choose(str(empty), create=True) == str(empty)
    assert folder.choose(str(drive), create=True) == str(drive / "Brightway3")
    (drive / "Brightway3" / "x").mkdir()
    with pytest.raises(ValueError, match="gibt es schon"):
        folder.choose(str(drive), create=True)
    with pytest.raises(ValueError, match="schon Brightway-Projekte"):
        folder.choose(brightway_folder(tmp_path / "a"), create=True)

    def fails(path):
        raise ValueError("no")

    monkeypatch.setattr(folder, "_opens", fails)
    other = tmp_path / "other"
    (other / "x").mkdir(parents=True)
    with pytest.raises(ValueError):
        folder.choose(str(other), create=True)
    assert os.listdir(other) == ["x"]  # what was made for it is gone again


def test_listing_marks_brightway_folders(tmp_path):
    bw = brightway_folder(tmp_path / "Brightway3", "one", "two")
    (tmp_path / "Archive").mkdir(), (tmp_path / ".hidden").mkdir(), (tmp_path / "file.txt").touch()
    r = folder.listing(str(tmp_path))
    assert [(f["name"], f["projects"]) for f in r["folders"]] == [("Archive", None), ("Brightway3", 2)]
    assert r["projects"] is None and r["parent"] == str(tmp_path.parent)
    (Path(bw) / "one.1234").mkdir()
    r = folder.listing(bw)
    assert r["projects"] == 2 and r["folders"] == []  # its folders are projects: nothing to go into


# ---------- in the app ----------

def test_api_without_the_folder(tmp_path, monkeypatch):
    c = TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1", "X-Lang": "en"})
    st = c.get("/api/state").json()["folder"]
    assert st["path"] == folder.current() and not st["missing"] and st["changeable"]
    monkeypatch.setattr(folder, "MISSING", str(tmp_path / "drive"))
    st = c.get("/api/state").json()
    assert st["folder"]["missing"] and st["folder"]["path"] == str(tmp_path / "drive")
    assert st["project"] is None and st["projects"] == [] and not st["bafu2026_import"]
    assert c.get("/api/poll").json()["missing"]
    r = c.post("/api/project/new", json={"name": "lca-wrench-test-lost"})
    assert r.status_code == 409 and "Is the drive connected?" in r.json()["detail"]


def test_gone_stays_until_a_new_start(monkeypatch):
    """Files Brightway had open on a drive are unusable even when it is back: only a new start ends it."""
    monkeypatch.setattr(folder, "_lost", False)
    with monkeypatch.context() as m:
        m.setattr(folder, "has_projects", lambda path: False)
        assert folder.gone()
    assert folder.has_projects(folder.current()) and folder.gone()


def test_api_refuses_while_something_runs(settings, tmp_path, monkeypatch):
    c = TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1", "X-Lang": "en"})
    bw = brightway_folder(tmp_path / "a", "one")
    monkeypatch.setitem(montecarlo.JOBS, "x", types.SimpleNamespace(state="läuft"))
    r = c.post("/api/folder", json={"path": bw})
    assert r.status_code == 400 and "Monte Carlo" in r.json()["detail"]
    assert not settings.exists() and not folder.RESTART


def test_fixed_on_a_server(monkeypatch):
    c = TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"})
    monkeypatch.setattr(folder, "FIXED", True)
    assert c.get("/api/state").json()["folder"]["path"] is None
    assert c.get("/api/folder/overview").status_code == 403
    assert c.post("/api/folder/list", json={"path": "/"}).status_code == 403
    assert c.post("/api/folder", json={"path": "/"}).status_code == 403


def test_windows_start_script_starts_again():
    text = (ROOT / "windows" / "Start LCA Wrench.cmd").read_text(encoding="utf-8")
    assert f'set "{folder.SUPERVISED}=1"' in text
    assert text.index(":serve") < text.index("-m uvicorn") < text.index(f"if %ERRORLEVEL% equ {folder.RESTART_CODE} goto serve")


# ---------- a real server ----------

@pytest.fixture
def server(tmp_path):
    """An LCA Wrench of its own, in an empty Brightway folder; HOME too, so that its standard folder is not the user's
    (macOS, Linux)."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    first = tmp_path / "first"
    first.mkdir(), (tmp_path / "home").mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LCA_WRENCH_REGISTRY", "LCA_WRENCH_PROJECT", "XDG_"))}
    env |= {"HOME": str(tmp_path / "home"), "BRIGHTWAY2_DIR": str(first), "PYTHONWARNINGS": "ignore",
            "LCA_WRENCH_SETTINGS": str(tmp_path / "settings.json")}
    group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {"start_new_session": True}
    with open(tmp_path / "server.log", "wb") as out:
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "lca_wrench.api:app", "--port", str(port), "--log-level", "warning"],
                                cwd=ROOT, env=env, stdout=out, stderr=subprocess.STDOUT, **group)

    def call(path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"Content-Type": "application/json", "X-LCA-Wrench": "1"},
                                     data=None if body is None else json.dumps(body).encode())
        return json.load(urllib.request.urlopen(req, timeout=60))

    def wait(boot=None):
        for _ in range(240):
            try:
                at = call("/api/folder")
                if at["boot"] != boot:
                    return at
            except OSError:
                assert proc.poll() is None, (tmp_path / "server.log").read_text(errors="replace")
            time.sleep(0.25)
        raise AssertionError("no answer: " + (tmp_path / "server.log").read_text(errors="replace"))

    yield types.SimpleNamespace(call=call, wait=wait, first=str(first), proc=proc, port=port)
    from test_browser import _stop

    _stop(proc)


def test_server_starts_again_in_the_other_folder(server, tmp_path):
    """The whole way with Brightway itself: a new folder, projects of the same name in both, and back."""
    at = server.wait()
    assert at["path"] == server.first
    server.call("/api/project/new", {"name": "same name"})
    (tmp_path / "drive" / "photos").mkdir(parents=True)
    r = server.call("/api/folder", {"path": str(tmp_path / "drive"), "create": True})
    second = str(tmp_path / "drive" / "Brightway3")
    assert r["path"] == second and r["boot"] == at["boot"]
    at = server.wait(at["boot"])
    assert at["path"] == second and not at["missing"]
    st = server.call("/api/state")
    assert st["project"] is None and [p["name"] for p in st["projects"]] == ["default"]
    st = server.call("/api/project/new", {"name": "same name"})["state"]
    assert st["project"] == "same name"
    assert folder.count(second) == folder.count(server.first) == 1
    # back, and the project open there last is open again
    r = server.call("/api/folder", {"path": server.first})
    at = server.wait(r["boot"])
    assert at["path"] == server.first and server.proc.poll() is None
    assert folder.count(server.first) == 1
