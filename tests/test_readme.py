"""The README's import-linter snippet must really stop a downstream repo using boto3."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

README = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("code", "passes"),
    [
        ("import mosaic_store", True),
        ("import boto3", False),
        ("from botocore.config import Config", False),
    ],
)
def test_snippet_bans_raw_boto3(tmp_path: Path, code: str, passes: bool) -> None:
    snippet = re.search(r"```toml\n(\[tool\.importlinter\].*?)```", README, re.DOTALL)
    assert snippet
    (tmp_path / "pyproject.toml").write_text(snippet[1], encoding="utf-8")
    nested = tmp_path / "your_package" / "jobs"
    nested.mkdir(parents=True)
    (nested.parent / "__init__.py").touch()
    (nested / "__init__.py").write_text(code, encoding="utf-8")

    lint = "from importlinter.cli import lint_imports_command; lint_imports_command()"
    result = subprocess.run(
        [sys.executable, "-c", lint], cwd=tmp_path, capture_output=True, text=True, check=False
    )
    assert (result.returncode == 0) is passes, result.stdout + result.stderr
    assert ("1 kept" in result.stdout) is passes, result.stdout + result.stderr


def test_readme_stays_short() -> None:
    assert len(README.splitlines()) < 100
