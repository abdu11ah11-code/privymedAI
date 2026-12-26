"""Account helpers that need no database: email and sign-in shape checks, permissions, policy.

All names and addresses are synthetic."""

from __future__ import annotations

import pytest

from privymed.api import accounts
from privymed.api.accounts import AccountError, Policy, User


@pytest.mark.parametrize(
    ("raw", "clean"),
    [(None, None), ("", None), ("   ", None), ("  Zara.Q@Example.COM ", "zara.q@example.com")],
)
def test_emails_are_lower_cased_and_blank_means_none(raw: str | None, clean: str | None) -> None:
    assert accounts.normalise_email(raw) == clean


@pytest.mark.parametrize(
    "raw", ["zara", "zara@", "@example.com", "zara@example", "a b@example.com"]
)
def test_malformed_emails_are_refused_without_echoing_them(raw: str) -> None:
    with pytest.raises(AccountError) as err:
        accounts.normalise_email(raw)
    assert str(err.value) == "email address is not valid"  # the input is never repeated


def test_an_email_over_the_length_limit_is_refused() -> None:
    long = "a" * 60 + "@" + "b" * 200 + ".com"
    assert len(long) > accounts.MAX_EMAIL
    with pytest.raises(AccountError):
        accounts.normalise_email(long)


@pytest.mark.parametrize(
    ("identifier", "password", "ok"),
    [
        ("amina.k", "a long password", True),
        ("zara.q@example.com", "a long password", True),
        ("ab", "a long password", False),  # username too short
        ("Amina", "a long password", False),  # usernames are lower case
        ("zara@", "a long password", False),
        ("amina.k", "x" * (accounts.MAX_PASSWORD + 1), False),  # bounds hashing work
        ("amina.k", "\ud800", False),  # not encodable as UTF-8
    ],
)
def test_sign_in_shape_check(identifier: str, password: str, ok: bool) -> None:
    assert accounts.plausible_credentials(identifier, password) is ok


def _user(role: str) -> User:
    return User(id=1, username="amina.k", role=role, institute_id=1, institute="Test Institute")


def test_permissions_follow_the_role() -> None:
    assert _user("owner").permissions == list(accounts.PERMISSIONS)
    viewer = _user("viewer")
    assert viewer.can("view_reports") and not viewer.can("process")
    assert "manage_users" not in viewer.permissions
    admin = _user("admin")
    assert admin.can("manage_users") and not admin.can("manage_admins")


def test_every_role_is_known_to_the_permission_table() -> None:
    granted = set().union(*accounts.PERMISSIONS.values())
    assert granted <= set(accounts.ROLES)


def test_policy_lists_its_locked_labels() -> None:
    d = Policy().to_dict()
    assert d["labels"] == list(accounts.DEFAULT_LABELS)
    assert d["locked_labels"] == ["PATIENT", "STAFF"]
    assert set(d["locked_labels"]) <= set(d["labels"])
    assert (d["mode"], d["system"], d["indexed"]) == ("label", "hybrid", True)
