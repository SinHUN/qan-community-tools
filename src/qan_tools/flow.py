"""Bounded chronological transaction reachability in account-based datasets."""

from collections import defaultdict, deque
from copy import deepcopy

from qan_tools.core.errors import QanError
from qan_tools.core.parsing import address, hash_value
from qan_tools.graph import (
    TransactionGraph,
    follows,
    order,
    positive,
    select,
    statistics,
)


def trace(
    graph: TransactionGraph,
    *,
    start_address=None,
    start_transaction=None,
    direction="outgoing",
    max_depth=3,
    min_value_atomic=1,
    status="success",
    max_nodes=1000,
    max_edges=5000,
    max_paths=1000,
    max_states=20_000,
    from_block=None,
    to_block=None,
    from_time=None,
    to_time=None,
    exclude=(),
    chronological=True,
    simple_paths=False,
    target_address=None,
    stop_at_target=False,
):
    """Explore time-ordered walks without assigning ownership of commingled funds.

    Incoming walks go backward in time; outgoing walks go forward. Both runs the
    two directions independently, without changing direction inside a path.
    Address revisits are allowed, transaction reuse inside a path is not.
    """
    if (start_address is None) == (start_transaction is None):
        raise QanError("Choose exactly one starting address or transaction")
    if direction not in {"incoming", "outgoing", "both"}:
        raise QanError("Direction must be incoming, outgoing or both")
    depth = positive(max_depth, "max_depth", minimum=0)
    node_limit = positive(max_nodes, "max_nodes")
    edge_limit = positive(max_edges, "max_edges", minimum=0)
    path_limit = positive(max_paths, "max_paths")
    state_limit = positive(max_states, "max_states")
    excluded = {address(value) for value in exclude}
    target_address = None if target_address is None else address(target_address)
    view = select(
        graph,
        from_block=from_block,
        to_block=to_block,
        from_time=from_time,
        to_time=to_time,
        min_value_atomic=min_value_atomic,
        status=status,
        exclude=excluded,
    )
    by_hash = {row["transaction_hash"]: row for row in view.transactions}
    original_nodes = {node["address"]: node for node in graph.nodes}
    incoming, outgoing = defaultdict(list), defaultdict(list)
    for row in view.transactions:
        if row["target"] is not None:
            outgoing[row["source"]].append(row)
            incoming[row["target"]].append(row)
    for rows in incoming.values():
        rows.reverse()
    directions = ("outgoing", "incoming") if direction == "both" else (direction,)
    queue, paths, discovered, addresses, reasons, frontier = (
        deque(),
        [],
        {},
        set(),
        set(),
        set(),
    )

    def path_record(mode, route, hashes):
        rows = [by_hash[key] for key in hashes]
        return {
            "direction": mode,
            "addresses": list(route),
            "transaction_hashes": list(hashes),
            "depth": len(hashes),
            "first_timestamp_utc": min(rows, key=order)["timestamp_utc"],
            "last_timestamp_utc": max(rows, key=order)["timestamp_utc"],
        }

    if start_address is not None:
        root = address(start_address)
        if root in excluded:
            raise QanError("Starting address is excluded")
        if root not in original_nodes:
            raise QanError("Starting address is not observed in the source dataset")
        addresses.add(root)
        for mode in directions:
            queue.append((mode, root, None, (root,), ()))
    else:
        key = hash_value(start_transaction)
        seed = by_hash.get(key)
        if seed is None or seed["target"] is None:
            raise QanError(
                "Starting transaction is absent, unresolved or excluded by the analysis filters"
            )
        if (
            depth < 1
            or edge_limit < 1
            or node_limit < len({seed["source"], seed["target"]})
            or path_limit < len(directions)
        ):
            raise QanError("Traversal limits cannot contain the starting transaction")
        addresses.update((seed["source"], seed["target"]))
        discovered[key] = seed
        for mode in directions:
            route = (
                (seed["source"], seed["target"])
                if mode == "outgoing"
                else (seed["target"], seed["source"])
            )
            paths.append(path_record(mode, route, (key,)))
            queue.append((mode, route[-1], seed, route, (key,)))
    examined = 0
    while queue:
        if examined >= state_limit:
            reasons.add("max_states")
            break
        mode, current, previous, route, hashes = queue.popleft()
        examined += 1
        for row in (outgoing if mode == "outgoing" else incoming).get(current, ()):
            key = row["transaction_hash"]
            if key in hashes:
                continue
            if (
                chronological
                and previous is not None
                and not (
                    follows(previous, row)
                    if mode == "outgoing"
                    else follows(row, previous)
                )
            ):
                continue
            if len(hashes) >= depth:
                frontier.add(current)
                continue
            other = row["target"] if mode == "outgoing" else row["source"]
            if simple_paths and other in route:
                continue
            if other not in addresses and len(addresses) >= node_limit:
                reasons.add("max_nodes")
                continue
            if key not in discovered and len(discovered) >= edge_limit:
                reasons.add("max_edges")
                continue
            if len(paths) >= path_limit:
                reasons.add("max_paths")
                queue.clear()
                break
            next_route, next_hashes = (*route, other), (*hashes, key)
            addresses.add(other)
            discovered[key] = row
            paths.append(path_record(mode, next_route, next_hashes))
            if stop_at_target and other == target_address:
                queue.clear()
                break
            queue.append((mode, other, row, next_route, next_hashes))
    rows = tuple(
        row for row in view.transactions if row["transaction_hash"] in discovered
    )
    nodes = tuple(deepcopy(original_nodes[value]) for value in sorted(addresses))
    metadata = deepcopy(view.metadata)
    metadata.update(
        analysis="trace",
        node_count=len(nodes),
        transaction_count=len(rows),
        edge_count=len(rows),
        unresolved_transaction_hashes=[],
        source_truncated=bool(
            view.metadata.get("source_truncated") or view.metadata.get("truncated")
        ),
        search_complete=not reasons,
        truncated=bool(reasons),
        truncation_reasons=sorted(reasons),
        depth_limited=bool(frontier),
        frontier_addresses=sorted(frontier),
        states_examined=examined,
        parameters={
            "start_address": None if start_address is None else address(start_address),
            "start_transaction": None
            if start_transaction is None
            else hash_value(start_transaction),
            "direction": direction,
            "max_depth": depth,
            "min_value_atomic": str(min_value_atomic),
            "status": status,
            "max_nodes": node_limit,
            "max_edges": edge_limit,
            "max_paths": path_limit,
            "max_states": state_limit,
            "chronological": chronological,
            "simple_paths": simple_paths,
            "target_address": target_address,
            "stop_at_target": stop_at_target,
        },
    )
    return {
        "metadata": metadata,
        "nodes": list(nodes),
        "addresses": sorted(addresses),
        "transactions": list(rows),
        "paths": paths,
        "statistics": dict(
            statistics(rows),
            path_count=len(paths),
            maximum_depth_reached=max((path["depth"] for path in paths), default=0),
        ),
    }
