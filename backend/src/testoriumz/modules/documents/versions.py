"""Upload rules: duplicate, new version or new document (decision 0016, P1)."""

import re
from dataclasses import dataclass
from typing import Literal

# Format rules for file names only: extension, version marker, copy counter.
_EXTENSION = re.compile(r"\.[a-z0-9]{1,5}$", re.IGNORECASE)
_VERSION = re.compile(r"(?:^|[\s_\-]+)(?:v|ver|version)[\s_\-]?\d+(?:\.\d+)*$", re.IGNORECASE)
_COPY = re.compile(r"\s*\(\d+\)$")
_SEPARATORS = re.compile(r"[\s_\-]+")

UploadKind = Literal["duplicate", "new_version", "new_document"]


@dataclass(frozen=True)
class KnownVersion:
    document_id: str
    title: str
    number: int
    sha256: str


def title_stem(title: str) -> str:
    """The file name without extension, copy counter and version marker, folded."""
    stem = _EXTENSION.sub("", title.strip())
    stem = _COPY.sub("", stem)
    stem = _VERSION.sub("", stem)
    return _SEPARATORS.sub(" ", stem).strip().casefold()


def decide_upload(
    known: list[KnownVersion], title: str, sha256: str
) -> tuple[UploadKind, str | None]:
    """Same content → duplicate; same stem → new version of that document; else new."""
    for version in known:
        if version.sha256 == sha256:
            return "duplicate", version.document_id
    stem = title_stem(title)
    same = [v for v in known if title_stem(v.title) == stem]
    if same:
        return "new_version", max(same, key=lambda v: v.number).document_id
    return "new_document", None


def can_delete_version(number: int, *, latest: int) -> bool:
    return number == latest
