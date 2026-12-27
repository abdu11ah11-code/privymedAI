"""``privymed-admin``: the operator's tool for institutes, accounts and applications
(plans 001 and 002).

Usage::

    uv run privymed-admin create-institute "Margalla Teaching Hospital"
    uv run privymed-admin create-user --institute "Margalla Teaching Hospital" \
        --username sana --role owner [--email sana@example.org] [--temporary]
    uv run privymed-admin list
    uv run privymed-admin reset-password --username sana
    uv run privymed-admin applications list
    uv run privymed-admin applications show APP-1A2B3C4D
    uv run privymed-admin applications approve APP-1A2B3C4D [--username other.name]
    uv run privymed-admin applications reject APP-1A2B3C4D
    uv run privymed-admin applications delete APP-1A2B3C4D

The password is read from a hidden prompt (or ``PRIVYMED_NEW_PASSWORD`` for scripts), never
from a command-line argument, which would end up in shell history. ``--temporary`` makes the
person change it at first sign-in. ``approve`` creates the institute and its owner with a
generated temporary password, printed once here for the operator to deliver out of band
(PrivyMed sends no email). ``reset-password`` does the same for an existing account, owners
included: it also ends the account's sessions and restarts its sign-in failure budget.
Database: ``PRIVYMED_DB`` (default data/app/privymed.db).
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
from collections.abc import Sequence

from privymed.api.accounts import ROLES, AccountError, AccountStore
from privymed.api.auth_routes import store


def _applications(
    s: AccountStore, action: str, reference: str | None, username: str | None = None
) -> None:
    if action == "list":
        for a in s.list_applications():
            inst = a["data"]["institution"]
            print(f"{a['reference']}  {a['status']:<9}  {a['created']}  {inst['name']}")
        return
    if reference is None:
        raise SystemExit(f"applications {action} needs a reference (APP-...)")
    if action == "show":
        app = s.application(reference)
        if app is None:
            raise SystemExit("no application with that reference")
        print(json.dumps(app, indent=2, ensure_ascii=False))
    elif action == "approve":
        iid, owner, temporary = s.approve_application(reference, username)
        print(f"approved: institute {iid} created; owner account '{owner}'")
        print(f"temporary password (shown once; deliver it out of band): {temporary}")
        print("the owner must change it at first sign-in")
    elif action == "reject":
        s.reject_application(reference)
        print("rejected")
    elif action == "delete":
        print("deleted" if s.delete_application(reference) else "no such application")


def main(argv: Sequence[str] | None = None) -> None:
    """Run ``privymed-admin``: institutes, users, password resets and applications."""
    parser = argparse.ArgumentParser(description="Manage PrivyMed institutes and accounts.")
    sub = parser.add_subparsers(dest="command", required=True)
    ci = sub.add_parser("create-institute")
    ci.add_argument("name")
    cu = sub.add_parser("create-user")
    cu.add_argument("--institute", required=True, help="institute name")
    cu.add_argument("--username", required=True)
    cu.add_argument("--role", choices=ROLES, default="researcher")
    cu.add_argument("--email", help="optional; the person may then sign in with it")
    cu.add_argument("--temporary", action="store_true",
                    help="the person must change the password at first sign-in")  # fmt: skip
    sub.add_parser("list")
    rp = sub.add_parser("reset-password", help="set a temporary password (owners included)")
    rp.add_argument("--username", required=True, help="username or email address")
    ap = sub.add_parser("applications", help="institutional applications (plan 002)")
    ap.add_argument("action", choices=["list", "show", "approve", "reject", "delete"])
    ap.add_argument("reference", nargs="?")
    ap.add_argument("--username", help="approve: use this owner username instead (if taken)")
    args = parser.parse_args(argv)
    s = store()

    try:
        if args.command == "create-institute":
            iid = s.create_institute(args.name)
            print(f"institute {iid} created")
        elif args.command == "create-user":
            found = s.institute_id(args.institute)
            if found is None:
                raise SystemExit("no such institute (create it first)")
            password = os.environ.get("PRIVYMED_NEW_PASSWORD") or getpass.getpass("Password: ")
            if not os.environ.get("PRIVYMED_NEW_PASSWORD") and password != getpass.getpass(
                "Repeat: "
            ):
                raise SystemExit("passwords do not match")
            uid = s.create_user(found, args.username.lower(), password, args.role,
                                email=args.email, must_change_password=args.temporary)  # fmt: skip
            print(f"user {uid} ({args.role}) created")
        elif args.command == "reset-password":
            target = s.user_id_for(args.username)
            if target is None:
                raise SystemExit("no such user")
            temporary = s.reset_password(target)
            print(f"Temporary password for user {target}: {temporary}")
            print("Deliver it in person; it is not shown again. The account must choose a new "
                  "password at its next sign-in, and all its sessions were ended.")  # fmt: skip
        elif args.command == "applications":
            _applications(s, args.action, args.reference, args.username)
        else:
            for inst in s._q("SELECT id, name FROM institutes ORDER BY name"):
                users = s.list_users(inst["id"])
                print(f"{inst['name']}: " + ", ".join(f"{u['username']} ({u['role']})"
                                                      for u in users))  # fmt: skip
    except AccountError as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()
