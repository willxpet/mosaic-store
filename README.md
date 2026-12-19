# mosaic-store

The only way in and out of Cloudflare R2. Every write is content-addressed, happens once and
records where the data came from. The rules it enforces are in `lakehouse/R2_GOVERNANCE.md`.

## Install

```sh
uv add "mosaic-store @ git+https://github.com/willxpet/mosaic-store"
```

## Set up `.env`

Copy `.env.example` and fill in **one** of the two modes. Setting both is an error.

| | Dev | Prod (approved pipelines only) |
|---|---|---|
| Endpoint | `R2_ENDPOINT` | `R2_ENDPOINT` |
| Reads | `p123-mosaic`, with `R2_READ_ACCESS_KEY_ID` and `R2_READ_SECRET_ACCESS_KEY` | `R2_BUCKET`, with `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY` |
| Writes | `scratch`, with `R2_SCRATCH_ACCESS_KEY_ID` and `R2_SCRATCH_SECRET_ACCESS_KEY` | the same |

`R2_READ_BUCKET` and `R2_SCRATCH_BUCKET` rename the dev buckets. Dev credentials can never write
to `p123-mosaic`: the write fails before anything is sent.

The package reads environment variables, not the file: run with `uv run --env-file .env ...`.

## Python

```python
from mosaic_store import MosaicStore

store = MosaicStore()
result = store.put(
    b"# Annual report",
    prefix="markdown",
    ext=".md",
    source_uri="https://example.com/report.pdf",
    content_type="text/markdown",
)
result.key  # markdown/<sha256>.md
result.status  # "created", or "already_exists" if it was there; nothing is overwritten

store.read(result.key, bucket="scratch")  # bytes
store.inspect(result.key, bucket="scratch")  # size, ETag, metadata
store.ls("markdown/")  # iterates over production, the default bucket
```

`put` computes the SHA-256 of the data and stores it with `ingested_at` and `source_uri`. Pass
`sha256` to have it checked, and `media_rid` (up to 128 letters, digits, `.`, `_` or `-`) to
store one too. Errors are all `StoreError`: `ConfigError`, `ContractError`, `NotFoundError`, or
R2's own.

For data derived from another file, pass that file's hash as `key_sha256`. It names the object and
is stored as `source_sha256`; `sha256` is still the hash of the data itself.

`store.put_log("markdown", run_id, data, source_uri)` writes a run's JSON log once to
`markdown/_runs/<run_id>.json`. Everything else is flat.

In prod mode `bucket="prod"` means `R2_BUCKET`, and there is no scratch.

## Command line

```sh
uv run --env-file .env mosaic-store ls --prefix markdown/
uv run --env-file .env mosaic-store inspect markdown/<sha256>.md --bucket scratch
```

Both read production unless given `--bucket scratch`.

## Ban raw boto3 in your repo

Run `uv add --dev import-linter`, add this to `pyproject.toml` with your package's name in both
places, and run `uv run lint-imports` in CI and `make check`.

```toml
[tool.importlinter]
root_package = "your_package"
include_external_packages = true

[[tool.importlinter.contracts]]
name = "R2 only through mosaic-store"
type = "forbidden"
source_modules = ["your_package"]
forbidden_modules = ["boto3", "botocore"]
allow_indirect_imports = true
```

## Develop

`uv sync`, then `make check`. Tests run against an in-memory R2 and need no credentials.
