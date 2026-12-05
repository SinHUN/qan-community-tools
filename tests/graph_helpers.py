"""Explicitly synthetic, internally consistent graph histories."""

from datetime import UTC, datetime, timedelta

from qan_tools.core.parsing import native_value
from qan_tools.transactions import ExportResult

A, B, C, D, E, F = ("0x" + character * 40 for character in "abcdef")


def tx(
    number,
    sender=A,
    recipient=B,
    value=1,
    *,
    block=None,
    index=0,
    status="success",
    fee=1,
    created=None,
    data="0x",
    moment=None,
):
    height = number if block is None else block
    time = (
        datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=height * 60)
        if moment is None
        else moment
    )
    return {
        "transaction_hash": "0x" + f"{number:064x}",
        "block_number": height,
        "block_hash": "0x" + f"{height + 1000:064x}",
        "timestamp_utc": time.isoformat().replace("+00:00", "Z"),
        "transaction_index": index,
        "sender": sender,
        "recipient": recipient,
        "value_atomic": str(value),
        "value_native": native_value(value),
        "status": status,
        "gas_used": fee,
        "effective_gas_price_atomic": "1" if fee is not None else None,
        "fee_atomic": str(fee) if fee is not None else None,
        "fee_native": native_value(fee) if fee is not None else None,
        "contract_address": created,
        "input_data": data,
    }


def dataset(rows=(), *, complete=True, scanned=None, filters=None):
    rows = list(rows)
    low = min((row["block_number"] for row in rows), default=0)
    high = max((row["block_number"] for row in rows), default=0)
    return ExportResult(
        rows,
        {
            "chain_id": 1121,
            "network": "QAN TestNet",
            "data_origin": "synthetic_test",
            "native_decimals": 18,
            "complete": complete,
            "requested_range": {"from_block": low, "to_block": high, "inclusive": True},
            "scanned_blocks": list(range(low, high + 1))
            if scanned is None
            else scanned,
            "missing_blocks": [],
            "missing_receipts": [],
            "filters": filters
            or {"addresses": [], "direction": "any", "status": "any"},
        },
    )
