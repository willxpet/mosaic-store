import pytest
from conftest import DEV, ENDPOINT, PROD

from mosaic_store import ConfigError
from mosaic_store.config import Access, read_access, write_access


def test_dev_reads_production_and_writes_scratch_with_separate_tokens() -> None:
    scratch = Access("scratch", ENDPOINT, "scratch-id", "scratch-secret")
    assert read_access(DEV, "prod") == Access("p123-mosaic", ENDPOINT, "read-id", "read-secret")
    assert read_access(DEV, "scratch") == scratch
    assert write_access(DEV) == scratch


def test_dev_buckets_can_be_renamed() -> None:
    env = DEV | {"R2_READ_BUCKET": "other", "R2_SCRATCH_BUCKET": "my-scratch"}
    assert read_access(env, "prod").bucket == "other"
    assert write_access(env).bucket == "my-scratch"


def test_prod_uses_its_single_token_for_both() -> None:
    prod = Access("p123-mosaic", ENDPOINT, "prod-id", "prod-secret")
    assert read_access(PROD, "prod") == prod
    assert write_access(PROD) == prod


def test_prod_has_no_scratch() -> None:
    with pytest.raises(ConfigError, match="scratch is not available in prod mode"):
        read_access(PROD, "scratch")


def test_dev_may_not_write_production_by_renaming_scratch() -> None:
    with pytest.raises(ConfigError, match="refusing to write to p123-mosaic"):
        write_access(DEV | {"R2_SCRATCH_BUCKET": "p123-mosaic"})


def test_a_read_token_alone_can_read_but_not_write() -> None:
    env = {name: value for name, value in DEV.items() if "SCRATCH" not in name}
    assert read_access(env, "prod").access_key_id == "read-id"
    with pytest.raises(ConfigError, match=r"missing.*R2_SCRATCH_ACCESS_KEY_ID"):
        write_access(env)


@pytest.mark.parametrize("name", list(PROD))
def test_incomplete_prod_settings_name_what_is_missing(name: str) -> None:
    with pytest.raises(ConfigError, match=f"missing environment variables: {name}$"):
        write_access(PROD | {name: ""})


def test_mixed_prod_and_dev_settings_are_refused() -> None:
    with pytest.raises(ConfigError, match="mixed"):
        write_access(DEV | PROD)


@pytest.mark.parametrize("settings", [DEV, PROD])
@pytest.mark.parametrize(
    "endpoint",
    [
        "https://account.r2.cloudflarestorage.com/p123-mosaic",
        "https://P123-mosaic.account.r2.cloudflarestorage.com",
        "https://account.r2.cloudflarestorage.com?a=b",
        "account.r2.cloudflarestorage.com",
    ],
)
def test_endpoint_may_not_name_a_bucket(settings: dict[str, str], endpoint: str) -> None:
    with pytest.raises(ConfigError, match="R2_ENDPOINT must be the account URL"):
        write_access(settings | {"R2_ENDPOINT": endpoint})


def test_endpoint_may_end_in_a_slash() -> None:
    assert write_access(DEV | {"R2_ENDPOINT": f"{ENDPOINT}/"}).endpoint == f"{ENDPOINT}/"


def test_secrets_are_not_shown() -> None:
    assert "prod-secret" not in repr(write_access(PROD))
