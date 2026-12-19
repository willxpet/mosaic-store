"""R2 replaced by moto: production and scratch buckets in memory, and no network."""

from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from moto import mock_aws

ENDPOINT = "https://s3.us-east-1.amazonaws.com"
DEV = {
    "R2_ENDPOINT": ENDPOINT,
    "R2_READ_ACCESS_KEY_ID": "read-id",
    "R2_READ_SECRET_ACCESS_KEY": "read-secret",
    "R2_SCRATCH_ACCESS_KEY_ID": "scratch-id",
    "R2_SCRATCH_SECRET_ACCESS_KEY": "scratch-secret",
}
PROD = {
    "R2_ENDPOINT": ENDPOINT,
    "R2_ACCESS_KEY_ID": "prod-id",
    "R2_SECRET_ACCESS_KEY": "prod-secret",
    "R2_BUCKET": "p123-mosaic",
}


@pytest.fixture
def r2() -> Iterator[Any]:
    """A raw client on the fake R2, for arranging and checking state behind the package."""
    with mock_aws():
        client = boto3.client(
            "s3",
            region_name="us-east-1",
            aws_access_key_id="test",
            aws_secret_access_key="test",
        )
        client.create_bucket(Bucket="p123-mosaic")
        client.create_bucket(Bucket="scratch")
        yield client
