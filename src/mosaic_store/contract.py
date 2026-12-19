"""The bronze-zone contract: what every written object is called and what it carries."""

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from mosaic_store.errors import ContractError

_PREFIX = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*")
_EXTENSION = re.compile(r"(\.[A-Za-z0-9]+)+")
_MEDIA_RID = re.compile(r"ri\.[a-z][a-z0-9-]*\.[a-z0-9-]*\.[a-z][a-z0-9-]*\.[A-Za-z0-9._-]+")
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
) -> BronzeRecord:
    """Name and describe `data`, or raise ContractError if any part breaks the contract."""
    if not _PREFIX.fullmatch(prefix):
        raise ContractError(f"prefix must be one folder name without slashes, not {prefix!r}")
    if not _EXTENSION.fullmatch(ext):
        raise ContractError(f"ext must look like '.md', not {ext!r}")
    if not _SOURCE_URI.fullmatch(source_uri):
        raise ContractError(
            f"source_uri must be a URI with a scheme, percent-encoded to ASCII, not {source_uri!r}"
        )
    if media_rid is not None and not _MEDIA_RID.fullmatch(media_rid):
        raise ContractError(
            f"media_rid must look like 'ri.service.instance.type.id', not {media_rid!r}"
        )
    digest = hashlib.sha256(data).hexdigest()
    if sha256 is not None and sha256 != digest:
        raise ContractError(f"sha256 {sha256!r} does not match the data, which hashes to {digest}")

    metadata = {
        "sha256": digest,
        "ingested_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source_uri": source_uri,
    }
    if media_rid is not None:
        metadata["media_rid"] = media_rid
    return BronzeRecord(f"{prefix}/{digest}{ext}", digest, metadata)
