"""Accounts, sessions, teams and login throttling of the server, in one SQLite file (gateway.db).

- Passwords: argon2id (argon2-cffi). An unknown user name costs the same time as a wrong password.
- Sessions: a random token in an HttpOnly cookie; the database keeps only its SHA-256, so a copy of the database
  (a backup) does not let anyone log in. Each session has its own CSRF token.
- Access tokens: for programs (the MCP server for Claude Desktop) instead of a password. Each is shown once; the
  database keeps only its SHA-256. A token works only for the user's workspaces (not for the account or the
  administration), ends when the account is disabled or deleted or an administrator resets its password, and its
  owner can revoke it at any time.
- Roles: "admin" manages accounts and teams; "user" works in private projects and in the teams they belong to.
  In a team a member is "viewer" (reads and calculates) or "editor" (changes the team project).
- Login throttling: too many failed logins for one user name from one address, or from one address at all, lock
  further tries from there for a while. A user name alone is locked only after very many failures from many
  addresses, so nobody can keep a real user locked out by guessing from their own machine. At most a few password
  hashes (64 MiB each) are computed at once.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

ROLES = ("admin", "user")
TEAM_ROLES = ("viewer", "editor")
MIN_PASSWORD = 10
USERNAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@+-]{1,63}$")
# email addresses in any text: a pasted Excel column, a CSV, a distribution list ("Name <a@b.ch>; ...")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
MAX_IMPORT = 500  # accounts in one import
_TEMP_CHARS = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # nothing to confuse when typed from a list

# failed logins within WINDOW seconds: at most FAIL_USER per user name and address, FAIL_IP per address, and
# FAIL_NAME per user name from all addresses together (a distributed guessing attack)
WINDOW = 15 * 60
FAIL_USER = 5
FAIL_IP = 20
FAIL_NAME = 100
HASHING = 4  # password checks at the same time
MAX_TOKENS = 10  # access tokens per user
TOKEN_PREFIX = "lcaw_"

# teams: AUTOINCREMENT, so a deleted team's id, and with it its folder teams/<id> kept on disk, is never reused
_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE, pw_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user', disabled INTEGER NOT NULL DEFAULT 0, must_change INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL, last_login REAL);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    csrf TEXT NOT NULL, created REAL NOT NULL, last_seen REAL NOT NULL);
CREATE TABLE IF NOT EXISTS tokens (
    id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, name TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE, created REAL NOT NULL, last_used REAL);
CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE, project TEXT NOT NULL, template TEXT,
    created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS members (
    team_id INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL, PRIMARY KEY (team_id, user_id));
CREATE TABLE IF NOT EXISTS failures (key TEXT NOT NULL, time REAL NOT NULL);
CREATE INDEX IF NOT EXISTS failures_key ON failures(key, time);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, time REAL NOT NULL, actor TEXT, action TEXT NOT NULL,
    detail TEXT);
"""


class AccountError(ValueError):
    """A request the accounts cannot fulfil; the message is shown to the user."""


class Throttled(AccountError):
    pass


def check_password(pw: str) -> None:
    if len(pw or "") < MIN_PASSWORD:
        raise AccountError(f"The password needs at least {MIN_PASSWORD} characters.")
    if len(pw) > 1024:
        raise AccountError("The password is too long.")


def find_emails(text: str) -> list[str]:
    """The email addresses in a text, lower case, each once, in their order."""
    return list(dict.fromkeys(m.lower() for m in EMAIL.findall(text or "")))


def temp_password() -> str:
    return "".join(secrets.choice(_TEMP_CHARS) for _ in range(12))


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Accounts:
    def __init__(self, path: str | Path, session_idle: float = 12 * 3600, session_max: float = 7 * 86400,
                 hasher: PasswordHasher | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.session_idle, self.session_max = session_idle, session_max
        self.ph = hasher or PasswordHasher()
        self._dummy = self.ph.hash(secrets.token_hex(16))
        self._lock = threading.RLock()
        self._hashing = threading.BoundedSemaphore(HASHING)
        # only the server's user reads it; SQLite gives its -wal and -shm files the database file's permissions
        os.close(os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600))
        for f in (self.path, *(self.path.with_name(self.path.name + x) for x in ("-wal", "-shm"))):
            try:
                f.chmod(0o600)
            except OSError:
                pass
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        with self._lock:
            self.db.execute("PRAGMA foreign_keys = ON")
            self.db.execute("PRAGMA journal_mode = WAL")
            self.db.executescript(_SCHEMA)

    def _q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self.db.execute(sql, args).fetchall()

    def _one(self, sql: str, args: tuple = ()) -> sqlite3.Row | None:
        rows = self._q(sql, args)
        return rows[0] if rows else None

    def audit(self, actor: str | None, action: str, detail: str = "") -> None:
        self._q("INSERT INTO audit (time, actor, action, detail) VALUES (?, ?, ?, ?)", (time.time(), actor, action, detail))

    # ---------- users ----------

    def count_users(self) -> int:
        return self._one("SELECT COUNT(*) AS n FROM users")["n"]

    def create_user(self, username: str, password: str, role: str = "user", must_change: bool = False,
                    actor: str | None = None) -> dict:
        username = (username or "").strip()
        if not USERNAME.match(username):
            raise AccountError("User names have 2 to 64 characters: letters, digits and . _ @ + -")
        if role not in ROLES:
            raise AccountError("Unknown role.")
        check_password(password)
        if self.user_by_name(username):
            raise AccountError(f"The user {username} exists already.")
        self._q("INSERT INTO users (username, pw_hash, role, must_change, created) VALUES (?, ?, ?, ?, ?)",
                (username, self.ph.hash(password), role, int(must_change), time.time()))
        self.audit(actor, "create user", f"{username} ({role})")
        return self.user_by_name(username)

    def sort_names(self, names: list[str]) -> dict:
        """Which of these user names would be new accounts, which have one already, and which are not valid names."""
        out = {"new": [], "existing": [], "invalid": []}
        for name in dict.fromkeys(n.strip() for n in names if n and n.strip()):
            key = "invalid" if not USERNAME.match(name) else "existing" if self.user_by_name(name) else "new"
            out[key].append(name)
        return out

    def import_users(self, names: list[str], role: str = "user", actor: str | None = None) -> dict:
        """Accounts for many people at once (e.g. a group's email addresses), each with its own temporary password that
        must be changed at the first login. Names that have an account already are left as they are and reported."""
        if role not in ROLES:
            raise AccountError("Unknown role.")
        out = self.sort_names(names)
        if len(out["new"]) > MAX_IMPORT:
            raise AccountError(f"At most {MAX_IMPORT} accounts at once.")
        created = []
        for name in out["new"]:
            pw = temp_password()
            try:
                user = self.create_user(name, pw, role, must_change=True, actor=actor)
            except AccountError:  # created in the meantime
                out["existing"].append(name)
                continue
            created.append({**user, "password": pw})
        self.audit(actor, "import users", f"{len(created)} created, {len(out['existing'])} existing, {len(out['invalid'])} invalid")
        return {"created": created, "existing": out["existing"], "invalid": out["invalid"]}

    @staticmethod
    def _public(row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        return {"id": row["id"], "username": row["username"], "role": row["role"], "disabled": bool(row["disabled"]),
                "must_change": bool(row["must_change"]), "created": row["created"], "last_login": row["last_login"]}

    def user_by_name(self, username: str) -> dict | None:
        return self._public(self._one("SELECT * FROM users WHERE username = ?", ((username or "").strip(),)))

    def user(self, user_id: int) -> dict | None:
        return self._public(self._one("SELECT * FROM users WHERE id = ?", (user_id,)))

    def users(self) -> list[dict]:
        return [self._public(r) for r in self._q("SELECT * FROM users ORDER BY username COLLATE NOCASE")]

    def update_user(self, user_id: int, role: str | None = None, disabled: bool | None = None, actor: str | None = None) -> dict:
        u = self.user(user_id)
        if u is None:
            raise AccountError("Unknown user.")
        if role is not None:
            if role not in ROLES:
                raise AccountError("Unknown role.")
            if u["role"] == "admin" and role != "admin" and self._active_admins() <= 1:
                raise AccountError("The last administrator cannot lose this role.")
            self._q("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
        if disabled is not None:
            if disabled and u["role"] == "admin" and self._active_admins() <= 1:
                raise AccountError("The last administrator cannot be disabled.")
            self._q("UPDATE users SET disabled = ? WHERE id = ?", (int(disabled), user_id))
            if disabled:
                self._q("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        self.audit(actor, "update user", f"{u['username']}: role={role} disabled={disabled}")
        return self.user(user_id)

    def delete_user(self, user_id: int, actor: str | None = None) -> dict:
        """Remove the account with its sessions and team memberships (the caller removes the user's files)."""
        u = self.user(user_id)
        if u is None:
            raise AccountError("Unknown user.")
        if u["role"] == "admin" and not u["disabled"] and self._active_admins() <= 1:
            raise AccountError("The last administrator cannot be deleted.")
        self._q("DELETE FROM users WHERE id = ?", (user_id,))
        self.audit(actor, "delete user", u["username"])
        return u

    def _active_admins(self) -> int:
        return self._one("SELECT COUNT(*) AS n FROM users WHERE role = 'admin' AND disabled = 0")["n"]

    def set_password(self, user_id: int, password: str, must_change: bool = False, actor: str | None = None,
                     keep_session: str | None = None) -> None:
        """New password; every session of the user ends (except `keep_session`, the one changing its own password)."""
        check_password(password)
        u = self.user(user_id)
        if u is None:
            raise AccountError("Unknown user.")
        self._q("UPDATE users SET pw_hash = ?, must_change = ? WHERE id = ?", (self.ph.hash(password), int(must_change), user_id))
        keep = _hash_token(keep_session) if keep_session else ""
        self._q("DELETE FROM sessions WHERE user_id = ? AND token_hash != ?", (user_id, keep))
        if must_change:  # reset by an administrator: the account may be in the wrong hands, its tokens too
            self._q("DELETE FROM tokens WHERE user_id = ?", (user_id,))
        self.audit(actor, "set password", u["username"] + (" (temporary)" if must_change else ""))

    def change_own_password(self, user_id: int, old: str, new: str, session_token: str) -> None:
        row = self._one("SELECT pw_hash FROM users WHERE id = ?", (user_id,))
        attempt = self._attempt({f"pw:{user_id}": FAIL_USER})  # a stolen session must not guess the password
        if row is None or not self._verify(row["pw_hash"], old):
            raise AccountError("The current password is wrong.")
        self._forget(attempt)
        if old == new:
            raise AccountError("Choose a new password, not the current one.")
        u = self.user(user_id)
        self.set_password(user_id, new, actor=u["username"], keep_session=session_token)

    def _verify(self, pw_hash: str, password: str) -> bool:
        with self._hashing:
            try:
                return self.ph.verify(pw_hash, password)
            except (VerifyMismatchError, VerificationError, InvalidHashError):
                return False

    # ---------- login, throttling, sessions ----------

    def _failures(self, key: str) -> int:
        return self._one("SELECT COUNT(*) AS n FROM failures WHERE key = ? AND time > ?", (key, time.time() - WINDOW))["n"]

    def _attempt(self, limits: dict[str, int]) -> list[int]:
        """Check the limits and count this try as a failure, in one step: parallel tries cannot pass a limit together.
        Returns the rows to remove (`_forget`) when the password turns out right."""
        with self._lock:
            self._q("DELETE FROM failures WHERE time < ?", (time.time() - WINDOW,))
            if any(self._failures(key) >= limit for key, limit in limits.items()):
                raise Throttled("Too many failed tries. Try again in 15 minutes.")
            now, rows = time.time(), []
            for key in limits:
                self.db.execute("INSERT INTO failures (key, time) VALUES (?, ?)", (key, now))
                rows.append(self.db.execute("SELECT last_insert_rowid()").fetchone()[0])
            return rows

    def _forget(self, rows: list[int]) -> None:
        self._q(f"DELETE FROM failures WHERE rowid IN ({','.join('?' * len(rows))})", tuple(rows))

    def login(self, username: str, password: str, ip: str) -> tuple[dict, str, str]:
        """Check the password; returns (user, session token, csrf token). Throttled per user name and address, per
        address, and (much later) per user name."""
        name = (username or "").strip().lower()[:200]
        attempt = self._attempt({f"p:{name}|{ip}": FAIL_USER, "ip:" + ip: FAIL_IP, "u:" + name: FAIL_NAME})
        row = self._one("SELECT * FROM users WHERE username = ?", (name,)) if name and len(name) <= 64 else None
        ok = self._verify(row["pw_hash"], password or "") if row else (self._verify(self._dummy, password or "") and False)
        if not ok or row["disabled"]:
            self.audit(name[:64], "login failed", ip)
            raise AccountError("User name or password is wrong, or the account is disabled.")
        if self.ph.check_needs_rehash(row["pw_hash"]):
            self._q("UPDATE users SET pw_hash = ? WHERE id = ?", (self.ph.hash(password), row["id"]))
        self._forget(attempt)
        self._q("DELETE FROM failures WHERE key = ?", (f"p:{name}|{ip}",))
        token, csrf, now = secrets.token_urlsafe(32), secrets.token_urlsafe(32), time.time()
        self._q("INSERT INTO sessions (token_hash, user_id, csrf, created, last_seen) VALUES (?, ?, ?, ?, ?)",
                (_hash_token(token), row["id"], csrf, now, now))
        self._q("UPDATE users SET last_login = ? WHERE id = ?", (now, row["id"]))
        self.audit(row["username"], "login", ip)
        return self._public(row), token, csrf

    def session(self, token: str | None) -> tuple[dict, str] | None:
        """The user and CSRF token of a live session, or None. Expired sessions are removed."""
        if not token or len(token) > 200:
            return None
        h, now = _hash_token(token), time.time()
        row = self._one("SELECT u.*, s.csrf, s.created AS s_created, s.last_seen FROM sessions s JOIN users u ON u.id = s.user_id "
                        "WHERE s.token_hash = ?", (h,))
        if row is None:
            return None
        if row["disabled"] or now - row["last_seen"] > self.session_idle or now - row["s_created"] > self.session_max:
            self._q("DELETE FROM sessions WHERE token_hash = ?", (h,))
            return None
        if now - row["last_seen"] > 60:
            self._q("UPDATE sessions SET last_seen = ? WHERE token_hash = ?", (now, h))
        return self._public(row), row["csrf"]

    def logout(self, token: str | None) -> None:
        if token:
            self._q("DELETE FROM sessions WHERE token_hash = ?", (_hash_token(token),))

    # ---------- access tokens ----------

    def create_token(self, user_id: int, name: str) -> tuple[dict, str]:
        """A new access token; returns (its entry, the token itself), which is shown only this once."""
        name = (name or "").strip()
        if not 1 <= len(name) <= 80:
            raise AccountError("Token names have 1 to 80 characters.")
        u = self.user(user_id)
        if u is None:
            raise AccountError("Unknown user.")
        with self._lock:
            if self._one("SELECT COUNT(*) AS n FROM tokens WHERE user_id = ?", (user_id,))["n"] >= MAX_TOKENS:
                raise AccountError(f"At most {MAX_TOKENS} access tokens per account. Revoke one first.")
            token = TOKEN_PREFIX + secrets.token_urlsafe(32)
            self.db.execute("INSERT INTO tokens (user_id, name, token_hash, created) VALUES (?, ?, ?, ?)",
                            (user_id, name, _hash_token(token), time.time()))
            tid = self.db.execute("SELECT last_insert_rowid()").fetchone()[0]
        self.audit(u["username"], "create token", name)
        return next(t for t in self.tokens(user_id) if t["id"] == tid), token

    def tokens(self, user_id: int) -> list[dict]:
        return [dict(r) for r in self._q("SELECT id, name, created, last_used FROM tokens WHERE user_id = ? ORDER BY created",
                                         (user_id,))]

    def token_counts(self) -> dict[int, int]:
        return {r["user_id"]: r["n"] for r in self._q("SELECT user_id, COUNT(*) AS n FROM tokens GROUP BY user_id")}

    def delete_token(self, user_id: int, token_id: int) -> None:
        row = self._one("SELECT name FROM tokens WHERE id = ? AND user_id = ?", (token_id, user_id))
        if row is None:
            raise AccountError("Unknown access token.")
        self._q("DELETE FROM tokens WHERE id = ?", (token_id,))
        u = self.user(user_id)
        self.audit(u["username"] if u else None, "delete token", row["name"])

    def token_user(self, token: str | None) -> dict | None:
        """The user of a valid access token, or None (unknown token, disabled account)."""
        if not token or not token.startswith(TOKEN_PREFIX) or len(token) > 200:
            return None
        h, now = _hash_token(token), time.time()
        row = self._one("SELECT u.*, t.last_used AS t_used FROM tokens t JOIN users u ON u.id = t.user_id WHERE t.token_hash = ?",
                        (h,))
        if row is None or row["disabled"]:
            return None
        if row["t_used"] is None or now - row["t_used"] > 60:
            self._q("UPDATE tokens SET last_used = ? WHERE token_hash = ?", (now, h))
        return self._public(row)

    # ---------- teams ----------

    def create_team(self, name: str, project: str, template: str | None, actor: str | None = None) -> dict:
        name = (name or "").strip()
        if not 2 <= len(name) <= 80:
            raise AccountError("Team names have 2 to 80 characters.")
        if self._one("SELECT id FROM teams WHERE name = ?", (name,)):
            raise AccountError(f"The team {name} exists already.")
        self._q("INSERT INTO teams (name, project, template, created) VALUES (?, ?, ?, ?)",
                (name, project, template, time.time()))
        self.audit(actor, "create team", f"{name} from {template or 'empty project'}")
        return self.team_by_name(name)

    def team_by_name(self, name: str) -> dict | None:
        r = self._one("SELECT * FROM teams WHERE name = ?", (name,))
        return dict(r) if r else None

    def team(self, team_id: int) -> dict | None:
        r = self._one("SELECT * FROM teams WHERE id = ?", (team_id,))
        return dict(r) if r else None

    def teams(self) -> list[dict]:
        out = []
        for r in self._q("SELECT * FROM teams ORDER BY name COLLATE NOCASE"):
            members = self._q("SELECT u.id, u.username, m.role FROM members m JOIN users u ON u.id = m.user_id "
                              "WHERE m.team_id = ? ORDER BY u.username COLLATE NOCASE", (r["id"],))
            out.append({**dict(r), "members": [dict(m) for m in members]})
        return out

    def delete_team(self, team_id: int, actor: str | None = None) -> None:
        t = self.team(team_id)
        if t is None:
            raise AccountError("Unknown team.")
        self._q("DELETE FROM teams WHERE id = ?", (team_id,))
        self.audit(actor, "delete team", t["name"])

    def set_member(self, team_id: int, user_id: int, role: str | None, actor: str | None = None) -> None:
        """Add or change a member (role viewer/editor), or remove them (role None)."""
        t, u = self.team(team_id), self.user(user_id)
        if t is None or u is None:
            raise AccountError("Unknown team or user.")
        if role is None:
            self._q("DELETE FROM members WHERE team_id = ? AND user_id = ?", (team_id, user_id))
        elif role in TEAM_ROLES:
            self._q("INSERT INTO members (team_id, user_id, role) VALUES (?, ?, ?) "
                    "ON CONFLICT(team_id, user_id) DO UPDATE SET role = excluded.role", (team_id, user_id, role))
        else:
            raise AccountError("Team roles are viewer and editor.")
        self.audit(actor, "team member", f"{t['name']}: {u['username']} -> {role or 'removed'}")

    def memberships(self, user_id: int) -> list[dict]:
        rows = self._q("SELECT t.id, t.name, t.project, m.role FROM members m JOIN teams t ON t.id = m.team_id "
                       "WHERE m.user_id = ? ORDER BY t.name COLLATE NOCASE", (user_id,))
        return [dict(r) for r in rows]

    def team_role(self, team_id: int, user_id: int) -> str | None:
        r = self._one("SELECT role FROM members WHERE team_id = ? AND user_id = ?", (team_id, user_id))
        return r["role"] if r else None

    def recent_audit(self, limit: int = 100) -> list[dict]:
        return [dict(r) for r in self._q("SELECT time, actor, action, detail FROM audit ORDER BY id DESC LIMIT ?", (limit,))]
