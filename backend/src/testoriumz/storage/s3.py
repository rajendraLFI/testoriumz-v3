"""S3-compatible object storage (MinIO locally).

`python -m testoriumz.storage.s3 ensure-bucket` creates the bucket if it is missing; the
API container runs it at start-up.
"""

import sys
from typing import TYPE_CHECKING

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from testoriumz.config import Settings
from testoriumz.errors import ConflictError, NotFoundError

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

_MISSING = frozenset({"404", "NoSuchKey", "NotFound", "NoSuchBucket"})
_EXISTS = frozenset({"PreconditionFailed", "412", "ConditionalRequestConflict"})


def _code(exc: ClientError) -> str:
    return str(exc.response.get("Error", {}).get("Code", ""))


class ObjectStore:
    def __init__(self, client: S3Client, bucket: str) -> None:
        self._client = client
        self.bucket = bucket

    @classmethod
    def from_settings(cls, settings: Settings) -> ObjectStore:
        access = settings.s3_access_key.get_secret_value() if settings.s3_access_key else None
        secret = settings.s3_secret_key.get_secret_value() if settings.s3_secret_key else None
        client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            region_name=settings.s3_region,
            aws_access_key_id=access,
            aws_secret_access_key=secret,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                connect_timeout=5,
                read_timeout=60,
                retries={"max_attempts": 3, "mode": "standard"},
            ),
        )
        return cls(client, settings.s3_bucket)

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        self._client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def put_once(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        """Stores the object only if the key is new; raises ConflictError if it exists.

        The existence check comes first; the conditional write (`If-None-Match: *`) also
        refuses a key written by someone else in the meantime.
        """
        if self.exists(key):
            raise ConflictError("object_exists", "An object with this key already exists")
        try:
            self._client.put_object(
                Bucket=self.bucket, Key=key, Body=data, ContentType=content_type, IfNoneMatch="*"
            )
        except ClientError as exc:
            if _code(exc) in _EXISTS:
                raise ConflictError(
                    "object_exists", "An object with this key already exists"
                ) from exc
            raise

    def get(self, key: str) -> bytes:
        try:
            response = self._client.get_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if _code(exc) in _MISSING:
                raise NotFoundError("object_not_found", "No object with this key") from exc
            raise
        return response["Body"].read()

    def exists(self, key: str) -> bool:
        try:
            self._client.head_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if _code(exc) in _MISSING:
                return False
            raise
        return True

    def list_keys(self, prefix: str) -> list[str]:
        """Every key under the prefix, in key order (S3 lists them sorted)."""
        keys: list[str] = []
        token = ""
        while True:
            if token:
                page = self._client.list_objects_v2(
                    Bucket=self.bucket, Prefix=prefix, ContinuationToken=token
                )
            else:
                page = self._client.list_objects_v2(Bucket=self.bucket, Prefix=prefix)
            keys.extend(item["Key"] for item in page.get("Contents", []) if "Key" in item)
            token = page.get("NextContinuationToken", "")
            if not page.get("IsTruncated") or not token:
                return keys

    def presigned_get(self, key: str, expires_seconds: int = 300) -> str:
        return self._client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=expires_seconds
        )

    def check(self) -> None:
        """For the health check: raises if the bucket cannot be reached."""
        self._client.head_bucket(Bucket=self.bucket)

    def ensure_bucket(self) -> None:
        try:
            self._client.head_bucket(Bucket=self.bucket)
        except ClientError as exc:
            if _code(exc) not in _MISSING:
                raise
            self._client.create_bucket(Bucket=self.bucket)


def main(argv: list[str]) -> int:
    if argv != ["ensure-bucket"]:
        print("usage: python -m testoriumz.storage.s3 ensure-bucket", file=sys.stderr)
        return 2
    store = ObjectStore.from_settings(Settings())
    store.ensure_bucket()
    print(f"bucket ready: {store.bucket}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
