"""Reads and write-once writes against R2. The only module that may use boto3."""

import os
from collections.abc import Generator, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from typing import TYPE_CHECKING, Literal

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from mosaic_store.config import Access, BucketName, read_access, write_access
from mosaic_store.contract import BronzeRecord, bronze_record, log_record
from mosaic_store.errors import NotFoundError, StoreError

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

_MAX_CONNECTIONS = 32


@dataclass(frozen=True)
class PutResult:
    """Where the data lives, and whether this call wrote it or it was already there.

    `sha256` is the hash of the data passed in. It is also the stored object's hash, except when
    `put(key_sha256=...)` or `put_log` finds that other data already has the key.
    """

    bucket: str
    key: str
    sha256: str
    status: Literal["created", "already_exists"]


@dataclass(frozen=True)
class ObjectSummary:
    """One line of a listing."""

    key: str
    size: int
    last_modified: datetime


@dataclass(frozen=True)
class ObjectInfo:
    """One object's details. `metadata` may be empty on objects older than the contract."""

    bucket: str
    key: str
    size: int
    etag: str
    last_modified: datetime
    content_type: str
    metadata: dict[str, str]


class MosaicStore:
    """R2 as configured by `env`, by default the process environment. Threads may share one.

    Reads take `bucket`, "prod" or "scratch". Writes have no such choice: dev credentials
    always write to scratch, and prod credentials to `R2_BUCKET`.
    """

    def __init__(self, env: Mapping[str, str] | None = None) -> None:
        self._env = dict(os.environ if env is None else env)
        self._client = cache(_connect)

    def put(
        self,
        data: bytes,
        *,
        prefix: str,
        ext: str,
        source_uri: str,
        sha256: str | None = None,
        media_rid: str | None = None,
        key_sha256: str | None = None,
        content_type: str = "application/octet-stream",
    ) -> PutResult:
        """Write `data` once to `<prefix>/<sha256><ext>` with its bronze metadata.

        A `sha256` that does not match `data` is refused. An object that already exists is left
        untouched, metadata included, and reported as "already_exists".

        For data derived from another file, pass that file's hash as `key_sha256`: it names the
        object instead and is stored as `source_sha256`.
        """
        record = bronze_record(
            data,
            prefix=prefix,
            ext=ext,
            source_uri=source_uri,
            sha256=sha256,
            media_rid=media_rid,
            key_sha256=key_sha256,
        )
        return self._write(record, data, content_type)

    def put_log(self, prefix: str, run_id: str, data: bytes, source_uri: str) -> PutResult:
        """Write one run's JSON log once to `<prefix>/_runs/<run_id>.json`."""
        record = log_record(data, prefix=prefix, run_id=run_id, source_uri=source_uri)
        return self._write(record, data, "application/json")

    def _write(self, record: BronzeRecord, data: bytes, content_type: str) -> PutResult:
        access = write_access(self._env)
        status: Literal["created", "already_exists"] = "created"
        with _r2_errors(access.bucket, record.key):
            try:
                self._client(access).put_object(
                    Bucket=access.bucket,
                    Key=record.key,
                    Body=data,
                    ContentType=content_type,
                    Metadata=record.metadata,
                    IfNoneMatch="*",
                )
            except ClientError as error:
                if _http_status(error) != 412:
                    raise
                status = "already_exists"
        return PutResult(access.bucket, record.key, record.sha256, status)

    def read(self, key: str, *, bucket: BucketName = "prod") -> bytes:
        """The content of one object."""
        access = read_access(self._env, bucket)
        with _r2_errors(access.bucket, key):
            return self._client(access).get_object(Bucket=access.bucket, Key=key)["Body"].read()

    def inspect(self, key: str, *, bucket: BucketName = "prod") -> ObjectInfo:
        """One object's size, ETag and metadata, without downloading it."""
        access = read_access(self._env, bucket)
        with _r2_errors(access.bucket, key):
            head = self._client(access).head_object(Bucket=access.bucket, Key=key)
        return ObjectInfo(
            bucket=access.bucket,
            key=key,
            size=head["ContentLength"],
            etag=head["ETag"].strip('"'),
            last_modified=head["LastModified"],
            content_type=head.get("ContentType", ""),
            metadata=head["Metadata"],
        )

    def ls(self, prefix: str = "", *, bucket: BucketName = "prod") -> Iterator[ObjectSummary]:
        """Every object whose key starts with `prefix`, in key order, fetched as you iterate."""
        access = read_access(self._env, bucket)
        with _r2_errors(access.bucket, prefix):
            paginator = self._client(access).get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=access.bucket, Prefix=prefix):
                for item in page.get("Contents", []):
                    yield ObjectSummary(item["Key"], item["Size"], item["LastModified"])


def _connect(access: Access) -> "S3Client":
    return boto3.client(
        "s3",
        endpoint_url=access.endpoint,
        aws_access_key_id=access.access_key_id,
        aws_secret_access_key=access.secret_access_key,
        region_name="auto",
        config=Config(retries={"max_attempts": 5}, max_pool_connections=_MAX_CONNECTIONS),
    )


@contextmanager
def _r2_errors(bucket: str, key: str) -> Generator[None]:
    """Re-raise boto3 failures as StoreError, since callers may not import botocore."""
    try:
        yield
    except ClientError as error:
        # A missing bucket is also a 404, but is a configuration mistake, not a missing object.
        # HEAD responses have no body, so there the two look the same and the code is just "404".
        code = error.response.get("Error", {}).get("Code")
        if _http_status(error) == 404 and code != "NoSuchBucket":
            doubt = ", or no such bucket" if code == "404" else ""
            raise NotFoundError(f"no object {key!r} in {bucket}{doubt}") from error
        raise StoreError(f"R2 refused {key!r} in {bucket}: {error}") from error
    except (BotoCoreError, ValueError) as error:  # boto3 raises ValueError for a bad endpoint
        raise StoreError(f"request for {key!r} in {bucket} failed: {error}") from error


def _http_status(error: ClientError) -> int | None:
    return error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
