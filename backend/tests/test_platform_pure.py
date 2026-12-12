import typing

import pytest

from testoriumz.platform.accounts import looks_like_email, normalize_email
from testoriumz.platform.capabilities import (
    CAPABILITIES,
    ROLES,
    Role,
    bypasses_membership,
    capabilities_for,
)
from testoriumz.platform.passwords import hash_password, password_problems, verify_password
from testoriumz.platform.tokens import new_token, token_digest

# The current product's matrix, read 2026-12-11 from
# artifacts/api-server/src/lib/auth/capabilities.ts:54-59 (decision 0004, A8).
NODE_MATRIX = {
    "admin": set(CAPABILITIES),
    "BA": {"view", "manage_requirements", "generate_plan", "edit_cases", "manage_members"},
    "tester": {"view", "generate_plan", "explore", "execute", "edit_cases", "manage_credentials"},
    "user": {"view"},
}


@pytest.mark.parametrize("role", sorted(NODE_MATRIX))
def test_matrix_matches_node(role: str) -> None:
    assert capabilities_for(role) == frozenset(NODE_MATRIX[role])


def test_unknown_role_has_nothing() -> None:
    assert capabilities_for("ghost") == frozenset()


def test_only_admin_bypasses_membership() -> None:
    assert bypasses_membership("admin")
    assert not any(bypasses_membership(r) for r in ("BA", "tester", "user"))


def test_password_round_trip() -> None:
    stored = hash_password("correct horse battery")
    assert stored.startswith("scrypt$")
    assert verify_password("correct horse battery", stored)
    assert not verify_password("wrong horse battery!", stored)


def test_same_password_different_hashes() -> None:
    assert hash_password("correct horse battery") != hash_password("correct horse battery")


def test_garbage_hash_never_verifies() -> None:
    assert not verify_password("x", "not-a-hash")
    assert not verify_password("x", "bcrypt$1$2$3$aa$bb")


@pytest.mark.parametrize(
    "stored",
    [
        "scrypt$16384$8$1$$",  # empty salt and empty hash
        "scrypt$16384$8$1$00112233445566778899aabbccddeeff$",  # empty hash
        "scrypt$16384$8$1$$" + "ab" * 32,  # empty salt
        "scrypt$x$8$1$0011$aabb",  # cost is not a number
        "scrypt$16384$8$1$zz$aabb",  # salt is not hex
    ],
)
def test_broken_stored_value_never_matches(stored: str) -> None:
    """The reference product once accepted any password for a hash with an empty salt or
    digest (decision 0004, A2). A broken row must read as a wrong password."""
    assert not verify_password("", stored)
    assert not verify_password("any password at all", stored)


def test_password_rules() -> None:
    assert password_problems("short") == ["too_short"]
    assert password_problems("long enough pass") == []
    assert password_problems("x" * 12) == []
    assert password_problems("x" * 256) == []
    assert password_problems("x" * 257) == ["too_long"]


def test_tokens_are_random_and_digest_is_stable() -> None:
    a, b = new_token(), new_token()
    assert a != b and len(a) >= 40
    assert token_digest(a) == token_digest(a)
    assert token_digest(a) != a and len(token_digest(a)) == 64


def test_role_type_matches_the_roles() -> None:
    assert typing.get_args(Role) == ROLES


def test_emails_are_normalized_and_lightly_checked() -> None:
    assert normalize_email("  Ann@Example.COM ") == "ann@example.com"
    assert looks_like_email(" Ann@Example.com ")
    for bad in ("", "ann", "ann@", "@example.com", "ann@example", "a b@example.com"):
        assert not looks_like_email(bad), bad
    assert not looks_like_email("a" * 320 + "@example.com")
