"""The bronze-zone contract: what every written object is called and what it carries."""

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from mosaic_store.errors import ContractError

_PREFIX = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*")
_EXTENSION = re.compile(r"(\.[A-Za-z0-9]+)+")
_MEDIA_RID = re.compile(r"[A-Za-z0-9._-]{1,128}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
# No leading dot, so never '.' or '..'.
_RUN_ID = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*")
# Object metadata travels in HTTP headers, so anything else must be percent-encoded first.
_SOURCE_URI = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:[!-~]+")


@dataclass(frozen=True)
class BronzeRecord:
    """The key and metadata of one object about to be written."""

    key: str
    sha256: str
    metadata: dict[str, str]


def bronze_record(
    data: bytes,
    *,
    prefix: str,
    ext: str,
    source_uri: str,
    sha256: str | None,
    media_rid: str | None,
    key_sha256: str | None,
) -> BronzeRecord:
    """Name and describe `data`, or raise ContractError if any part breaks the contract."""
    if not _EXTENSION.fullmatch(ext):
        raise ContractError(f"ext must look like '.md', not {ext!r}")
    if media_rid is not None and not _MEDIA_RID.fullmatch(media_rid):
        raise ContractError(
            f"media_rid must be 1 to 128 letters, digits, '.', '_' or '-', not {media_rid!r}"
        )
    if key_sha256 is not None and not _SHA256.fullmatch(key_sha256):
        raise ContractError(f"key_sha256 must be 64 lowercase hex digits, not {key_sha256!r}")
    digest = hashlib.sha256(data).hexdigest()
    if sha256 is not None and sha256 != digest:
        raise ContractError(f"sha256 {sha256!r} does not match the data, which hashes to {digest}")

    extra = {}
    if media_rid is not None:
        extra["media_rid"] = media_rid
    if key_sha256 is not None:
        extra["source_sha256"] = key_sha256
    return _record(prefix, f"{key_sha256 or digest}{ext}", digest, source_uri, extra)


def log_record(data: bytes, *, prefix: str, run_id: str, source_uri: str) -> BronzeRecord:
    """Name and describe one run's log, the only object that is not named by a hash."""
    if not _RUN_ID.fullmatch(run_id):
        raise ContractError(
            f"run_id must be letters, digits, '.', '_' or '-', not starting with '.': {run_id!r}"
        )
    return _record(prefix, f"_runs/{run_id}.json", hashlib.sha256(data).hexdigest(), source_uri, {})


def _record(
    prefix: str, name: str, digest: str, source_uri: str, extra: dict[str, str]
) -> BronzeRecord:
    if not _PREFIX.fullmatch(prefix):
        raise ContractError(f"prefix must be one folder name without slashes, not {prefix!r}")
    if not _SOURCE_URI.fullmatch(source_uri):
        raise ContractError(
            f"source_uri must be a URI with a scheme, percent-encoded to ASCII, not {source_uri!r}"
        )
    metadata = {
        "sha256": digest,
        "ingested_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source_uri": source_uri,
        **extra,
    }
    return BronzeRecord(f"{prefix}/{name}", digest, metadata)
