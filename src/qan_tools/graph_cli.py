"""Offline graph commands sharing exporter data and CLI output handling."""

import json
import sys
from pathlib import Path

from qan_tools.core.errors import QanError
from qan_tools.flow import trace
from qan_tools.graph_io import read_graph, read_json


def input_arguments(command):
    command.add_argument(
        "--input", required=True, help="local transaction-export or graph JSON"
    )
    command.add_argument(
        "--output", required=True, help="output path, or - for JSON stdout"
    )
    command.add_argument(
        "--labels", help="local JSON mapping addresses to label/category objects"
    )
    command.add_argument(
        "--node-limit",
        type=int,
        default=100_000,
        help="source graph construction limit",
    )
    command.add_argument("--transaction-limit", type=int, default=200_000)


def selection_arguments(command, *, minimum=0, status="any"):
    command.add_argument("--from-block", type=int)
    command.add_argument("--to-block", type=int)
    command.add_argument("--from-time", help="inclusive zoned ISO UTC timestamp")
    command.add_argument("--to-time", help="exclusive zoned ISO UTC timestamp")
    command.add_argument("--min-value-atomic", default=str(minimum))
    command.add_argument(
        "--status", choices=["any", "success", "failed", "unknown"], default=status
    )
    command.add_argument("--exclude", action="append", default=[])


def traversal_arguments(command):
    command.add_argument("--max-depth", type=int, default=3)
    command.add_argument("--max-nodes", type=int, default=1000)
    command.add_argument("--max-edges", type=int, default=5000)
    command.add_argument("--max-paths", type=int, default=1000)
    command.add_argument("--max-states", type=int, default=20_000)


def register(commands):
    group = commands.add_parser("graph", help="local transaction graph investigation")
    actions = group.add_subparsers(dest="graph_action", required=True)
    command = actions.add_parser(
        "trace", help="bounded chronological forward/backward tracing"
    )
    input_arguments(command)
    selection_arguments(command, minimum=1, status="success")
    traversal_arguments(command)
    seeds = command.add_mutually_exclusive_group(required=True)
    seeds.add_argument("--start-address")
    seeds.add_argument("--start-transaction")
    command.add_argument(
        "--direction", choices=["outgoing", "incoming", "both"], default="outgoing"
    )


def selection(args):
    return {
        key: getattr(args, key)
        for key in (
            "from_block",
            "to_block",
            "from_time",
            "to_time",
            "status",
            "exclude",
        )
    } | {"min_value_atomic": args.min_value_atomic}


def traversal(args):
    return {
        key: getattr(args, key)
        for key in ("max_depth", "max_nodes", "max_edges", "max_paths", "max_states")
    }


def run(args):
    from qan_tools.cli import _atomic_write

    protected = {Path(args.input).resolve()}
    if args.labels:
        protected.add(Path(args.labels).resolve())
    if args.output != "-" and Path(args.output).resolve() in protected:
        raise QanError("Graph input/labels and output paths must be different")
    labels = None if args.labels is None else read_json(args.labels)
    graph = read_graph(
        args.input,
        labels=labels,
        max_nodes=args.node_limit,
        max_transactions=args.transaction_limit,
    )
    report = trace(
        graph,
        start_address=args.start_address,
        start_transaction=args.start_transaction,
        direction=args.direction,
        **selection(args),
        **traversal(args),
    )

    def write(stream):
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")

    if args.output == "-":
        write(sys.stdout)
    else:
        _atomic_write(args.output, write)
    metadata = report["metadata"]
    complete = metadata["dataset"]["complete"] and metadata["search_complete"]
    print(
        f"{'complete' if complete else 'INCOMPLETE'}: {len(report['addresses'])} addresses; {len(report['transactions'])} transactions; {len(report['paths'])} paths",
        file=sys.stderr,
    )
    return 0 if complete else 2
