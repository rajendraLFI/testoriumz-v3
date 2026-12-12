"""Session tokens (decision 0004, A4): the cookie holds the token; the database holds only
its SHA-256, so a copy of the database contains no usable sessions."""

from __future__ import annotations

import hashlib
import secrets


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
