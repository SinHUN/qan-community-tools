"""Shared, deterministic address/transaction graph snapshots."""

import re
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime

import networkx as nx

from qan_tools.core.errors import QanError
from qan_tools.core.network import TESTNET
from qan_tools.core.parsing import address, hash_value, integer, native_value
from qan_tools.transactions import ExportResult

ASSET = "native:1121"


def utc(value):
    """Parse an explicitly zoned ISO timestamp and normalize it to UTC."""
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None:
            raise ValueError("timezone required")
        return result.astimezone(UTC)
    except (AttributeError, TypeError, ValueError, OverflowError) as exc:
        raise QanError("Use an ISO timestamp with an explicit UTC offset or Z") from exc


def timestamp(value):
    return utc(value).isoformat().replace("+00:00", "Z")


def order(row):
    return (
        utc(row["timestamp_utc"]),
        row["block_number"],
        -1 if row["transaction_index"] is None else row["transaction_index"],
        row["transaction_hash"],
    )


def follows(earlier, later):
    """Strict chain order; unknown indices cannot order transactions in one block."""
    if utc(later["timestamp_utc"]) < utc(earlier["timestamp_utc"]):
        return False
    if later["block_number"] != earlier["block_number"]:
        return later["block_number"] > earlier["block_number"]
    left, right = earlier["transaction_index"], later["transaction_index"]
    return left is not None and right is not None and right > left


def positive(value, name, *, minimum=1):
    result = integer(value, name)
    if result < minimum:
        raise QanError(f"{name} must be at least {minimum}")
    return result


def _record(row, covered):
    if not isinstance(row, dict):
        raise QanError("Each graph transaction must be an object")
    if row.get("asset_id", ASSET) != ASSET:
        raise QanError("Only the TestNet native asset is supported")
    number = integer(row.get("block_number"), "block_number")
    if number not in covered:
        raise QanError("Transaction block is outside successfully scanned coverage")
    value = integer(row.get("value_atomic"), "value_atomic")
    status = row.get("status")
    if status not in (None, "success", "failed"):
        raise QanError("Transaction status must be success, failed or null")
    fee = row.get("fee_atomic")
    fee = None if fee is None else integer(fee, "fee_atomic")
    price = row.get("effective_gas_price_atomic")
    price = None if price is None else integer(price, "effective_gas_price_atomic")
    gas = row.get("gas_used")
    gas = None if gas is None else integer(gas, "gas_used")
    if fee is not None and gas is not None and price is not None and fee != gas * price:
        raise QanError("Transaction fee does not match receipt gas and effective price")
    for key, expected in (
        ("value_native", native_value(value)),
        ("fee_native", native_value(fee) if fee is not None else None),
    ):
        if key in row and row[key] != expected:
            raise QanError(f"Inconsistent {key}")
    data = row.get("input_data")
    if data is not None and (
        not isinstance(data, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})*", data)
    ):
        raise QanError("Transaction input must be hex bytes or null")
    result = {
        "transaction_hash": hash_value(row.get("transaction_hash")),
        "block_number": number,
        "block_hash": hash_value(row.get("block_hash")),
        "timestamp_utc": timestamp(row.get("timestamp_utc")),
        "transaction_index": None
        if row.get("transaction_index") is None
        else integer(row["transaction_index"], "transaction_index"),
        "sender": address(row.get("sender")),
        "recipient": address(row.get("recipient"), nullable=True),
        "value_atomic": str(value),
        "value_native": native_value(value),
        "status": status,
        "gas_used": gas,
        "effective_gas_price_atomic": str(price) if price is not None else None,
        "fee_atomic": str(fee) if fee is not None else None,
        "fee_native": native_value(fee) if fee is not None else None,
        "input_data": data,
        "contract_address": address(row.get("contract_address"), nullable=True),
        "asset_id": ASSET,
    }
    creation = (
        result["recipient"] is None
        and result["contract_address"] is not None
        and status == "success"
    )
    result["source"] = result["sender"]
    result["target"] = result["contract_address"] if creation else result["recipient"]
    result["activity_type"] = (
        "contract_creation"
        if creation
        else "input_call"
        if result["input_data"] not in {None, "0x"}
        else "top_level_transaction"
    )
    result["successful_value_atomic"] = str(value) if status == "success" else None
    return result


@dataclass(frozen=True)
class TransactionGraph:
    """An address graph plus all transactions, including unresolved destinations."""

    metadata: dict
    nodes: tuple[dict, ...]
    transactions: tuple[dict, ...]

    def to_networkx(self, *, aggregated=False):
        graph = nx.DiGraph() if aggregated else nx.MultiDiGraph()
        graph.graph.update(deepcopy(self.metadata))
        for node in self.nodes:
            graph.add_node(node["address"], **deepcopy(node))
        if aggregated:
            for edge in self.aggregate():
                graph.add_edge(edge["source"], edge["target"], **edge)
        else:
            for row in self.transactions:
                if row["target"] is not None:
                    graph.add_edge(
                        row["source"],
                        row["target"],
                        key=row["transaction_hash"],
                        **deepcopy(row),
                    )
        return graph

    def aggregate(self):
        groups = defaultdict(list)
        for row in self.transactions:
            if row["target"] is not None:
                groups[(row["source"], row["target"])].append(row)
        result = []
        for (source, target), rows in sorted(groups.items()):
            value = sum(
                int(row["value_atomic"]) for row in rows if row["status"] == "success"
            )
            requested = sum(int(row["value_atomic"]) for row in rows)
            fee = sum(
                int(row["fee_atomic"]) for row in rows if row["fee_atomic"] is not None
            )
            result.append(
                {
                    "source": source,
                    "target": target,
                    "asset_id": ASSET,
                    "transaction_count": len(rows),
                    "transaction_hashes": [row["transaction_hash"] for row in rows],
                    "success_count": sum(row["status"] == "success" for row in rows),
                    "failed_count": sum(row["status"] == "failed" for row in rows),
                    "unknown_count": sum(row["status"] is None for row in rows),
                    "requested_value_atomic": str(requested),
                    "successful_value_atomic": str(value),
                    "successful_value_native": native_value(value),
                    "known_fee_atomic": str(fee),
                    "unknown_fee_count": sum(row["fee_atomic"] is None for row in rows),
                    "first_timestamp_utc": rows[0]["timestamp_utc"],
                    "last_timestamp_utc": rows[-1]["timestamp_utc"],
                }
            )
        return result


def build(
    result: ExportResult, *, labels=None, max_nodes=100_000, max_transactions=200_000
):
    """Build from the existing exporter result without fetching additional data."""
    max_nodes = positive(max_nodes, "max_nodes")
    max_transactions = positive(max_transactions, "max_transactions")
    dataset = deepcopy(result.metadata)
    if not isinstance(dataset, dict):
        raise QanError("Graph data must include collection metadata")
    if dataset.get("chain_id") != TESTNET.chain_id:
        raise QanError("Graph data must identify QAN TestNet chain ID 1121")
    if dataset.get("native_decimals", 18) != 18:
        raise QanError("QAN TestNet native amounts require 18 decimals")
    if not isinstance(dataset.get("complete"), bool):
        raise QanError("Graph data must include explicit collection completeness")
    bounds = dataset.get("requested_range", {})
    if not isinstance(bounds, dict):
        raise QanError("Graph coverage requires a requested block range")
    first, last = (
        integer(bounds.get("from_block"), "from_block"),
        integer(bounds.get("to_block"), "to_block"),
    )
    if first > last or bounds.get("inclusive") is not True:
        raise QanError("Graph coverage requires an inclusive ascending block range")
    if not isinstance(dataset.get("scanned_blocks"), list):
        raise QanError("Graph data must list successfully scanned blocks")
    covered = {integer(number, "scanned block") for number in dataset["scanned_blocks"]}
    if len(covered) != len(dataset["scanned_blocks"]):
        raise QanError("Scanned blocks must not contain duplicates")
    if any(number < first or number > last for number in covered):
        raise QanError("Scanned blocks fall outside the requested range")
    if dataset["complete"] and (
        len(covered) != last - first + 1
        or dataset.get("missing_blocks")
        or dataset.get("missing_receipts")
        or dataset.get("errors")
        or dataset.get("chain_changed")
        or dataset.get("interrupted")
        or dataset.get("rate_limited")
    ):
        raise QanError("Complete collection metadata conflicts with recorded coverage")
    records, positions, blocks, nodes = {}, {}, {}, {}
    for raw in result.transactions:
        row = _record(raw, covered)
        key = row["transaction_hash"]
        if key in records:
            if records[key] != row:
                raise QanError("Conflicting duplicate transaction")
            continue
        block = row["block_number"]
        identity = row["block_hash"], row["timestamp_utc"]
        if block in blocks and blocks[block] != identity:
            raise QanError("Conflicting block identity/timestamp in graph input")
        blocks[block] = identity
        if row["transaction_index"] is not None:
            position = block, row["transaction_index"]
            if position in positions:
                raise QanError("Different transactions share a block index")
            positions[position] = key
        records[key] = row
        if len(records) > max_transactions:
            raise QanError(
                "Graph transaction limit exceeded; use a smaller source range or increase max_transactions"
            )
        for value in (row["source"], row["target"]):
            if value is not None:
                nodes.setdefault(
                    value,
                    {
                        "address": value,
                        "kind": "address",
                        "label": "",
                        "category": "",
                        "label_source": "",
                    },
                )
        if row["activity_type"] == "contract_creation":
            nodes[row["target"]]["kind"] = "contract"
        if len(nodes) > max_nodes:
            raise QanError(
                "Graph node limit exceeded; use a smaller source range or increase max_nodes"
            )
    unmatched, normalized_labels = [], {}
    if labels is not None and not isinstance(labels, dict):
        raise QanError("Labels must be an address-keyed object")
    for raw_address, annotation in (labels or {}).items():
        value = address(raw_address)
        if value in normalized_labels and normalized_labels[value] != annotation:
            raise QanError("Conflicting annotations for the same normalized address")
        normalized_labels[value] = annotation
    for value, annotation in sorted(normalized_labels.items()):
        if not isinstance(annotation, dict) or set(annotation) - {"label", "category"}:
            raise QanError("Labels map addresses to label/category objects")
        for text in annotation.values():
            if not isinstance(text, str) or any(
                (ord(char) < 32 and char not in "\t\n\r")
                or 0xD800 <= ord(char) <= 0xDFFF
                or ord(char) in {0xFFFE, 0xFFFF}
                for char in text
            ):
                raise QanError(
                    "Labels and categories must be plain text without control characters"
                )
        if value not in nodes:
            unmatched.append(value)
            continue
        nodes[value].update(annotation, label_source="analyst")
    rows = tuple(sorted(records.values(), key=order))
    metadata = {
        "graph_schema_version": 1,
        "representation": "individual",
        "network": TESTNET.name,
        "chain_id": TESTNET.chain_id,
        "asset_id": ASSET,
        "native_decimals": TESTNET.native_decimals,
        "dataset": dataset,
        "node_count": len(nodes),
        "transaction_count": len(rows),
        "edge_count": sum(row["target"] is not None for row in rows),
        "unresolved_transaction_hashes": [
            row["transaction_hash"] for row in rows if row["target"] is None
        ],
        "unmatched_label_addresses": sorted(set(unmatched)),
    }
    return TransactionGraph(
        metadata, tuple(nodes[value] for value in sorted(nodes)), rows
    )


def select(
    graph,
    *,
    from_block=None,
    to_block=None,
    from_time=None,
    to_time=None,
    min_value_atomic=0,
    status="any",
    exclude=(),
):
    """Filter an existing snapshot; dates are half-open, blocks inclusive."""
    if status not in {"any", "success", "failed", "unknown"}:
        raise QanError("Invalid graph status filter")
    minimum = integer(min_value_atomic, "min_value_atomic")
    low = None if from_block is None else integer(from_block, "from_block")
    high = None if to_block is None else integer(to_block, "to_block")
    start, end = (
        None if from_time is None else utc(from_time),
        None if to_time is None else utc(to_time),
    )
    if low is not None and high is not None and low > high:
        raise QanError("Graph block bounds must be ascending")
    if start is not None and end is not None and start >= end:
        raise QanError("Graph time interval must have a positive duration")
    excluded = {address(value) for value in exclude}
    rows = []
    for row in graph.transactions:
        moment = utc(row["timestamp_utc"])
        if (
            row["source"] in excluded
            or row["target"] in excluded
            or int(row["value_atomic"]) < minimum
            or (status != "any" and (row["status"] or "unknown") != status)
            or (low is not None and row["block_number"] < low)
            or (high is not None and row["block_number"] > high)
            or (start is not None and moment < start)
            or (end is not None and moment >= end)
        ):
            continue
        rows.append(row)
    active = {
        value
        for row in rows
        for value in (row["source"], row["target"])
        if value is not None
    }
    metadata = deepcopy(graph.metadata)
    metadata.setdefault("selections", []).append(
        {
            "from_block": low,
            "to_block": high,
            "from_time": None if start is None else timestamp(from_time),
            "to_time": None if end is None else timestamp(to_time),
            "min_value_atomic": str(minimum),
            "status": status,
            "exclude": sorted(excluded),
        }
    )
    unrestricted = not any(
        (
            low is not None,
            high is not None,
            start is not None,
            end is not None,
            minimum,
            status != "any",
            excluded,
        )
    )
    nodes = tuple(
        node for node in graph.nodes if unrestricted or node["address"] in active
    )
    metadata.update(
        node_count=len(nodes),
        transaction_count=len(rows),
        edge_count=sum(row["target"] is not None for row in rows),
        unresolved_transaction_hashes=[
            row["transaction_hash"] for row in rows if row["target"] is None
        ],
    )
    return TransactionGraph(metadata, nodes, tuple(rows))


def statistics(rows):
    """Distinct transaction-value sums, not balance changes or attributed funds."""
    unique = {row["transaction_hash"]: row for row in rows}
    value = sum(
        int(row["value_atomic"])
        for row in unique.values()
        if row["status"] == "success"
    )
    return {
        "transaction_count": len(unique),
        "successful_value_atomic": str(value),
        "successful_value_native": native_value(value),
        "known_fee_atomic": str(
            sum(
                int(row["fee_atomic"])
                for row in unique.values()
                if row["fee_atomic"] is not None
            )
        ),
        "unknown_fee_count": sum(row["fee_atomic"] is None for row in unique.values()),
    }


def analysis_report(
    graph,
    name,
    parameters,
    *,
    rows=None,
    search_complete=True,
    truncation_reasons=(),
    **content,
):
    all_rows = rows is None
    rows = graph.transactions if rows is None else tuple(sorted(rows, key=order))
    active = {
        value
        for row in rows
        for value in (row["source"], row["target"])
        if value is not None
    }
    nodes = (
        graph.nodes
        if all_rows
        else tuple(node for node in graph.nodes if node["address"] in active)
    )
    metadata = deepcopy(graph.metadata)
    metadata.update(
        analysis=name,
        parameters=parameters,
        representation="individual",
        source_truncated=bool(
            graph.metadata.get("source_truncated") or graph.metadata.get("truncated")
        ),
        search_complete=search_complete,
        truncated=not search_complete,
        truncation_reasons=sorted(set(truncation_reasons)),
        node_count=len(nodes),
        transaction_count=len(rows),
        edge_count=sum(row["target"] is not None for row in rows),
        unresolved_transaction_hashes=[
            row["transaction_hash"] for row in rows if row["target"] is None
        ],
    )
    return {
        "metadata": metadata,
        "nodes": list(nodes),
        "transactions": list(rows),
        "statistics": statistics(rows),
        **content,
    }
