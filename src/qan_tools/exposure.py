"""Analyst reference relationships without attribution or risk scores."""

from collections import defaultdict

from qan_tools.core.errors import QanError
from qan_tools.core.parsing import address
from qan_tools.flow import trace
from qan_tools.graph import analysis_report, positive, statistics


def analyze(
    graph,
    references,
    *,
    subjects=None,
    direction="both",
    chronological=True,
    max_depth=3,
    min_value_atomic=0,
    status="any",
    max_nodes=1000,
    max_edges=5000,
    max_paths=1000,
    max_states=20_000,
    max_results=1000,
    reference_labels=None,
):
    references = sorted({address(value) for value in references})
    if not references:
        raise QanError("Provide at least one analyst reference address")
    wanted = None if subjects is None else {address(value) for value in subjects}
    node_limit = positive(max_nodes, "max_nodes")
    edge_limit = positive(max_edges, "max_edges", minimum=0)
    path_limit = positive(max_paths, "max_paths")
    remaining = positive(max_states, "max_states")
    result_limit = positive(max_results, "max_results")
    if len(references) > node_limit:
        raise QanError("Reference set exceeds the address budget")
    nodes = {node["address"]: node for node in graph.nodes}
    if reference_labels is not None and not isinstance(reference_labels, dict):
        raise QanError("Reference labels must be an address-keyed object")
    labels = {address(key): value for key, value in (reference_labels or {}).items()}
    for annotation in labels.values():
        if not isinstance(annotation, dict) or any(
            not isinstance(value, str) for value in annotation.values()
        ):
            raise QanError(
                "Reference labels must contain plain-text label/category objects"
            )
    groups = defaultdict(list)
    related, active, reasons = {}, set(), set()
    count = 0
    absent = [value for value in references if value not in nodes]
    for reference in references:
        if reference not in nodes:
            continue
        if remaining <= 0:
            reasons.add("max_states")
            break
        explored = trace(
            graph,
            start_address=reference,
            direction=direction,
            chronological=chronological,
            max_depth=max_depth,
            min_value_atomic=min_value_atomic,
            status=status,
            max_nodes=max_nodes,
            max_edges=max_edges,
            max_paths=max_paths,
            max_states=remaining,
        )
        remaining -= explored["metadata"]["states_examined"]
        reasons.update(explored["metadata"]["truncation_reasons"])
        by_hash = {row["transaction_hash"]: row for row in explored["transactions"]}
        for path in explored["paths"]:
            subject = path["addresses"][-1]
            if subject == reference or (wanted is not None and subject not in wanted):
                continue
            key = reference, subject, path["direction"]
            if key not in groups and len(groups) >= result_limit:
                reasons.add("max_results")
                continue
            if count >= path_limit:
                reasons.add("max_paths")
                break
            new_nodes = set(path["addresses"]) - active
            new_hashes = set(path["transaction_hashes"]) - related.keys()
            if (
                len(active) + len(new_nodes) > node_limit
                or len(related) + len(new_hashes) > edge_limit
            ):
                reasons.add(
                    "max_nodes"
                    if len(active) + len(new_nodes) > node_limit
                    else "max_edges"
                )
                continue
            groups[key].append(path)
            count += 1
            active.update(new_nodes)
            related.update((value, by_hash[value]) for value in new_hashes)
        if count >= path_limit:
            if reference != references[-1]:
                reasons.add("max_paths")
            break
    entries = []
    for (reference, subject, mode), paths in sorted(groups.items()):
        hashes = {key for path in paths for key in path["transaction_hashes"]}
        entries.append(
            {
                "reference": reference,
                "subject": subject,
                "direction": mode,
                "minimum_depth": min(path["depth"] for path in paths),
                "paths": paths,
                "transaction_hashes": sorted(hashes),
                **statistics(related[key] for key in sorted(hashes)),
            }
        )
    reference_data = []
    for value in references:
        annotation = dict(nodes.get(value, {}))
        annotation.update(labels.get(value, {}))
        reference_data.append(
            {
                "address": value,
                "label": annotation.get("label", ""),
                "category": annotation.get("category", ""),
                "selected_activity": value in nodes,
            }
        )
    params = dict(
        references=references,
        subjects=None if wanted is None else sorted(wanted),
        direction=direction,
        chronological=chronological,
        max_depth=max_depth,
        min_value_atomic=str(min_value_atomic),
        status=status,
        max_nodes=max_nodes,
        max_edges=max_edges,
        max_paths=max_paths,
        max_states=max_states,
        max_results=max_results,
    )
    return analysis_report(
        graph,
        "exposure",
        params,
        rows=related.values(),
        search_complete=not reasons,
        truncation_reasons=reasons,
        references=reference_data,
        references_without_selected_activity=absent,
        relationships=entries,
    )
