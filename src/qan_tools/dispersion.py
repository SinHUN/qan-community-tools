"""Windowed, chronological distribution/consolidation transaction patterns."""

from collections import defaultdict
from datetime import timedelta

from qan_tools.core.errors import QanError
from qan_tools.flow import trace
from qan_tools.graph import (
    TransactionGraph,
    analysis_report,
    positive,
    select,
    statistics,
    utc,
)


def analyze(
    graph,
    *,
    window_seconds,
    min_counterparties,
    direction="outgoing",
    max_depth=1,
    min_value_atomic=1,
    max_results=1000,
    min_repeats=2,
    max_window_transactions=50_000,
    max_nodes=1000,
    max_edges=5000,
    max_paths=2000,
    max_states=20_000,
):
    window = positive(window_seconds, "window_seconds")
    counterparties = positive(min_counterparties, "min_counterparties", minimum=2)
    depth = positive(max_depth, "max_depth")
    minimum = positive(min_value_atomic, "min_value_atomic")
    limit = positive(max_results, "max_results")
    repeats = positive(min_repeats, "min_repeats", minimum=2)
    window_limit = positive(max_window_transactions, "max_window_transactions")
    positive(max_nodes, "max_nodes")
    positive(max_edges, "max_edges", minimum=0)
    positive(max_paths, "max_paths")
    positive(max_states, "max_states")
    if direction not in {"incoming", "outgoing"}:
        raise QanError("Dispersion direction must be incoming or outgoing")
    view = select(graph, status="success", min_value_atomic=minimum)
    eligible = tuple(
        row
        for row in view.transactions
        if row["target"] is not None and row["source"] != row["target"]
    )
    view = TransactionGraph(view.metadata, view.nodes, eligible)
    groups = defaultdict(list)
    for row in eligible:
        groups[row["source"] if direction == "outgoing" else row["target"]].append(row)
    events, reasons, related = [], set(), {}
    for focal, rows in sorted(groups.items()):
        moments = [utc(row["timestamp_utc"]) for row in rows]
        right, last_right = 0, -1
        for left, start in enumerate(moments):
            if left and start == moments[left - 1]:
                continue
            try:
                end = start + timedelta(seconds=window)
            except OverflowError as exc:
                raise QanError("Window exceeds the supported UTC range") from exc
            while right < len(rows) and moments[right] < end:
                right += 1
            if right == last_right and depth == 1:
                continue
            last_right = right
            if right - left > window_limit:
                reasons.add("max_window_transactions")
                continue
            direct = rows[left:right]
            others = {
                row["target"] if direction == "outgoing" else row["source"]
                for row in direct
            }
            if len(others) + 1 > max_nodes or len(direct) > max_edges:
                reasons.add("max_nodes" if len(others) + 1 > max_nodes else "max_edges")
                continue
            if len(others) < counterparties:
                continue
            if len(events) >= limit:
                reasons.add("max_results")
                break
            expanded, paths = direct, []
            if depth > 1:
                result = trace(
                    view,
                    start_address=focal,
                    direction=direction,
                    max_depth=depth,
                    min_value_atomic=minimum,
                    from_time=start.isoformat(),
                    to_time=end.isoformat(),
                    max_nodes=max_nodes,
                    max_edges=max_edges,
                    max_paths=max_paths,
                    max_states=max_states,
                )
                expanded = result["transactions"]
                paths = result["paths"]
                reasons.update(result["metadata"]["truncation_reasons"])
            event = {
                "type": "dispersion" if direction == "outgoing" else "consolidation",
                "focal_address": focal,
                "counterparties": sorted(others),
                "window_start_utc": start.isoformat().replace("+00:00", "Z"),
                "window_end_utc": end.isoformat().replace("+00:00", "Z"),
                "sources": sorted({row["source"] for row in expanded}),
                "destinations": sorted({row["target"] for row in expanded}),
                "graph_depth": max((path["depth"] for path in paths), default=1),
                "transaction_hashes": [row["transaction_hash"] for row in expanded],
                "direct_transaction_hashes": [
                    row["transaction_hash"] for row in direct
                ],
                "direct_statistics": statistics(direct),
                **statistics(expanded),
                "subsequent_consolidations": [],
            }
            if direction == "outgoing" and depth > 1:
                arrivals = defaultdict(dict)
                for path in paths:
                    if path["depth"] >= 2:
                        arrivals[path["addresses"][-1]].setdefault(
                            path["addresses"][1], path
                        )
                by_hash = {row["transaction_hash"]: row for row in expanded}
                for target, branches in sorted(arrivals.items()):
                    if len(branches) >= counterparties:
                        chosen = [branches[value] for value in sorted(branches)]
                        keys = {
                            key for path in chosen for key in path["transaction_hashes"]
                        }
                        event["subsequent_consolidations"].append(
                            {
                                "destination": target,
                                "first_hop_sources": sorted(branches),
                                "graph_depth": max(path["depth"] for path in chosen),
                                "paths": chosen,
                                "transaction_hashes": sorted(keys),
                                **statistics(by_hash[key] for key in sorted(keys)),
                            }
                        )
            events.append(event)
            related.update((row["transaction_hash"], row) for row in expanded)
        if "max_results" in reasons:
            break
    signatures = defaultdict(list)
    accepted_until = {}
    for index, event in enumerate(events):
        focal = event["focal_address"]
        if utc(event["window_start_utc"]) < accepted_until.get(
            focal, utc(event["window_start_utc"])
        ):
            continue
        accepted_until[focal] = utc(event["window_end_utc"])
        signatures[(focal, tuple(event["counterparties"]))].append(index)
    repeated = [
        {
            "focal_address": focal,
            "counterparties": list(values),
            "event_indices": indices,
            "count": len(indices),
        }
        for (focal, values), indices in sorted(signatures.items())
        if len(indices) >= repeats
    ]
    params = dict(
        window_seconds=window,
        min_counterparties=counterparties,
        direction=direction,
        max_depth=depth,
        min_value_atomic=str(minimum),
        max_results=limit,
        min_repeats=repeats,
        max_window_transactions=window_limit,
        max_nodes=max_nodes,
        max_edges=max_edges,
        max_paths=max_paths,
        max_states=max_states,
    )
    return analysis_report(
        graph,
        "dispersion" if direction == "outgoing" else "consolidation",
        params,
        rows=related.values(),
        search_complete=not reasons,
        truncation_reasons=reasons,
        events=events,
        repeated_patterns=repeated,
    )
