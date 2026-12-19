import subprocess
import sys
from typing import Any

import pytest
from conftest import DEV, PROD

from mosaic_store import MosaicStore
from mosaic_store.cli import main


@pytest.fixture(autouse=True)
def dev_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (*PROD, "R2_READ_BUCKET", "R2_SCRATCH_BUCKET"):
        monkeypatch.delenv(name, raising=False)
    for name, value in DEV.items():
        monkeypatch.setenv(name, value)


def test_ls_shows_the_chosen_bucket_and_prefix(r2: Any, capsys: pytest.CaptureFixture[str]) -> None:
    r2.put_object(Bucket="p123-mosaic", Key="markdown/a.md", Body=b"x" * 1234)
    r2.put_object(Bucket="p123-mosaic", Key="documents/b.pdf", Body=b"x")
    r2.put_object(Bucket="scratch", Key="markdown/c.md", Body=b"x")

    assert main(["ls", "--prefix", "markdown/"]) == 0
    prod = capsys.readouterr().out
    assert main(["ls", "--bucket", "scratch"]) == 0
    scratch = capsys.readouterr().out

    assert prod.count("\n") == 1
    assert "1,234  markdown/a.md" in prod
    assert scratch.count("\n") == 1
    assert "markdown/c.md" in scratch


def test_inspect_shows_bronze_metadata(r2: Any, capsys: pytest.CaptureFixture[str]) -> None:
    put = MosaicStore().put(b"hello", prefix="markdown", ext=".md", source_uri="s3://a/b")

    assert main(["inspect", put.key, "--bucket", "scratch"]) == 0
    rows = dict(line.split(maxsplit=1) for line in capsys.readouterr().out.splitlines())

    assert rows["size"] == "5 bytes"
    assert rows["etag"] == "5d41402abc4b2a76b9719d911017c592"
    assert rows["sha256"] == put.sha256
    assert rows["source_uri"] == "s3://a/b"
    assert rows["ingested_at"].endswith("+00:00")
    assert rows["media_rid"] == "(missing)"


def test_failure_is_one_line_and_exit_code_1(r2: Any, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["inspect", "nope"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: no object 'nope' in p123-mosaic, or no such bucket\n"


LS_IN_A_REAL_PROCESS = """
import sys
import boto3
from moto import mock_aws
from mosaic_store.cli import main

with mock_aws():
    r2 = boto3.client("s3", "us-east-1", aws_access_key_id="a", aws_secret_access_key="b")
    r2.create_bucket(Bucket="p123-mosaic")
    r2.put_object(Bucket="p123-mosaic", Key="a/\\u682a\\u5f0f.pdf", Body=b"x")
    for number in range(300):
        r2.put_object(Bucket="p123-mosaic", Key=f"b/{number}/" + "x" * 800, Body=b"x")
    sys.exit(main(["ls"]))
"""


def test_ls_into_a_pipe_survives_any_key_and_an_early_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
    with subprocess.Popen(
        [sys.executable, "-c", LS_IN_A_REAL_PROCESS],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as process:
        assert process.stdout and process.stderr
        assert "a/\u682a\u5f0f.pdf" in process.stdout.readline().decode("utf-8")
        process.stdout.close()
        assert process.stderr.read() == b""
    assert process.returncode == 0
