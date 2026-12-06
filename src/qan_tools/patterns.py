"""Explicit-parameter transaction patterns; outputs contain evidence, not scores."""

from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from fractions import Fraction

from qan_tools import dispersion
from qan_tools.core.errors import QanError
from qan_tools.core.parsing import address, native_value, positive
from qan_tools.dataset import statistics, utc
from qan_tools.flow import trace
from qan_tools.graph import TransactionGraph, analysis_report
from qan_tools.temporal import covered_senders, windows


def _event(kind, rows, **fields):
    return {
        "type": kind,
        "transaction_hashes": [row["transaction_hash"] for row in rows],
        **statistics(rows),
        **fields,
    }


def _report(graph, kind, params, events, reasons, **extra):
    hashes = {key for event in events for key in event["transaction_hashes"]}
    return analysis_report(
        graph,
        "pattern:" + kind,
        params,
        rows=[row for row in graph.transactions if row["transaction_hash"] in hashes],
        search_complete=not reasons,
        truncation_reasons=reasons,
        events=events,
        **extra,
    )


def windowed(
    graph,
    kind,
    *,
    window_seconds,
    min_transactions,
    group_by="sender",
    addresses=None,
    max_results=1000,
    max_windows=100000,
    max_window_transactions=50000,
):
    if kind not in {"high_frequency", "repeated_amount"} or group_by not in {
        "sender",
        "pair",
        "global",
    }:
        raise QanError("Invalid windowed pattern or amount grouping")
    window = positive(window_seconds, "window_seconds")
    minimum = positive(min_transactions, "min_transactions")
    limit = positive(max_results, "max_results")
    budget = positive(max_windows, "max_windows")
    window_limit = positive(max_window_transactions, "max_window_transactions")
    selected = None if addresses is None else {address(value) for value in addresses}
    groups = defaultdict(list)
    for row in graph.transactions:
        if selected is not None and row["source"] not in selected:
            continue
        if kind == "high_frequency":
            key = (row["source"],)
        else:
            key = (
                (row["value_atomic"],)
                if group_by == "global"
                else (row["source"], row["value_atomic"])
                if group_by == "sender"
                else (row["source"], row["target"] or "", row["value_atomic"])
            )
        groups[key].append(row)
    events, reasons, checked = [], set(), 0
    for key, rows in sorted(groups.items()):
        previous_right = -1
        for left, right, start, end in windows(rows, window):
            checked += 1
            if checked > budget:
                reasons.add("max_windows")
                break
            if right == previous_right:
                continue
            previous_right = right
            if right - left > window_limit:
                reasons.add("max_window_transactions")
                continue
            if right - left < minimum:
                continue
            if len(events) >= limit:
                reasons.add("max_results")
                break
            items = rows[left:right]
            fields = {
                "group": list(key),
                "window_start_utc": start.isoformat().replace("+00:00", "Z"),
                "window_end_utc": end.isoformat().replace("+00:00", "Z"),
                "transactions_per_window": len(items),
                "window_seconds": window,
            }
            if kind == "repeated_amount":
                fields.update(
                    repeated_value_atomic=key[-1],
                    repeated_value_native=native_value(int(key[-1])),
                )
            events.append(_event(kind, items, **fields))
        if reasons & {"max_windows", "max_results"}:
            break
    return _report(
        graph,
        kind,
        dict(
            window_seconds=window,
            min_transactions=minimum,
            group_by=group_by,
            addresses=None if selected is None else sorted(selected),
            max_results=limit,
            max_windows=budget,
            max_window_transactions=window_limit,
        ),
        events,
        reasons,
    )


def circular(
    graph,
    *,
    max_depth=3,
    window_seconds=None,
    addresses=None,
    max_results=1000,
    max_nodes=1000,
    max_edges=5000,
    max_paths=1000,
    max_states=20000,
):
    limit = positive(max_results, "max_results")
    remaining = positive(max_states, "max_states")
    window = (
        None if window_seconds is None else positive(window_seconds, "window_seconds")
    )
    max_nodes = positive(max_nodes, "max_nodes")
    max_edges = positive(max_edges, "max_edges", minimum=0)
    active, selected_hashes = set(), set()
    eligible = tuple(
        row
        for row in graph.transactions
        if row["target"] is not None and row["source"] != row["target"]
    )
    view = TransactionGraph(graph.metadata, graph.nodes, eligible)
    seeds = sorted(
        {row["source"] for row in eligible}
        if addresses is None
        else {address(value) for value in addresses}
    )
    known = {node["address"] for node in graph.nodes}
    events, reasons, seen = [], set(), set()
    for seed in seeds:
        if seed not in known:
            continue
        if remaining <= 0:
            reasons.add("max_states")
            break
        explored = trace(
            view,
            start_address=seed,
            status="any",
            min_value_atomic=0,
            max_depth=max_depth,
            max_nodes=max_nodes,
            max_edges=max_edges,
            max_paths=max_paths,
            max_states=remaining,
        )
        remaining -= explored["metadata"]["states_examined"]
        reasons.update(explored["metadata"]["truncation_reasons"])
        by_hash = {row["transaction_hash"]: row for row in explored["transactions"]}
        for path in explored["paths"]:
            route, hashes = path["addresses"], path["transaction_hashes"]
            if (
                len(hashes) < 2
                or route[-1] != seed
                or len(set(route[:-1])) != len(route) - 1
            ):
                continue
            if window is not None:
                elapsed = utc(path["last_timestamp_utc"]) - utc(
                    path["first_timestamp_utc"]
                )
                if elapsed.days * 86400 + elapsed.seconds >= window:
                    continue
            canonical = min(
                tuple(hashes[index:] + hashes[:index]) for index in range(len(hashes))
            )
            if canonical in seen:
                continue
            if len(events) >= limit:
                reasons.add("max_results")
                break
            if (
                len(active | set(route)) > max_nodes
                or len(selected_hashes | set(hashes)) > max_edges
            ):
                reasons.add(
                    "max_nodes" if len(active | set(route)) > max_nodes else "max_edges"
                )
                continue
            seen.add(canonical)
            active.update(route)
            selected_hashes.update(hashes)
            events.append(
                _event(
                    "circular",
                    [by_hash[key] for key in hashes],
                    addresses=route,
                    graph_depth=len(hashes),
                    first_timestamp_utc=path["first_timestamp_utc"],
                    last_timestamp_utc=path["last_timestamp_utc"],
                )
            )
        if "max_results" in reasons:
            break
    return _report(
        graph,
        "circular",
        dict(
            max_depth=max_depth,
            window_seconds=window,
            addresses=seeds,
            max_results=limit,
            max_nodes=max_nodes,
            max_edges=max_edges,
            max_paths=max_paths,
            max_states=max_states,
        ),
        events,
        reasons,
    )


def reactivation(graph, *, inactive_seconds, addresses=None, max_results=1000):
    minimum = positive(inactive_seconds, "inactive_seconds")
    limit = positive(max_results, "max_results")
    eligible, ineligible = covered_senders(graph, addresses)
    previous = {}
    events, reasons = [], set()
    for row in graph.transactions:
        sender = row["source"]
        if sender not in eligible:
            continue
        prior = previous.get(sender)
        previous[sender] = row
        if prior is None:
            continue
        gap = utc(row["timestamp_utc"]) - utc(prior["timestamp_utc"])
        if gap.days * 86400 + gap.seconds < minimum:
            continue
        if len(events) >= limit:
            reasons.add("max_results")
            break
        events.append(
            _event(
                "reactivation",
                [prior, row],
                address=sender,
                previous_transaction_hash=prior["transaction_hash"],
                current_transaction_hash=row["transaction_hash"],
                previous_utc=prior["timestamp_utc"],
                current_utc=row["timestamp_utc"],
                inactivity_seconds=gap.days * 86400 + gap.seconds,
                current_status=row["status"],
                current_value_atomic=row["value_atomic"],
            )
        )
    return _report(
        graph,
        "reactivation",
        dict(
            inactive_seconds=minimum,
            eligible_senders=sorted(eligible),
            max_results=limit,
        ),
        events,
        reasons,
        ineligible_senders=ineligible,
    )


def activity_change(
    graph,
    *,
    window_seconds,
    baseline_windows,
    change_factor,
    min_transactions,
    change_direction="both",
    addresses=None,
    max_results=1000,
    max_windows=100000,
):
    window = positive(window_seconds, "window_seconds")
    baseline = positive(baseline_windows, "baseline_windows")
    minimum = positive(min_transactions, "min_transactions")
    limit = positive(max_results, "max_results")
    budget = positive(max_windows, "max_windows")
    if baseline > budget:
        raise QanError("Baseline windows exceed the computational window budget")
    try:
        factor = Fraction(str(change_factor))
        if factor <= 1:
            raise ValueError()
    except (ValueError, ZeroDivisionError) as exc:
        raise QanError(
            "change_factor must be a finite number greater than one"
        ) from exc
    if change_direction not in {"increase", "decrease", "both"}:
        raise QanError("Invalid activity change direction")
    eligible, ineligible = covered_senders(graph, addresses)
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    groups = defaultdict(lambda: defaultdict(list))
    for row in graph.transactions:
        if row["source"] in eligible:
            delta = utc(row["timestamp_utc"]) - epoch
            seconds = delta.days * 86400 + delta.seconds
            groups[row["source"]][seconds // window * window].append(row)
    events, reasons, checked = [], set(), 0
    interval = None
    if graph.transactions:
        low = utc(graph.transactions[0]["timestamp_utc"])
        high = utc(graph.transactions[-1]["timestamp_utc"])
        delta = low - epoch
        seconds = delta.days * 86400 + delta.seconds + (1 if delta.microseconds else 0)
        first = (seconds + window - 1) // window * window
        delta = high - epoch
        last = (delta.days * 86400 + delta.seconds) // window * window
        if last > first:
            interval = {
                "from_utc": (epoch + timedelta(seconds=first))
                .isoformat()
                .replace("+00:00", "Z"),
                "to_utc": (epoch + timedelta(seconds=last))
                .isoformat()
                .replace("+00:00", "Z"),
            }
        for sender, bins in sorted(groups.items()):
            if (last - first) // window <= baseline:
                continue
            history = deque(
                len(bins.get(first + index * window, ())) for index in range(baseline)
            )
            total = sum(history)
            for start in range(first + baseline * window, last, window):
                checked += 1
                if checked > budget:
                    reasons.add("max_windows")
                    break
                current = len(bins.get(start, ()))
                change = None
                if (
                    change_direction in {"increase", "both"}
                    and current >= minimum
                    and (
                        total == 0
                        or current * baseline * factor.denominator
                        >= total * factor.numerator
                    )
                ):
                    change = "increase_from_zero" if total == 0 else "increase"
                elif (
                    change_direction in {"decrease", "both"}
                    and total >= minimum * baseline
                    and current * baseline * factor.numerator
                    <= total * factor.denominator
                ):
                    change = "decrease"
                if change:
                    if len(events) >= limit:
                        reasons.add("max_results")
                        break
                    evidence = [
                        row
                        for offset in range(-baseline, 1)
                        for row in bins.get(start + offset * window, ())
                    ]
                    events.append(
                        _event(
                            "activity_change",
                            evidence,
                            address=sender,
                            change=change,
                            window_start_utc=(epoch + timedelta(seconds=start))
                            .isoformat()
                            .replace("+00:00", "Z"),
                            window_end_utc=(epoch + timedelta(seconds=start + window))
                            .isoformat()
                            .replace("+00:00", "Z"),
                            baseline_transaction_count=total,
                            current_transaction_count=current,
                            baseline_mean_numerator=total,
                            baseline_mean_denominator=baseline,
                            ratio_numerator=current * baseline if total else None,
                            ratio_denominator=total or None,
                        )
                    )
                total += current - history.popleft()
                history.append(current)
            if reasons:
                break
    return _report(
        graph,
        "activity_change",
        dict(
            window_seconds=window,
            baseline_windows=baseline,
            change_factor=str(factor),
            min_transactions=minimum,
            change_direction=change_direction,
            max_windows=budget,
            max_results=limit,
            eligible_senders=sorted(eligible),
        ),
        events,
        reasons,
        observation_interval=interval,
        ineligible_senders=ineligible,
    )


def rapid(graph, *, direction, window_seconds, min_counterparties, **kwargs):
    from qan_tools.core.parsing import integer

    kwargs["min_value_atomic"] = max(
        1, integer(kwargs.get("min_value_atomic", 1), "min_value_atomic")
    )
    result = dispersion.analyze(
        graph,
        direction=direction,
        window_seconds=window_seconds,
        min_counterparties=min_counterparties,
        **kwargs,
    )
    result["metadata"]["analysis"] = (
        "pattern:rapid_dispersion"
        if direction == "outgoing"
        else "pattern:rapid_consolidation"
    )
    return result
