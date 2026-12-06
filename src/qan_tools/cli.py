"""Command-line presentation; library code does not print or exit."""

import argparse
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

from qan_tools import __version__, graph_cli, investigation_cli, registry
from qan_tools.core.cache import Cache
from qan_tools.core.client import Client
from qan_tools.core.errors import QanError
from qan_tools.core.network import TESTNET
from qan_tools.transactions import collect, write_csv, write_json
from qan_tools.wallet import analyze


def _collection_arguments(command):
    bounds = command.add_mutually_exclusive_group(required=True)
    bounds.add_argument(
        "--from-block", type=int, help="inclusive start; requires --to-block"
    )
    bounds.add_argument(
        "--last-blocks", type=int, help="pin the latest height at scan start"
    )
    bounds.add_argument(
        "--resume",
        action="store_true",
        help="restore the last pinned request from --cache",
    )
    command.add_argument(
        "--address",
        action="append",
        default=[],
        help="repeat to select addresses (case insensitive)",
    )
    command.add_argument("--output", required=True, help="output file, or - for stdout")
    rpc_arguments(command)
    registry_argument(command)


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


def parser():
    root = argparse.ArgumentParser(
        description="Independent read-only QAN TestNet tools"
    )
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)
    export = commands.add_parser(
        "export", help="export a bounded inclusive block range (up to 10,000 blocks)"
    )
    _collection_arguments(export)
    export.add_argument(
        "--direction", choices=["any", "incoming", "outgoing"], default="any"
    )
    export.add_argument("--status", choices=["any", "success", "failed"], default="any")
    export.add_argument("--format", choices=["csv", "json"], default="csv")
    export.add_argument(
        "--metadata-output", help="CSV metadata sidecar; required for CSV stdout"
    )
    wallet = commands.add_parser(
        "wallet", help="summarize per-address native activity in a bounded range"
    )
    _collection_arguments(wallet)
    wallet.add_argument(
        "--include-transactions",
        action="store_true",
        help="include matching source rows in the JSON report",
    )
    wallet.set_defaults(
        format="json", metadata_output=None, direction="any", status="any"
    )
    graph_cli.register(commands)
    investigation_cli.register(commands)
    registry_command = commands.add_parser(
        "registry", help="export local address labels"
    )
    actions = registry_command.add_subparsers(dest="registry_action", required=True)
    export_registry = actions.add_parser(
        "export", help="write the bundled or a local registry"
    )
    registry_argument(export_registry)
    export_registry.add_argument(
        "--output", required=True, help="output file, or - for stdout"
    )
    return root


def _atomic_write(path, write):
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


def main(argv=None):
    root = parser()
    args = root.parse_args(argv)
    try:
        if args.command == "graph":
            return graph_cli.run(args)
        if args.command == "investigate":
            return investigation_cli.run(args)
        local_registry = (
            registry.load_registry(args.registry) if args.registry else None
        )
        if args.command == "registry":
            selected = (
                registry.community_registry()
                if local_registry is None
                else local_registry
            )
            if args.output == "-":
                selected.write_json(sys.stdout)
            else:
                if (
                    args.registry
                    and Path(args.output).resolve() == Path(args.registry).resolve()
                ):
                    raise QanError("Registry input and output paths must be different")
                _atomic_write(args.output, selected.write_json)
            return 0
        if args.command == "wallet" and not args.resume and not args.address:
            raise QanError(
                "Wallet analysis requires --address (repeat for multiple addresses)"
            )
        if args.format == "json" and args.metadata_output:
            raise QanError("JSON includes metadata; --metadata-output is only for CSV")
        if args.format == "csv" and args.output == "-" and not args.metadata_output:
            raise QanError("CSV stdout requires --metadata-output PATH")
        cache_path = Path(args.cache)
        sidecar = args.metadata_output or (
            args.output + ".metadata.json" if args.format == "csv" else None
        )
        paths = [cache_path.resolve()]
        if args.output != "-":
            paths.append(Path(args.output).resolve())
        if sidecar:
            paths.append(Path(sidecar).resolve())
        if len(set(paths)) != len(paths):
            raise QanError("Output, metadata and cache paths must be different")
        if args.registry and Path(args.registry).resolve() in paths:
            raise QanError(
                "Registry, output, metadata and cache paths must be different"
            )
        for path in paths[1:]:
            if not path.parent.is_dir():
                raise QanError(f"Output directory does not exist: {path.parent}")
            if path.exists() and not path.is_file():
                raise QanError(f"Output path is not a file: {path}")
        client = Client(args.rpc_url, timeout=args.timeout)
        cache_path.parent.mkdir(parents=True, exist_ok=True)

        def progress(number, end, count):
            if not args.quiet:
                print(
                    f"Block {number}/{end}; {count} matching transactions",
                    file=sys.stderr,
                )

        with Cache(
            cache_path, {"rpc_url": client.base_url, "chain_id": TESTNET.chain_id}
        ) as cache:
            wallet_addresses = args.address
            if args.command == "wallet" and args.resume and not wallet_addresses:
                job = cache.get_meta("job") or {}
                wallet_addresses = job.get("addresses", [])
                if not wallet_addresses:
                    raise QanError(
                        "Specify --address when resuming an unfiltered export for wallet analysis"
                    )
            result = collect(
                client,
                cache,
                from_block=args.from_block,
                to_block=args.to_block,
                last_blocks=args.last_blocks,
                addresses=()
                if args.command == "wallet" and args.resume
                else args.address,
                direction=args.direction,
                status=args.status,
                resume=args.resume,
                progress=progress,
                registry=local_registry,
            )
        write = write_csv if args.format == "csv" else write_json
        report = None
        if args.command == "wallet":
            report = analyze(
                result,
                wallet_addresses,
                include_transactions=args.include_transactions,
                registry=local_registry,
            )

            def write_report(_result, stream):
                json.dump(report, stream, indent=2, allow_nan=False)
                stream.write("\n")

            write = write_report
        # Two files cannot be atomically replaced together. Mark the sidecar
        # incomplete until the corresponding data has been fully written.
        if sidecar:
            pending = dict(result.metadata, complete=False, output_write_pending=True)
            _atomic_write(sidecar, lambda handle: json.dump(pending, handle, indent=2))
        if args.output == "-":
            write(result, sys.stdout)
        else:
            _atomic_write(args.output, lambda handle: write(result, handle))
        if sidecar:
            _atomic_write(
                sidecar, lambda handle: json.dump(result.metadata, handle, indent=2)
            )
        state = "complete" if result.metadata["complete"] else "INCOMPLETE"
        count = (
            len(result.transactions)
            if report is None
            else report["metadata"]["transaction_count"]
        )
        wallet_count = "" if report is None else f"{len(report['wallets'])} wallets; "
        print(
            f"{state}: {wallet_count}{count} transactions; "
            f"{len(result.metadata['scanned_blocks'])} blocks; "
            f"{len(result.metadata['missing_blocks'])} missing blocks; "
            f"{len(result.metadata['missing_receipts'])} missing receipts",
            file=sys.stderr,
        )
        if result.metadata["interrupted"]:
            return 130
        return 0 if result.metadata["complete"] else 2
    except KeyboardInterrupt:
        print(
            "Interrupted; cached blocks remain available for --resume.", file=sys.stderr
        )
        return 130
    except (QanError, OSError, sqlite3.Error) as exc:
        print(f"qan-tools: {exc}", file=sys.stderr)
        return 1
