"""The object store calls that modules use for files: `ObjectStore` (storage/s3.py) in the
app, `MemoryFiles` (storage/memory.py) in tests."""

from typing import Protocol


class FileStore(Protocol):
    def put_once(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None: ...

    def get(self, key: str) -> bytes: ...
