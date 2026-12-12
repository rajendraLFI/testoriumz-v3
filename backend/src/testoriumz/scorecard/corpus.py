"""The reference corpus in the object store (decision 0002, S2).

A document set is `<prefix><set>/`: the documents, `expected.json` (the testers' answer
sheet) and, once a stage has run, `produced.json` with the same keys. Every key is
optional, so annotators add them stage by stage.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol

EXPECTED_FILE = "expected.json"
PRODUCED_FILE = "produced.json"

VocabKeys = Mapping[str, frozenset[str]]


class Objects(Protocol):
    def list_keys(self, prefix: str) -> list[str]: ...

    def get(self, key: str) -> bytes: ...

    def put(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None: ...


def _text(value: object) -> bool:
    return isinstance(value, str)


def _optional_text(value: object) -> bool:
    return value is None or isinstance(value, str)


def _bool(value: object) -> bool:
    return isinstance(value, bool)


def _two_quotes(value: object) -> bool:
    return isinstance(value, list) and len(value) == 2 and all(isinstance(q, str) for q in value)


# Field -> (required, check, what the problem says). Format rules, not content rules.
Field = tuple[bool, Callable[[object], bool], str]
_REQ_TEXT: Field = (True, _text, "must be text")
_OPT_TEXT: Field = (False, _optional_text, "must be text")
_OPT_BOOL: Field = (False, _bool, "must be true or false")

SHAPES: dict[str, dict[str, Field]] = {
    "documents": {"file": _REQ_TEXT, "role": _REQ_TEXT},
    "sections": {"document": _REQ_TEXT, "heading": _REQ_TEXT, "purpose": _OPT_TEXT},
    "requirements": {
        "id": _OPT_TEXT,
        "quote": _REQ_TEXT,
        "actor": _OPT_TEXT,
        "document": _OPT_TEXT,
        "stated": _OPT_BOOL,
        "proof_ok": _OPT_BOOL,
    },
    "relations": {"from": _REQ_TEXT, "to": _REQ_TEXT, "type": _REQ_TEXT},
    "contradictions": {"quotes": (True, _two_quotes, "must be two quotes")},
    "criteria": {"requirement": _REQ_TEXT, "dimension": _REQ_TEXT},
    "findings": {"type": _REQ_TEXT, "quote": _REQ_TEXT},
}
ABOUT_FIELDS = frozenset({"industry", "language", "annotated_by", "checked_by"})
# Fields whose values come from a vocabulary file, checked once that file exists.
VOCAB_FIELDS: dict[tuple[str, str], str] = {
    ("documents", "role"): "document_roles",
    ("sections", "purpose"): "section_purposes",
    ("relations", "type"): "relation_types",
    ("findings", "type"): "finding_types",
}
_NOT_EMPTY = frozenset({("requirements", "quote"), ("findings", "quote")})


def _check_about(value: object) -> list[str]:
    if not isinstance(value, dict):
        return ["about must be an object"]
    problems = [f"about has unknown field '{name}'" for name in value if name not in ABOUT_FIELDS]
    problems += [f"about.{name} must be text" for name, v in value.items() if not _text(v)]
    return problems


def _check_item(key: str, index: int, item: object, vocab: VocabKeys) -> list[str]:
    where = f"{key}[{index}]"
    if not isinstance(item, dict):
        return [f"{where} must be an object"]
    shape = SHAPES[key]
    problems = [f"{where} has unknown field '{name}'" for name in item if name not in shape]
    for name, (required, check, message) in shape.items():
        if name not in item:
            if required:
                problems.append(f"{where}.{name} is missing")
            continue
        value = item[name]
        if not check(value):
            problems.append(f"{where}.{name} {message}")
        elif (key, name) in _NOT_EMPTY and not str(value).strip():
            problems.append(f"{where}.{name} is empty")
        elif (key, name) == ("contradictions", "quotes") and not all(str(q).strip() for q in value):
            problems.append(f"{where}.{name} has an empty quote")
        kind = VOCAB_FIELDS.get((key, name))
        if (
            kind is not None
            and kind in vocab
            and isinstance(value, str)
            and value not in vocab[kind]
        ):
            problems.append(f"{where}.{name} '{value}' is not in {kind}")
    return problems


def check_answer(data: object, *, vocab: VocabKeys) -> list[str]:
    """Every format problem in one `expected.json` or `produced.json`, in file order."""
    if not isinstance(data, dict):
        return ["the file must hold one JSON object"]
    problems: list[str] = []
    for key, value in data.items():
        if key == "about":
            problems += _check_about(value)
        elif key not in SHAPES:
            problems.append(f"unknown key '{key}'")
        elif not isinstance(value, list):
            problems.append(f"{key} must be a list")
        else:
            for index, item in enumerate(value):
                problems += _check_item(key, index, item, vocab)
    return problems


def load_vocab_keys(folder: Path) -> dict[str, frozenset[str]]:
    """The allowed keys of every vocabulary file in `folder` (`vocab/data/*.json`)."""
    if not folder.is_dir():
        return {}
    found: dict[str, frozenset[str]] = {}
    for path in sorted(folder.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data.get("items", [])
        found[str(data["kind"])] = frozenset(
            str(item["key"]) for item in items if not item.get("disabled")
        )
    return found


def find_sets(objects: Objects, prefix: str) -> list[str]:
    """The names of the sets: every folder under the prefix with an `expected.json`."""
    names = set()
    for key in objects.list_keys(prefix):
        parts = key[len(prefix) :].split("/")
        if len(parts) == 2 and parts[1] == EXPECTED_FILE:
            names.add(parts[0])
    return sorted(names)


def read_json(objects: Objects, key: str) -> tuple[Any, str | None]:
    """(value, None), or (None, problem) when the file is not valid JSON."""
    try:
        return json.loads(objects.get(key)), None
    except UnicodeDecodeError, json.JSONDecodeError:
        return None, "not valid JSON"


def load_set(
    objects: Objects, prefix: str, name: str, *, vocab: VocabKeys
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, list[str]]:
    """(expected, produced or None, problems) for one set."""
    keys = set(objects.list_keys(f"{prefix}{name}/"))
    found: list[dict[str, Any] | None] = []
    problems: list[str] = []
    for file in (EXPECTED_FILE, PRODUCED_FILE):
        key = f"{prefix}{name}/{file}"
        if key not in keys:
            found.append(None)
            continue
        value, broken = read_json(objects, key)
        file_problems = [broken] if broken else check_answer(value, vocab=vocab)
        problems += [f"{file}: {problem}" for problem in file_problems]
        found.append(value if not file_problems else None)
    return found[0], found[1], problems


def check_corpus(objects: Objects, prefix: str, *, vocab: VocabKeys) -> dict[str, list[str]]:
    """Problems per set; an empty list means the set is fine."""
    return {
        name: load_set(objects, prefix, name, vocab=vocab)[2] for name in find_sets(objects, prefix)
    }
