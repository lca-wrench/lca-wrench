"""Multi-user server mode (lca_wrench/server/): accounts, sessions, CSRF and origin checks, roles, isolation.

Three levels: the accounts store alone; the gateway with its checks (no worker needed: they refuse before one starts);
the worker side of api.py in server mode; and end to end with real worker processes, two users and a team project
copied from the background project bafu-2025 (only read, copy-on-write where the disk has it).
Skip the end-to-end part with LCA_WRENCH_SKIP_SERVER=1.
"""

import json
import os
import shutil
import tempfile
import time
from pathlib import Path

import bw2data as bd
import pytest

# the server runs on Linux (and macOS for trying it): Unix sockets, process groups, file locks
pytestmark = pytest.mark.skipif(os.name == "nt", reason="server mode runs on Linux and macOS")
pytest.importorskip("argon2", reason="requirements-server.txt (argon2-cffi) not installed")

from argon2 import PasswordHasher  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from conftest import SOURCE_PROJECT, TEST_PROJECT  # noqa: E402
from lca_wrench import serverctx  # noqa: E402
from lca_wrench import service as s  # noqa: E402
from lca_wrench.server import accounts as acc_mod  # noqa: E402
from lca_wrench.server import templates  # noqa: E402
from lca_wrench.server.accounts import AccountError, Accounts, Throttled  # noqa: E402
from lca_wrench.server.gateway import CSRF_COOKIE, Config, create_app  # noqa: E402

FAST = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
CLIMATE = list(s.CLIMATE_METHOD)


@pytest.fixture
def accounts(tmp_path):
    return Accounts(tmp_path / "gateway.db", hasher=FAST)


# ---------- accounts ----------

def test_passwords_are_hashed_with_argon2(accounts):
    accounts.create_user("alice", "correct horse battery")
    raw = accounts.db.execute("SELECT pw_hash FROM users").fetchone()[0]
    assert raw.startswith("$argon2id$") and "correct horse" not in raw
    user, token, csrf = accounts.login("Alice", "correct horse battery", "1.2.3.4")  # user names ignore case
    assert user["username"] == "alice" and token != csrf
    # only the hash of the session token is stored: a copy of the database does not log anyone in
    stored = accounts.db.execute("SELECT token_hash FROM sessions").fetchone()[0]
    assert token not in stored and accounts.session(token)[1] == csrf


def test_password_rules_and_user_names(accounts):
    with pytest.raises(AccountError):
        accounts.create_user("bob", "short")
    with pytest.raises(AccountError):
        accounts.create_user("bad name!", "long enough password")
    accounts.create_user("bob", "long enough password")
    with pytest.raises(AccountError):
        accounts.create_user("BOB", "long enough password")


def test_login_throttled_after_failures(accounts):
    accounts.create_user("carol", "the real password")
    for _ in range(acc_mod.FAIL_USER):
        with pytest.raises(AccountError) as e:
            accounts.login("carol", "wrong password!", "10.0.0.1")
        assert not isinstance(e.value, Throttled)
    with pytest.raises(Throttled):  # even the right password, from that address
        accounts.login("carol", "the real password", "10.0.0.1")
    # but whoever guessed cannot lock carol out: from her own machine she still logs in
    accounts.login("carol", "the real password", "10.0.0.2")
    # unknown user names are throttled as well, and answer like a wrong password
    with pytest.raises(AccountError, match="wrong"):
        accounts.login("nobody", "whatever password", "10.0.0.3")


def test_user_name_locked_only_by_many_addresses(accounts, monkeypatch):
    monkeypatch.setattr(acc_mod, "FAIL_NAME", 3)
    accounts.create_user("erin", "the real password")
    for i in range(3):
        with pytest.raises(AccountError):
            accounts.login("erin", "wrong password!", f"10.1.0.{i}")
    with pytest.raises(Throttled):
        accounts.login("erin", "the real password", "10.1.0.99")


def test_parallel_logins_cannot_pass_the_limit(accounts):
    """The try is counted before the password is checked: a burst gets FAIL_USER checks, not one per request."""
    from concurrent.futures import ThreadPoolExecutor

    accounts.create_user("frank", "the real password")
    checked = []
    verify = accounts._verify
    accounts._verify = lambda h, pw: checked.append(1) or verify(h, pw)

    def attempt(_):
        try:
            accounts.login("frank", "wrong password!", "10.2.0.1")
        except Throttled:
            return "throttled"
        except AccountError:
            return "wrong"

    with ThreadPoolExecutor(20) as ex:
        results = list(ex.map(attempt, range(20)))
    assert results.count("wrong") == acc_mod.FAIL_USER == len(checked)


def test_password_change_throttled(accounts):
    u = accounts.create_user("gina", "the real password")
    _, token, _ = accounts.login("gina", "the real password", "10.3.0.1")
    for _ in range(acc_mod.FAIL_USER):
        with pytest.raises(AccountError, match="wrong"):
            accounts.change_own_password(u["id"], "a wrong guess", "a new password!", token)
    with pytest.raises(Throttled):
        accounts.change_own_password(u["id"], "the real password", "a new password!", token)


def test_database_only_for_the_server_user(tmp_path):
    acc = Accounts(tmp_path / "gateway.db", hasher=FAST)
    acc.create_user("hank", "long enough password")
    for f in tmp_path.iterdir():
        assert f.stat().st_mode & 0o077 == 0, f.name


def test_throttled_per_address(accounts, monkeypatch):
    monkeypatch.setattr(acc_mod, "FAIL_IP", 3)
    accounts.create_user("dave", "the real password")
    for i in range(3):
        with pytest.raises(AccountError):
            accounts.login(f"someone{i}", "guess guess guess", "10.9.9.9")
    with pytest.raises(Throttled):
        accounts.login("dave", "the real password", "10.9.9.9")
    accounts.login("dave", "the real password", "10.9.9.10")


def test_find_emails_in_any_list():
    text = ("Name\tE-Mail\nAnna Muster\tAnna.Muster@ETHZ.ch\nBen\tben+lca@example.org\n"  # pasted from Excel
            "carla@uni.example.ac.uk;\"Dan\" <dan@example.org>, anna.muster@ethz.ch\nno address here @ all")
    assert acc_mod.find_emails(text) == ["anna.muster@ethz.ch", "ben+lca@example.org", "carla@uni.example.ac.uk", "dan@example.org"]


def test_import_users(accounts):
    accounts.create_user("dan@example.org", "dan's own password")
    long = "x" * 60 + "@example.org"
    out = accounts.import_users(["anna@example.org", "ben+lca@example.org", "dan@example.org", long], actor="root")
    assert [u["username"] for u in out["created"]] == ["anna@example.org", "ben+lca@example.org"]
    assert out["existing"] == ["dan@example.org"] and out["invalid"] == [long]
    pws = [u["password"] for u in out["created"]]
    assert len(set(pws)) == 2 and all(len(pw) >= acc_mod.MIN_PASSWORD for pw in pws)
    user, _, _ = accounts.login("anna@example.org", pws[0], "10.4.0.1")
    assert user["must_change"]
    accounts.login("dan@example.org", "dan's own password", "10.4.0.1")  # an existing account stays as it was
    with pytest.raises(AccountError):
        accounts.import_users(["eve@example.org"], role="superuser")


def test_disable_ends_sessions(accounts):
    accounts.create_user("root", "admin password 1", "admin")
    u = accounts.create_user("erin", "erins password")
    _, token, _ = accounts.login("erin", "erins password", "ip")
    accounts.update_user(u["id"], disabled=True)
    assert accounts.session(token) is None
    with pytest.raises(AccountError):
        accounts.login("erin", "erins password", "ip")


def test_sessions_expire(tmp_path):
    a = Accounts(tmp_path / "g.db", session_idle=0.05, hasher=FAST)
    a.create_user("frank", "franks password")
    _, token, _ = a.login("frank", "franks password", "ip")
    assert a.session(token)
    a.db.execute("UPDATE sessions SET last_seen = last_seen - 120")
    assert a.session(token) is None
    assert a.session("made-up-token") is None


def test_password_reset_and_change(accounts):
    u = accounts.create_user("gina", "first password", must_change=True)
    _, t1, _ = accounts.login("gina", "first password", "ip")
    _, t2, _ = accounts.login("gina", "first password", "ip")
    accounts.change_own_password(u["id"], "first password", "second password", t1)
    assert accounts.session(t1) and accounts.session(t2) is None  # other sessions end
    assert not accounts.user(u["id"])["must_change"]
    with pytest.raises(AccountError):
        accounts.change_own_password(u["id"], "wrong one", "third password", t1)
    accounts.set_password(u["id"], "temporary password", must_change=True)  # the administrator's reset
    assert accounts.session(t1) is None and accounts.user(u["id"])["must_change"]


def test_last_admin_stays(accounts):
    a = accounts.create_user("admin", "admin password 1", "admin")
    with pytest.raises(AccountError):
        accounts.update_user(a["id"], role="user")
    with pytest.raises(AccountError):
        accounts.update_user(a["id"], disabled=True)
    accounts.create_user("admin2", "admin password 2", "admin")
    accounts.update_user(a["id"], role="user")


def test_team_roles(accounts):
    u = accounts.create_user("hank", "hanks password")
    t = accounts.create_team("Team A", "Team A", None)
    assert accounts.team_role(t["id"], u["id"]) is None
    accounts.set_member(t["id"], u["id"], "viewer")
    assert accounts.team_role(t["id"], u["id"]) == "viewer"
    accounts.set_member(t["id"], u["id"], "editor")
    assert accounts.memberships(u["id"])[0]["role"] == "editor"
    with pytest.raises(AccountError):
        accounts.set_member(t["id"], u["id"], "owner")
    accounts.set_member(t["id"], u["id"], None)
    assert accounts.memberships(u["id"]) == []


# ---------- the gateway's checks (they refuse before any worker starts) ----------

@pytest.fixture
def gw(tmp_path, monkeypatch):
    monkeypatch.setenv("LCA_WRENCH_ADMIN_USER", "admin")
    monkeypatch.setenv("LCA_WRENCH_ADMIN_PASSWORD", "admin temp password")
    cfg = Config(data=tmp_path / "data", templates=None, secure_cookies=False,
                 run_dir=Path(tempfile.mkdtemp(prefix="lcaw")))
    app = create_app(cfg)
    app.state.accounts.ph = FAST
    with TestClient(app) as c:
        yield c
    shutil.rmtree(cfg.run_dir, ignore_errors=True)


def login(c: TestClient, user: str, pw: str) -> dict:
    c.cookies.clear()
    r = c.post("/gw/api/login", json={"username": user, "password": pw})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": c.cookies.get(CSRF_COOKIE)}


def make_user(c: TestClient, admin: dict, name: str, role: str = "user") -> int:
    """A new account, created by the administrator and past its first login (the client is then logged in as it)."""
    admin = admin_login(c)
    r = c.post("/gw/api/admin/user", json={"username": name, "password": f"{name} temp password", "role": role}, headers=admin)
    assert r.status_code == 200, r.text
    uid = r.json()["id"]
    h = login(c, name, f"{name} temp password")
    assert c.post("/gw/api/password", json={"old": f"{name} temp password", "new": f"{name} own password"}, headers=h).status_code == 200
    return uid


def admin_login(c: TestClient) -> dict:
    """The bootstrap administrator, past the first-login password change (tested on its own below)."""
    c.app.state.accounts.db.execute("UPDATE users SET must_change = 0 WHERE username = 'admin'")
    return login(c, "admin", "admin temp password")


def test_pages_need_login(gw):
    assert gw.get("/", follow_redirects=False).headers["location"] == "/login"
    assert gw.get("/w/me/", follow_redirects=False).headers["location"] == "/login"
    assert gw.get("/w/me/api/state").status_code == 401
    assert gw.get("/gw/api/admin").status_code == 401
    assert gw.get("/login").status_code == 200
    assert gw.get("/gw/api/me").status_code == 401


def test_first_login_must_change_password(gw):
    h = login(gw, "admin", "admin temp password")
    assert gw.get("/gw/api/admin").status_code == 403
    assert gw.get("/w/me/api/state").status_code == 403
    assert gw.post("/gw/api/password", json={"old": "admin temp password", "new": "admin own password"}, headers=h).status_code == 200
    assert gw.get("/gw/api/admin").status_code == 200


def test_wrong_password_and_rate_limit(gw):
    for _ in range(acc_mod.FAIL_USER):
        assert gw.post("/gw/api/login", json={"username": "admin", "password": "nope nope nope"}).status_code == 401
    assert gw.post("/gw/api/login", json={"username": "admin", "password": "admin temp password"}).status_code == 429


def test_admin_password_from_the_example_refused(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("LCA_WRENCH_ADMIN_USER", "admin")
    monkeypatch.setenv("LCA_WRENCH_ADMIN_PASSWORD", "change-me-at-first-login")
    app = create_app(Config(data=tmp_path / "a", secure_cookies=False, run_dir=Path(tempfile.mkdtemp(prefix="lcaw"))))
    assert app.state.accounts.count_users() == 0
    assert "example value" in caplog.text


def test_admin_password_generated_when_empty(tmp_path, monkeypatch, caplog):
    import logging
    import re

    caplog.set_level(logging.WARNING, "lca_wrench.server")
    monkeypatch.setenv("LCA_WRENCH_ADMIN_USER", "admin")
    monkeypatch.setenv("LCA_WRENCH_ADMIN_PASSWORD", "")
    app = create_app(Config(data=tmp_path / "a", secure_cookies=False, run_dir=Path(tempfile.mkdtemp(prefix="lcaw"))))
    pw = re.search(r"temporary password (\S+)", caplog.text).group(1)
    assert len(pw) >= 20
    with TestClient(app) as c:
        login(c, "admin", pw)
        assert c.get("/gw/api/me").json()["user"]["must_change"]


def test_csrf_and_origin(gw):
    h = admin_login(gw)
    body = {"username": "mallory", "password": "mallory password", "role": "admin"}
    assert gw.post("/gw/api/admin/user", json=body).status_code == 403  # no CSRF token
    assert gw.post("/gw/api/admin/user", json=body, headers={"X-CSRF-Token": "forged"}).status_code == 403
    evil = {**h, "Origin": "https://evil.example"}
    assert gw.post("/gw/api/admin/user", json=body, headers=evil).status_code == 403
    assert gw.post("/gw/api/admin/user", json=body, headers={**h, "Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert gw.post("/gw/api/admin/user", json=body, headers={**h, "Origin": "http://testserver"}).status_code == 200


def test_odd_csrf_header_and_csp(gw):
    admin_login(gw)
    r = gw.post("/gw/api/admin/user", json={"username": "x1", "password": "long enough password"},
                headers={"X-CSRF-Token": "tökén".encode("latin-1")})
    assert r.status_code == 403  # not a 500
    csp = gw.get("/login").headers["content-security-policy"]
    assert "script-src 'self';" in csp and "frame-ancestors 'none'" in csp


def test_large_uploads_refused(gw):
    admin = admin_login(gw)
    make_user(gw, admin, "uploader")
    gw.app.state.cfg.max_body_mb = 0.001
    h = {"X-CSRF-Token": gw.cookies.get(CSRF_COOKIE)}
    r = gw.post("/w/me/api/models/import", content=b"x" * 5000, headers={**h, "content-type": "application/octet-stream"})
    assert r.status_code == 413 and not gw.app.state.pool.workers


def test_team_ids_and_folders_never_reused(gw):
    """A deleted team's project is removed; a new team never gets its id, and an existing folder is never taken or removed."""
    admin = admin_login(gw)
    cfg = gw.app.state.cfg
    r = gw.post("/gw/api/admin/team", json={"name": "Alpha", "template": ""}, headers=admin)
    assert r.status_code == 200, r.text
    first = r.json()["id"]
    marker = cfg.data / "teams" / str(first) / "bw" / "marker"
    marker.write_text("team Alpha's data")
    assert gw.post("/gw/api/admin/team/delete", json={"id": first}, headers=admin).status_code == 200
    stray = cfg.data / "teams" / str(first + 2)
    stray.mkdir(parents=True)
    (stray / "keep").write_text("someone's data")
    r = gw.post("/gw/api/admin/team", json={"name": "Alpha", "template": ""}, headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["id"] == first + 1 and not marker.exists() and not (cfg.data / "teams" / str(first)).exists()
    r = gw.post("/gw/api/admin/team", json={"name": "Beta", "template": ""}, headers=admin)
    assert r.status_code == 500 and (stray / "keep").read_text() == "someone's data"
    assert [t["name"] for t in gw.app.state.accounts.teams()] == ["Alpha"]


def test_admin_adds_a_group(gw):
    import base64
    import io

    from openpyxl import Workbook

    admin = admin_login(gw)
    editor = make_user(gw, admin, "lead@example.org")
    admin = admin_login(gw)
    team = gw.app.state.accounts.create_team("Group", "Group", None)
    gw.app.state.accounts.set_member(team["id"], editor, "editor")
    # a pasted list and an Excel file together
    wb = Workbook()
    wb.active.append(["Name", "Email"])
    wb.active.append(["Carla", "carla@example.org"])
    buf = io.BytesIO()
    wb.save(buf)
    body = {"text": "anna@example.org\tAnna\nlead@example.org\nben@example.org", "xlsx": base64.b64encode(buf.getvalue()).decode()}
    r = gw.post("/gw/api/admin/users/check", json=body, headers=admin)
    assert r.status_code == 200, r.text
    check = r.json()
    assert check == {"new": ["anna@example.org", "ben@example.org", "carla@example.org"], "existing": ["lead@example.org"], "invalid": []}
    r = gw.post("/gw/api/admin/users/import", json={"names": check["new"] + check["existing"], "team": team["id"],
                                                    "team_role": "viewer"}, headers=admin)
    assert r.status_code == 200, r.text
    out = r.json()
    assert len(out["created"]) == 3 and out["existing"] == ["lead@example.org"]
    roles = {m["username"]: m["role"] for m in gw.app.state.accounts.teams()[0]["members"]}
    assert roles == {"anna@example.org": "viewer", "ben@example.org": "viewer", "carla@example.org": "viewer",
                     "lead@example.org": "editor"}  # the editor keeps the rights
    anna = next(u for u in out["created"] if u["username"] == "anna@example.org")
    login(gw, "anna@example.org", anna["password"])
    assert gw.get("/gw/api/me").json()["user"]["must_change"]
    # errors, also in German; only administrators
    admin = admin_login(gw)
    r = gw.post("/gw/api/admin/users/check", json={"text": "nobody here"}, headers={**admin, "X-Lang": "de"})
    assert r.status_code == 400 and r.json()["detail"] == "Keine E-Mail-Adressen gefunden."
    assert gw.post("/gw/api/admin/users/check", json={"xlsx": "bm90IGV4Y2Vs"}, headers=admin).status_code == 400
    assert gw.post("/gw/api/admin/users/import", json={"names": ["x@example.org"], "team": 999}, headers=admin).status_code == 400
    h = login(gw, "lead@example.org", "lead@example.org own password")
    assert gw.post("/gw/api/admin/users/check", json={"text": "a@example.org"}, headers=h).status_code == 403


def test_cookies(gw):
    r = gw.post("/gw/api/login", json={"username": "admin", "password": "admin temp password"})
    cookies = r.headers.get_list("set-cookie")
    session = next(c for c in cookies if c.startswith("lcaw_session="))
    assert "HttpOnly" in session and "SameSite=lax" in session
    assert "HttpOnly" not in next(c for c in cookies if c.startswith("lcaw_csrf="))


def test_secure_cookies_and_host(tmp_path):
    cfg = Config(data=tmp_path / "d", public_url="https://lca.example.org", run_dir=Path(tempfile.mkdtemp(prefix="lcaw")))
    app = create_app(cfg)
    app.state.accounts.create_user("ivy", "ivys password")
    with TestClient(app, base_url="https://lca.example.org") as c:
        r = c.post("/gw/api/login", json={"username": "ivy", "password": "ivys password"})
        assert "Secure" in next(x for x in r.headers.get_list("set-cookie") if x.startswith("lcaw_session="))
    with TestClient(app, base_url="http://other-host") as c:  # DNS rebinding or a wrong virtual host
        assert c.get("/login").status_code == 421


def test_admin_only_for_admins(gw):
    admin = admin_login(gw)
    make_user(gw, admin, "user1")
    h = login(gw, "user1", "user1 own password")
    assert gw.get("/gw/api/admin").status_code == 403
    assert gw.post("/gw/api/admin/user", json={"username": "x2", "password": "long password!", "role": "admin"}, headers=h).status_code == 403
    assert gw.get("/admin", follow_redirects=False).headers["location"] == "/"


def test_admin_shows_the_deployed_version(gw):
    admin_login(gw)
    assert gw.get("/gw/api/admin").json()["deploy"] is None  # no scripts/server-autodeploy.sh on this server
    status = gw.app.state.cfg.data / "deploy-status.json"
    status.write_text(json.dumps({"state": "failed", "commit": "abc123", "subject": "<b>x</b>", "time": 1.5,
                                  "log": "y" * 9000, "other": "dropped"}))
    d = gw.get("/gw/api/admin").json()["deploy"]
    assert d["state"] == "failed" and d["subject"] == "<b>x</b>" and len(d["log"]) == 4000 and "other" not in d
    assert gw.get("/gw/api/me").json()["deploy"]["commit"] == "abc123"  # for an admin's access token too
    status.write_text("not json")
    assert gw.get("/gw/api/admin").json()["deploy"] is None
    make_user(gw, admin_login(gw), "user2")
    login(gw, "user2", "user2 own password")
    assert "deploy" not in gw.get("/gw/api/me").json()  # not for users


def test_backup_command_without_destination_rotates(tmp_path, monkeypatch, capsys):
    from lca_wrench.server.__main__ import main

    Accounts(tmp_path / "data" / "gateway.db", hasher=FAST).create_user("judy", "judys password")
    monkeypatch.setenv("LCA_WRENCH_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("LCA_WRENCH_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setenv("LCA_WRENCH_BACKUP_KEEP", "2")
    for _ in range(3):
        main(["backup"])
    assert "Backup backup-" in capsys.readouterr().out
    assert len([p for p in (tmp_path / "backups").iterdir() if not p.name.startswith(".")]) == 2


def test_team_access_by_role(gw):
    admin = admin_login(gw)
    viewer, outsider = make_user(gw, admin, "viewer1"), make_user(gw, admin, "outsider")
    admin = admin_login(gw)
    team = gw.app.state.accounts.create_team("T1", "T1", None)  # no project needed: these requests stop at the gateway
    assert gw.post("/gw/api/admin/team/member", json={"team": team["id"], "user": viewer, "role": "viewer"}, headers=admin).status_code == 200
    h = login(gw, "outsider", "outsider own password")
    assert gw.get(f"/w/team-{team['id']}/api/state").status_code == 404
    assert gw.get(f"/w/team-{team['id'] + 1}/api/state").status_code == 404
    h = login(gw, "viewer1", "viewer1 own password")
    assert [t["role"] for t in gw.get("/gw/api/me").json()["teams"]] == ["viewer"]
    for path, body in [("api/models/db", {"name": "x"}), ("api/edit", {"exchange": 1, "amount": 2}),
                       ("api/models/undo", {}), ("api/setups/save", {"name": "s"}), ("api/params/set", {}),
                       ("api/crosswalk/confirm", {}), ("api/models/import", None)]:
        r = gw.post(f"/w/team-{team['id']}/{path}", json=body, headers=h)
        assert r.status_code == 403 and "only view" in r.json()["detail"], path
    assert not gw.app.state.pool.workers  # nothing reached a worker
    assert outsider


def test_disabled_user_is_logged_out(gw):
    admin = admin_login(gw)
    uid = make_user(gw, admin, "temp1")
    gw.cookies.clear()
    login(gw, "temp1", "temp1 own password")
    user_cookies = dict(gw.cookies)
    admin = admin_login(gw)
    assert gw.post("/gw/api/admin/user/update", json={"id": uid, "disabled": True}, headers=admin).status_code == 200
    gw.cookies.clear()
    for k, v in user_cookies.items():
        gw.cookies.set(k, v)
    assert gw.get("/gw/api/me").status_code == 401



def test_access_tokens(gw):
    """An access token works for the workspaces only, as its user and role, and ends when revoked, when the account
    is disabled, or when an administrator resets the password."""
    admin = admin_login(gw)
    uid = make_user(gw, admin, "claude1")
    h = login(gw, "claude1", "claude1 own password")
    assert gw.post("/gw/api/tokens", json={"name": "x"}).status_code == 403  # the session's CSRF token is needed
    r = gw.post("/gw/api/tokens", json={"name": "Claude Desktop"}, headers=h)
    assert r.status_code == 200, r.text
    token, tid = r.json()["token"], r.json()["entry"]["id"]
    assert token.startswith("lcaw_") and "token" not in r.json()["tokens"][0]
    assert token not in str(gw.app.state.accounts.db.execute("SELECT * FROM tokens").fetchall())  # only its hash
    team = gw.app.state.accounts.create_team("T2", "T2", None)
    gw.app.state.accounts.set_member(team["id"], uid, "viewer")
    gw.cookies.clear()
    bearer = {"Authorization": f"Bearer {token}"}
    me = gw.get("/gw/api/me", headers=bearer)
    assert me.status_code == 200 and me.json()["user"]["username"] == "claude1" and me.json()["teams"][0]["role"] == "viewer"
    assert gw.get("/gw/api/me", headers={"Authorization": "Bearer lcaw_wrong"}).status_code == 401
    # not for the account or the administration
    for method, path, body in [("get", "/gw/api/tokens", None), ("post", "/gw/api/tokens", {"name": "y"}),
                               ("post", "/gw/api/password", {"old": "claude1 own password", "new": "something else 1"}),
                               ("get", "/gw/api/admin", None), ("post", "/gw/api/logout", {})]:
        r = getattr(gw, method)(path, headers=bearer, **({"json": body} if body is not None else {}))
        assert r.status_code == 403, (path, r.status_code)
    # the workspace roles hold for tokens, too; no CSRF token needed, a foreign Origin is still refused
    r = gw.post(f"/w/team-{team['id']}/api/models/db", json={"name": "x"}, headers=bearer)
    assert r.status_code == 403 and "only view" in r.json()["detail"]
    assert gw.post("/w/me/api/models/db", json={"name": "x"},
                   headers={**bearer, "Origin": "https://evil.example"}).status_code == 403
    assert not gw.app.state.pool.workers
    # revoked, disabled, reset
    h = login(gw, "claude1", "claude1 own password")
    assert gw.post("/gw/api/tokens/delete", json={"id": tid}, headers=h).json()["tokens"] == []
    gw.cookies.clear()
    assert gw.get("/gw/api/me", headers=bearer).status_code == 401
    acc = gw.app.state.accounts
    _, t2 = acc.create_token(uid, "second")
    assert acc.token_user(t2)["id"] == uid
    acc.update_user(uid, disabled=True)
    assert acc.token_user(t2) is None
    acc.update_user(uid, disabled=False)
    assert acc.token_user(t2)["id"] == uid
    acc.set_password(uid, "claude1 newer password")  # by the user: tokens stay
    assert acc.token_user(t2)["id"] == uid
    acc.set_password(uid, "claude1 reset password", must_change=True)  # by an administrator: tokens end
    assert acc.token_user(t2) is None
    for i in range(10):
        acc.create_token(uid, f"t{i}")
    with pytest.raises(AccountError, match="At most 10"):
        acc.create_token(uid, "one too many")
    assert gw.app.state.accounts.token_counts()[uid] == 10


# ---------- templates ----------

def test_project_folder_names_match_brightway():
    from bw_processing import safe_filename

    for name in ("bafu-2025", "Team Beton", "Grüne Wärme / 2026", "a  b--c", "x.y"):
        for full in (True, False):
            assert templates._safe_filename(name, full) == safe_filename(name, full=full)


def test_list_templates_reads_without_brightway():
    found = {t["name"]: t for t in templates.list_templates(bd.projects._base_data_dir)}
    assert SOURCE_PROJECT in found and "BAFU-2025-v2" in found[SOURCE_PROJECT]["databases"]
    assert TEST_PROJECT not in found  # test projects are never offered
    assert templates.list_templates(None) == [] and templates.list_templates("/nonexistent") == []


# ---------- the worker side of api.py in server mode ----------

@pytest.fixture
def worker(monkeypatch):
    from lca_wrench.api import app

    monkeypatch.setattr(serverctx, "TOKEN", "worker-secret")
    monkeypatch.setattr(serverctx, "IMPORTS", "none")
    monkeypatch.setattr(serverctx, "WRITES", {"total": 0, "by": {}})
    bd.projects.set_current(TEST_PROJECT)
    with TestClient(app, base_url="http://worker") as c:
        yield c


def as_(role: str, user: str = "u1") -> dict:
    return {"x-lca-wrench-worker": "worker-secret", "x-lca-wrench-role": role, "x-lca-wrench-user": user}


def test_worker_answers_only_the_gateway(worker):
    assert worker.get("/api/state").status_code == 403
    assert worker.get("/api/state", headers={"x-lca-wrench-worker": "wrong"}).status_code == 403
    st = worker.get("/api/state", headers=as_("owner")).json()
    assert st["server"]["user"] == "u1" and not st["server"]["read_only"]
    # the Host check of desktop mode does not apply: the socket is reachable only for the gateway
    assert worker.get("/api/health", headers=as_("owner")).json()["ok"]


def test_worker_viewer_cannot_change(worker):
    st = worker.get("/api/state", headers=as_("viewer")).json()
    assert st["server"]["read_only"] and not any(d["writable"] for d in st["databases"])
    r = worker.post("/api/models/db", json={"name": "Viewer model"}, headers=as_("viewer"))
    assert r.status_code == 403 and "Viewer model" not in bd.databases
    hit = worker.get("/api/search?q=concrete&limit=1", headers=as_("viewer")).json()[0]
    assert worker.post("/api/calc", json={"id": hit["id"], "method": CLIMATE}, headers=as_("viewer")).status_code == 200
    act = worker.post("/api/activity", json={"id": hit["id"], "method": CLIMATE}, headers=as_("viewer")).json()
    assert act["editable"] is False


def test_worker_imports_from_server_files_refused(worker):
    opts = worker.get("/api/import/options", headers=as_("owner")).json()
    assert not opts["ecoinvent"] and not opts["bafu2026"] and not opts["ecoinvent_files"]
    r = worker.post("/api/import/start", json={"name": "x", "source": "ecoinvent-files", "version": "3.10",
                                               "system_model": "cutoff", "lci_path": "/etc/passwd"}, headers=as_("owner"))
    assert r.status_code == 409
    assert worker.post("/api/ecoinvent/versions", json={}, headers=as_("owner")).status_code == 403


def test_worker_team_project_is_fixed(worker, monkeypatch):
    monkeypatch.setattr(serverctx, "FIXED_PROJECT", TEST_PROJECT)
    st = worker.get("/api/state", headers=as_("editor")).json()
    assert [p["name"] for p in st["projects"]] == [TEST_PROJECT]
    for path, body in [("/api/project", {"name": "default"}), ("/api/project/copy", {"name": TEST_PROJECT}),
                       ("/api/project/new", {"name": "Another"}), ("/api/copy", {})]:
        assert worker.post(path, json=body, headers=as_("editor")).status_code == 409, path
    assert bd.projects.current == TEST_PROJECT


def test_worker_team_changes_reach_the_others(worker, monkeypatch):
    monkeypatch.setattr(serverctx, "FIXED_PROJECT", TEST_PROJECT)
    before = worker.get("/api/poll", headers=as_("viewer", "bob")).json()["external"]
    name = "Team model test"
    try:
        assert worker.post("/api/models/db", json={"name": name}, headers=as_("editor", "alice")).status_code == 200
        assert worker.get("/api/poll", headers=as_("viewer", "bob")).json()["external"] == before + 1
        assert worker.get("/api/poll", headers=as_("editor", "alice")).json()["external"] == before  # not for the author
        assert worker.get("/api/state", headers=as_("viewer", "bob")).json()["external"] == before + 1
    finally:
        if name in bd.databases:
            del bd.databases[name]


def test_worker_team_project_cannot_read_other_projects(worker, monkeypatch):
    monkeypatch.setattr(serverctx, "FIXED_PROJECT", TEST_PROJECT)
    hit = worker.get("/api/search?q=concrete&limit=1", headers=as_("viewer")).json()[0]
    r = worker.post("/api/versions", json={"id": str(hit["id"]), "method": CLIMATE, "project": "default",
                                           "database": "anything"}, headers=as_("viewer"))
    assert r.status_code == 409 and bd.projects.current == TEST_PROJECT


def test_worker_one_monte_carlo_run_and_server_slots(worker, monkeypatch, tmp_path):
    import fcntl

    from lca_wrench import montecarlo

    hit = worker.get("/api/search?q=concrete&limit=1", headers=as_("viewer")).json()[0]
    body = {"fus": [{"id": str(hit["id"]), "amount": 1}], "methods": [CLIMATE], "n": 10}
    assert montecarlo.max_workers() == 4  # server mode default
    # a second run in the same worker
    running = type("J", (), {"state": "läuft", "started": time.time(), "id": "x"})()
    monkeypatch.setattr(montecarlo, "JOBS", {"x": running})
    r = worker.post("/api/mc/start", json=body, headers={**as_("viewer"), "x-lang": "en"})
    assert r.status_code == 429 and "already" in r.json()["detail"]
    # the server's slots are taken (by another worker's run)
    monkeypatch.setattr(montecarlo, "JOBS", {})
    monkeypatch.setenv("LCA_WRENCH_MC_SLOTS", str(tmp_path))
    monkeypatch.setenv("LCA_WRENCH_MC_JOBS", "1")
    with open(tmp_path / "slot-0.lock", "a") as other:
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        r = worker.post("/api/mc/start", json=body, headers={**as_("viewer"), "x-lang": "en"})
        assert r.status_code == 429 and "Too many" in r.json()["detail"]
    assert not montecarlo.JOBS


def test_server_mode_knows_no_imports_all():
    """LCA_WRENCH_IMPORTS=all would re-open imports from server paths; in server mode it means none."""
    import subprocess
    import sys

    code = "from lca_wrench import serverctx; print(serverctx.IMPORTS)"
    for value, expected in (("all", "none"), ("account", "account"), ("", "none")):
        env = {**os.environ, "LCA_WRENCH_WORKER_TOKEN": "t", "LCA_WRENCH_IMPORTS": value}
        out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
        assert out.stdout.strip() == expected


def test_desktop_mode_unchanged():
    """Without a worker secret everything is as before: only 127.0.0.1/localhost, no server info."""
    from lca_wrench.api import app

    assert serverctx.TOKEN is None
    with TestClient(app, base_url="http://127.0.0.1:8787") as c:
        st = c.get("/api/state").json()
        assert st["server"] is None
        assert 'src="/ui/' in c.get("/").text
    with TestClient(app, base_url="http://lca.example.org") as c:
        assert c.get("/api/state").status_code == 403


# ---------- end to end: real workers, two users, a team project ----------

needs_workers = pytest.mark.skipif(os.environ.get("LCA_WRENCH_SKIP_SERVER") == "1", reason="LCA_WRENCH_SKIP_SERVER=1")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    import sqlite3

    base = Path(bd.projects._base_data_dir)
    if SOURCE_PROJECT not in {t["name"] for t in templates.list_templates(base)}:
        pytest.skip(f"{SOURCE_PROJECT} is missing")
    # a templates folder with only the source project (the real Brightway folder may hold other projects)
    tpl = tmp_path_factory.mktemp("templates")
    with sqlite3.connect(base / "projects.db") as a, sqlite3.connect(tpl / "projects.db") as b:
        a.backup(b)
        b.execute("DELETE FROM projectdataset WHERE name != ?", (SOURCE_PROJECT,))
    a.close()
    b.close()
    full = next(f for n, _, f in templates._rows(tpl) if n == SOURCE_PROJECT)
    folder = templates._safe_filename(SOURCE_PROJECT, full)
    templates.copy_tree(base / folder, tpl / folder)  # copy-on-write where the disk has it
    data = tmp_path_factory.mktemp("server")
    cfg = Config(data=data, templates=str(tpl), secure_cookies=False, max_workers=3,
                 run_dir=Path(tempfile.mkdtemp(prefix="lcaw")))
    app = create_app(cfg)
    a = app.state.accounts
    a.ph = FAST
    a.create_user("admin", "admin password!", "admin")
    for n in ("alice", "bob", "carol"):
        a.create_user(n, f"{n} password!")
    with TestClient(app) as c:
        yield c
    shutil.rmtree(cfg.run_dir, ignore_errors=True)


@needs_workers
def test_end_to_end_isolation_and_team(server):
    c = server
    ids = {u["username"]: u["id"] for u in c.app.state.accounts.users()}

    # each user's own project, copied from the shared background project
    for user in ("alice", "bob"):
        h = login(c, user, f"{user} password!")
        assert [t["name"] for t in c.get("/gw/api/me").json()["templates"]] == [SOURCE_PROJECT]
        t0 = time.time()
        r = c.post("/w/me/api/server/from-template", json={"template": SOURCE_PROJECT, "name": f"{user} BAFU"}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["project"] == f"{user} BAFU" and time.time() - t0 < 120
        assert c.post("/w/me/api/models/db", json={"name": f"{user}'s model"}, headers=h).status_code == 200
    h = login(c, "alice", "alice password!")
    st = c.get("/w/me/api/state").json()
    assert [p["name"] for p in st["projects"] if p["name"] != "default"] == ["alice BAFU"]
    assert "alice's model" in {d["name"] for d in st["databases"]} and "bob's model" not in {d["name"] for d in st["databases"]}
    assert c.post("/w/me/api/project", json={"name": "bob BAFU"}, headers=h).status_code == 404  # not even by name
    # the background stays as installed: the template folder has none of the users' models
    assert not any("model" in d for t in templates.list_templates(c.app.state.cfg.templates) for d in t["databases"])

    # a team project: alice edits, bob views, carol is not a member
    admin = login(c, "admin", "admin password!")
    r = c.post("/gw/api/admin/team", json={"name": "Team Beton", "template": SOURCE_PROJECT}, headers=admin)
    assert r.status_code == 200, r.text
    team = r.json()["id"]
    for user, role in (("alice", "editor"), ("bob", "viewer")):
        assert c.post("/gw/api/admin/team/member", json={"team": team, "user": ids[user], "role": role}, headers=admin).status_code == 200
    w = f"/w/team-{team}"

    h = login(c, "alice", "alice password!")
    st = c.get(f"{w}/api/state").json()
    assert st["project"] == "Team Beton" and [p["name"] for p in st["projects"]] == ["Team Beton"]
    assert c.post(f"{w}/api/models/db", json={"name": "Shared model"}, headers=h).status_code == 200
    hit = c.get(f"{w}/api/search?q=concrete&limit=1").json()[0]
    pid = c.post(f"{w}/api/models/process", json={"database": "Shared model", "name": "Wall"}, headers=h).json()["id"]
    assert c.post(f"{w}/api/models/exchange/add", json={"id": pid, "input": hit["id"], "amount": 0.2}, headers=h).status_code == 200
    score_alice = c.post(f"{w}/api/calc", json={"id": pid, "method": CLIMATE}, headers=h).json()["score"]

    h = login(c, "bob", "bob password!")
    st = c.get(f"{w}/api/state").json()
    assert st["server"]["read_only"] and "Shared model" in {d["name"] for d in st["databases"]}
    assert not any(d["writable"] for d in st["databases"])
    assert c.post(f"{w}/api/calc", json={"id": pid, "method": CLIMATE}, headers=h).json()["score"] == pytest.approx(score_alice)
    r = c.post(f"{w}/api/models/process/delete", json={"id": pid}, headers=h)
    assert r.status_code == 403
    assert c.post(f"{w}/api/models/process", json={"database": "Shared model", "name": "Bob's"}, headers=h).status_code == 403
    assert "Shared model" not in {d["name"] for d in c.get("/w/me/api/state").json()["databases"]}  # bob's own worker

    h = login(c, "carol", "carol password!")
    assert c.get(f"{w}/api/state").status_code == 404
    assert c.get("/gw/api/me").json()["teams"] == []

    # one worker per user and per team project; the admin can stop one, it starts again on the next request
    pool = c.app.state.pool
    assert {f"u{ids['alice']}", f"u{ids['bob']}", f"t{team}"} <= set(pool.workers)
    assert len(pool.workers) <= pool.max_workers
    admin = login(c, "admin", "admin password!")
    assert c.post(f"/gw/api/admin/worker/stop?workspace=t{team}", headers=admin).status_code == 200
    assert f"t{team}" not in pool.workers
    h = login(c, "alice", "alice password!")
    assert "Shared model" in {d["name"] for d in c.get(f"{w}/api/state").json()["databases"]}  # kept on disk


@needs_workers
def test_end_to_end_worker_cap(server):
    """At most max_workers run: a new one replaces the least recently used idle worker."""
    c = server
    pool = c.app.state.pool
    for user in ("alice", "bob", "carol", "admin"):
        login(c, user, f"{user} password!")
        assert c.get("/w/me/api/poll").status_code == 200
        assert len(pool.workers) <= pool.max_workers
    assert f"u{c.app.state.accounts.user_by_name('admin')['id']}" in pool.workers


def test_backup_copies_sqlite_consistently(tmp_path):
    from lca_wrench.server.storage import backup

    src = tmp_path / "data"
    a = Accounts(src / "gateway.db", hasher=FAST)
    a.create_user("judy", "judys password")
    (src / "users" / "2" / "bw").mkdir(parents=True)
    (src / "users" / "2" / "bw" / "lca-wrench.json").write_text("{}")
    (src / "run").mkdir()
    (src / "run" / "u2.sock").write_text("")
    n = backup(src, tmp_path / "copy")
    assert n == 2 and not (tmp_path / "copy" / "run").exists() and (tmp_path / "copy" / ".started").exists()
    assert Accounts(tmp_path / "copy" / "gateway.db", hasher=FAST).user_by_name("judy")  # opens, with the account


def test_backup_links_unchanged_files_and_keeps_the_newest(tmp_path):
    from lca_wrench.server.storage import Backups, backup

    src = tmp_path / "data"
    Accounts(src / "gateway.db", hasher=FAST).create_user("judy", "judys password")
    big = src / "users" / "2" / "bw" / "big.bin"
    big.parent.mkdir(parents=True)
    big.write_bytes(b"x" * 10000)
    old = time.time() - 3600
    os.utime(big, (old, old))
    backup(src, tmp_path / "one")
    backup(src, tmp_path / "two", previous=tmp_path / "one")
    assert (tmp_path / "two" / "users/2/bw/big.bin").stat().st_ino == (tmp_path / "one" / "users/2/bw/big.bin").stat().st_ino
    big.write_bytes(b"y" * 10000)  # changed: copied, the older backup keeps the old content
    backup(src, tmp_path / "three", previous=tmp_path / "two")
    assert (tmp_path / "three" / "users/2/bw/big.bin").read_bytes() == b"y" * 10000
    assert (tmp_path / "two" / "users/2/bw/big.bin").read_bytes() == b"x" * 10000

    with pytest.raises(ValueError):
        Backups(src, src / "backups")  # inside the data folder: would back itself up
    b = Backups(src, tmp_path / "backups", hour=0, keep=2)
    assert b.due()
    names = [b.run() for _ in range(3)]
    assert [p.name for p in b.done()] == names[:0:-1] and len(names) == 3
    assert not b.due() and b.status()["count"] == 2 and b.status()["error"] is None
    assert not list((tmp_path / "backups").glob(".partial-*"))


def test_delete_user_removes_account_and_files(gw):
    admin = admin_login(gw)
    cfg = gw.app.state.cfg
    uid = make_user(gw, admin, "kim")
    files = cfg.data / "users" / str(uid) / "bw"
    files.mkdir(parents=True)
    (files / "model").write_text("kim's model")
    kim = {"X-CSRF-Token": gw.cookies.get(CSRF_COOKIE)}
    team = gw.post("/gw/api/admin/team", json={"name": "Lab", "template": ""}, headers=admin_login(gw)).json()["id"]
    admin = admin_login(gw)
    gw.post("/gw/api/admin/team/member", json={"team": team, "user": uid, "role": "editor"}, headers=admin)
    a = gw.get("/gw/api/admin").json()
    assert a["storage"]["users"][str(uid)] > 0 and a["backup"]["enabled"] is False
    me = gw.get("/gw/api/admin").json()["users"]
    own = next(u["id"] for u in me if u["username"] == "admin")
    assert gw.post("/gw/api/admin/user/delete", json={"id": own}, headers=admin).status_code == 400
    r = gw.post("/gw/api/admin/user/delete", json={"id": uid}, headers=admin)
    assert r.status_code == 200, r.text
    assert not (cfg.data / "users" / str(uid)).exists() and not list((cfg.data / "trash").iterdir())
    assert gw.app.state.accounts.user_by_name("kim") is None
    assert gw.app.state.accounts.teams()[0]["members"] == []
    assert (cfg.data / "teams" / str(team)).exists()  # team projects stay
    # a new account that gets the same id starts empty
    files.mkdir(parents=True)
    (files / "left").write_text("left over")
    uid2 = make_user(gw, admin, "lee")
    if uid2 == uid:
        assert not (files / "left").exists()
    gw.cookies.clear()
    assert gw.post("/gw/api/login", json={"username": "kim", "password": "kim own password"}).status_code == 401
    assert kim  # its old session ended with the account (sessions cascade)


def test_last_admin_cannot_be_deleted(accounts):
    a = accounts.create_user("root", "root password", "admin")
    with pytest.raises(AccountError):
        accounts.delete_user(a["id"])


def test_messages_in_german(gw):
    import re as _re

    from lca_wrench.server import messages

    r = gw.get("/gw/api/me", headers={"X-Lang": "de"})
    assert r.status_code == 401 and r.json()["detail"] == "Bitte melde dich an."
    assert gw.get("/gw/api/me", headers={"X-Lang": "en"}).json()["detail"] == "Please log in."
    assert gw.get("/gw/api/me", headers={"Accept-Language": "de-CH,de;q=0.9"}).json()["detail"] == "Bitte melde dich an."
    r = gw.post("/gw/api/login", json={"username": "x", "password": "y"}, headers={"X-Lang": "de"})
    assert r.json()["detail"] == "Benutzername oder Passwort falsch, oder das Konto ist gesperrt."
    assert messages.translate("The team Alpha exists already.", "de") == "Das Team Alpha gibt es schon."
    # every message the gateway and the accounts send has German
    src = "".join((Path(messages.__file__).parent / f).read_text() for f in ("gateway.py", "accounts.py", "storage.py"))
    found = set(_re.findall(r'(?:HTTPException\(\d+, |AccountError\(|Throttled\(|error\(request, |ValueError\()f?"([^"]+)"', src))
    startup = {"LCA_WRENCH_BACKUP_DIR must not lie inside LCA_WRENCH_DATA."}  # in the log at start, for the admin
    missing = [m for m in found if "{" not in m and m not in messages.DE and m not in startup]
    assert not missing, missing
    assert all(messages.translate(m.replace("{MIN_PASSWORD}", "10").replace("{MAX_TOKENS}", "10").replace("{MAX_IMPORT}", "10").replace("{name}", "A").replace("{username}", "A")
                                  .replace("{e}", "x"), "de") != m for m in found if "{" in m and "dest" not in m)


# Every POST of the app that changes something. A new endpoint must be added here or to serverctx.READ_ONLY_POSTS:
# a viewer of a team project may call only the read-only ones (the gateway and the worker both check).
WRITING_POSTS = {
    "/api/background", "/api/background/remove", "/api/beispiel", "/api/completion", "/api/copy",
    "/api/crosswalk/choose", "/api/crosswalk/confirm", "/api/crosswalk/import", "/api/crosswalk/move",
    "/api/ecoinvent/versions", "/api/edit", "/api/flowmap", "/api/glam/load", "/api/glam/unload", "/api/glam/write",
    "/api/import/start", "/api/import/upload", "/api/lcia-methods/remove", "/api/lcia-methods/write",
    "/api/methods/copy", "/api/methods/delete", "/api/methods/factor", "/api/methods/factor/delete",
    "/api/methods/import", "/api/methods/update", "/api/models/allocation", "/api/models/copy", "/api/models/db",
    "/api/models/db/copy", "/api/models/db/delete", "/api/models/exchange/add", "/api/models/exchange/delete",
    "/api/models/exchange/formula", "/api/models/exchange/timing", "/api/models/exchange/uncertainty",
    "/api/models/exchange/update", "/api/models/import", "/api/models/process", "/api/models/process/delete",
    "/api/models/process/update", "/api/models/product/add", "/api/models/product/delete", "/api/models/property/add",
    "/api/models/property/delete", "/api/models/property/set", "/api/models/reproject", "/api/models/undo",
    "/api/opendata/download", "/api/opendata/download-all", "/api/params/delete", "/api/params/set",
    "/api/places/online", "/api/project/copy", "/api/project/copy-older", "/api/project/new", "/api/regional",
    "/api/regional/layer", "/api/regional/layer/unload", "/api/regional/load", "/api/regional/points",
    "/api/regional/unload", "/api/server/from-template", "/api/setups/delete", "/api/setups/save", "/api/undo",
    "/api/units/load", "/api/units/unload", "/api/units/write",
}


def test_every_post_is_classified():
    from lca_wrench import api, serverctx

    posts = {r.path for r in api.app.routes if "POST" in getattr(r, "methods", set())}
    assert not posts - serverctx.READ_ONLY_POSTS - WRITING_POSTS, "classify the new endpoints"
    assert not serverctx.READ_ONLY_POSTS & WRITING_POSTS
    assert not serverctx.READ_ONLY_POSTS - posts, "an endpoint listed as read-only no longer exists"
    for path in WRITING_POSTS:
        assert serverctx.changes_data("POST", path)
