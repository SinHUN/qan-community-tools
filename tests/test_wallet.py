"""Synthetic wallet histories exercise exact values, coverage and edge cases."""

import unittest
from copy import deepcopy

from qan_tools.core.errors import QanError
from qan_tools.core.parsing import native_value, parse_block
from qan_tools.transactions import ExportResult
from qan_tools.wallet import analyze
from tests.helpers import block, receipts

A, B, C, D = ("0x" + character * 40 for character in "abcd")


def transaction(
    number,
    sender,
    recipient,
    value,
    *,
    status="success",
    fee="1",
    timestamp="2026-12-05T00:00:00Z",
):
    row = parse_block(block(), receipts())[0][0]
    row.update(
        transaction_hash="0x" + f"{number:064x}",
        block_number=number,
        sender=sender,
        recipient=recipient,
        value_atomic=str(value),
        status=status,
        fee_atomic=fee,
        timestamp_utc=timestamp,
    )
    row["value_native"] = native_value(value)
    row["fee_native"] = native_value(int(fee)) if fee is not None else None
    return row


def source(rows, **metadata):
    return ExportResult(
        rows,
        {
            "chain_id": 1121,
            "complete": True,
            "requested_range": {"from_block": 10, "to_block": 16, "inclusive": True},
            "filters": {"addresses": [], "direction": "any", "status": "any"},
            **metadata,
        },
    )


class WalletTests(unittest.TestCase):
    def history(self):
        rows = [
            transaction(
                10, B, A, 10**18 + 1, fee="7", timestamp="2026-12-04T23:59:50Z"
            ),
            transaction(
                11, A, B, 2 * 10**18 + 3, fee="11", timestamp="2026-12-05T00:00:10Z"
            ),
            transaction(
                12,
                A,
                C,
                9 * 10**18,
                status="failed",
                fee="13",
                timestamp="2026-12-05T00:00:20Z",
            ),
            transaction(
                13, A, A, 100 * 10**18, fee="17", timestamp="2026-12-05T00:00:20Z"
            ),
            transaction(14, A, None, 5, fee="19", timestamp="2026-12-05T00:00:40Z"),
            transaction(
                15, A, C, 999, status=None, fee=None, timestamp="2026-12-05T00:01:00Z"
            ),
            transaction(
                16,
                C,
                A,
                999,
                status="failed",
                fee="23",
                timestamp="2026-12-05T00:01:10Z",
            ),
        ]
        rows[4]["contract_address"] = D
        return rows

    def test_exact_direction_values_status_and_sender_fees(self):
        wallet = analyze(source(self.history()), [A])["wallets"][0]
        self.assertEqual(wallet["transaction_count"], 7)
        self.assertEqual(
            wallet["counts"],
            {
                "incoming": {"success": 1, "failed": 1, "unknown": 0},
                "outgoing": {"success": 2, "failed": 1, "unknown": 1},
                "self": {"success": 1, "failed": 0, "unknown": 0},
            },
        )
        self.assertEqual(wallet["successful_incoming_value_atomic"], str(10**18 + 1))
        self.assertEqual(
            wallet["successful_outgoing_value_atomic"], str(2 * 10**18 + 8)
        )
        self.assertEqual(
            wallet["successful_outgoing_value_native"], "2.000000000000000008"
        )
        self.assertEqual(wallet["known_outgoing_fee_atomic"], "60")
        self.assertEqual(wallet["unknown_outgoing_fee_count"], 1)

    def test_counterparties_exclude_self_and_null_creation_recipient(self):
        wallets = analyze(source(self.history()), [A, D])["wallets"]
        self.assertEqual(wallets[0]["counterparties"], [B, C])
        self.assertEqual(wallets[0]["unique_counterparty_count"], 2)
        self.assertEqual(wallets[1]["transaction_count"], 0)

    def test_daily_boundaries_and_observed_gaps(self):
        wallet = analyze(source(list(reversed(self.history()))), [A])["wallets"][0]
        self.assertEqual(
            [day["date_utc"] for day in wallet["daily_activity"]],
            ["2026-12-04", "2026-12-05"],
        )
        self.assertEqual(
            [day["transaction_count"] for day in wallet["daily_activity"]], [1, 6]
        )
        self.assertEqual(wallet["daily_activity"][1]["known_outgoing_fee_atomic"], "60")
        self.assertEqual(
            [gap["seconds"] for gap in wallet["observed_gaps"]], [20, 10, 0, 20, 20, 10]
        )
        self.assertEqual(wallet["max_observed_gap_seconds"], 20)
        self.assertEqual(wallet["first_activity_utc"], "2026-12-04T23:59:50Z")
        self.assertEqual(wallet["last_activity_utc"], "2026-12-05T00:01:10Z")

    def test_selected_addresses_are_deduplicated_and_shared_transfers_are_per_wallet(
        self,
    ):
        report = analyze(
            source(self.history()),
            [A, B, A.upper().replace("0X", "0x")],
            include_transactions=True,
        )
        self.assertEqual(report["metadata"]["addresses"], [A, B])
        self.assertEqual(report["metadata"]["transaction_count"], 7)
        self.assertEqual(len(report["transactions"]), 7)
        self.assertEqual(report["wallets"][1]["transaction_count"], 2)
        self.assertEqual(
            report["wallets"][1]["successful_outgoing_value_atomic"], str(10**18 + 1)
        )
        self.assertEqual(report["wallets"][1]["known_outgoing_fee_atomic"], "7")

    def test_no_activity_preserves_coverage_and_null_times(self):
        report = analyze(source([]), [A])
        wallet = report["wallets"][0]
        self.assertTrue(report["metadata"]["complete"])
        self.assertEqual(
            wallet["successful_incoming_value_native"], "0.000000000000000000"
        )
        self.assertEqual(wallet["daily_activity"], [])
        self.assertEqual(wallet["observed_gaps"], [])
        self.assertIsNone(wallet["first_activity_utc"])
        self.assertIsNone(wallet["max_observed_gap_seconds"])
        self.assertNotIn("transactions", report)

    def test_partial_scan_keeps_unknown_status_and_fees(self):
        result = source(
            [transaction(10, A, B, 999, status=None, fee=None)],
            complete=False,
            missing_receipts=["hash"],
        )
        report = analyze(result, [A])
        wallet = report["wallets"][0]
        self.assertFalse(report["metadata"]["complete"])
        self.assertEqual(
            report["metadata"]["source_scan"]["missing_receipts"], ["hash"]
        )
        self.assertEqual(wallet["counts"]["outgoing"]["unknown"], 1)
        self.assertEqual(wallet["successful_outgoing_value_atomic"], "0")
        self.assertEqual(wallet["unknown_outgoing_fee_count"], 1)

    def test_values_beyond_default_decimal_precision(self):
        amount = 2**256 - 1
        wallet = analyze(
            source([transaction(10, A, B, amount), transaction(11, A, B, amount)]), [A]
        )["wallets"][0]
        self.assertEqual(wallet["successful_outgoing_value_atomic"], str(2 * amount))
        whole, fraction = wallet["successful_outgoing_value_native"].split(".")
        self.assertEqual(int(whole) * 10**18 + int(fraction), 2 * amount)

    def test_filtered_source_cannot_claim_full_wallet_activity(self):
        for filters in (
            {"direction": "outgoing"},
            {"status": "success"},
            {"addresses": [B]},
        ):
            with self.subTest(filters=filters), self.assertRaises(QanError):
                analyze(source([], filters=filters), [A])
        self.assertEqual(
            len(analyze(source([], filters={"addresses": [A, B]}), [A])["wallets"]), 1
        )

    def test_duplicate_rows_are_deduplicated_but_conflicts_rejected(self):
        row = transaction(10, A, B, 1)
        self.assertEqual(
            analyze(source([row, deepcopy(row)]), [A])["wallets"][0][
                "transaction_count"
            ],
            1,
        )
        conflicting = dict(row, value_atomic="2")
        with self.assertRaises(QanError):
            analyze(source([row, conflicting]), [A])

    def test_input_order_is_not_mutated(self):
        rows = list(reversed(self.history()))
        original = deepcopy(rows)
        analyze(source(rows), [A])
        self.assertEqual(rows, original)

    def test_invalid_selection_or_chain_is_rejected(self):
        for addresses in ([], ["invalid"]):
            with self.subTest(addresses=addresses), self.assertRaises(QanError):
                analyze(source([]), addresses)
        with self.assertRaises(QanError):
            analyze(source([], chain_id=1), [A])
