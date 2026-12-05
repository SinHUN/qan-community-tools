"""Local graph input; no remote fetching or implicit coverage expansion."""

import json
from pathlib import Path

from qan_tools.core.errors import QanError
from qan_tools.core.parsing import address
from qan_tools.graph import build
from qan_tools.transactions import ExportResult


def read_json(path, *, max_bytes=128 * 1024 * 1024):
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise QanError("JSON input exceeds the configured byte limit")
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise QanError("JSON input must be an object")
        return value
    except (ValueError, UnicodeError) as exc:
        raise QanError("Input is not valid JSON") from exc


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
    return graph
