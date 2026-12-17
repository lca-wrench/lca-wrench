"""Command line of the LCA Wrench server (in Docker: docker compose exec lca-wrench python -m lca_wrench.server ...).

  serve [--host 0.0.0.0] [--port 8080]     run the gateway (the container's command)
  create-admin NAME                        a new administrator; asks for a temporary password
  reset-password NAME                      a new temporary password, e.g. when the last administrator forgot theirs
  list-users                               accounts and their roles
  backup DEST                              a consistent copy of the data folder (accounts, all projects) into DEST

Settings come from the environment (SERVER.md): LCA_WRENCH_DATA, LCA_WRENCH_TEMPLATES, LCA_WRENCH_PUBLIC_URL ...
"""

from __future__ import annotations

import argparse
import getpass
import shutil
import sqlite3
import sys
from pathlib import Path


def _password(args) -> str:
    if args.password_stdin:
        return sys.stdin.readline().rstrip("\n")
    pw = getpass.getpass("Temporary password (at least 10 characters): ")
    if pw != getpass.getpass("Again: "):
        sys.exit("The two passwords differ.")
    return pw


def backup(src: Path, dest: Path) -> int:
    """Copy the data folder; every SQLite file (accounts, Brightway projects) through SQLite's online backup, so it is
    consistent even while workers write. Sockets and SQLite's side files are left out. Returns the number of files."""
    if dest.exists() and any(dest.iterdir()):
        sys.exit(f"{dest} is not empty.")
    n = 0
    for path in sorted(src.rglob("*")):
        rel = path.relative_to(src)
        if rel.parts[0] == "run" or path.is_socket() or path.name.endswith(("-wal", "-shm", "-journal")) or dest in path.parents:
            continue
        target = dest / rel
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".db":
            with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as a, sqlite3.connect(target) as b:
                a.backup(b)
            a.close()
            b.close()
        else:
            shutil.copy2(path, target)
        n += 1
    return n


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m lca_wrench.server")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--host", default="0.0.0.0")
    s.add_argument("--port", type=int, default=8080)
    for name in ("create-admin", "reset-password"):
        c = sub.add_parser(name)
        c.add_argument("name")
        c.add_argument("--password-stdin", action="store_true", help="read the password from standard input")
    sub.add_parser("list-users")
    b = sub.add_parser("backup")
    b.add_argument("dest", type=Path)
    args = ap.parse_args(argv)

    from .gateway import Config

    cfg = Config.from_env()
    if args.cmd == "serve":
        import uvicorn

        from .gateway import create_app

        # behind the reverse proxy: it sets X-Forwarded-*; uvicorn's own handling is off, the gateway reads them
        uvicorn.run(create_app(cfg), host=args.host, port=args.port, log_level="info", proxy_headers=False,
                    server_header=False)
        return

    if args.cmd == "backup":
        print(f"{backup(cfg.data, args.dest)} files copied to {args.dest}.")
        return

    from .accounts import AccountError, Accounts

    acc = Accounts(cfg.data / "gateway.db")
    try:
        if args.cmd == "create-admin":
            acc.create_user(args.name, _password(args), "admin", must_change=True, actor="command line")
            print(f"Administrator {args.name} created. The password must be changed at the first login.")
        elif args.cmd == "reset-password":
            u = acc.user_by_name(args.name)
            if u is None:
                sys.exit(f"There is no user {args.name}.")
            acc.set_password(u["id"], _password(args), must_change=True, actor="command line")
            if u["disabled"]:
                acc.update_user(u["id"], disabled=False, actor="command line")
            print(f"New temporary password set for {args.name}; all their sessions ended.")
        else:
            for u in acc.users():
                print(f"{u['username']:<30} {u['role']:<6} {'disabled' if u['disabled'] else 'active'}")
    except AccountError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
