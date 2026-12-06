"""Bounded top-level transaction collection, filtering and structured export."""

import csv
import json
from dataclasses import dataclass
from datetime import UTC, datetime

from qan_tools import __version__
from qan_tools.core.errors import QanError, RetryLaterError
from qan_tools.core.network import TESTNET
from qan_tools.core.parsing import (
    address,
    block_identity,
    integer,
    parse_block,
    utc_timestamp,
)
from qan_tools.registry import resolve

MAX_BLOCKS = 10_000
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


def now_utc():
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


@dataclass
class ExportResult:
    """Rows and coverage for the requested range, including partial results."""

    transactions: list[dict]
    metadata: dict
    receipt_logs: dict | None = None


def _anchored_cache(cache, first, last, end_block):
    """Find cached ancestors linked without gaps to the live pinned end block."""
    end_hash, expected_parent = block_identity(end_block, last)
    anchored = {}
    cached = cache.get_block(last)
    if cached and cached[0] == end_hash:
        if block_identity(cached[1], last) == (end_hash, expected_parent):
            anchored[last] = cached
    for number in range(last - 1, first - 1, -1):
        cached = cache.get_block(number)
        if cached is None or cached[0] != expected_parent:
            break
        current_hash, parent = block_identity(cached[1], number)
        if current_hash != expected_parent:
            break
        anchored[number] = cached
        expected_parent = parent
    return anchored


def collect(
    client,
    cache,
    *,
    from_block=None,
    to_block=None,
    last_blocks=None,
    addresses=(),
    direction="any",
    status="any",
    resume=False,
    progress=None,
    include_receipt_logs=False,
    registry=None,
):
    """Collect at most 10,000 blocks, inclusive; never print or exit.

    End height/hash and filters are persisted before processing. Resume restores
    that exact request. Cached ancestors linked to the live end block are reused;
    other cached hashes are revalidated individually. Changed hashes invalidate
    their cached descendants. Ctrl+C returns marked partial
    data and leaves per-block checkpoints available for a later resume.
    """
    if integer(client.chain_id(), "ChainId") != TESTNET.chain_id:
        raise QanError("RPC chain ID does not match QAN TestNet (1121)")
    if cache.get_meta("source") != {
        "rpc_url": client.base_url,
        "chain_id": TESTNET.chain_id,
    }:
        raise QanError("Cache source does not match the client")
    started = now_utc()
    if resume:
        if (
            from_block is not None
            or to_block is not None
            or last_blocks is not None
            or addresses
            or direction != "any"
            or status != "any"
        ):
            raise QanError(
                "Resume restores the saved range and filters; omit new range/filter arguments"
            )
        job = cache.get_meta("job")
        if job is None:
            raise QanError("No saved scan to resume in this cache")
        from_block, to_block = job["from_block"], job["to_block"]
        addresses, direction, status = job["addresses"], job["direction"], job["status"]
    else:
        if last_blocks is not None:
            if from_block is not None or to_block is not None:
                raise QanError(
                    "Use either last_blocks or an explicit inclusive block range"
                )
            last_blocks = integer(last_blocks, "last_blocks")
            if not 1 <= last_blocks <= MAX_BLOCKS:
                raise QanError(f"last_blocks must be between 1 and {MAX_BLOCKS}")
            to_block = integer(client.latest_number(), "BlockNumber")
            from_block = max(0, to_block - last_blocks + 1)
        if from_block is None or to_block is None:
            raise QanError("Specify both range endpoints or last_blocks")
        from_block = integer(from_block, "from_block")
        to_block = integer(to_block, "to_block")
        if (
            from_block > to_block
            or to_block > 2**63 - 1
            or to_block - from_block + 1 > MAX_BLOCKS
        ):
            raise QanError(
                f"Use an ascending inclusive range of at most {MAX_BLOCKS} blocks"
            )
        addresses = sorted({address(value) for value in addresses})
        if direction not in {"any", "incoming", "outgoing"} or status not in {
            "any",
            "success",
            "failed",
        }:
            raise QanError("Invalid direction or status filter")
        if direction != "any" and not addresses:
            raise QanError("Direction filtering requires at least one address")
        job = {
            "from_block": from_block,
            "to_block": to_block,
            "addresses": addresses,
            "direction": direction,
            "status": status,
        }
    end_block = client.block(to_block)
    end_hash, _ = block_identity(end_block, to_block)
    if resume and end_hash != job["end_block_hash"]:
        cache.invalidate_from(from_block)
        raise QanError(
            "Pinned end block changed; start a new explicit scan instead of resuming"
        )
    job["end_block_hash"] = end_hash
    cache.set_meta("job", job)
    anchored = _anchored_cache(cache, from_block, to_block, end_block)
    rows, scanned, missing_blocks, missing_receipts, errors = [], [], [], [], []
    logs_by_hash = {} if include_receipt_logs else None
    log_errors = []
    first_scanned_utc = last_scanned_utc = None
    interrupted, chain_changed = False, False
    rate_limited = False
    previous_number = previous_hash = None
    selected = set(addresses)
    seen_hashes = set()
    for number in range(from_block, to_block + 1):
        prior_row_count, prior_missing_count = len(rows), len(missing_receipts)
        try:
            cached = anchored.get(number) or cache.get_block(number)
            current = (
                end_block
                if number == to_block
                else cached[1]
                if number in anchored
                else client.block(number, full=cached is None)
            )
            current_hash, parent = block_identity(current, number)
            if cached and cached[0] != current_hash:
                cache.invalidate_from(number)
                cached = None
                current = client.block(number)
                current_hash, parent = block_identity(current, number)
            if previous_number == number - 1 and parent != previous_hash:
                cache.invalidate_from(number - 1)
                chain_changed = True
                missing_blocks.extend(range(number, to_block + 1))
                errors.append(
                    {
                        "block_number": number,
                        "error": "Parent hash does not match previous block; scan stopped",
                    }
                )
                break
            block = cached[1] if cached else current
            receipts = cached[2] if cached else None
            if receipts is None:
                if not block.get("Transactions"):
                    receipts = []
                else:
                    try:
                        receipts = client.receipts(number)
                    except RetryLaterError:
                        raise
                    except QanError as exc:
                        errors.append({"block_number": number, "error": str(exc)})
            block_logs = {} if include_receipt_logs else None
            block_log_errors = []
            parsed, missing = parse_block(
                block, receipts, logs_by_hash=block_logs, log_errors=block_log_errors
            )
            hashes = {row["transaction_hash"] for row in parsed}
            if seen_hashes & hashes:
                raise QanError("Transaction hash appears in more than one block")
            # Do not freeze partial receipt sets: fetch again on the next run.
            cache.put_block(number, current_hash, block, None if missing else receipts)
            seen_hashes.update(hashes)
            matched = [
                row for row in parsed if _matches(row, selected, direction, status)
            ]
            rows.extend(matched)
            if logs_by_hash is not None:
                logs_by_hash.update(
                    (row["transaction_hash"], block_logs[row["transaction_hash"]])
                    for row in matched
                )
                log_errors.extend(block_log_errors)
            missing_receipts.extend(missing)
            scanned.append(number)
            if include_receipt_logs:
                last_scanned_utc = utc_timestamp(block["Timestamp"])
                if first_scanned_utc is None:
                    first_scanned_utc = last_scanned_utc
            previous_number, previous_hash = number, current_hash
            if progress:
                progress(number, to_block, len(rows))
        except KeyboardInterrupt:
            interrupted = True
            if number not in scanned:
                del rows[prior_row_count:]
                del missing_receipts[prior_missing_count:]
            next_number = number + 1 if number in scanned else number
            missing_blocks.extend(range(next_number, to_block + 1))
            break
        except RetryLaterError as exc:
            rate_limited = True
            missing_blocks.extend(range(number, to_block + 1))
            errors.append({"block_number": number, "error": str(exc)})
            break
        except QanError as exc:
            missing_blocks.append(number)
            errors.append({"block_number": number, "error": str(exc)})
            previous_number = previous_hash = None
    if not (interrupted or rate_limited):
        try:
            final_hash, _ = block_identity(client.block(to_block, full=False), to_block)
            if final_hash != end_hash:
                chain_changed = True
                cache.invalidate_from(from_block)
                errors.append(
                    {
                        "block_number": to_block,
                        "error": "Pinned end block changed during scan",
                    }
                )
        except KeyboardInterrupt:
            interrupted = True
        except RetryLaterError as exc:
            rate_limited = True
            errors.append({"block_number": to_block, "error": str(exc)})
        except QanError as exc:
            errors.append(
                {
                    "block_number": to_block,
                    "error": f"End block revalidation failed: {exc}",
                }
            )
    complete = not (
        missing_blocks or missing_receipts or errors or interrupted or chain_changed
    )
    metadata = {
        "schema_version": 1,
        "tool_version": __version__,
        "network": TESTNET.name,
        "chain_id": TESTNET.chain_id,
        "rpc_url": client.base_url,
        "native_decimals": TESTNET.native_decimals,
        "started_at_utc": started,
        "finished_at_utc": now_utc(),
        "requested_range": {
            "from_block": from_block,
            "to_block": to_block,
            "inclusive": True,
        },
        "end_block_hash": end_hash,
        "scanned_blocks": scanned,
        "missing_blocks": sorted(set(missing_blocks)),
        "missing_receipts": sorted(set(missing_receipts)),
        "result_count": len(rows),
        "complete": complete,
        "interrupted": interrupted,
        "chain_changed": chain_changed,
        "rate_limited": rate_limited,
        "errors": errors,
        "filters": {
            "addresses": list(addresses),
            "direction": direction,
            "status": status,
        },
        "scope": "top-level transactions only; no token transfers, logs or internal execution",
    }
    if logs_by_hash is not None:
        logs_by_hash = {
            row["transaction_hash"]: logs_by_hash.get(row["transaction_hash"])
            for row in rows
        }
        metadata["invalid_receipt_log_transactions"] = [
            key for key in log_errors if key in logs_by_hash
        ]
        metadata["collection_method"] = "contiguous_range"
        metadata["scanned_time_bounds"] = {
            "first_block_utc": first_scanned_utc,
            "last_block_utc": last_scanned_utc,
        }
    annotations = resolve(
        TESTNET.chain_id,
        set(addresses)
        | {
            row[key]
            for row in rows
            for key in ("sender", "recipient", "contract_address")
        },
        registry=registry,
    )
    if annotations:
        metadata["address_labels"] = annotations
    return ExportResult(rows, metadata, logs_by_hash)


def _matches(row, addresses, direction, status):
    if status != "any" and row["status"] != status:
        return False
    if not addresses:
        return True
    incoming, outgoing = row["recipient"] in addresses, row["sender"] in addresses
    return {"any": incoming or outgoing, "incoming": incoming, "outgoing": outgoing}[
        direction
    ]


def write_json(result, stream):
    """Write one JSON document, preserving nulls and exact monetary strings."""
    data = {"metadata": result.metadata, "transactions": result.transactions}
    if result.receipt_logs is not None:
        data["receipt_logs"] = result.receipt_logs
    json.dump(data, stream, indent=2, allow_nan=False)
    stream.write("\n")


def write_csv(result, stream):
    """Write fixed columns. Nulls use an empty cell; metadata is separate."""
    writer = csv.DictWriter(stream, fieldnames=FIELDS)
    writer.writeheader()
    writer.writerows(result.transactions)
