"""Validate API values without rounding or inventing unavailable fields."""

import re
from datetime import UTC, datetime

from qan_tools.core.errors import QanError
from qan_tools.core.network import TESTNET


def integer(value, field):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise QanError(f"{field} must be an unsigned integer or decimal/hex string")
    if isinstance(value, str) and not re.fullmatch(r"(?:[0-9]+|0x[0-9a-fA-F]+)", value):
        raise QanError(f"Invalid {field}")
    result = (
        int(value, 16 if isinstance(value, str) and value.startswith("0x") else 10)
        if isinstance(value, str)
        else value
    )
    if result < 0:
        raise QanError(f"{field} cannot be negative")
    return result


def optional_integer(value, field):
    return None if value is None else integer(value, field)


def positive(value, name, *, minimum=1):
    result = integer(value, name)
    if result < minimum:
        raise QanError(f"{name} must be at least {minimum}")
    return result


def hex_value(value, size, field, *, nullable=False):
    if value is None and nullable:
        return None
    if not isinstance(value, str) or not re.fullmatch(
        rf"0x[0-9a-fA-F]{{{size}}}", value
    ):
        raise QanError(f"Invalid {field}: expected 0x followed by {size} hex digits")
    return value.lower()


def address(value, *, nullable=False):
    return hex_value(value, 40, "address", nullable=nullable)


def hash_value(value):
    return hex_value(value, 64, "hash")


def hex_bytes(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})*", value):
        raise QanError(f"Invalid {field}: expected hex bytes")
    return value.lower()


def receipt_logs(logs, row, *, recorded=False):
    """Validate and normalize logs associated with one mined transaction."""
    if logs is None:
        return None
    if not isinstance(logs, list):
        raise QanError("Receipt logs must be an array")
    output = {}
    for log in logs:
        if not isinstance(log, dict):
            raise QanError("Receipt log must be an object")
        if not recorded:
            if (
                hash_value(log.get("TransactionHash")) != row["transaction_hash"]
                or hash_value(log.get("BlockHash")) != row["block_hash"]
                or integer(log.get("BlockNumber"), "log block") != row["block_number"]
                or log.get("Removed") is not False
            ):
                raise QanError("Receipt log does not belong to this mined transaction")
            index = optional_integer(
                log.get("TransactionIndex"), "log transaction index"
            )
            if index is not None and row["transaction_index"] not in (None, index):
                raise QanError("Receipt log index does not match the transaction index")
        fields = (
            ("address", "topics", "data", "log_index")
            if recorded
            else ("Address", "Topics", "Data", "LogIndex")
        )
        emitter, topics, data, index = (log.get(field) for field in fields)
        if not isinstance(topics, list) or len(topics) > 4:
            raise QanError("Receipt log topics must be an array of up to four hashes")
        index = integer(index, "log index")
        parsed = {
            "address": address(emitter),
            "topics": [hash_value(topic) for topic in topics],
            "data": hex_bytes(data, "log data"),
            "log_index": index,
        }
        if index in output and output[index] != parsed:
            raise QanError("Conflicting receipt logs share a log index")
        output[index] = parsed
    return [output[index] for index in sorted(output)]


def native_value(value):
    """Exact fixed-point text, independent of the decimal context precision."""
    whole, fraction = divmod(value, 10**TESTNET.native_decimals)
    return f"{whole}.{fraction:018d}"


def utc_timestamp(value):
    try:
        return (
            datetime.fromtimestamp(integer(value, "Timestamp"), UTC)
            .isoformat()
            .replace("+00:00", "Z")
        )
    except (ValueError, OverflowError, OSError) as exc:
        raise QanError("Timestamp is outside the supported UTC range") from exc


def block_identity(block, number):
    if integer(block.get("Number"), "block Number") != number:
        raise QanError("API returned the wrong block number")
    return hash_value(block.get("Hash")), hash_value(block.get("ParentHash"))


def parse_block(block, receipts, *, logs_by_hash=None, log_errors=None):
    """Return (rows, missing receipt hashes); reject inconsistent source data."""
    number = integer(block.get("Number"), "Number")
    block_hash, _ = block_identity(block, number)
    timestamp = utc_timestamp(block.get("Timestamp"))
    transactions = block.get("Transactions")
    if not isinstance(transactions, list):
        raise QanError("Full block Transactions must be an array")
    receipt_map = {}
    for receipt in receipts or []:
        if not isinstance(receipt, dict):
            raise QanError("Receipt must be an object")
        key = hash_value(receipt.get("TransactionHash"))
        if key in receipt_map and receipt_map[key] != receipt:
            raise QanError("Conflicting duplicate receipt")
        receipt_map[key] = receipt
    rows, missing, seen, indices = [], [], {}, set()
    for tx in transactions:
        if not isinstance(tx, dict):
            raise QanError("Full transaction object required")
        tx_hash = hash_value(tx.get("Hash"))
        if tx_hash in seen:
            if seen[tx_hash] != tx:
                raise QanError("Conflicting duplicate transaction")
            continue
        seen[tx_hash] = tx
        if (
            hash_value(tx.get("BlockHash")) != block_hash
            or integer(tx.get("BlockNumber"), "BlockNumber") != number
        ):
            raise QanError("Transaction does not belong to this block")
        if (
            tx.get("ChainId") is not None
            and integer(tx["ChainId"], "ChainId") != TESTNET.chain_id
        ):
            raise QanError("Transaction chain ID does not match QAN TestNet")
        sender = address(tx.get("From"))
        recipient = address(tx.get("To"), nullable=True)
        value = integer(tx.get("Value"), "Value")
        index = optional_integer(tx.get("TransactionIndex"), "TransactionIndex")
        if index is not None:
            if index in indices:
                raise QanError("Different transactions share an index")
            indices.add(index)
        data = tx.get("Input")
        if data is not None and (
            not isinstance(data, str)
            or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})*", data)
        ):
            raise QanError("Invalid transaction Input")
        receipt = receipt_map.get(tx_hash)
        status = gas = price = contract = None
        if receipt is None:
            missing.append(tx_hash)
        else:
            if (
                hash_value(receipt.get("BlockHash")) != block_hash
                or integer(receipt.get("BlockNumber"), "receipt BlockNumber") != number
            ):
                raise QanError("Receipt does not belong to this block")
            receipt_index = optional_integer(
                receipt.get("TransactionIndex"), "receipt TransactionIndex"
            )
            if (
                index is not None
                and receipt_index is not None
                and index != receipt_index
            ):
                raise QanError("Receipt index does not match transaction")
            for field, expected in (("From", sender), ("To", recipient)):
                if (
                    field in receipt
                    and address(receipt[field], nullable=field == "To") != expected
                ):
                    raise QanError(
                        "Receipt sender/recipient does not match transaction"
                    )
            status_number = optional_integer(receipt.get("Status"), "Status")
            if status_number not in {None, 0, 1}:
                raise QanError("Unknown transaction status")
            status = {None: None, 0: "failed", 1: "success"}[status_number]
            gas = optional_integer(receipt.get("GasUsed"), "GasUsed")
            price = optional_integer(
                receipt.get("EffectiveGasPrice"), "EffectiveGasPrice"
            )
            contract = address(receipt.get("ContractAddress"), nullable=True)
        fee = gas * price if gas is not None and price is not None else None
        rows.append(
            {
                "transaction_hash": tx_hash,
                "block_number": number,
                "block_hash": block_hash,
                "timestamp_utc": timestamp,
                "transaction_index": index,
                "sender": sender,
                "recipient": recipient,
                "value_atomic": str(value),
                "value_native": native_value(value),
                "status": status,
                "gas_used": gas,
                "effective_gas_price_atomic": str(price) if price is not None else None,
                "fee_atomic": str(fee) if fee is not None else None,
                "fee_native": native_value(fee) if fee is not None else None,
                "input_data": data,
                "contract_address": contract,
            }
        )
        if logs_by_hash is not None:
            try:
                logs_by_hash[tx_hash] = receipt_logs(
                    receipt.get("Logs") if receipt else None, rows[-1]
                )
            except QanError:
                if log_errors is None:
                    raise
                logs_by_hash[tx_hash] = None
                log_errors.append(tx_hash)
    if set(receipt_map) - set(seen):
        raise QanError("API returned receipts for transactions outside this block")
    return rows, missing
