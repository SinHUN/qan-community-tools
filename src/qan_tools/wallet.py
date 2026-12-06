"""Per-address summaries of collected top-level transaction activity."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta

from qan_tools.core.errors import QanError
from qan_tools.core.network import TESTNET
from qan_tools.core.parsing import address, integer, native_value
from qan_tools.registry import resolve
from qan_tools.transactions import ExportResult, now_utc

STATUSES = ("success", "failed", "unknown")
DIRECTIONS = ("incoming", "outgoing", "self")


def _totals():
    return {
        "transaction_count": 0,
        "counts": {direction: dict.fromkeys(STATUSES, 0) for direction in DIRECTIONS},
        "successful_incoming_value_atomic": 0,
        "successful_outgoing_value_atomic": 0,
        "known_outgoing_fee_atomic": 0,
        "unknown_outgoing_fee_count": 0,
    }


def _add(totals, row, direction, is_sender):
    status = row["status"] or "unknown"
    if status not in STATUSES:
        raise QanError("Unknown transaction status in wallet input")
    totals["transaction_count"] += 1
    totals["counts"][direction][status] += 1
    if status == "success" and direction != "self":
        totals[f"successful_{direction}_value_atomic"] += integer(
            row["value_atomic"], "value_atomic"
        )
    if is_sender:
        fee = row["fee_atomic"]
        if fee is None:
            totals["unknown_outgoing_fee_count"] += 1
        else:
            totals["known_outgoing_fee_atomic"] += integer(fee, "fee_atomic")


def _format_totals(totals):
    result = dict(totals)
    for field in (
        "successful_incoming_value",
        "successful_outgoing_value",
        "known_outgoing_fee",
    ):
        value = result[field + "_atomic"]
        result[field + "_atomic"] = str(value)
        result[field + "_native"] = native_value(value)
    return result


def analyze(
    result: ExportResult,
    addresses,
    *,
    include_transactions=False,
    bucket_seconds=None,
    registry=None,
):
    """Return a JSON-serializable wallet report without further API requests.

    Values exclude failed/unknown attempts and self-transfers. Sender fees include
    self-transfers and failed transactions; unavailable fees are counted separately.
    A report preserves the source scan's completeness rather than implying full
    account history or a balance reconciliation.
    """
    selected = sorted({address(value) for value in addresses})
    if not selected:
        raise QanError("Wallet analysis requires at least one address")
    if bucket_seconds is not None:
        bucket_seconds = integer(bucket_seconds, "bucket_seconds")
        if bucket_seconds == 0:
            raise QanError("bucket_seconds must be positive")
    source = result.metadata
    if source.get("chain_id") != TESTNET.chain_id:
        raise QanError("Wallet input must come from QAN TestNet")
    filters = source.get("filters", {})
    if (
        filters.get("direction", "any") != "any"
        or filters.get("status", "any") != "any"
    ):
        raise QanError(
            "Wallet analysis requires transactions without direction/status filters"
        )
    source_addresses = {address(value) for value in filters.get("addresses", [])}
    if source_addresses and not set(selected).issubset(source_addresses):
        raise QanError("Source scan does not cover every requested wallet address")

    rows_by_address = {value: [] for value in selected}
    matching, seen = [], {}
    for row in result.transactions:
        tx_hash = row["transaction_hash"]
        if tx_hash in seen:
            if seen[tx_hash] != row:
                raise QanError("Conflicting duplicate transaction in wallet input")
            continue
        seen[tx_hash] = row
        participants = {row["sender"], row["recipient"]} & rows_by_address.keys()
        if participants:
            matching.append(row)
            for value in participants:
                rows_by_address[value].append(row)

    wallets = []
    for value, rows in rows_by_address.items():
        rows.sort(
            key=lambda row: (
                row["timestamp_utc"],
                row["block_number"],
                row["transaction_index"]
                if row["transaction_index"] is not None
                else -1,
                row["transaction_hash"],
            )
        )
        totals, daily, counterparties, gaps = _totals(), defaultdict(_totals), set(), []
        buckets = defaultdict(_totals)
        epoch = datetime(1970, 1, 1, tzinfo=UTC)
        previous = None
        for row in rows:
            is_sender = row["sender"] == value
            is_recipient = row["recipient"] == value
            if is_sender and is_recipient:
                direction = "self"
            elif is_sender:
                direction = "outgoing"
            else:
                direction = "incoming"
            _add(totals, row, direction, is_sender)
            _add(daily[row["timestamp_utc"][:10]], row, direction, is_sender)
            other = row["recipient"] if is_sender else row["sender"]
            if other is not None and other != value:
                counterparties.add(other)
            current_time = datetime.fromisoformat(
                row["timestamp_utc"].replace("Z", "+00:00")
            )
            if bucket_seconds is not None:
                delta = current_time - epoch
                seconds = delta.days * 86400 + delta.seconds
                _add(buckets[seconds // bucket_seconds], row, direction, is_sender)
            if previous is not None:
                prior_row, prior_time = previous
                elapsed = current_time - prior_time
                gaps.append(
                    {
                        "previous_transaction_hash": prior_row["transaction_hash"],
                        "current_transaction_hash": row["transaction_hash"],
                        "from_utc": prior_row["timestamp_utc"],
                        "to_utc": row["timestamp_utc"],
                        "seconds": elapsed.days * 86400 + elapsed.seconds,
                    }
                )
            previous = row, current_time
        wallets.append(
            {
                "address": value,
                **_format_totals(totals),
                "unique_counterparty_count": len(counterparties),
                "counterparties": sorted(counterparties),
                "first_activity_utc": rows[0]["timestamp_utc"] if rows else None,
                "last_activity_utc": rows[-1]["timestamp_utc"] if rows else None,
                "daily_activity": [
                    dict(date_utc=day, **_format_totals(daily[day]))
                    for day in sorted(daily)
                ],
                "observed_gaps": gaps,
                "max_observed_gap_seconds": max(
                    (gap["seconds"] for gap in gaps), default=None
                ),
            }
        )
        if bucket_seconds is not None:
            wallets[-1]["activity_buckets"] = [
                dict(
                    from_utc=(epoch + timedelta(seconds=index * bucket_seconds))
                    .isoformat()
                    .replace("+00:00", "Z"),
                    **_format_totals(buckets[index]),
                )
                for index in sorted(buckets)
            ]
    report = {
        "metadata": {
            "schema_version": 1,
            "report_type": "wallet_activity",
            "generated_at_utc": now_utc(),
            "addresses": selected,
            "transaction_count": len(matching),
            "complete": source["complete"],
            "source_scan": dict(source),
        },
        "wallets": wallets,
    }
    annotations = resolve(
        TESTNET.chain_id,
        set(selected)
        | {
            row.get(key)
            for row in matching
            for key in ("sender", "recipient", "contract_address")
        },
        registry=registry,
        recorded=source.get("address_labels"),
    )
    if annotations:
        report["metadata"]["address_labels"] = annotations
    if include_transactions:
        report["transactions"] = matching
    return report
