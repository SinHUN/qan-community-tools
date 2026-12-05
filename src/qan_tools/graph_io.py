"""Local graph input; no remote fetching or implicit coverage expansion."""

import csv
import json
from copy import deepcopy
from pathlib import Path

import networkx as nx

from qan_tools.core.errors import QanError
from qan_tools.core.parsing import address
from qan_tools.graph import TransactionGraph, build
from qan_tools.transactions import ExportResult


def read_json(path, *, max_bytes=128 * 1024 * 1024):
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise QanError("JSON input exceeds the configured byte limit")
        value = json.loads(raw, parse_constant=_invalid_constant)
        if not isinstance(value, dict):
            raise QanError("JSON input must be an object")
        return value
    except (ValueError, UnicodeError) as exc:
        raise QanError("Input is not valid JSON") from exc


def _invalid_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def read_graph(path, *, labels=None, max_nodes=100_000, max_transactions=200_000):
    data = read_json(path)
    metadata, rows = data.get("metadata"), data.get("transactions")
    if not isinstance(metadata, dict) or not isinstance(rows, list):
        raise QanError("Input must contain metadata and transaction rows")
    annotations = {}
    graph_input = metadata.get("graph_schema_version") == 1
    if graph_input:
        for node in data.get("nodes", []):
            if not isinstance(node, dict):
                raise QanError("Graph nodes must be objects")
            if node.get("label_source") == "analyst":
                annotations[address(node.get("address"))] = {
                    key: node[key] for key in ("label", "category") if key in node
                }
    if labels is not None:
        if not isinstance(labels, dict):
            raise QanError("Labels must be an address-keyed object")
        for value, annotation in labels.items():
            if not isinstance(annotation, dict):
                raise QanError("Labels must map addresses to label/category objects")
            annotations.setdefault(address(value), {}).update(annotation)
    dataset = metadata.get("dataset") if graph_input else metadata
    if not isinstance(dataset, dict):
        raise QanError("Graph input must contain original dataset coverage")
    graph = build(
        ExportResult(rows, dataset),
        labels=annotations,
        max_nodes=max_nodes,
        max_transactions=max_transactions,
    )
    if graph_input:
        for key in (
            "selections",
            "analysis",
            "parameters",
            "search_complete",
            "truncated",
            "truncation_reasons",
            "depth_limited",
            "frontier_addresses",
        ):
            if key in metadata:
                graph.metadata[key] = metadata[key]
        graph.metadata["source_truncated"] = bool(
            metadata.get("truncated") or metadata.get("source_truncated")
        )
        known = {node["address"] for node in graph.nodes}
        extra = []
        for node in data.get("nodes", []):
            value = address(node.get("address"))
            if value not in known:
                annotation = annotations.get(value, {})
                extra.append(
                    {
                        "address": value,
                        "kind": "address",
                        "label": annotation.get("label", ""),
                        "category": annotation.get("category", ""),
                        "label_source": "analyst" if annotation else "",
                    }
                )
                known.add(value)
        if extra:
            nodes = tuple(
                sorted((*graph.nodes, *extra), key=lambda node: node["address"])
            )
            graph.metadata["node_count"] = len(nodes)
            graph = TransactionGraph(graph.metadata, nodes, graph.transactions)
    return graph


def document(graph, *, aggregated=False):
    metadata = deepcopy(graph.metadata)
    metadata["representation"] = "aggregated" if aggregated else "individual"
    metadata["individual_edge_count"] = graph.metadata["edge_count"]
    if aggregated:
        metadata["edge_count"] = len(graph.aggregate())
    result = {
        "metadata": metadata,
        "nodes": deepcopy(list(graph.nodes)),
        "transactions": deepcopy(list(graph.transactions)),
    }
    if aggregated:
        result["aggregated_edges"] = graph.aggregate()
    return result


def write_graph_json(graph, stream, *, aggregated=False):
    json.dump(
        document(graph, aggregated=aggregated),
        stream,
        indent=2,
        sort_keys=True,
        allow_nan=False,
    )
    stream.write("\n")


def _scalar_attributes(attributes):
    result, nulls = {}, []
    for key, value in attributes.items():
        if value is None:
            nulls.append(key)
        elif isinstance(value, (list, dict)):
            result[key] = json.dumps(
                value, sort_keys=True, ensure_ascii=True, allow_nan=False
            )
        else:
            result[key] = str(value)
    if nulls:
        result["null_fields_json"] = json.dumps(sorted(nulls))
    return result


def exchange_graph(graph, *, aggregated=False):
    result = nx.DiGraph() if aggregated else nx.MultiDiGraph()
    metadata = document(graph, aggregated=aggregated)["metadata"]
    result.graph["metadata_json"] = json.dumps(
        metadata, sort_keys=True, allow_nan=False
    )
    unresolved = [row for row in graph.transactions if row["target"] is None]
    result.graph["unresolved_transactions_json"] = json.dumps(
        unresolved, sort_keys=True, allow_nan=False
    )
    for node in graph.nodes:
        attrs = _scalar_attributes(node)
        attrs["analyst_label"] = node["label"]
        attrs["label"] = node["label"] or node["address"]
        result.add_node(node["address"], **attrs)
    for row in graph.aggregate() if aggregated else graph.transactions:
        if row["target"] is None:
            continue
        attrs = _scalar_attributes(row)
        if aggregated:
            result.add_edge(row["source"], row["target"], **attrs)
        else:
            result.add_edge(
                row["source"], row["target"], key=row["transaction_hash"], **attrs
            )
    return result


def write_graphml(graph, stream, *, aggregated=False):
    for line in nx.generate_graphml(exchange_graph(graph, aggregated=aggregated)):
        stream.write(line + "\n")


def write_table(rows, stream, *, fields):
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    writer.writerows(
        {
            key: (
                json.dumps(row[key], sort_keys=True)
                if isinstance(row.get(key), (list, dict))
                else row.get(key)
            )
            for key in fields
        }
        for row in rows
    )


def write_csv_tables(
    graph, node_stream, edge_stream, unresolved_stream, *, aggregated=False
):
    write_table(
        graph.nodes,
        node_stream,
        fields=("address", "kind", "label", "category", "label_source"),
    )
    rows = (
        graph.aggregate()
        if aggregated
        else [row for row in graph.transactions if row["target"] is not None]
    )
    from qan_tools.transactions import FIELDS

    fields = (
        (
            "source",
            "target",
            "asset_id",
            "transaction_count",
            "transaction_hashes",
            "success_count",
            "failed_count",
            "unknown_count",
            "requested_value_atomic",
            "successful_value_atomic",
            "successful_value_native",
            "known_fee_atomic",
            "unknown_fee_count",
            "first_timestamp_utc",
            "last_timestamp_utc",
        )
        if aggregated
        else (
            "source",
            "target",
            *FIELDS,
            "asset_id",
            "activity_type",
            "successful_value_atomic",
        )
    )
    write_table(rows, edge_stream, fields=fields)
    unresolved = [row for row in graph.transactions if row["target"] is None]
    write_table(unresolved, unresolved_stream, fields=FIELDS)
