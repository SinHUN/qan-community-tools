"""Command-line entry point for offline and live address investigation."""

import sys
from pathlib import Path

from qan_tools import investigation
from qan_tools.core.cache import Cache
from qan_tools.core.client import Client
from qan_tools.core.errors import QanError
from qan_tools.core.network import TESTNET
from qan_tools.core.parsing import address
from qan_tools.graph_io import read_json
from qan_tools.registry import load_registry, read_labels


def register(commands):
    from qan_tools.cli import registry_argument, rpc_arguments

    command = commands.add_parser(
        "investigate",
        help="build an interactive HTML or structured JSON address report",
    )
    command.add_argument(
        "--address", required=True, help="TestNet address to investigate"
    )
    sources = command.add_mutually_exclusive_group(required=True)
    sources.add_argument("--input", help="recorded transaction export or graph JSON")
    sources.add_argument(
        "--from-block", type=int, help="inclusive start; requires --to-block"
    )
    sources.add_argument(
        "--last-blocks", type=int, help="pin the latest block at scan start"
    )
    sources.add_argument(
        "--resume", action="store_true", help="restore an unfiltered pinned scan"
    )
    rpc_arguments(command)
    command.add_argument(
        "--no-state",
        action="store_true",
        help="skip live balance, bytecode and XLINK queries",
    )
    command.add_argument(
        "--record", help="save the unfiltered live dataset for offline use"
    )
    command.add_argument("--labels", help="local address-keyed analyst labels JSON")
    registry_argument(command)
    command.add_argument(
        "--abi", help="local Solidity JSON ABI for the investigated address"
    )
    command.add_argument(
        "--format",
        choices=["html", "json"],
        help="defaults to HTML, or JSON for .json output",
    )
    command.add_argument("--output", required=True, help="report path, or - for stdout")
    for key, default in vars(investigation.Limits()).items():
        command.add_argument(
            "--" + key.replace("_", "-"),
            type=int,
            default=default,
            help=f"default: {default}",
        )


def run(args):
    from qan_tools.cli import _atomic_write

    value = address(args.address)
    limits = investigation.Limits(
        **{key: getattr(args, key) for key in vars(investigation.Limits())}
    )
    if args.input and (args.to_block is not None or args.record or args.no_state):
        raise QanError(
            "Offline --input cannot be combined with --to-block, --record or --no-state"
        )
    if not args.input and (args.from_block is None) != (args.to_block is None):
        raise QanError("Use both --from-block and --to-block for an explicit scan")
    protected = {
        Path(path).resolve()
        for path in (args.input, args.labels, args.registry, args.abi)
        if path
    }
    if not args.input:
        protected.add(Path(args.cache).resolve())
    for path in (args.output, args.record):
        if not path or path == "-":
            continue
        current = Path(path).resolve()
        if current in protected:
            raise QanError("Input, cache, recording and report paths must be different")
        if not current.parent.is_dir() or (current.exists() and not current.is_file()):
            raise QanError(
                f"Output needs an existing directory and a file path: {path}"
            )
        protected.add(current)
    if args.record == "-":
        raise QanError("--record requires a file path")
    labels = read_labels(args.labels) if args.labels else None
    registry = load_registry(args.registry) if args.registry else None
    abi = read_json(args.abi, allow_array=True) if args.abi else None
    if args.input:
        dataset = investigation.read_dataset(args.input)
    else:
        client = Client(args.rpc_url, timeout=args.timeout)
        cache_path = Path(args.cache)
        cache_path.parent.mkdir(parents=True, exist_ok=True)

        def progress(number, end, count):
            if not args.quiet:
                print(
                    f"Block {number}/{end}; {count} source transactions",
                    file=sys.stderr,
                )

        with Cache(
            cache_path, {"rpc_url": client.base_url, "chain_id": TESTNET.chain_id}
        ) as cache:
            dataset = investigation.collect_dataset(
                client,
                cache,
                value,
                include_state=not args.no_state,
                from_block=args.from_block,
                to_block=args.to_block,
                last_blocks=args.last_blocks,
                resume=args.resume,
                progress=progress,
            )
        if args.record:
            _atomic_write(
                args.record, lambda stream: investigation.write_json(dataset, stream)
            )
    result = investigation.investigate(
        dataset, value, labels=labels, registry=registry, abi=abi, limits=limits
    )
    format_name = args.format or (
        "json" if Path(args.output).suffix.lower() == ".json" else "html"
    )
    write = (
        investigation.write_json if format_name == "json" else investigation.write_html
    )
    if args.output == "-":
        write(result, sys.stdout)
    else:
        _atomic_write(args.output, lambda stream: write(result, stream))
    coverage = result["coverage"]
    incomplete_source = coverage["source_truncated"] or coverage["source_rows_omitted"]
    complete = coverage["complete_collection"] and not incomplete_source
    print(
        f"{len(result['transactions'])} address transactions; "
        f"{coverage['scanned_block_count']} scanned blocks; "
        + (
            "incomplete source transactions"
            if incomplete_source
            else "complete collection"
            if complete
            else "incomplete collection"
        ),
        file=sys.stderr,
    )
    if coverage["interrupted"]:
        return 130
    return 0 if complete else 2
