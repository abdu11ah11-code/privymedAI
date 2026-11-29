"""``privymed-admin``: create institutes and accounts for the server app (plan 001).

Usage::

    uv run privymed-admin create-institute "Margalla Teaching Hospital"
    uv run privymed-admin create-user --institute "Margalla Teaching Hospital" \
        --username sana --role admin
    uv run privymed-admin list

The password is read from a hidden prompt (or ``PRIVYMED_NEW_PASSWORD`` for scripts) —
never from a command-line argument, which would end up in shell history.
Database: ``PRIVYMED_DB`` (default data/app/privymed.db).
"""

from __future__ import annotations

import argparse
import getpass
import os
from collections.abc import Sequence

from privymed.api.auth_routes import store


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Manage PrivyMed institutes and accounts.")
    sub = parser.add_subparsers(dest="command", required=True)
    ci = sub.add_parser("create-institute")
    ci.add_argument("name")
    cu = sub.add_parser("create-user")
    cu.add_argument("--institute", required=True, help="institute name")
    cu.add_argument("--username", required=True)
    cu.add_argument("--role", choices=["admin", "user"], default="user")
    sub.add_parser("list")
    args = parser.parse_args(argv)
    s = store()

    if args.command == "create-institute":
        iid = s.create_institute(args.name)
        print(f"institute {iid} created")
    elif args.command == "create-user":
        rows = s._q("SELECT id FROM institutes WHERE name = ?", (" ".join(args.institute.split()),))
        if not rows:
            raise SystemExit("no such institute (create it first)")
        password = os.environ.get("PRIVYMED_NEW_PASSWORD") or getpass.getpass("Password: ")
        if not os.environ.get("PRIVYMED_NEW_PASSWORD") and password != getpass.getpass("Repeat: "):
            raise SystemExit("passwords do not match")
        try:
            uid = s.create_user(rows[0]["id"], args.username.lower(), password, args.role)
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
        print(f"user {uid} ({args.role}) created")
    else:
        for inst in s._q("SELECT id, name FROM institutes ORDER BY name"):
            users = s.list_users(inst["id"])
            print(f"{inst['name']}: " + ", ".join(f"{u['username']} ({u['role']})" for u in users))


if __name__ == "__main__":
    main()
