from typing import Any

import pytest
from botocore.exceptions import ClientError

from testoriumz.errors import ConflictError, NotFoundError
from testoriumz.storage.s3 import ObjectStore


def _client_error(code: str, status: int) -> ClientError:
    return ClientError(
        {"Error": {"Code": code, "Message": code}, "ResponseMetadata": {"HTTPStatusCode": status}},
        "op",
    )


class _Body:
    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self) -> bytes:
        return self._data


class StubS3:
    """The few S3 client calls ObjectStore makes, kept in memory."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.ignore_if_none_match = False
        self.page_size = 1000

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, **kw: Any) -> None:
        if kw.get("IfNoneMatch") == "*" and Key in self.objects and not self.ignore_if_none_match:
            raise _client_error("PreconditionFailed", 412)
        self.objects[Key] = Body

    def head_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        if Key not in self.objects:
            raise _client_error("404", 404)
        return {}

    def get_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        if Key not in self.objects:
            raise _client_error("NoSuchKey", 404)
        return {"Body": _Body(self.objects[Key])}

    def list_objects_v2(
        self, *, Bucket: str, Prefix: str, ContinuationToken: str = "", MaxKeys: int = 1000
    ) -> dict[str, Any]:
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        start = int(ContinuationToken or 0)
        page = keys[start : start + self.page_size]
        more = start + self.page_size < len(keys)
        answer: dict[str, Any] = {"IsTruncated": more}
        if page:
            answer["Contents"] = [{"Key": k} for k in page]
        if more:
            answer["NextContinuationToken"] = str(start + self.page_size)
        return answer

    def generate_presigned_url(self, op: str, Params: dict[str, str], ExpiresIn: int) -> str:
        return f"https://store/{Params['Key']}?expires={ExpiresIn}"


def _store() -> tuple[ObjectStore, StubS3]:
    stub = StubS3()
    return ObjectStore(stub, "bucket"), stub  # type: ignore[arg-type]


def test_put_get_exists() -> None:
    store, _ = _store()
    assert not store.exists("a/b.txt")
    store.put("a/b.txt", b"hello")
    assert store.exists("a/b.txt") and store.get("a/b.txt") == b"hello"
    store.put("a/b.txt", b"again")
    assert store.get("a/b.txt") == b"again"


def test_put_once_refuses_an_existing_key() -> None:
    store, stub = _store()
    store.put_once("docs/1.pdf", b"v1")
    with pytest.raises(ConflictError):
        store.put_once("docs/1.pdf", b"v2")
    stub.ignore_if_none_match = True  # a store without conditional writes
    with pytest.raises(ConflictError):
        store.put_once("docs/1.pdf", b"v2")
    assert store.get("docs/1.pdf") == b"v1"


def test_get_missing_is_not_found() -> None:
    store, _ = _store()
    with pytest.raises(NotFoundError):
        store.get("missing")


def test_presigned_get() -> None:
    store, _ = _store()
    assert store.presigned_get("a.txt", expires_seconds=60) == "https://store/a.txt?expires=60"


def test_list_keys_reads_every_page_under_the_prefix() -> None:
    store, stub = _store()
    stub.page_size = 2
    for key in ("corpus/a/expected.json", "corpus/a/doc.pdf", "corpus/b/expected.json", "other"):
        store.put(key, b"x")
    assert store.list_keys("corpus/") == [
        "corpus/a/doc.pdf",
        "corpus/a/expected.json",
        "corpus/b/expected.json",
    ]
    assert store.list_keys("nothing/") == []
