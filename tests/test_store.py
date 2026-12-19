import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from conftest import DEV, PROD

from mosaic_store import (
    ConfigError,
    ContractError,
    MosaicStore,
    NotFoundError,
    PutResult,
    StoreError,
)

DATA = b"# Annual report"
SHA = hashlib.sha256(DATA).hexdigest()
SOURCE = "https://example.com/report.pdf"
RID = "ri.mio.main.media-item.0a1b-2c3d"


def keys(r2: Any, bucket: str) -> list[str]:
    return [item["Key"] for item in r2.list_objects_v2(Bucket=bucket).get("Contents", [])]


def test_put_writes_a_flat_key_with_bronze_metadata(r2: Any) -> None:
    result = MosaicStore(DEV).put(
        DATA,
        prefix="markdown",
        ext=".md",
        source_uri=SOURCE,
        sha256=SHA,
        media_rid=RID,
        content_type="text/markdown",
    )

    assert (result.bucket, result.key) == ("scratch", f"markdown/{SHA}.md")
    assert (result.sha256, result.status) == (SHA, "created")
    assert keys(r2, "p123-mosaic") == []
    stored = r2.get_object(Bucket="scratch", Key=result.key)
    assert stored["Body"].read() == DATA
    assert stored["ContentType"] == "text/markdown"
    ingested_at = datetime.fromisoformat(stored["Metadata"].pop("ingested_at"))
    assert ingested_at.utcoffset() == timedelta(0)
    assert abs(datetime.now(UTC) - ingested_at) < timedelta(minutes=1)
    assert stored["Metadata"] == {"sha256": SHA, "source_uri": SOURCE, "media_rid": RID}


def test_prod_credentials_write_production(r2: Any) -> None:
    result = MosaicStore(PROD).put(DATA, prefix="markdown", ext=".meta.json", source_uri=SOURCE)
    assert result.bucket == "p123-mosaic"
    assert keys(r2, "p123-mosaic") == [f"markdown/{SHA}.meta.json"]


def test_second_put_leaves_the_first_untouched(r2: Any) -> None:
    store = MosaicStore(DEV)
    first = store.put(DATA, prefix="markdown", ext=".md", source_uri=SOURCE)
    second = store.put(DATA, prefix="markdown", ext=".md", source_uri="https://example.com/other")

    assert second.status == "already_exists"
    assert second.key == first.key
    assert store.inspect(first.key, bucket="scratch").metadata["source_uri"] == SOURCE


@pytest.mark.parametrize(
    "broken",
    [
        {"prefix": ""},
        {"prefix": "markdown/2026"},
        {"prefix": "markdown/"},
        {"prefix": ".."},
        {"ext": ""},
        {"ext": "md"},
        {"ext": "/a.md"},
        {"source_uri": ""},
        {"source_uri": "report.pdf"},
        {"source_uri": "https://example.com/a b.pdf"},
        {"source_uri": "https://example.com/é.pdf"},
        {"sha256": "0" * 64},
        {"media_rid": ""},
        {"media_rid": "a/b"},
        {"media_rid": "a" * 129},
        {"key_sha256": ""},
        {"key_sha256": "A" * 64},
        {"key_sha256": "a" * 63},
    ],
)
def test_contract_violations_are_refused(r2: Any, broken: dict[str, str]) -> None:
    valid = {"prefix": "markdown", "ext": ".md", "source_uri": SOURCE}
    with pytest.raises(ContractError):
        MosaicStore(DEV).put(DATA, **(valid | broken))
    assert keys(r2, "scratch") == []


def test_derived_data_is_named_by_its_source(r2: Any) -> None:
    store = MosaicStore(DEV)
    source_sha = "a" * 64

    def put(data: bytes) -> PutResult:
        return store.put(
            data, prefix="markdown", ext=".md", source_uri=SOURCE, key_sha256=source_sha
        )

    result = put(DATA)
    assert (result.key, result.sha256) == (f"markdown/{source_sha}.md", SHA)
    metadata = store.inspect(result.key, bucket="scratch").metadata
    assert (metadata["sha256"], metadata["source_sha256"]) == (SHA, source_sha)

    assert put(b"a later extraction").status == "already_exists"
    assert store.read(result.key, bucket="scratch") == DATA


@pytest.mark.parametrize("rid", ["rid-000001", RID, "a" * 128])
def test_media_rid_may_be_any_safe_identifier(r2: Any, rid: str) -> None:
    store = MosaicStore(DEV)
    key = store.put(DATA, prefix="markdown", ext=".md", source_uri=SOURCE, media_rid=rid).key
    assert store.inspect(key, bucket="scratch").metadata["media_rid"] == rid


def test_put_log_writes_once_under_runs(r2: Any) -> None:
    store = MosaicStore(DEV)
    run_id = "20261219T063000Z_0a1b2c3d"
    result = store.put_log("markdown", run_id, b"{}", SOURCE)

    assert (result.key, result.status) == (f"markdown/_runs/{run_id}.json", "created")
    info = store.inspect(result.key, bucket="scratch")
    assert info.content_type == "application/json"
    assert info.metadata.pop("ingested_at")
    assert info.metadata == {"sha256": hashlib.sha256(b"{}").hexdigest(), "source_uri": SOURCE}

    assert store.put_log("markdown", run_id, b"[]", SOURCE).status == "already_exists"
    assert store.read(result.key, bucket="scratch") == b"{}"


@pytest.mark.parametrize(
    ("prefix", "run_id", "source_uri"),
    [
        ("markdown", "", SOURCE),
        ("markdown", "a/b", SOURCE),
        ("markdown", "a\\b", SOURCE),
        ("markdown", "..", SOURCE),
        ("a/b", "run", SOURCE),
        ("markdown", "run", "report.pdf"),
    ],
)
def test_put_log_refuses_unsafe_names(r2: Any, prefix: str, run_id: str, source_uri: str) -> None:
    with pytest.raises(ContractError):
        MosaicStore(DEV).put_log(prefix, run_id, b"{}", source_uri)
    assert keys(r2, "scratch") == []


def test_dev_write_to_production_fails_before_any_client_exists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_client(*args: object, **kwargs: object) -> None:
        pytest.fail("a client was created")

    monkeypatch.setattr("mosaic_store.store.boto3.client", no_client)
    store = MosaicStore(DEV | {"R2_SCRATCH_BUCKET": "p123-mosaic"})
    with pytest.raises(ConfigError, match="p123-mosaic"):
        store.put(DATA, prefix="markdown", ext=".md", source_uri=SOURCE)
    with pytest.raises(ConfigError, match="p123-mosaic"):
        store.put_log("markdown", "run", b"{}", SOURCE)


def test_read_takes_the_bucket(r2: Any) -> None:
    r2.put_object(Bucket="p123-mosaic", Key="documents/old/a.pdf", Body=b"prod")
    r2.put_object(Bucket="scratch", Key="documents/old/a.pdf", Body=b"scratch")
    store = MosaicStore(DEV)
    assert store.read("documents/old/a.pdf") == b"prod"
    assert store.read("documents/old/a.pdf", bucket="scratch") == b"scratch"


def test_missing_object_is_not_found(r2: Any) -> None:
    store = MosaicStore(DEV)
    for action in (store.read, store.inspect):
        with pytest.raises(NotFoundError, match="nope"):
            action("nope")


def test_r2_refusal_is_a_store_error(r2: Any) -> None:
    store = MosaicStore(DEV | {"R2_READ_BUCKET": "no-such-bucket"})
    with pytest.raises(StoreError, match="no-such-bucket") as caught:
        store.read("a")
    assert not isinstance(caught.value, NotFoundError)


def test_bad_endpoint_is_a_store_error() -> None:
    with pytest.raises(StoreError, match="Invalid endpoint"):
        MosaicStore(DEV | {"R2_ENDPOINT": "https://bad_host!"}).read("a")


def test_ls_follows_every_page(r2: Any) -> None:
    for number in range(1005):
        r2.put_object(Bucket="p123-mosaic", Key=f"markdown/{number:04}", Body=b"x")
    r2.put_object(Bucket="p123-mosaic", Key="documents/a", Body=b"x")
    found = list(MosaicStore(DEV).ls("markdown/"))
    assert [item.key for item in found] == [f"markdown/{number:04}" for number in range(1005)]
    assert found[0].size == 1
