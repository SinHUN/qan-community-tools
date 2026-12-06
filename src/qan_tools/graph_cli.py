"""Offline graph commands sharing exporter data and CLI output handling."""

import json
import sys
from pathlib import Path

from qan_tools import dispersion, exposure, patterns, relationships
from qan_tools.core.errors import QanError
from qan_tools.flow import trace
from qan_tools.graph import select
from qan_tools.graph_io import (
    document,
    read_graph,
    write_csv_tables,
    write_dot,
    write_gexf,
    write_graph_json,
    write_graphml,
)
from qan_tools.registry import load_registry, read_labels


def input_arguments(command):
    from qan_tools.cli import registry_argument

    command.add_argument(
        "--input", required=True, help="local transaction-export or graph JSON"
    )
    command.add_argument(
        "--output", required=True, help="output path, or - for JSON stdout"
    )
    command.add_argument(
        "--labels", help="local JSON mapping addresses to label/category objects"
    )
    registry_argument(command)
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

    command = actions.add_parser(
        "build", help="export an individual or aggregated transaction graph"
    )
    input_arguments(command)
    selection_arguments(command)
    command.add_argument(
        "--format",
        choices=["json", "graphml", "gexf", "dot", "csv", "html"],
        default="json",
    )
    command.add_argument("--html-node-limit", type=int, default=2000)
    command.add_argument("--html-transaction-limit", type=int, default=10000)
    command.add_argument(
        "--aggregate",
        action="store_true",
        help="group directed address pairs while retaining transaction references",
    )

    command = actions.add_parser(
        "paths", help="directed or chronological paths between addresses"
    )
    input_arguments(command)
    selection_arguments(command)
    traversal_arguments(command)
    command.add_argument("--source", required=True)
    command.add_argument("--target", required=True)
    command.add_argument("--shortest", action="store_true")
    command.add_argument("--chronological", action="store_true")
    command = actions.add_parser("common", help="common direct counterparties")
    input_arguments(command)
    selection_arguments(command)
    command.add_argument("--address", action="append", required=True)
    command.add_argument(
        "--direction", choices=["incoming", "outgoing", "both"], default="both"
    )
    command = actions.add_parser(
        "components", help="weak or strong connected components"
    )
    input_arguments(command)
    selection_arguments(command)
    command.add_argument("--kind", choices=["weak", "strong"], default="weak")
    command = actions.add_parser(
        "centrality", help="unweighted directed address centrality"
    )
    input_arguments(command)
    selection_arguments(command)
    command.add_argument(
        "--metric",
        choices=["degree", "in_degree", "out_degree", "closeness", "betweenness"],
        default="in_degree",
    )
    command.add_argument("--sample-size", type=int)
    command = actions.add_parser(
        "relationships", help="transaction frequency and exact pair-value aggregates"
    )
    input_arguments(command)
    selection_arguments(command)
    command.add_argument("--address")
    command.add_argument(
        "--direction", choices=["incoming", "outgoing", "both"], default="both"
    )
    command.add_argument("--bucket-seconds", type=int)

    for action in ("dispersion", "consolidation"):
        command = actions.add_parser(
            action, help="windowed native-value distribution/consolidation"
        )
        input_arguments(command)
        selection_arguments(command, minimum=1, status="success")
        traversal_arguments(command)
        command.add_argument("--window-seconds", type=int, required=True)
        command.add_argument("--min-counterparties", type=int, required=True)
        command.add_argument("--max-results", type=int, default=1000)
        command.add_argument("--min-repeats", type=int, default=2)
        command.add_argument("--max-window-transactions", type=int, default=50_000)

    command = actions.add_parser(
        "exposure", help="chronological relationships to analyst reference addresses"
    )
    input_arguments(command)
    selection_arguments(command)
    traversal_arguments(command)
    command.add_argument("--reference", action="append", required=True)
    command.add_argument("--subject", action="append")
    command.add_argument(
        "--direction", choices=["incoming", "outgoing", "both"], default="both"
    )
    command.add_argument(
        "--static",
        action="store_true",
        help="ignore time order for topological relationships",
    )
    command.add_argument("--max-results", type=int, default=1000)

    command = actions.add_parser(
        "patterns", help="explicit-threshold temporal transaction patterns"
    )
    input_arguments(command)
    selection_arguments(command)
    traversal_arguments(command)
    command.add_argument(
        "--kind",
        required=True,
        choices=[
            "circular",
            "high_frequency",
            "repeated_amount",
            "reactivation",
            "activity_change",
            "rapid_dispersion",
            "rapid_consolidation",
        ],
    )
    command.add_argument("--address", action="append")
    command.add_argument("--window-seconds", type=int)
    command.add_argument("--min-transactions", type=int)
    command.add_argument("--inactive-seconds", type=int)
    command.add_argument("--baseline-windows", type=int)
    command.add_argument("--change-factor")
    command.add_argument(
        "--change-direction", choices=["increase", "decrease", "both"], default="both"
    )
    command.add_argument(
        "--group-by", choices=["sender", "pair", "global"], default="sender"
    )
    command.add_argument("--min-counterparties", type=int)
    command.add_argument("--max-results", type=int, default=1000)
    command.add_argument("--max-windows", type=int, default=100000)
    command.add_argument("--max-window-transactions", type=int, default=50000)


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

    protected = {
        Path(path).resolve()
        for path in (args.input, args.labels, args.registry)
        if path
    }
    if args.output != "-" and Path(args.output).resolve() in protected:
        raise QanError(
            "Graph input, labels, registry and output paths must be different"
        )
    labels = read_labels(args.labels) if args.labels else None
    registry = load_registry(args.registry) if args.registry else None
    graph = read_graph(
        args.input,
        labels=labels,
        registry=registry,
        max_nodes=args.node_limit,
        max_transactions=args.transaction_limit,
    )
    if args.graph_action == "build":
        return export_graph(args, select(graph, **selection(args)), protected)
    if args.graph_action == "trace":
        report = trace(
            graph,
            start_address=args.start_address,
            start_transaction=args.start_transaction,
            direction=args.direction,
            **selection(args),
            **traversal(args),
        )
    else:
        graph = select(graph, **selection(args))
        if args.graph_action == "paths":
            report = relationships.paths(
                graph,
                args.source,
                args.target,
                shortest=args.shortest,
                chronological=args.chronological,
                **traversal(args),
            )
        elif args.graph_action == "common":
            report = relationships.common_counterparties(
                graph, args.address, direction=args.direction
            )
        elif args.graph_action == "components":
            report = relationships.components(graph, kind=args.kind)
        elif args.graph_action == "centrality":
            report = relationships.centrality(
                graph, metric=args.metric, sample_size=args.sample_size
            )
        elif args.graph_action == "patterns":
            report = pattern_report(args, graph)
        elif args.graph_action == "exposure":
            report = exposure.analyze(
                graph,
                args.reference,
                subjects=args.subject,
                direction=args.direction,
                chronological=not args.static,
                min_value_atomic=args.min_value_atomic,
                status=args.status,
                max_results=args.max_results,
                reference_labels=labels,
                registry=registry,
                **traversal(args),
            )
        elif args.graph_action in {"dispersion", "consolidation"}:
            report = dispersion.analyze(
                graph,
                window_seconds=args.window_seconds,
                min_counterparties=args.min_counterparties,
                direction="outgoing"
                if args.graph_action == "dispersion"
                else "incoming",
                min_value_atomic=args.min_value_atomic,
                max_results=args.max_results,
                min_repeats=args.min_repeats,
                max_window_transactions=args.max_window_transactions,
                **traversal(args),
            )
        else:
            report = relationships.frequency(
                graph,
                focus=args.address,
                direction=args.direction,
                bucket_seconds=args.bucket_seconds,
            )

    def write(stream):
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")

    if args.output == "-":
        write(sys.stdout)
    else:
        _atomic_write(args.output, write)
    metadata = report["metadata"]
    complete = (
        metadata["dataset"]["complete"]
        and metadata["search_complete"]
        and not metadata.get("source_truncated")
        and not metadata.get("source_rows_omitted")
    )
    print(
        f"{'complete' if complete else 'INCOMPLETE'}: {metadata['analysis']}; {metadata['node_count']} addresses; {metadata['transaction_count']} transactions",
        file=sys.stderr,
    )
    return 0 if complete else 2


def export_graph(args, graph, protected):
    from io import StringIO

    from qan_tools.cli import _atomic_write

    if args.format == "csv":
        if args.output == "-":
            raise QanError("CSV graph export requires a file prefix")
        paths = [
            Path(args.output + suffix)
            for suffix in (
                ".nodes.csv",
                ".edges.csv",
                ".unresolved.csv",
                ".metadata.json",
            )
        ]
        if any(path.resolve() in protected for path in paths):
            raise QanError(
                "CSV output paths must not overwrite graph input, labels or registry"
            )
        buffers = [StringIO(newline="") for _ in range(3)]
        write_csv_tables(graph, *buffers, aggregated=args.aggregate)
        metadata = document(graph, aggregated=args.aggregate)["metadata"]
        _atomic_write(
            paths[3],
            lambda stream: json.dump(
                dict(metadata, output_write_pending=True),
                stream,
                indent=2,
                allow_nan=False,
            ),
        )
        for path, buffer in zip(paths, buffers):
            _atomic_write(
                path, lambda stream, buffer=buffer: stream.write(buffer.getvalue())
            )
        _atomic_write(
            paths[3],
            lambda stream: json.dump(metadata, stream, indent=2, allow_nan=False),
        )
    else:
        if args.format == "html":
            from functools import partial

            from qan_tools.graph_html import write_html

            writer = partial(
                write_html,
                max_nodes=args.html_node_limit,
                max_transactions=args.html_transaction_limit,
            )
        else:
            writer = {
                "graphml": write_graphml,
                "gexf": write_gexf,
                "dot": write_dot,
                "json": write_graph_json,
            }[args.format]
        if args.output == "-":
            writer(graph, sys.stdout, aggregated=args.aggregate)
        else:
            _atomic_write(
                args.output,
                lambda stream: writer(graph, stream, aggregated=args.aggregate),
            )
    complete = (
        graph.metadata["dataset"]["complete"]
        and not graph.metadata.get("truncated")
        and not graph.metadata.get("source_truncated")
        and not graph.metadata.get("source_rows_omitted")
    )
    print(
        f"{'complete' if complete else 'INCOMPLETE'}: {len(graph.nodes)} nodes; {len(graph.transactions)} transactions; {args.format}",
        file=sys.stderr,
    )
    return 0 if complete else 2


def pattern_report(args, graph):
    common = dict(addresses=args.address, max_results=args.max_results)
    if args.kind == "circular":
        return patterns.circular(
            graph, window_seconds=args.window_seconds, **common, **traversal(args)
        )
    if args.kind == "reactivation":
        return patterns.reactivation(
            graph, inactive_seconds=args.inactive_seconds, **common
        )
    if args.kind == "activity_change":
        return patterns.activity_change(
            graph,
            window_seconds=args.window_seconds,
            baseline_windows=args.baseline_windows,
            change_factor=args.change_factor,
            min_transactions=args.min_transactions,
            change_direction=args.change_direction,
            max_windows=args.max_windows,
            **common,
        )
    if args.kind in {"high_frequency", "repeated_amount"}:
        return patterns.windowed(
            graph,
            args.kind,
            window_seconds=args.window_seconds,
            min_transactions=args.min_transactions,
            group_by=args.group_by,
            max_windows=args.max_windows,
            max_window_transactions=args.max_window_transactions,
            **common,
        )
    if args.address:
        raise QanError(
            "For rapid distribution use graph selection filters; --address applies to sender-pattern queries"
        )
    return patterns.rapid(
        graph,
        direction="outgoing" if args.kind == "rapid_dispersion" else "incoming",
        window_seconds=args.window_seconds,
        min_counterparties=args.min_counterparties,
        min_value_atomic=args.min_value_atomic,
        max_results=args.max_results,
        max_window_transactions=args.max_window_transactions,
        **traversal(args),
    )
