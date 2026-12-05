"""Durable recovery, coverage, filtering and chain consistency."""

import json
import tempfile
import unittest
from copy import deepcopy
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from qan_tools.core.cache import Cache
from qan_tools.core.errors import QanError, RetryLaterError
from qan_tools.transactions import collect, write_csv, write_json
from tests.helpers import FakeClient


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "cache.sqlite3"
        self.client = FakeClient()
        self.cache = Cache(
            self.path, {"rpc_url": self.client.base_url, "chain_id": 1121}
        )
        self.addCleanup(self.cache.db.close)

    def run_scan(self, **kwargs):
        return collect(self.client, self.cache, from_block=10, to_block=12, **kwargs)

    def test_complete_ordered_export(self):
        result = self.run_scan()
        self.assertTrue(result.metadata["complete"])
        self.assertEqual(result.metadata["scanned_blocks"], [10, 11, 12])
        self.assertEqual(
            [row["block_number"] for row in result.transactions], [10, 11, 12]
        )

    def test_interruption_mid_block_does_not_export_unscanned_rows(self):
        block = self.client.blocks[10]
        duplicate = deepcopy(block["Transactions"][0])
        duplicate.update(Hash="0x" + f"{999:064x}", TransactionIndex="1")
        block["Transactions"].append(duplicate)
        receipt = deepcopy(self.client.receipt_sets[10][0])
        receipt.update(TransactionHash=duplicate["Hash"], TransactionIndex="1")
        self.client.receipt_sets[10].append(receipt)

        def interrupted_filter(row, *_):
            if row["transaction_index"] == 1:
                raise KeyboardInterrupt
            return True

        with patch("qan_tools.transactions._matches", side_effect=interrupted_filter):
            result = self.run_scan()
        self.assertEqual(result.transactions, [])
        self.assertEqual(result.metadata["scanned_blocks"], [])
        self.assertEqual(result.metadata["missing_blocks"], [10, 11, 12])
        self.assertIsNotNone(self.cache.get_block(10))

    def test_missing_block_returns_partial_rows(self):
        self.client.fail_blocks.add(11)
        result = self.run_scan()
        self.assertFalse(result.metadata["complete"])
        self.assertEqual(result.metadata["missing_blocks"], [11])
        self.assertEqual(len(result.transactions), 2)

    def test_receipt_outage_and_recovery(self):
        self.client.fail_receipts.add(11)
        first = self.run_scan()
        self.assertEqual(len(first.metadata["missing_receipts"]), 1)
        self.assertIsNone(first.transactions[1]["status"])
        self.client.fail_receipts.clear()
        self.client.receipt_calls.clear()
        resumed = collect(self.client, self.cache, resume=True)
        self.assertTrue(resumed.metadata["complete"])
        self.assertEqual(self.client.receipt_calls, [11])

    def test_interruption_survives_reopening_database(self):
        self.client.interrupt_at = 11
        first = self.run_scan()
        self.assertTrue(first.metadata["interrupted"])
        self.assertEqual(first.metadata["missing_blocks"], [11, 12])
        self.client.interrupt_at = None
        self.client.receipt_calls.clear()
        with Cache(
            self.path, {"rpc_url": self.client.base_url, "chain_id": 1121}
        ) as reopened:
            resumed = collect(self.client, reopened, resume=True)
        self.assertTrue(resumed.metadata["complete"])
        self.assertEqual(len(resumed.transactions), 3)
        self.assertEqual(self.client.receipt_calls, [11, 12])

    def test_resume_preserves_pinned_last_blocks(self):
        first = collect(self.client, self.cache, last_blocks=2)
        self.client.latest_number = lambda: "99"
        second = collect(self.client, self.cache, resume=True)
        self.assertEqual(
            first.metadata["requested_range"], second.metadata["requested_range"]
        )

    def test_address_deduplication_direction_and_self_transfer(self):
        selected = self.client.blocks[10]["Transactions"][0]["From"]
        for direction in ("any", "incoming", "outgoing"):
            result = self.run_scan(
                addresses=[selected, selected.upper().replace("0X", "0x")],
                direction=direction,
            )
            self.assertEqual(len(result.transactions), 3)
            self.assertEqual(result.metadata["filters"]["addresses"], [selected])
        self.assertEqual(self.run_scan(addresses=["0x" + "f" * 40]).transactions, [])

    def test_status_filter_keeps_missing_receipt_coverage(self):
        self.client.receipt_sets[10][0]["Status"] = "0"
        self.client.fail_receipts.add(11)
        result = self.run_scan(status="failed")
        self.assertEqual(len(result.transactions), 1)
        self.assertFalse(result.metadata["complete"])
        self.assertEqual(len(result.metadata["missing_receipts"]), 1)

    def test_parent_mismatch_stops_scan(self):
        self.client.blocks[11]["ParentHash"] = "0x" + "f" * 64
        result = self.run_scan()
        self.assertTrue(result.metadata["chain_changed"])
        self.assertEqual(result.metadata["missing_blocks"], [11, 12])
        self.assertIsNone(self.cache.get_block(10))

    def test_changed_cached_block_invalidates_descendants(self):
        self.run_scan()
        for number in range(10, 13):
            current = self.client.blocks[number]
            current["Hash"] = "0x" + f"{number + 1000:064x}"
            if number > 10:
                current["ParentHash"] = self.client.blocks[number - 1]["Hash"]
            current["Transactions"][0]["BlockHash"] = current["Hash"]
            self.client.receipt_sets[number][0]["BlockHash"] = current["Hash"]
        self.client.receipt_calls.clear()
        result = self.run_scan()
        self.assertTrue(result.metadata["complete"])
        self.assertEqual(self.client.receipt_calls, [10, 11, 12])

    def test_complete_cached_chain_uses_only_end_block_queries(self):
        self.run_scan()
        self.client.block_calls.clear()
        self.client.receipt_calls.clear()
        result = collect(self.client, self.cache, resume=True)
        self.assertTrue(result.metadata["complete"])
        self.assertEqual(self.client.block_calls, [(12, True), (12, False)])
        self.assertEqual(self.client.receipt_calls, [])

    def test_gap_in_cache_requires_individual_checks_before_anchored_suffix(self):
        self.run_scan()
        with self.cache.db:
            self.cache.db.execute("DELETE FROM blocks WHERE number = 11")
        self.client.block_calls.clear()
        self.client.receipt_calls.clear()
        result = collect(self.client, self.cache, resume=True)
        self.assertTrue(result.metadata["complete"])
        self.assertEqual(
            self.client.block_calls, [(12, True), (10, False), (11, True), (12, False)]
        )
        self.assertEqual(self.client.receipt_calls, [11])

    def test_changed_pinned_end_block_refuses_resume(self):
        self.run_scan()
        self.client.blocks[12]["Hash"] = "0x" + "f" * 64
        with self.assertRaisesRegex(QanError, "Pinned end block changed"):
            collect(self.client, self.cache, resume=True)

    def test_partial_receipt_array_is_refetched_on_resume(self):
        original = self.client.receipt_sets[11]
        self.client.receipt_sets[11] = []
        first = self.run_scan()
        self.assertFalse(first.metadata["complete"])
        self.assertIsNone(self.cache.get_block(11)[2])
        self.client.receipt_sets[11] = original
        self.client.receipt_calls.clear()
        resumed = collect(self.client, self.cache, resume=True)
        self.assertTrue(resumed.metadata["complete"])
        self.assertEqual(self.client.receipt_calls, [11])

    def test_end_hash_change_during_scan_marks_all_rows_partial(self):
        def mutate_after_collection(number, end, count):
            if number == end:
                self.client.blocks[end]["Hash"] = "0x" + "f" * 64

        result = self.run_scan(progress=mutate_after_collection)
        self.assertFalse(result.metadata["complete"])
        self.assertTrue(result.metadata["chain_changed"])
        self.assertIsNone(self.cache.get_block(10))

    def test_interrupt_after_completed_block_does_not_mark_it_missing(self):
        def interrupt_after_checkpoint(*_):
            raise KeyboardInterrupt

        result = self.run_scan(progress=interrupt_after_checkpoint)
        self.assertEqual(result.metadata["scanned_blocks"], [10])
        self.assertEqual(result.metadata["missing_blocks"], [11, 12])

    def test_empty_block_skips_receipt_request(self):
        self.client.blocks[11]["Transactions"] = []
        result = self.run_scan()
        self.assertTrue(result.metadata["complete"])
        self.assertNotIn(11, self.client.receipt_calls)
        self.assertEqual(len(result.transactions), 2)

    def test_no_saved_job_cannot_be_resumed(self):
        with self.assertRaisesRegex(QanError, "No saved scan"):
            collect(self.client, self.cache, resume=True)

    def test_receipt_rate_limit_stops_without_end_revalidation(self):
        original = self.client.receipts

        def limited(number):
            if number == 11:
                raise RetryLaterError("Wait before retrying")
            return original(number)

        with patch.object(self.client, "receipts", side_effect=limited):
            result = self.run_scan()
        self.assertTrue(result.metadata["rate_limited"])
        self.assertFalse(result.metadata["complete"])
        self.assertEqual(result.metadata["scanned_blocks"], [10])
        self.assertEqual(result.metadata["missing_blocks"], [11, 12])
        self.assertEqual(self.client.block_calls, [(12, True), (10, True), (11, True)])
        resumed = collect(self.client, self.cache, resume=True)
        self.assertTrue(resumed.metadata["complete"])

    def test_end_revalidation_failure_does_not_claim_a_chain_change(self):
        original = self.client.block

        def fail_final(number, *, full=True):
            if number == 12 and not full:
                raise QanError("Unavailable")
            return original(number, full=full)

        with patch.object(self.client, "block", side_effect=fail_final):
            result = self.run_scan()
        self.assertFalse(result.metadata["complete"])
        self.assertFalse(result.metadata["chain_changed"])
        self.assertEqual(result.metadata["missing_blocks"], [])

    def test_wrong_network_and_source_are_rejected(self):
        self.client.chain = "1"
        with self.assertRaises(QanError):
            self.run_scan()
        with self.assertRaises(QanError):
            Cache(self.path, {"rpc_url": "https://other.invalid", "chain_id": 1121})

    def test_invalid_ranges_and_filters(self):
        for kwargs in (
            {"from_block": 12, "to_block": 10},
            {"last_blocks": 0},
            {"from_block": 0, "to_block": 10000},
            {"from_block": 10},
            {"from_block": 10, "to_block": 12, "direction": "incoming"},
            {"last_blocks": 2, "to_block": 12},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(QanError):
                collect(self.client, self.cache, **kwargs)

    def test_json_and_csv_preserve_full_identifiers(self):
        result = self.run_scan()
        stream = StringIO()
        write_json(result, stream)
        decoded = json.loads(stream.getvalue())
        self.assertEqual(decoded["transactions"], result.transactions)
        self.assertIsNone(decoded["transactions"][0]["contract_address"])
        stream = StringIO()
        write_csv(result, stream)
        self.assertIn(result.transactions[0]["transaction_hash"], stream.getvalue())
        self.assertIn("0.000016800000000000", stream.getvalue())
