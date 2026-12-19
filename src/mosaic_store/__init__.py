"""The only way in and out of Cloudflare R2: write-once, content-addressed, with provenance."""

from mosaic_store.config import BucketName
from mosaic_store.errors import ConfigError, StoreError

__all__ = ["BucketName", "ConfigError", "StoreError"]
