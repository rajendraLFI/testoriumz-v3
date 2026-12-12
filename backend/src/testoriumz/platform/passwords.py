"""Password hashing with the standard library's scrypt (decision 0004, A2). No new dependency.

Stored as `scrypt$N$r$p$<salt hex>$<hash hex>`. The cost settings are stored with each
hash, so they can be raised later without breaking old passwords.

Hashing is slow on purpose: async routes call these functions through
`asyncio.to_thread`, so they never block other requests.
"""

from __future__ import annotations

import functools
import hashlib
import hmac
import secrets

MIN_LENGTH = 12
MAX_LENGTH = 256
_N, _R, _P, _LEN = 2**14, 8, 1, 32


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=_LEN)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${dk.hex()}"


@functools.cache
def _dummy_hash() -> str:
    return hash_password("timing only, never a real password")


def dummy_verify(password: str) -> None:
    """Spends the time of one real check. Login calls it for an unknown email, so the
    answer takes as long as for a real account and does not reveal which emails exist
    (decision 0004, A3)."""
    verify_password(password, _dummy_hash())


def verify_password(password: str, stored: str) -> bool:
    """True only for the right password. A broken or unknown stored value never matches
    and never raises: a corrupt row must read as a wrong password, not as an error."""
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt, expected = bytes.fromhex(parts[4]), bytes.fromhex(parts[5])
        # An empty salt or hash must never match. (The reference product once compared an
        # empty derived key with an empty expected one, and accepted any password.)
        if not salt or not expected:
            return False
        # hashlib's default memory cap (32 MB) also stops a row with a huge cost.
        got = hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=len(expected))
    except ValueError, OverflowError:
        return False
    return hmac.compare_digest(got, expected)


def password_problems(password: str) -> list[str]:
    """Codes for what is wrong with a new password; empty when it is fine. The rule is
    length only: 12 to 256 characters (decision 0004, A2)."""
    if len(password) < MIN_LENGTH:
        return ["too_short"]
    if len(password) > MAX_LENGTH:
        return ["too_long"]
    return []
