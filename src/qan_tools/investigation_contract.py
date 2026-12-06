"""Contract evidence from shared transactions, receipts and bounded state queries."""

from collections import Counter, defaultdict

from qan_tools.core.errors import QanError, RetryLaterError
from qan_tools.core.parsing import (
    address,
    block_identity,
    hex_bytes,
    integer,
    native_value,
)
from qan_tools.graph import follows, statistics, timestamp, utc
from qan_tools.investigation_abi import Decoder
from qan_tools.transactions import now_utc


def observe_state(client, value, metadata):
    """Observe historical balance/code at the pinned block and current XLINK separately."""
    snapshot = {
        "address": value,
        "balance": None,
        "bytecode": None,
        "xlink": None,
        "errors": {},
    }
    if any(
        metadata.get(key) for key in ("interrupted", "rate_limited", "chain_changed")
    ):
        return snapshot
    height = metadata["requested_range"]["to_block"]
    expected = metadata["end_block_hash"]
    state_verified = False
    try:
        for key, query in (("balance", client.balance), ("bytecode", client.bytecode)):
            try:
                observed = query(value, height)
                snapshot[key] = {
                    "block_number": height,
                    "block_hash": expected,
                    "observed_at_utc": now_utc(),
                    "value": str(observed) if key == "balance" else observed,
                }
            except RetryLaterError:
                raise
            except QanError as exc:
                snapshot["errors"][key] = str(exc)
        if any(snapshot[key] is not None for key in ("balance", "bytecode")):
            try:
                actual, _ = block_identity(client.block(height, full=False), height)
                if actual != expected:
                    raise QanError("Pinned block changed during state queries")
                state_verified = True
            except QanError:
                snapshot["balance"] = snapshot["bytecode"] = None
                raise
        try:
            expiry = client.xlink_expiry(value)
            snapshot["xlink"] = {"observed_at_utc": now_utc(), "expiry_utc": expiry}
        except RetryLaterError:
            raise
        except QanError as exc:
            snapshot["errors"]["xlink"] = str(exc)
    except QanError as exc:
        snapshot["errors"]["state"] = str(exc)
        if not state_verified:
            snapshot["balance"] = snapshot["bytecode"] = None
    return snapshot


def state_details(recorded, value):
    if recorded is None:
        recorded = {}
    if not isinstance(recorded, dict):
        raise QanError("Recorded state must identify the investigated address")
    if recorded and address(recorded.get("address")) != value:
        recorded = {}
    balance, code, xlink = (
        recorded.get(key) for key in ("balance", "bytecode", "xlink")
    )
    if not all(
        item is None or isinstance(item, dict) for item in (balance, code, xlink)
    ):
        raise QanError("Recorded state observations must be objects or null")
    if balance is not None:
        amount = integer(balance.get("value"), "Balance")
        balance = {
            **balance,
            "value": str(amount),
            "value_native": native_value(amount),
        }
    if code is not None:
        data = hex_bytes(code.get("value"), "Bytecode")
        code = {**code, "value": data, "size_bytes": (len(data) - 2) // 2}
    if xlink is not None:
        seen = timestamp(xlink.get("observed_at_utc"))
        raw = xlink.get("expiry_utc")
        expiry = None if raw is None else timestamp(raw)
        xlink = {
            "observed_at_utc": seen,
            "expiry_utc": expiry,
            "status": "no_validity_returned"
            if expiry is None
            else ("active" if utc(expiry) > utc(seen) else "expired"),
        }
    return {
        "balance": balance,
        "bytecode": code,
        "xlink": xlink,
        "state_query_errors": recorded.get("errors", {}),
    }


def contract_activity(value, direct_rows, all_rows, logs, state, abi):
    decoder = Decoder(abi) if abi is not None else None
    creations = [
        row
        for row in direct_rows
        if row["target"] == value and row["activity_type"] == "contract_creation"
    ]
    runtime = state["bytecode"]
    has_code = runtime is not None and runtime["size_bytes"] > 0
    confirmed = bool(creations or has_code)
    kind = (
        "contract"
        if confirmed
        else "no_runtime_code"
        if runtime is not None
        else "unknown"
    )
    calls, grouped, caller_calls, log_rows = (
        [],
        defaultdict(list),
        defaultdict(list),
        [],
    )
    for row in direct_rows:
        if row["recipient"] != value:
            continue
        data = row["input_data"] or "0x"
        if not (confirmed or data != "0x"):
            continue
        selector = data[:10].lower() if len(data) >= 10 else None
        decoded = decoder.call(selector, data) if decoder and selector else None
        call = {
            **row,
            "selector": selector,
            "decoded": decoded,
            "classification": "contract_call"
            if confirmed or decoded
            else "calldata_interaction",
        }
        calls.append(call)
        grouped[selector].append(call)
        caller_calls[row["sender"]].append(call)
    functions = [
        {
            "selector": selector,
            "first_utc": rows[0]["timestamp_utc"],
            "last_utc": rows[-1]["timestamp_utc"],
            "unique_callers": len({row["sender"] for row in rows}),
            "status_counts": dict(Counter(row["status"] or "unknown" for row in rows)),
            "transaction_hashes": [row["transaction_hash"] for row in rows],
            **statistics(rows),
        }
        for selector, rows in sorted(
            grouped.items(), key=lambda item: (-len(item[1]), item[0] or "")
        )
    ]
    sequences = defaultdict(list)
    for caller, rows in caller_calls.items():
        for first, second in zip(rows, rows[1:]):
            if first["selector"] and second["selector"] and follows(first, second):
                sequences[(first["selector"], second["selector"])].append(
                    {
                        "caller": caller,
                        "from_utc": first["timestamp_utc"],
                        "to_utc": second["timestamp_utc"],
                        "transaction_hashes": [
                            first["transaction_hash"],
                            second["transaction_hash"],
                        ],
                    }
                )
    for row in all_rows:
        for log in logs.get(row["transaction_hash"]) or ():
            if log["address"] == value:
                log_rows.append(
                    {
                        **log,
                        "transaction_hash": row["transaction_hash"],
                        "timestamp_utc": row["timestamp_utc"],
                        "decoded": decoder.event(log["topics"], log["data"])
                        if decoder
                        else None,
                    }
                )
    with_logs = sum(logs.get(row["transaction_hash"]) is not None for row in all_rows)
    return {
        "address_type": kind,
        "creations": creations,
        "abi_source": "analyst" if decoder else None,
        "calls": calls,
        "functions": functions,
        "call_statistics": statistics(calls),
        "unique_callers": len(caller_calls),
        "call_status_counts": dict(
            Counter(row["status"] or "unknown" for row in calls)
        ),
        "repeated_call_sequences": [
            {"selectors": list(pair), "count": len(items), "observations": items}
            for pair, items in sorted(
                sequences.items(), key=lambda item: (-len(item[1]), item[0])
            )
            if len(items) > 1
        ],
        "events": log_rows,
        "topic_counts": [
            {"topic": topic, "count": count}
            for topic, count in Counter(
                log["topics"][0] if log["topics"] else None for log in log_rows
            ).most_common()
        ],
        "receipt_log_coverage": {
            "transactions_with_logs_available": with_logs,
            "transactions_without_logs_available": len(all_rows) - with_logs,
        },
    }
