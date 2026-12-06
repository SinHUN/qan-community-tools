"""Reusable address investigation over one collected or recorded TestNet dataset."""

import json
from collections import Counter, defaultdict
from dataclasses import dataclass

from qan_tools import __version__, dispersion, patterns, relationships, wallet
from qan_tools.core.errors import QanError
from qan_tools.core.network import TESTNET
from qan_tools.core.parsing import address, native_value, receipt_logs
from qan_tools.flow import trace
from qan_tools.graph import TransactionGraph, build, follows, positive, utc
from qan_tools.graph_io import document, load_graph, read_json
from qan_tools.investigation_contract import (
    contract_activity,
    observe_state,
    state_details,
)
from qan_tools.temporal import covered_senders
from qan_tools.transactions import ExportResult, collect


@dataclass(frozen=True)
class Limits:
    """Bounds shared by chronological tracing and multihop patterns."""

    max_depth: int = 3
    max_nodes: int = 300
    max_edges: int = 1000
    max_paths: int = 500
    max_states: int = 20000
    max_results: int = 80
    window_seconds: int = 3600
    inactive_seconds: int = 86400

    def __post_init__(self):
        for key, value in vars(self).items():
            if type(value) is not int:
                raise QanError(f"{key} must be an integer")
            positive(value, key)

    def traversal(self):
        return {
            key: value
            for key, value in vars(self).items()
            if key in {"max_depth", "max_nodes", "max_edges", "max_paths", "max_states"}
        }


def collect_dataset(client, cache, value, *, include_state=True, **bounds):
    """Collect once with receipts and surrounding transactions, using a resumable cache."""
    value = address(value)
    if bounds.get("resume"):
        job = cache.get_meta("job") or {}
        if (
            job.get("addresses")
            or job.get("direction", "any") != "any"
            or job.get("status", "any") != "any"
        ):
            raise QanError(
                "Investigation resume requires an unfiltered collection checkpoint"
            )
    result = collect(client, cache, include_receipt_logs=True, **bounds)
    state = observe_state(client, value, result.metadata) if include_state else None
    return {
        "metadata": result.metadata,
        "transactions": result.transactions,
        "receipt_logs": result.receipt_logs,
        "address_state": state,
    }


def read_dataset(path):
    """Read an existing transaction export, graph document or recorded investigation dataset."""
    return read_json(path)


def _bucket_seconds(rows, bounds):
    if not rows:
        return 3600
    start = bounds.get("first_block_utc") or rows[0]["timestamp_utc"]
    end = bounds.get("last_block_utc") or rows[-1]["timestamp_utc"]
    elapsed = utc(end) - utc(start)
    seconds = elapsed.total_seconds()
    if seconds <= 600:
        return 10
    if seconds <= 10800:
        return 60
    if seconds <= 3 * 86400:
        return 3600
    if seconds <= 90 * 86400:
        return 86400
    return 604800


def _ranges(numbers):
    ranges = []
    for number in sorted(set(numbers)):
        if ranges and number == ranges[-1][1] + 1:
            ranges[-1][1] = number
        else:
            ranges.append([number, number])
    return ranges


def _coverage(graph, source_count):
    meta = graph.metadata
    source = meta["dataset"]
    first, last = (
        int(source["requested_range"][key]) for key in ("from_block", "to_block")
    )
    scanned = _ranges(map(int, source["scanned_blocks"]))
    gaps, cursor = [], first
    for start, end in [*scanned, (last + 1, last + 1)]:
        if start > cursor:
            gaps.append([cursor, start - 1])
        cursor = end + 1
    filters = source.get("filters") or {}
    if not isinstance(filters, dict):
        raise QanError("Source filters must be an object")
    time_bounds = source.get("scanned_time_bounds") or {}
    if not isinstance(time_bounds, dict):
        raise QanError("Source time bounds must be an object")
    selections = meta.get("selections", [])
    if not isinstance(selections, list) or not all(
        isinstance(item, dict) for item in selections
    ):
        raise QanError("Graph selections must be objects in an array")
    applied_selection = any(
        item.get("status", "any") != "any"
        or item.get("min_value_atomic") not in (0, "0", None)
        or item.get("exclude")
        or any(
            item.get(key) is not None
            for key in ("from_block", "to_block", "from_time", "to_time")
        )
        for item in selections
    )
    selected = bool(
        filters.get("addresses")
        or filters.get("direction", "any") != "any"
        or filters.get("status", "any") != "any"
        or meta.get("analysis")
        or applied_selection
        or meta.get("source_truncated")
        or source.get("result_count", source_count) != source_count
        or source.get("row_selection")
    )
    method = source.get("collection_method")
    if method not in ("contiguous_range", "targeted_blocks", "event_discovery"):
        method = (
            "targeted_blocks"
            if source.get("coverage_method") and gaps
            else "contiguous_range"
            if not gaps or source.get("end_block_hash")
            else "recorded_blocks"
        )
    unscanned = source.get("intentionally_unscanned_blocks")
    legacy_note = source.get("coverage_method")
    if (
        unscanned is None
        and isinstance(legacy_note, str)
        and "intentionally unscanned" in legacy_note
    ):
        unscanned = source.get("missing_blocks", [])
    stated_missing = set(map(int, source.get("missing_blocks", [])))
    intentional = set(map(int, unscanned or []))
    return {
        "collection_method": method,
        "requested_range": source["requested_range"],
        "scanned_ranges": scanned,
        "scanned_block_count": len(source["scanned_blocks"]),
        "uncovered_ranges": gaps,
        "missing_ranges": _ranges(stated_missing - intentional),
        "intentionally_unscanned_ranges": _ranges(intentional),
        "complete_collection": source["complete"],
        "scanned_time_bounds": time_bounds,
        "interrupted": bool(source.get("interrupted")),
        "selected_transactions": selected,
        "source_transaction_count": source_count,
        "missing_receipts": source.get("missing_receipts", []),
        "invalid_receipt_log_transactions": source.get(
            "invalid_receipt_log_transactions", []
        ),
        "source_filters": filters,
        "source_selections": selections,
        "source_analysis": meta.get("analysis"),
        "collection_started_at_utc": source.get("started_at_utc"),
        "collection_finished_at_utc": source.get("finished_at_utc"),
        "collection_note": source.get("coverage_method"),
        "row_selection": source.get("row_selection"),
        "event_discovery": source.get("log_coverage"),
        "collection_errors": source.get("errors", []),
        "end_block_hash": source.get("end_block_hash"),
    }


def _relationship_sections(direct, value):
    pairs = relationships.frequency(direct, focus=value)["relationships"]
    result = {}
    for direction, side, other in (
        ("incoming", "target", "source"),
        ("outgoing", "source", "target"),
    ):
        groups = sorted(
            (pair for pair in pairs if pair[side] == value and pair[other] != value),
            key=lambda row: (
                -row["transaction_count"],
                -int(row["successful_value_atomic"]),
                row[other],
            ),
        )
        total = sum(int(pair["successful_value_atomic"]) for pair in groups)
        largest_share = max(
            (int(pair["successful_value_atomic"]) for pair in groups), default=0
        )
        transfers = sorted(
            (
                row
                for row in direct.transactions
                if row[side] == value
                and row[other] not in (None, value)
                and row["status"] == "success"
                and int(row["value_atomic"]) > 0
            ),
            key=lambda row: -int(row["value_atomic"]),
        )
        result[direction] = {
            "counterparties": [dict(pair, address=pair[other]) for pair in groups],
            "transaction_count": sum(pair["transaction_count"] for pair in groups),
            "successful_value_atomic": str(total),
            "successful_value_native": native_value(total),
            "top_counterparty_value_share_bps": largest_share * 10000 // total
            if total
            else None,
            "repeated_counterparty_count": sum(
                pair["transaction_count"] > 1 for pair in groups
            ),
            "largest_transfers": transfers[:10],
        }
    return result


def _activity_summary(graph, rows, value, bucket):
    return wallet.analyze(
        ExportResult(
            [dict(row, recipient=row["target"]) for row in rows],
            dict(graph.metadata["dataset"], filters={}),
        ),
        [value],
        bucket_seconds=bucket,
    )["wallets"][0]


def _creator_history(graph, creation, value, limits):
    creator = creation["source"]
    direct = tuple(
        row for row in graph.transactions if creator in (row["source"], row["target"])
    )
    funding = tuple(
        row
        for row in graph.transactions
        if row["recipient"] is not None
        and row["source"] != row["target"]
        and row["status"] == "success"
        and int(row["value_atomic"]) > 0
    )
    incoming = tuple(row for row in funding if row["target"] == creator)
    incoming_graph = TransactionGraph(graph.metadata, graph.nodes, incoming)
    prior = tuple(row for row in funding if follows(row, creation))
    upstream = trace(
        TransactionGraph(graph.metadata, graph.nodes, prior),
        start_address=creator,
        direction="incoming",
        simple_paths=True,
        **limits.traversal(),
    )
    # Incoming trace searches backwards. Present steps in transfer order.
    paths = [
        dict(
            path,
            addresses=path["addresses"][::-1],
            transaction_hashes=path["transaction_hashes"][::-1],
        )
        for path in upstream["paths"]
    ]
    other_creations = [
        row
        for row in direct
        if row["source"] == creator
        and row["activity_type"] == "contract_creation"
        and row["target"] != value
    ]
    counterparties = defaultdict(list)
    for row in direct:
        other = row["target"] if row["source"] == creator else row["source"]
        if other not in (None, creator):
            counterparties[other].append(row["transaction_hash"])
    return {
        "address": creator,
        "creation": creation,
        "activity": _activity_summary(graph, direct, creator, None),
        "recurring_counterparties": [
            {
                "address": other,
                "transaction_count": len(hashes),
                "transaction_hashes": hashes,
            }
            for other, hashes in sorted(
                (
                    (other, hashes)
                    for other, hashes in counterparties.items()
                    if len(hashes) > 1
                ),
                key=lambda item: (-len(item[1]), item[0]),
            )
        ],
        "incoming_funding": {
            "transactions": list(incoming),
            "relationships": relationships.frequency(incoming_graph, focus=creator)[
                "relationships"
            ],
        },
        "upstream_funding": {
            "paths": paths,
            "transactions": upstream["transactions"],
            "search_complete": upstream["metadata"]["search_complete"],
            "depth_limited": upstream["metadata"]["depth_limited"],
            "truncation_reasons": upstream["metadata"]["truncation_reasons"],
        },
        "other_creations": other_creations,
    }


def _patterns(graph, direct, value, coverage, limits):
    window, max_results = limits.window_seconds, limits.max_results
    options = dict(window_seconds=window, max_results=max_results)
    reports = {
        "repeated_amount": patterns.windowed(
            direct, "repeated_amount", min_transactions=2, group_by="pair", **options
        ),
        "high_frequency": patterns.windowed(
            direct, "high_frequency", min_transactions=5, **options
        ),
        "circular": patterns.circular(
            graph, addresses=[value], **options, **limits.traversal()
        ),
        "dispersion": dispersion.analyze(
            graph,
            focus=value,
            direction="outgoing",
            min_counterparties=2,
            **options,
            **limits.traversal(),
        ),
        "consolidation": dispersion.analyze(
            graph,
            focus=value,
            direction="incoming",
            min_counterparties=2,
            **options,
            **limits.traversal(),
        ),
    }
    unavailable = {}
    try:
        source = graph.metadata["dataset"]
        if (
            coverage["row_selection"]
            or source.get("result_count", len(graph.transactions))
            != len(graph.transactions)
            or coverage["collection_method"] in ("targeted_blocks", "event_discovery")
        ):
            raise QanError("Recorded selection omits outgoing history")
        covered_senders(graph, [value])
    except QanError:
        unavailable = dict.fromkeys(
            ("reactivation", "activity_change"), "Requires complete outgoing coverage"
        )
    else:
        reports["reactivation"] = patterns.reactivation(
            graph,
            inactive_seconds=limits.inactive_seconds,
            addresses=[value],
            max_results=max_results,
        )
        reports["activity_change"] = patterns.activity_change(
            graph,
            addresses=[value],
            baseline_windows=3,
            change_factor="2",
            min_transactions=3,
            **options,
        )
    return {
        key: {
            "events": report["events"],
            "parameters": report["metadata"]["parameters"],
            "truncation_reasons": report["metadata"]["truncation_reasons"],
            "repeated_patterns": report.get("repeated_patterns", []),
            "unavailable": None,
        }
        for key, report in reports.items()
    } | {
        key: {"events": [], "unavailable": reason}
        for key, reason in unavailable.items()
    }


def _focused_graph(graph, direct_rows, value, kind, limits, creator):
    traced = trace(
        graph,
        start_address=value,
        direction="both",
        min_value_atomic=0,
        status="any",
        **limits.traversal(),
    )
    by_hash, nodes = {}, {value}
    reasons = set(traced["metadata"]["truncation_reasons"])
    primary = direct_rows
    creator_rows = ()
    upstream_paths = []
    if creator:
        upstream = creator["upstream_funding"]
        primary = (creator["creation"], *direct_rows)
        recurring = {
            key
            for item in creator["recurring_counterparties"]
            for key in item["transaction_hashes"]
        }
        creator_rows = (
            *reversed(upstream["transactions"]),
            *creator["other_creations"],
            *creator["incoming_funding"]["transactions"],
            *(
                row
                for row in graph.transactions
                if row["transaction_hash"] in recurring
            ),
        )
        upstream_paths = upstream["paths"]
        reasons.update(upstream["truncation_reasons"])
    for row in [*primary, *creator_rows, *traced["transactions"]]:
        key = row["transaction_hash"]
        if key in by_hash:
            continue
        if len(by_hash) == limits.max_edges:
            reasons.add("max_edges")
            break
        participants = {row["source"], row["target"]} - {None}
        if len(nodes | participants) > limits.max_nodes:
            reasons.add("max_nodes")
            continue
        nodes.update(participants)
        by_hash[key] = row
    rows = tuple(
        row for row in graph.transactions if row["transaction_hash"] in by_hash
    )
    selected = [
        dict(node, kind="contract")
        if node["address"] == value and kind == "contract"
        else node
        for node in graph.nodes
        if node["address"] in nodes
    ]
    metadata = dict(
        traced["metadata"],
        node_count=len(selected),
        transaction_count=len(rows),
        edge_count=sum(row["target"] is not None for row in rows),
        unresolved_transaction_hashes=[
            row["transaction_hash"] for row in rows if row["target"] is None
        ],
        truncated=bool(reasons),
        search_complete=not reasons,
        truncation_reasons=sorted(reasons),
        depth_limited=traced["metadata"]["depth_limited"]
        or bool(creator and creator["upstream_funding"]["depth_limited"]),
    )
    view = TransactionGraph(metadata, tuple(selected), rows)
    paths = [
        path
        for path in traced["paths"]
        if all(key in by_hash for key in path["transaction_hashes"])
    ]
    return document(view, aggregated=True) | {
        "focus": value,
        "paths": paths,
        "creator_funding_paths": [
            path
            for path in upstream_paths
            if all(key in by_hash for key in path["transaction_hashes"])
        ],
    }


def investigate(dataset, value, *, labels=None, registry=None, abi=None, limits=None):
    """Analyze a recorded graph/export dict or ExportResult. All analysis is offline."""
    value = address(value)
    limits = limits or Limits()
    if isinstance(dataset, ExportResult):
        graph = build(
            dataset, labels=labels, registry=registry, include_addresses=[value]
        )
        raw_logs, raw_state = dataset.receipt_logs, None
    else:
        graph = load_graph(
            dataset, labels=labels, registry=registry, include_addresses=[value]
        )
        raw_logs, raw_state = dataset.get("receipt_logs"), dataset.get("address_state")
    rows = graph.transactions
    if raw_logs is not None and not isinstance(raw_logs, dict):
        raise QanError("Recorded receipt logs must be keyed by transaction hash")
    logs = {
        row["transaction_hash"]: receipt_logs(
            raw_logs[row["transaction_hash"]], row, recorded=True
        )
        for row in rows
        if raw_logs is not None and row["transaction_hash"] in raw_logs
    }
    state = state_details(raw_state, value)
    direct_rows = tuple(row for row in rows if value in (row["source"], row["target"]))
    direct = TransactionGraph(graph.metadata, graph.nodes, direct_rows)
    coverage = _coverage(graph, len(rows))
    bucket = _bucket_seconds(direct_rows, coverage["scanned_time_bounds"])
    summary = _activity_summary(graph, direct_rows, value, bucket)
    contract = contract_activity(value, direct_rows, rows, logs, state, abi)
    creation = next(iter(contract["creations"]), None)
    creator = _creator_history(graph, creation, value, limits) if creation else None
    observed_times = [
        summary["first_activity_utc"],
        summary["last_activity_utc"],
    ]
    if contract["events"]:
        observed_times.extend(
            (
                contract["events"][0]["timestamp_utc"],
                contract["events"][-1]["timestamp_utc"],
            )
        )
    observed_times = sorted(filter(None, observed_times), key=utc)
    calls = {row["transaction_hash"]: row for row in contract["calls"]}
    transactions = []
    for row in direct_rows:
        key = row["transaction_hash"]
        call = calls.get(key)
        other = row["target"] if row["source"] == value else row["source"]
        direction = (
            "self"
            if other == value
            else "outgoing"
            if row["source"] == value
            else "incoming"
        )
        input_data = row["input_data"] or "0x"
        selector = (
            input_data[:10].lower()
            if len(input_data) >= 10 and row["recipient"]
            else None
        )
        interaction = row["activity_type"]
        if row["recipient"] is None and interaction != "contract_creation":
            interaction = "creation_attempt"
        elif interaction == "top_level_transaction" and row["input_data"] is None:
            interaction = "input_unavailable"
        transactions.append(
            dict(
                row,
                direction=direction,
                counterparty=other,
                selector=call["selector"] if call else selector,
                interaction=call["classification"] if call else interaction,
            )
        )
    return {
        "metadata": {
            "schema_version": 1,
            "report_type": "address_investigation",
            "tool_version": __version__,
            "network": TESTNET.name,
            "chain_id": TESTNET.chain_id,
            "native_unit": "QANX",
            "allow_explorer": not str(
                graph.metadata["dataset"].get("data_origin", "")
            ).startswith("synthetic"),
            "parameters": vars(limits),
        },
        "overview": {
            "address": value,
            "address_type": contract["address_type"],
            "first_activity_utc": observed_times[0] if observed_times else None,
            "last_activity_utc": observed_times[-1] if observed_times else None,
            "creation": creation,
            **state,
        },
        "activity": {
            **summary,
            "bucket_seconds": bucket,
            "interaction_counts": dict(
                Counter(item["interaction"] for item in transactions)
            ),
            "known_outgoing_fee_count": sum(
                item["fee_atomic"] is not None
                for item in transactions
                if item["direction"] in ("outgoing", "self")
            ),
            "zero_value_count": sum(row["value_atomic"] == "0" for row in transactions),
            "positive_value_count": sum(
                row["value_atomic"] != "0" for row in transactions
            ),
        },
        "relationships": _relationship_sections(direct, value),
        "patterns": _patterns(graph, direct, value, coverage, limits),
        "contract": contract,
        "creator_history": creator,
        "address_labels": {
            node["address"]: {
                key: item
                for key, item in node.items()
                if key not in ("address", "kind")
            }
            for node in graph.nodes
            if node["label_source"]
        },
        "graph": _focused_graph(
            graph, direct_rows, value, contract["address_type"], limits, creator
        ),
        "transactions": transactions,
        "coverage": coverage,
    }


def write_json(report, stream):
    """Write an investigation document with exact monetary strings."""
    json.dump(report, stream, indent=2, ensure_ascii=True, allow_nan=False)
    stream.write("\n")


def write_html(report, stream):
    """Write a self-contained, interactive investigation report."""
    from qan_tools.investigation_html import render

    stream.write(render(report))
