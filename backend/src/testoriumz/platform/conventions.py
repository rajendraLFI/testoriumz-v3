"""API conventions every stage reuses (Task 1.6): expected revisions (R1.9) and cursor
paging (R1.11)."""

from __future__ import annotations

import base64
import binascii
import datetime as dt
import hashlib
import json
from collections.abc import Callable, Sequence
from typing import Annotated

from fastapi import Query
from pydantic import BaseModel

from testoriumz.errors import ConflictError, InvalidInputError

DEFAULT_LIMIT = 50
MAX_LIMIT = 200

# Query parameters for every list route: `?cursor=&limit=`.
CursorQuery = Annotated[str | None, Query(max_length=500)]
LimitQuery = Annotated[int, Query(ge=1, le=MAX_LIMIT)]


class Page[T](BaseModel):
    """One page of a list. `next_cursor` is None on the last page."""

    items: list[T]
    next_cursor: str | None


# ---- revisions -----------------------------------------------------------------------


def revision_of(*parts: object) -> str:
    """A short revision from the fields that make up an item's version."""
    text = "\x1f".join("" if p is None else str(p) for p in parts)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def check_revision(if_match: str | None, current: str) -> None:
    """Missing or stale `If-Match` -> 409 `version_changed`, and nothing changes."""
    if not if_match or if_match.strip().strip('"') != current:
        raise ConflictError(
            "version_changed",
            "This item changed since you loaded it. Reload it and try again.",
        )


# ---- cursors and pages ----------------------------------------------------------------


def encode_cursor(created_at: dt.datetime, item_id: str) -> str:
    raw = json.dumps([created_at.isoformat(), item_id]).encode()
    return base64.urlsafe_b64encode(raw).decode()


def decode_cursor(cursor: str) -> tuple[dt.datetime, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        at, item_id = json.loads(base64.urlsafe_b64decode(padded.encode()))
        when = dt.datetime.fromisoformat(at)
    except ValueError, TypeError, binascii.Error:
        raise InvalidInputError("invalid_cursor", "This page link is not valid") from None
    # A time without a zone cannot be compared with stored times: refuse it here.
    if not isinstance(item_id, str) or when.tzinfo is None:
        raise InvalidInputError("invalid_cursor", "This page link is not valid")
    return when, item_id


def page_of[T](
    items: Sequence[T],
    *,
    cursor: str | None,
    limit: int,
    key: Callable[[T], tuple[dt.datetime, str]],
) -> tuple[list[T], str | None]:
    """The page after `cursor` from `items`, which must be sorted by `key` (time, id).

    V1 lists are small and come whole from the store; a later stage moves paging into the
    query when a list can grow large. The cursor format stays the same.
    """
    after = decode_cursor(cursor) if cursor else None
    remaining = [i for i in items if after is None or key(i) > after]
    page = remaining[:limit]
    more = len(remaining) > limit
    next_cursor = encode_cursor(*key(page[-1])) if page and more else None
    return page, next_cursor
