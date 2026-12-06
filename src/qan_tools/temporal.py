"""Shared, half-open observed-time windows and outgoing-coverage checks."""

from datetime import timedelta

from qan_tools.core.errors import QanError
from qan_tools.core.parsing import address, integer, positive
from qan_tools.dataset import utc


def windows(rows, seconds):
    seconds = positive(seconds, "window_seconds")
    times = [utc(row["timestamp_utc"]) for row in rows]
    right = 0
    for left, start in enumerate(times):
        if left and start == times[left - 1]:
            continue
        try:
            end = start + timedelta(seconds=seconds)
        except OverflowError as exc:
            raise QanError("Window exceeds the supported UTC range") from exc
        while right < len(times) and times[right] < end:
            right += 1
        yield left, right, start, end


def covered_senders(graph, requested=None):
    dataset = graph.metadata["dataset"]
    filters = dataset.get("filters", {})
    if (
        not dataset["complete"]
        or graph.metadata.get("analysis")
        or graph.metadata.get("truncated")
        or graph.metadata.get("source_truncated")
        or graph.metadata.get("source_rows_omitted")
        or dataset.get("row_selection")
        or dataset.get("collection_method") in ("targeted_blocks", "event_discovery")
        or not isinstance(filters, dict)
        or filters.get("status", "any") != "any"
        or filters.get("direction", "any") not in {"any", "outgoing"}
        or set(filters) - {"addresses", "direction", "status"}
    ):
        raise QanError(
            "This pattern requires complete, unfiltered outgoing transaction coverage"
        )
    for selection in graph.metadata.get("selections", []):
        if (
            not isinstance(selection, dict)
            or selection.get("status", "any") != "any"
            or integer(selection.get("min_value_atomic", 0), "minimum") != 0
            or selection.get("exclude")
            or set(selection)
            - {
                "from_block",
                "to_block",
                "from_time",
                "to_time",
                "min_value_atomic",
                "status",
                "exclude",
            }
        ):
            raise QanError(
                "Absence-based patterns cannot use status/value/exclusion or analytical subsets"
            )
    observed = {row["source"] for row in graph.transactions}
    scope = {address(value) for value in filters.get("addresses", [])}
    eligible = observed if not scope else observed & scope
    ineligible = sorted(observed - eligible)
    wanted = None if requested is None else {address(value) for value in requested}
    if wanted is not None:
        if scope and not wanted.issubset(scope):
            raise QanError("Selected sender lacks complete outgoing address coverage")
        eligible &= wanted
    return eligible, ineligible
