"""Every error this package raises on purpose, so that callers never need botocore."""


class StoreError(Exception):
    """Base of every mosaic-store error, and any failure reported by R2 itself."""


class ConfigError(StoreError):
    """The R2 settings in the environment are missing, mixed, or do not allow the action."""


class ContractError(StoreError):
    """A write would break the bronze-zone contract."""


class NotFoundError(StoreError):
    """No object has the requested key."""
