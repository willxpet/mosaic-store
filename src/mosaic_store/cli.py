"""`mosaic-store ls` and `mosaic-store inspect`: look at R2 without writing to it."""

import argparse
import errno
import io
import os
import sys
from collections.abc import Sequence

from mosaic_store.config import BucketName
from mosaic_store.errors import StoreError
from mosaic_store.store import MosaicStore

_BRONZE = ("sha256", "source_sha256", "media_rid", "ingested_at", "source_uri")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line and return its exit code."""
    args = _parser().parse_args(argv)
    if isinstance(sys.stdout, io.TextIOWrapper):
        # Piped output on Windows is cp1252 by default, which cannot print every key.
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.command == "ls":
            _ls(args.prefix, args.bucket)
        else:
            _inspect(args.key, args.bucket)
        sys.stdout.flush()
    except StoreError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        # The reader, such as `head`, closed the pipe. Windows reports that as EINVAL.
        if error.errno not in (errno.EPIPE, errno.EINVAL):
            raise
        # Python flushes stdout again on exit, which must not fail.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    return 0


def _parser() -> argparse.ArgumentParser:
    bucket = argparse.ArgumentParser(add_help=False)
    bucket.add_argument("--bucket", choices=("prod", "scratch"), default="prod")

    parser = argparse.ArgumentParser(prog="mosaic-store", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    ls = commands.add_parser("ls", parents=[bucket], help="list objects")
    ls.add_argument("--prefix", default="", help="only keys that start with this")
    inspect = commands.add_parser("inspect", parents=[bucket], help="show one object's metadata")
    inspect.add_argument("key")
    return parser


def _ls(prefix: str, bucket: BucketName) -> None:
    for item in MosaicStore().ls(prefix, bucket=bucket):
        print(f"{item.last_modified:%Y-%m-%d %H:%M}  {item.size:>12,}  {item.key}")


def _inspect(key: str, bucket: BucketName) -> None:
    info = MosaicStore().inspect(key, bucket=bucket)
    rows = {
        "bucket": info.bucket,
        "key": info.key,
        "size": f"{info.size:,} bytes",
        "etag": info.etag,
        "last_modified": info.last_modified.isoformat(),
        "content_type": info.content_type,
        **{name: info.metadata.get(name, "(missing)") for name in _BRONZE},
    }
    for name, value in rows.items():
        print(f"{name:<14} {value}")
