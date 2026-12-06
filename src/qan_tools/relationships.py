"""Directed, temporal and topological relationships over the shared graph."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta

import networkx as nx

from qan_tools.core.errors import QanError
from qan_tools.core.parsing import address, positive
from qan_tools.dataset import statistics, utc
from qan_tools.flow import trace
from qan_tools.graph import analysis_report


def paths(
    graph,
    source,
    target,
    *,
    shortest=False,
    chronological=False,
    max_depth=3,
    max_nodes=1000,
    max_edges=5000,
    max_paths=1000,
    max_states=20_000,
):
    source, target = address(source), address(target)
    parameters = dict(
        source=source,
        target=target,
        shortest=shortest,
        chronological=chronological,
        max_depth=max_depth,
        max_nodes=max_nodes,
        max_edges=max_edges,
        max_paths=max_paths,
        max_states=max_states,
    )
    depth = positive(max_depth, "max_depth", minimum=0)
    positive(max_nodes, "max_nodes")
    positive(max_edges, "max_edges", minimum=0)
    positive(max_paths, "max_paths")
    positive(max_states, "max_states")
    known = {node["address"] for node in graph.nodes}
    if source not in known or target not in known:
        return analysis_report(
            graph, "paths", parameters, rows=[], paths=[], found=False
        )
    if source == target:
        report = analysis_report(
            graph,
            "paths",
            parameters,
            rows=[],
            paths=[{"addresses": [source], "transaction_hashes": [], "depth": 0}],
            found=True,
        )
        report["nodes"] = [node for node in graph.nodes if node["address"] == source]
        report["metadata"]["node_count"] = 1
        return report
    if shortest and not chronological:
        network = graph.to_networkx(aggregated=True)
        try:
            route = nx.shortest_path(network, source, target)
        except nx.NetworkXNoPath:
            return analysis_report(
                graph, "paths", parameters, rows=[], paths=[], found=False
            )
        if len(route) - 1 > depth:
            return analysis_report(
                graph, "paths", parameters, rows=[], paths=[], found=False
            )
        if len(route) > positive(max_nodes, "max_nodes") or len(route) - 1 > positive(
            max_edges, "max_edges", minimum=0
        ):
            return analysis_report(
                graph,
                "paths",
                parameters,
                rows=[],
                search_complete=False,
                truncation_reasons=["graph_size"],
                paths=[],
                found=False,
            )
        by_pair = {}
        for row in graph.transactions:
            by_pair.setdefault((row["source"], row["target"]), row)
        rows = [by_pair[pair] for pair in zip(route, route[1:])]
        return analysis_report(
            graph,
            "paths",
            parameters,
            rows=rows,
            found=True,
            paths=[
                {
                    "addresses": route,
                    "transaction_hashes": [row["transaction_hash"] for row in rows],
                    "depth": len(rows),
                }
            ],
        )
    explored = trace(
        graph,
        start_address=source,
        min_value_atomic=0,
        status="any",
        max_depth=depth,
        max_nodes=max_nodes,
        max_edges=max_edges,
        max_paths=max_paths,
        max_states=max_states,
        chronological=chronological,
        simple_paths=True,
        target_address=target,
        stop_at_target=shortest,
    )
    found = [path for path in explored["paths"] if path["addresses"][-1] == target]
    if shortest and found:
        found = found[:1]
    hashes = {key for path in found for key in path["transaction_hashes"]}
    return analysis_report(
        graph,
        "paths",
        parameters,
        rows=[row for row in graph.transactions if row["transaction_hash"] in hashes],
        search_complete=explored["metadata"]["search_complete"],
        truncation_reasons=explored["metadata"]["truncation_reasons"],
        paths=found,
        found=bool(found),
    )


def common_counterparties(graph, addresses, *, direction="both"):
    selected = sorted({address(value) for value in addresses})
    if len(selected) < 2 or direction not in {"incoming", "outgoing", "both"}:
        raise QanError("Choose at least two addresses and a valid direction")
    network = graph.to_networkx(aggregated=True)
    neighbours = []
    for value in selected:
        current = set()
        if value in network:
            if direction in {"incoming", "both"}:
                current.update(network.predecessors(value))
            if direction in {"outgoing", "both"}:
                current.update(network.successors(value))
        neighbours.append(current - set(selected))
    common = set.intersection(*neighbours)
    rows = [
        row
        for row in graph.transactions
        if (
            direction in {"outgoing", "both"}
            and row["source"] in selected
            and row["target"] in common
        )
        or (
            direction in {"incoming", "both"}
            and row["target"] in selected
            and row["source"] in common
        )
    ]
    return analysis_report(
        graph,
        "common_counterparties",
        {"addresses": selected, "direction": direction},
        rows=rows,
        counterparties=sorted(common),
    )


def components(graph, *, kind="weak"):
    if kind not in {"weak", "strong"}:
        raise QanError("Component kind must be weak or strong")
    network = graph.to_networkx(aggregated=True)
    algorithm = (
        nx.weakly_connected_components
        if kind == "weak"
        else nx.strongly_connected_components
    )
    result = sorted(
        (sorted(component) for component in algorithm(network)),
        key=lambda values: (-len(values), values),
    )
    return analysis_report(graph, "components", {"kind": kind}, components=result)


def centrality(
    graph, *, metric="in_degree", sample_size=None, seed=0, max_exact_nodes=5000
):
    network = graph.to_networkx(aggregated=True)
    network.remove_edges_from(list(nx.selfloop_edges(network)))
    if metric not in {"degree", "in_degree", "out_degree", "closeness", "betweenness"}:
        raise QanError("Unsupported centrality metric")
    if (
        metric in {"closeness", "betweenness"}
        and len(network) > positive(max_exact_nodes, "max_exact_nodes")
        and sample_size is None
    ):
        raise QanError(
            "Exact centrality size limit exceeded; select a smaller graph or sample betweenness"
        )
    if sample_size is not None:
        sample_size = positive(sample_size, "sample_size")
        if metric != "betweenness" or sample_size > len(network):
            raise QanError(
                "sample_size is only supported for betweenness and cannot exceed node count"
            )
    if metric == "betweenness":
        values = nx.betweenness_centrality(
            network, k=sample_size, seed=seed, normalized=True, weight=None
        )
    else:
        function = {
            "degree": nx.degree_centrality,
            "in_degree": nx.in_degree_centrality,
            "out_degree": nx.out_degree_centrality,
            "closeness": nx.closeness_centrality,
        }[metric]
        values = function(network)
    return analysis_report(
        graph,
        "centrality",
        {
            "metric": metric,
            "sample_size": sample_size,
            "seed": seed,
            "projection": "directed binary adjacency without self-loops",
        },
        metrics=[
            {"address": value, "value": values[value]} for value in sorted(values)
        ],
    )


def frequency(graph, *, focus=None, direction="both", bucket_seconds=None):
    if direction not in {"incoming", "outgoing", "both"}:
        raise QanError("Invalid relationship direction")
    focus = None if focus is None else address(focus)
    rows = [
        row
        for row in graph.transactions
        if focus is None
        or (direction in {"outgoing", "both"} and row["source"] == focus)
        or (direction in {"incoming", "both"} and row["target"] == focus)
    ]
    from qan_tools.graph import TransactionGraph

    snapshot = TransactionGraph(graph.metadata, graph.nodes, tuple(rows))
    buckets = defaultdict(list)
    if bucket_seconds is not None:
        bucket_seconds = positive(bucket_seconds, "bucket_seconds")
        epoch = datetime(1970, 1, 1, tzinfo=UTC)
        for row in rows:
            elapsed = utc(row["timestamp_utc"]) - epoch
            seconds = elapsed.days * 86400 + elapsed.seconds
            buckets[seconds // bucket_seconds * bucket_seconds].append(row)
    series = []
    for start, items in sorted(buckets.items()):
        try:
            low = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=start)
            high = low + timedelta(seconds=bucket_seconds)
        except OverflowError as exc:
            raise QanError(
                "Relationship bucket exceeds the supported UTC range"
            ) from exc
        series.append(
            {
                "from_utc": low.isoformat().replace("+00:00", "Z"),
                "to_utc": high.isoformat().replace("+00:00", "Z"),
                **statistics(items),
            }
        )
    return analysis_report(
        graph,
        "relationships",
        {"focus": focus, "direction": direction, "bucket_seconds": bucket_seconds},
        rows=rows,
        relationships=snapshot.aggregate(),
        time_buckets=series,
    )
