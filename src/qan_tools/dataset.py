"""Shared transaction records, coverage and ordering for collected datasets."""

from dataclasses import dataclass
from datetime import UTC, datetime

from qan_tools.core.errors import QanError
from qan_tools.core.parsing import native_value

FIELDS = (
    "transaction_hash",
    "block_number",
    "block_hash",
    "timestamp_utc",
    "transaction_index",
    "sender",
    "recipient",
    "value_atomic",
    "value_native",
    "status",
    "gas_used",
    "effective_gas_price_atomic",
    "fee_atomic",
    "fee_native",
    "input_data",
    "contract_address",
)


@dataclass
class ExportResult:
    """Rows and coverage for the requested range, including partial results."""

    transactions: list[dict]
    metadata: dict
    receipt_logs: dict | None = None


def now_utc():
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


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
