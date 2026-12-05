"""Precision, provenance, nulls and transaction semantics."""

import json
import unittest
from copy import deepcopy

from qan_tools.core.errors import QanError
from qan_tools.core.parsing import address, integer, native_value, parse_block
from tests.helpers import FIXTURES, block, receipts


class ParsingTests(unittest.TestCase):
    def test_recorded_nonempty_block(self):
        rows, missing = parse_block(block(), receipts())
        self.assertEqual(len(rows), 4)
        self.assertEqual(missing, [])
        row = rows[0]
        self.assertEqual(
            row["transaction_hash"],
            "0x3cdbb5ee93da5a02179a64589b0cc667431426690580672baf3e6b1e04799450",
        )
        self.assertEqual(row["fee_atomic"], "16800000000000")
        self.assertEqual(row["fee_native"], "0.000016800000000000")
        self.assertEqual(row["timestamp_utc"], "2026-12-05T12:18:26Z")
        self.assertEqual(row["status"], "success")

    def test_recorded_empty_block(self):
        empty = json.loads((FIXTURES / "block_4261871.json").read_text())["Block"]
        self.assertEqual(parse_block(empty, []), ([], []))

    def test_precision_exceeds_decimal_default_context(self):
        current = block()
        value = 2**256 - 1
        current["Transactions"][0]["Value"] = str(value)
        rows, _ = parse_block(current, receipts())
        self.assertEqual(rows[0]["value_atomic"], str(value))
        whole, fraction = rows[0]["value_native"].split(".")
        self.assertEqual(int(whole) * 10**18 + int(fraction), value)
        self.assertEqual(native_value(1), "0.000000000000000001")

    def test_failed_attempt_preserves_requested_value(self):
        current, receipt_set = block(), receipts()
        current["Transactions"][0]["Value"] = "123"
        receipt_set[0]["Status"] = "0"
        rows, _ = parse_block(current, receipt_set)
        self.assertEqual(rows[0]["status"], "failed")
        self.assertEqual(rows[0]["value_atomic"], "123")

    def test_creation_and_unavailable_optional_fields(self):
        current, receipt_set = block(), receipts()
        current["Transactions"][0]["To"] = None
        current["Transactions"][0].pop("TransactionIndex")
        receipt_set[0]["To"] = None
        receipt_set[0]["ContractAddress"] = "0x" + "a" * 40
        receipt_set[0].pop("EffectiveGasPrice")
        rows, _ = parse_block(current, receipt_set)
        self.assertIsNone(rows[0]["recipient"])
        self.assertIsNone(rows[0]["transaction_index"])
        self.assertIsNone(rows[0]["fee_atomic"])
        self.assertEqual(rows[0]["contract_address"], "0x" + "a" * 40)

    def test_missing_receipts_are_explicit(self):
        rows, missing = parse_block(block(), None)
        self.assertEqual(len(missing), 4)
        self.assertIsNone(rows[0]["status"])
        self.assertIsNone(rows[0]["gas_used"])

    def test_exact_duplicates_are_deduplicated(self):
        current, receipt_set = block(), receipts()
        current["Transactions"].append(deepcopy(current["Transactions"][0]))
        receipt_set.append(deepcopy(receipt_set[0]))
        self.assertEqual(len(parse_block(current, receipt_set)[0]), 4)

    def test_conflicting_duplicates_are_rejected(self):
        current = block()
        duplicate = deepcopy(current["Transactions"][0])
        duplicate["Value"] = "1"
        current["Transactions"].append(duplicate)
        with self.assertRaises(QanError):
            parse_block(current, receipts())

    def test_mismatched_receipt_is_rejected(self):
        for field, value in (
            ("BlockHash", "0x" + "0" * 64),
            ("BlockNumber", "1"),
            ("TransactionIndex", "123"),
            ("From", "0x" + "0" * 40),
            ("Status", "2"),
        ):
            with self.subTest(field=field):
                receipt_set = receipts()
                receipt_set[0][field] = value
                with self.assertRaises(QanError):
                    parse_block(block(), receipt_set)

    def test_integer_validation_and_hex(self):
        self.assertEqual(integer("0x10", "test"), 16)
        for value in (True, -1, "-1", "1.1", 1.0, None, "", " 1", "1e3"):
            with self.subTest(value=value), self.assertRaises(QanError):
                integer(value, "test")

    def test_addresses_normalize_without_claiming_checksum_validation(self):
        self.assertEqual(address("0x" + "A" * 40), "0x" + "a" * 40)
        with self.assertRaises(QanError):
            address("0x123")
