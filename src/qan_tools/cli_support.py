"""Shared command-line arguments, scan setup and output helpers."""

import json
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from qan_tools.core.cache import Cache
from qan_tools.core.client import Client
from qan_tools.core.network import TESTNET


def registry_argument(command):
    command.add_argument("--registry", help="local chain-scoped address registry JSON")


def rpc_arguments(command):
    command.add_argument("--to-block", type=int, help="inclusive end")
    command.add_argument(
        "--cache",
        default=".qan-tools/cache.sqlite3",
        help="local SQLite checkpoint file",
    )
    command.add_argument(
        "--rpc-url",
        default=TESTNET.rpc_url,
        help="explicit override; must report TestNet chain ID 1121",
    )
    command.add_argument(
        "--timeout",
        type=float,
        default=20,
        help="request timeout in seconds (default: 20)",
    )
    command.add_argument(
        "--quiet",
        action="store_true",
        help="suppress progress, keeping final summary and errors",
    )


@contextmanager
def scan_resources(args):
    client = Client(args.rpc_url, timeout=args.timeout)
    cache_path = Path(args.cache)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    source = {"rpc_url": client.base_url, "chain_id": TESTNET.chain_id}
    with Cache(cache_path, source) as cache:
        yield client, cache


def progress_reporter(*, quiet, description):
    def progress(number, end, count):
        if not quiet:
            print(f"Block {number}/{end}; {count} {description}", file=sys.stderr)

    return progress


def atomic_write(path, write):
    """Replace each output only after its full content has been written."""
    path = Path(path)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=path.parent,
            prefix=path.name + ".",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temp = Path(handle.name)
            write(handle)
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def write_output(path, write):
    if path == "-":
        write(sys.stdout)
    else:
        atomic_write(path, write)


def write_json_report(report, stream):
    json.dump(report, stream, indent=2, allow_nan=False)
    stream.write("\n")
