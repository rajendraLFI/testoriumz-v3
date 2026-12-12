"""An in-memory version of the object store's file calls, for tests. It follows the same
rules as `ObjectStore`: `put_once` refuses a key that exists, `get` of a missing key is
404."""

from testoriumz.errors import ConflictError, NotFoundError


class MemoryFiles:
    def __init__(self) -> None:
        self.files: dict[str, tuple[bytes, str]] = {}

    def put_once(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        if key in self.files:
            raise ConflictError("object_exists", "An object with this key already exists")
        self.files[key] = (data, content_type)

    def get(self, key: str) -> bytes:
        if key not in self.files:
            raise NotFoundError("object_not_found", "No object with this key")
        return self.files[key][0]
