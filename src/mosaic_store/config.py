"""Which bucket and token each read or write uses, decided from environment variables only.

Dev mode has two tokens: one reads production, one reads and writes scratch. Prod mode has a
single token for a single bucket. Production is writable in prod mode only.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from mosaic_store.errors import ConfigError

BucketName = Literal["prod", "scratch"]

_PRODUCTION = "p123-mosaic"
_ENDPOINT = re.compile(r"https?://[^/?#\s]+/?")
_PROD_VARIABLES = ("R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
_DEV_VARIABLES = (
    "R2_READ_ACCESS_KEY_ID",
    "R2_READ_SECRET_ACCESS_KEY",
    "R2_READ_BUCKET",
    "R2_SCRATCH_ACCESS_KEY_ID",
    "R2_SCRATCH_SECRET_ACCESS_KEY",
    "R2_SCRATCH_BUCKET",
)


@dataclass(frozen=True)
class Access:
    """One bucket and the token that opens it."""

    bucket: str
    endpoint: str
    access_key_id: str
    secret_access_key: str = field(repr=False)


def read_access(env: Mapping[str, str], bucket: BucketName) -> Access:
    """Access for reading `bucket`. In prod mode only "prod", meaning `R2_BUCKET`, exists."""
    if _is_prod_mode(env):
        if bucket != "prod":
            raise ConfigError("scratch is not available in prod mode, which has a single bucket")
        return _access(env, "R2", env.get("R2_BUCKET", ""))
    if bucket == "prod":
        return _access(env, "R2_READ", env.get("R2_READ_BUCKET") or _PRODUCTION)
    return _access(env, "R2_SCRATCH", env.get("R2_SCRATCH_BUCKET") or "scratch")


def write_access(env: Mapping[str, str]) -> Access:
    """Access for writing: `R2_BUCKET` in prod mode, otherwise scratch and never production."""
    if _is_prod_mode(env):
        return read_access(env, "prod")
    if env.get("R2_SCRATCH_BUCKET") == _PRODUCTION:
        raise ConfigError(
            f"refusing to write to {_PRODUCTION} with dev credentials (R2_SCRATCH_BUCKET is "
            f"{_PRODUCTION}). Approved pipelines must set {', '.join(_PROD_VARIABLES)} instead"
        )
    return read_access(env, "scratch")


def _is_prod_mode(env: Mapping[str, str]) -> bool:
    prod = [name for name in _PROD_VARIABLES if env.get(name)]
    dev = [name for name in _DEV_VARIABLES if env.get(name)]
    if prod and dev:
        raise ConfigError(
            f"prod and dev settings are mixed: unset either {', '.join(prod)} or {', '.join(dev)}"
        )
    return bool(prod)


def _access(env: Mapping[str, str], token: str, bucket: str) -> Access:
    endpoint, key_id, secret = "R2_ENDPOINT", f"{token}_ACCESS_KEY_ID", f"{token}_SECRET_ACCESS_KEY"
    missing = [name for name in (endpoint, key_id, secret) if not env.get(name)]
    if not bucket:
        missing.append(f"{token}_BUCKET")
    if missing:
        raise ConfigError(f"missing environment variables: {', '.join(missing)}")
    _check_endpoint(env[endpoint], bucket)
    return Access(bucket, env[endpoint], env[key_id], env[secret])


def _check_endpoint(endpoint: str, bucket: str) -> None:
    """Refuse a URL that names a bucket: requests would go to that bucket, whatever we ask for."""
    names_bucket = any(f"//{name}." in endpoint.lower() for name in (bucket, _PRODUCTION))
    if names_bucket or not _ENDPOINT.fullmatch(endpoint):
        raise ConfigError(
            "R2_ENDPOINT must be the account URL without a bucket name or path, like "
            f"https://<account-id>.r2.cloudflarestorage.com, not {endpoint!r}"
        )
