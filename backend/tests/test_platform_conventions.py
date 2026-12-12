"""API conventions, pure parts (Task 1.6; R1.8 to R1.11)."""

import datetime as dt
from dataclasses import dataclass

import pytest

from testoriumz.api.errors import problem_body
from testoriumz.errors import ConflictError, InvalidInputError
from testoriumz.platform.conventions import (
    check_revision,
    decode_cursor,
    encode_cursor,
    page_of,
    revision_of,
)
from testoriumz.platform.idempotency import body_hash, replay_decision


def test_check_revision_accepts_current() -> None:
    check_revision('"rev-3"', "rev-3")
    check_revision("rev-3", "rev-3")


@pytest.mark.parametrize("given", [None, "", "rev-2"])
def test_check_revision_refuses_missing_or_stale(given: str | None) -> None:
    with pytest.raises(ConflictError) as raised:
        check_revision(given, "rev-3")
    assert raised.value.code == "version_changed"


def test_cursor_round_trip() -> None:
    at = dt.datetime(2026, 12, 11, 9, 30, tzinfo=dt.UTC)
    assert decode_cursor(encode_cursor(at, "abc")) == (at, "abc")


NAIVE_TIME = encode_cursor(dt.datetime(2026, 12, 11, 9, 30), "abc")


@pytest.mark.parametrize(
    "junk", ["", "not base64!", "bm90IGpzb24", "WzEsMiwzXQ", "WyJ4IiwgInkiXQ", NAIVE_TIME]
)
def test_a_broken_cursor_is_invalid_input(junk: str) -> None:
    with pytest.raises(InvalidInputError) as raised:
        decode_cursor(junk)
    assert raised.value.code == "invalid_cursor"


def test_replay_first_time_same_and_different_body() -> None:
    h = body_hash(b'{"a":1}')
    assert replay_decision(stored_hash=None, new_hash=h) == "new"
    assert replay_decision(stored_hash=h, new_hash=h) == "replay"
    assert replay_decision(stored_hash=body_hash(b"x"), new_hash=h) == "conflict"


@dataclass(frozen=True)
class _Item:
    id: str
    created_at: dt.datetime


def _items(n: int) -> list[_Item]:
    start = dt.datetime(2026, 12, 12, tzinfo=dt.UTC)
    return [_Item(f"id-{i:03}", start + dt.timedelta(seconds=i)) for i in range(n)]


def _key(item: _Item) -> tuple[dt.datetime, str]:
    return item.created_at, item.id


def test_120_items_come_back_as_50_50_20() -> None:
    items = _items(120)
    seen: list[_Item] = []
    sizes = []
    cursor = None
    while True:
        page, cursor = page_of(items, cursor=cursor, limit=50, key=_key)
        sizes.append(len(page))
        seen += page
        if cursor is None:
            break
    assert sizes == [50, 50, 20]
    assert seen == items


def test_a_page_that_ends_exactly_has_no_next_cursor() -> None:
    page, cursor = page_of(_items(50), cursor=None, limit=50, key=_key)
    assert len(page) == 50 and cursor is None
    assert page_of([], cursor=None, limit=50, key=_key) == ([], None)


def test_items_with_the_same_time_are_ordered_by_id() -> None:
    same = dt.datetime(2026, 12, 12, tzinfo=dt.UTC)
    items = [_Item("a", same), _Item("b", same), _Item("c", same)]
    first, cursor = page_of(items, cursor=None, limit=2, key=_key)
    second, end = page_of(items, cursor=cursor, limit=2, key=_key)
    assert [i.id for i in first + second] == ["a", "b", "c"] and end is None


def test_revision_changes_with_any_part() -> None:
    base = revision_of("tester", "active", None)
    assert base == revision_of("tester", "active", None)
    assert base != revision_of("BA", "active", None)
    assert base != revision_of("tester", "disabled", None)
    assert len(base) == 16


def test_problem_details_shape() -> None:
    body = problem_body(403, "missing_capability", "This call needs 'execute'")
    assert body == {
        "type": "urn:testoriumz:problem:missing_capability",
        "title": "Forbidden",
        "status": 403,
        "detail": "This call needs 'execute'",
        "code": "missing_capability",
        "details": {},
    }
