"""Local graph input; no remote fetching or implicit coverage expansion."""

import csv
import json
from copy import deepcopy
from pathlib import Path
from xml.etree import ElementTree as ET

import networkx as nx

from qan_tools.core.errors import QanError
from qan_tools.core.parsing import address, positive
from qan_tools.dataset import FIELDS, ExportResult
from qan_tools.graph import build, selection_filters_rows


def read_json(path, *, max_bytes=128 * 1024 * 1024, allow_array=False):
    max_bytes = positive(max_bytes, "max_bytes")
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise QanError("JSON input exceeds the configured byte limit")
        value = json.loads(raw, parse_constant=_invalid_constant)
        if not isinstance(value, dict) and not (
            allow_array and isinstance(value, list)
        ):
            raise QanError("JSON input must be an object")
        return value
    except (ValueError, UnicodeError) as exc:
        raise QanError("Input is not valid JSON") from exc


def _invalid_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def read_graph(
    path, *, labels=None, registry=None, max_nodes=100_000, max_transactions=200_000
):
    return load_graph(
        read_json(path),
        labels=labels,
        registry=registry,
        max_nodes=max_nodes,
        max_transactions=max_transactions,
    )


def load_graph(
    data,
    *,
    labels=None,
    registry=None,
    include_addresses=(),
    max_nodes=100_000,
    max_transactions=200_000,
):
    """Build the existing graph from a decoded export or graph document."""
    if not isinstance(data, dict):
        raise QanError("Graph input must be an object")
    metadata, rows = data.get("metadata"), data.get("transactions")
    if not isinstance(metadata, dict) or not isinstance(rows, list):
        raise QanError("Input must contain metadata and transaction rows")
    graph_input = metadata.get("graph_schema_version") == 1
    input_nodes = data.get("nodes", []) if graph_input else []
    if not isinstance(input_nodes, list):
        raise QanError("Graph nodes must be an array")
    known_nodes = {}
    for node in input_nodes:
        if not isinstance(node, dict):
            raise QanError("Graph nodes must be objects")
        value = address(node.get("address"))
        if node.get("kind") not in ("address", "contract"):
            raise QanError("Graph node kind must be address or contract")
        if value in known_nodes and known_nodes[value] != node:
            raise QanError("Conflicting duplicate graph node")
        known_nodes[value] = node
    dataset = metadata.get("dataset") if graph_input else metadata
    if not isinstance(dataset, dict):
        raise QanError("Graph input must contain original dataset coverage")
    graph = build(
        ExportResult(rows, dataset),
        labels=labels,
        registry=registry,
        include_addresses=include_addresses,
        _recorded_nodes=known_nodes,
        max_nodes=max_nodes,
        max_transactions=max_transactions,
    )
    if graph_input:
        selections = metadata.get("selections", [])
        if not isinstance(selections, list) or not all(
            isinstance(selection, dict) for selection in selections
        ):
            raise QanError("Graph selections must be objects in an array")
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
        # Older graph files can record a deliberate selection without this flag.
        selected = metadata.get("analysis") or any(
            map(selection_filters_rows, selections)
        )
        if "source_rows_omitted" in metadata or selected:
            graph.metadata["source_rows_omitted"] = bool(
                metadata.get("source_rows_omitted")
            ) or metadata.get("transaction_count") != len(graph.transactions)
    return graph


def _document_metadata(graph, aggregated_edges):
    metadata = dict(
        graph.metadata,
        representation="individual" if aggregated_edges is None else "aggregated",
        individual_edge_count=graph.metadata["edge_count"],
    )
    if aggregated_edges is not None:
        metadata["edge_count"] = len(aggregated_edges)
    return metadata


def document(graph, *, aggregated=False):
    edges = graph.aggregate() if aggregated else None
    result = {
        "metadata": deepcopy(_document_metadata(graph, edges)),
        "nodes": deepcopy(list(graph.nodes)),
        "transactions": deepcopy(list(graph.transactions)),
    }
    if aggregated:
        result["aggregated_edges"] = edges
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
        elif (
            isinstance(value, int)
            and not isinstance(value, bool)
            and -(2**63) <= value < 2**63
        ):
            result[key] = value
        else:
            result[key] = str(value)
    if nulls:
        result["null_fields_json"] = json.dumps(sorted(nulls))
    return result


def exchange_graph(graph, *, aggregated=False):
    result = nx.DiGraph() if aggregated else nx.MultiDiGraph()
    edges = graph.aggregate() if aggregated else None
    metadata = _document_metadata(graph, edges)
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
    for row in edges if aggregated else graph.transactions:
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


def write_gexf(graph, stream, *, aggregated=False):
    """Write stable GEXF with graph provenance in the standard description field."""
    network = exchange_graph(graph, aggregated=aggregated)
    # GEXF reserves edge id and label; use the complete hash as its stable id.
    for _, _, attrs in network.edges(data=True):
        if not aggregated:
            attrs["id"] = attrs["transaction_hash"]
    root = ET.fromstring("\n".join(nx.generate_gexf(network)))
    namespace = "http://www.gexf.net/1.2draft"
    meta = root.find(f"{{{namespace}}}meta")
    meta.attrib.pop("lastmodifieddate", None)
    description = ET.SubElement(meta, f"{{{namespace}}}description")
    description.text = json.dumps(
        {key: json.loads(value) for key, value in network.graph.items()},
        sort_keys=True,
        allow_nan=False,
    )
    ET.register_namespace("", namespace)
    ET.register_namespace("xsi", "http://www.w3.org/2001/XMLSchema-instance")
    stream.write(ET.tostring(root, encoding="unicode") + "\n")


def write_dot(graph, stream, *, aggregated=False):
    """Write a directed Graphviz multigraph without optional parser dependencies."""
    network = exchange_graph(graph, aggregated=aggregated)

    def quoted(value):
        value = str(value).replace("\\", "\\\\").replace('"', '\\"')
        return '"' + value.replace("\n", "\\n").replace("\r", "\\r") + '"'

    def attributes(values):
        return ", ".join(
            f"{key}={quoted(value)}" for key, value in sorted(values.items())
        )

    stream.write("digraph transactions {\n")
    stream.write(f"  graph [{attributes(network.graph)}];\n")
    for value, attrs in network.nodes(data=True):
        stream.write(f"  {quoted(value)} [{attributes(attrs)}];\n")
    for source, target, attrs in network.edges(data=True):
        stream.write(f"  {quoted(source)} -> {quoted(target)} [{attributes(attrs)}];\n")
    stream.write("}\n")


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
    _write_csv_tables(
        graph, node_stream, edge_stream, unresolved_stream, aggregated=aggregated
    )


def _write_csv_tables(
    graph, node_stream, edge_stream, unresolved_stream, *, aggregated
):
    """Write the tables and return the aggregate edges when requested."""
    write_table(
        graph.nodes,
        node_stream,
        fields=(
            "address",
            "kind",
            "label",
            "category",
            "label_source",
            "label_provenance",
        ),
    )
    edges = graph.aggregate() if aggregated else None
    rows = (
        edges
        if aggregated
        else [row for row in graph.transactions if row["target"] is not None]
    )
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
    return edges
