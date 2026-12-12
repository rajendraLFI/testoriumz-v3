"""Small account rules shared by the routes and the seed-admin command (decision 0004)."""

from __future__ import annotations

import re

# A light check only: one @, something on both sides, a dot in the domain, no spaces.
# The real proof that an address works is the admin's approval, not this pattern.
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
MAX_EMAIL_LENGTH = 320


def normalize_email(email: str) -> str:
    """Emails are trimmed and lower-cased before they are stored or looked up (A1)."""
    return email.strip().lower()


def looks_like_email(email: str) -> bool:
    email = normalize_email(email)
    return len(email) <= MAX_EMAIL_LENGTH and _EMAIL.fullmatch(email) is not None
