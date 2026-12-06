import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from qan_tools import investigation
from qan_tools.cli import main
from qan_tools.core.cache import Cache
from qan_tools.core.client import Client
from qan_tools.core.errors import QanError, RetryLaterError
from qan_tools.core.parsing import native_value
from qan_tools.graph import build
from qan_tools.graph_io import document
from qan_tools.investigation_contract import observe_state
from tests.graph_helpers import A, B, C, D, dataset, tx
from tests.helpers import FakeClient


class InvestigationTests(unittest.TestCase):
    def test_creator_history_respects_chain_order_and_source_coverage(self):
        large = 2**200 + 1
        rows = [
            tx(1, D, B, large),
            tx(2, B, A, large, block=3, index=0),
            tx(3, A, None, 0, block=3, index=1, created=C),
            tx(4, B, A, 3, block=3, index=2),
            tx(5, D, A, 5, status="failed"),
            tx(6, D, A, 7, status=None, fee=None),
            tx(7, A, A, 9),
            tx(8, A, None, 0, created=D),
        ]
        report = investigation.investigate(
            dataset(rows, complete=False, scanned=[1, 3, 5, 6, 7, 8]), C
        )
        history = report["creator_history"]
        self.assertEqual(history["address"], A)
        self.assertEqual(
            history["creation"]["transaction_hash"], rows[2]["transaction_hash"]
        )
        self.assertEqual(
            history["incoming_funding"]["relationships"][0]["successful_value_atomic"],
            str(large + 3),
        )
        self.assertEqual(
            history["activity"]["counts"]["incoming"],
            {"success": 2, "failed": 1, "unknown": 1},
        )
        path = next(
            path for path in history["upstream_funding"]["paths"] if path["depth"] == 2
        )
        self.assertEqual(path["addresses"], [D, B, A])
        self.assertEqual(
            path["transaction_hashes"], [row["transaction_hash"] for row in rows[:2]]
        )
        self.assertEqual(
            [
                row["transaction_hash"]
                for row in history["upstream_funding"]["transactions"]
            ],
            path["transaction_hashes"],
        )
        self.assertEqual(history["other_creations"][0]["contract_address"], D)
        self.assertEqual(
            [item["address"] for item in history["recurring_counterparties"]], [D, B]
        )
        self.assertIn(path, report["graph"]["creator_funding_paths"])
        self.assertFalse(report["coverage"]["complete_collection"])
        self.assertEqual(report["coverage"]["uncovered_ranges"], [[2, 2], [4, 4]])
        bounded = investigation.investigate(
            dataset(rows), C, limits=investigation.Limits(max_depth=1, max_edges=1)
        )
        self.assertTrue(bounded["creator_history"]["upstream_funding"]["depth_limited"])
        self.assertEqual(len(bounded["graph"]["transactions"]), 1)
        self.assertEqual(bounded["graph"]["creator_funding_paths"], [])
        self.assertIn("max_edges", bounded["graph"]["metadata"]["truncation_reasons"])

    def test_creator_requires_observed_successful_creation(self):
        result = investigation.investigate(
            dataset([tx(1, A, None, 0, status="failed"), tx(2, A, C, 0)]), C
        )
        self.assertIsNone(result["creator_history"])

    def test_exact_wallet_totals_statuses_and_relationships(self):
        large = 2**200 + 1
        rows = [
            tx(1, B, A, large),
            tx(2, A, B, 7),
            tx(3, A, A, 3),
            tx(4, B, A, 200, status="failed"),
            tx(5, A, C, 0, status=None, fee=None),
        ]
        result = investigation.investigate(dataset(rows + rows[:1]), A)
        activity = result["activity"]
        self.assertEqual(activity["transaction_count"], 5)
        self.assertEqual(
            activity["counts"]["incoming"], {"success": 1, "failed": 1, "unknown": 0}
        )
        self.assertEqual(
            activity["successful_incoming_value_native"], native_value(large)
        )
        self.assertEqual(activity["successful_outgoing_value_atomic"], "7")
        self.assertEqual(activity["known_outgoing_fee_atomic"], "2")
        self.assertEqual(activity["unknown_outgoing_fee_count"], 1)
        self.assertEqual(activity["zero_value_count"], 1)
        self.assertEqual(
            result["relationships"]["incoming"]["repeated_counterparty_count"], 1
        )
        self.assertEqual(
            result["relationships"]["incoming"]["top_counterparty_value_share_bps"],
            10000,
        )
        self.assertEqual(result["transactions"][2]["direction"], "self")
        self.assertEqual(
            sum(row["transaction_count"] for row in activity["activity_buckets"]), 5
        )

    def test_surrounding_data_reused_for_multihop_and_convergence(self):
        source = dataset([tx(1, A, B), tx(2, A, C), tx(3, B, D), tx(4, C, D)])
        report = investigation.investigate(source, A)
        self.assertEqual(len(report["transactions"]), 2)
        self.assertEqual(len(report["graph"]["transactions"]), 4)
        event = report["patterns"]["dispersion"]["events"][0]
        self.assertEqual(event["subsequent_consolidations"][0]["destination"], D)
        self.assertEqual(event["graph_depth"], 2)
        self.assertEqual(set(report["activity"]["counterparties"]), {B, C})
        bounded = investigation.investigate(
            source, A, limits=investigation.Limits(max_edges=1)
        )
        self.assertEqual(len(bounded["transactions"]), 2)
        self.assertEqual(len(bounded["graph"]["transactions"]), 1)
        self.assertIn("max_edges", bounded["graph"]["metadata"]["truncation_reasons"])

    def test_contract_uses_creation_zero_value_calls_and_all_emitter_logs(self):
        emitted_through_other_address = tx(6, B, D)
        rows = [
            tx(1, A, None, 2, created=C, data="0xdeadbeef"),
            tx(2, A, C, 0, data="0x12345678"),
            tx(3, A, C, 0, data="0xabcdef00"),
            tx(4, A, C, 0, data="0x12345678"),
            tx(5, A, C, 0, data="0xabcdef00", status="failed"),
            emitted_through_other_address,
        ]
        source = dataset(rows)
        topic = "0x" + "12" * 32
        source.receipt_logs = {
            emitted_through_other_address["transaction_hash"]: [
                {"address": C, "topics": [topic], "data": "0x00", "log_index": 0}
            ],
            rows[1]["transaction_hash"]: [],
        }
        result = investigation.investigate(source, C)
        self.assertEqual(result["overview"]["address_type"], "contract")
        self.assertEqual(result["overview"]["creation"]["sender"], A)
        self.assertEqual(result["activity"]["successful_incoming_value_atomic"], "2")
        self.assertEqual(result["activity"]["zero_value_count"], 4)
        contract = result["contract"]
        self.assertEqual(contract["unique_callers"], 1)
        self.assertEqual(contract["call_status_counts"], {"success": 3, "failed": 1})
        self.assertEqual(contract["repeated_call_sequences"][0]["count"], 2)
        self.assertEqual(contract["topic_counts"], [{"topic": topic, "count": 1}])
        self.assertEqual(
            result["overview"]["last_activity_utc"],
            emitted_through_other_address["timestamp_utc"],
        )
        self.assertEqual(
            contract["events"][0]["transaction_hash"],
            emitted_through_other_address["transaction_hash"],
        )
        self.assertEqual(
            contract["receipt_log_coverage"]["transactions_with_logs_available"], 2
        )

    def test_sparse_event_coverage_and_no_absence_inference(self):
        source = dataset([tx(1), tx(4)], scanned=[1, 4], complete=False)
        source.metadata.update(
            collection_method="event_discovery",
            intentionally_unscanned_blocks=[2],
            missing_blocks=[2, 3],
            log_coverage={"returned_logs": 2},
        )
        report = investigation.investigate(source, A)
        coverage = report["coverage"]
        self.assertEqual(coverage["scanned_ranges"], [[1, 1], [4, 4]])
        self.assertEqual(coverage["intentionally_unscanned_ranges"], [[2, 2]])
        self.assertEqual(coverage["missing_ranges"], [[3, 3]])
        self.assertIsNotNone(report["patterns"]["reactivation"]["unavailable"])
        self.assertIsNotNone(report["patterns"]["activity_change"]["unavailable"])
        self.assertEqual(coverage["event_discovery"]["returned_logs"], 2)

    def test_empty_and_unknown_state_keep_zero_distinct_from_unavailable(self):
        empty_result = investigation.investigate(dataset(), A)
        self.assertEqual(empty_result["transactions"], [])
        self.assertEqual(empty_result["activity"]["transaction_count"], 0)
        self.assertEqual(empty_result["overview"]["address_type"], "unknown")
        self.assertIsNone(empty_result["overview"]["balance"])
        self.assertEqual(empty_result["graph"]["nodes"][0]["address"], A)
        source = dataset([tx(1, A, B, 0, data="0x01234567")])
        report = investigation.investigate(
            {
                "metadata": source.metadata,
                "transactions": source.transactions,
                "address_state": {
                    "address": B,
                    "balance": {"value": "0", "block_number": 1},
                    "bytecode": {"value": "0x", "block_number": 1},
                },
            },
            B,
        )
        self.assertEqual(report["overview"]["balance"]["value"], "0")
        self.assertEqual(report["overview"]["address_type"], "no_runtime_code")
        self.assertEqual(
            report["contract"]["calls"][0]["classification"], "calldata_interaction"
        )
        self.assertEqual(report["contract"]["events"], [])

    def test_collection_fetches_each_receipt_once_and_resumes_with_cache(self):
        client = FakeClient()
        receipt = client.receipt_sets[10][0]
        receipt["Logs"] = [
            {
                "Address": A,
                "Topics": [],
                "Data": "0x",
                "LogIndex": "0",
                "TransactionHash": receipt["TransactionHash"],
                "BlockHash": receipt["BlockHash"],
                "BlockNumber": "10",
                "Removed": False,
                "TransactionIndex": receipt["TransactionIndex"],
            }
        ]
        client.receipt_sets[11][0]["Logs"] = [{"invalid": True}]
        target = client.blocks[10]["Transactions"][0]["From"]
        with (
            tempfile.TemporaryDirectory() as folder,
            Cache(
                Path(folder) / "cache.db",
                {"rpc_url": client.base_url, "chain_id": 1121},
            ) as cache,
        ):
            client.interrupt_at = 11
            partial = investigation.collect_dataset(
                client, cache, target, from_block=10, to_block=12, include_state=False
            )
            self.assertTrue(partial["metadata"]["interrupted"])
            client.interrupt_at = None
            recording = investigation.collect_dataset(
                client, cache, target, resume=True, include_state=False
            )
        self.assertEqual(client.receipt_calls, [10, 11, 12])
        self.assertEqual(
            len(recording["metadata"]["invalid_receipt_log_transactions"]), 1
        )
        self.assertTrue(recording["metadata"]["complete"])
        self.assertEqual(
            recording["receipt_logs"][receipt["TransactionHash"]][0]["address"], A
        )
        with patch("qan_tools.investigation.collect", side_effect=AssertionError):
            report = investigation.investigate(recording, target)
            self.assertEqual(report["activity"]["transaction_count"], 3)

    def test_state_requests_preserve_verified_balance_on_later_rate_limit(self):
        client = FakeClient()
        client.balance = lambda *_: 0
        client.bytecode = lambda *_: "0x63"

        def limited(*_):
            raise RetryLaterError("Retry later")

        client.xlink_expiry = limited
        source = {
            "requested_range": {"to_block": 12},
            "end_block_hash": client.blocks[12]["Hash"],
        }
        state = observe_state(client, A, source)
        self.assertEqual(state["balance"]["value"], "0")
        self.assertEqual(state["bytecode"]["value"], "0x63")
        self.assertIsNone(state["xlink"])
        self.assertIsNone(
            observe_state(client, A, source | {"end_block_hash": "changed"})["balance"]
        )
        client.bytecode = limited
        self.assertIsNone(observe_state(client, A, source)["balance"])

    def test_documented_state_urls_and_xlink_null_literal(self):
        client = Client()
        with patch.object(
            client,
            "_get",
            side_effect=[
                {"Balance": "1"},
                {"Bytecode": "0x00"},
                {"Validity": "<nil>"},
                {"Validity": "1"},
                {},
            ],
        ) as get:
            self.assertEqual(client.balance(A, 42), 1)
            self.assertEqual(client.bytecode(A, 42), "0x00")
            self.assertIsNone(client.xlink_expiry(B))
            self.assertEqual(client.xlink_expiry(A), "1970-01-01T00:00:01Z")
            with self.assertRaises(QanError):
                client.xlink_expiry(A)
        self.assertEqual(
            [call.args[0] for call in get.call_args_list[:3]],
            [
                f"/getBalance/{A}/?BlockNumber=42",
                f"/getCode/{A}/?BlockNumber=42",
                f"/xlinkValid/{B}/",
            ],
        )

    @unittest.skipUnless(importlib.util.find_spec("eth_abi"), "optional ABI decoder")
    def test_optional_abi_decodes_arguments_and_logs_separately_from_value(self):
        from eth_abi import encode
        from eth_hash.auto import keccak

        payload = keccak(b"record(uint256)")[:4] + encode(["uint256"], [2**255])
        item = tx(1, A, B, 0, data="0x" + payload.hex())
        source = dataset([item, tx(2, A, B, 0, data="0x" + payload.hex() + "ff")])
        topic = "0x" + keccak(b"Recorded(string,uint256)").hex()
        indexed = "0x" + keccak(b"index").hex()
        source.receipt_logs = {
            item["transaction_hash"]: [
                {
                    "address": B,
                    "topics": [topic, indexed],
                    "data": "0x" + encode(["uint256"], [7]).hex(),
                    "log_index": 0,
                }
            ]
        }
        abi = [
            {
                "type": "function",
                "name": "record",
                "inputs": [{"name": "amount", "type": "uint"}],
            },
            {
                "type": "event",
                "name": "Recorded",
                "inputs": [
                    {"name": "key", "type": "string", "indexed": True},
                    {"name": "recorded", "type": "uint256", "indexed": False},
                ],
            },
        ]
        report = investigation.investigate(source, B, abi=abi)
        self.assertEqual(report["transactions"][0]["value_atomic"], "0")
        self.assertEqual(
            report["contract"]["calls"][0]["decoded"]["arguments"][0]["value"],
            str(2**255),
        )
        self.assertIsNone(report["contract"]["calls"][1]["decoded"])
        args = report["contract"]["events"][0]["decoded"]["arguments"]
        self.assertEqual(
            (args[0]["indexed_hash"], args[0]["value"], args[1]["value"]),
            (True, indexed, "7"),
        )

    def test_html_escapes_untrusted_labels_and_structure_can_render_offline(self):
        malicious = (
            '</script><img src=x onerror="window.__pwned=1"> & __REPORT_SCRIPT__'
        )
        source = dataset([tx(1)])
        source.metadata["coverage_method"] = malicious
        report = investigation.investigate(source, A, labels={B: {"label": malicious}})
        output = io.StringIO()
        investigation.write_html(report, output)
        html = output.getvalue()
        self.assertNotIn(malicious, html)
        self.assertIn(r"\u003c/script>", html)
        self.assertIn("connect-src 'none'", html)
        self.assertIn('sandbox="allow-scripts', html)
        self.assertIn("Positive values only", html)
        self.assertIn("window.__pwned", html)  # Escaped field remains recoverable.

    def test_cli_writes_html_and_json_without_rpc_and_reports_partial_status(self):
        source = dataset([tx(1)], complete=False)
        with tempfile.TemporaryDirectory() as tmp:
            input_path = Path(tmp) / "source.json"
            html = Path(tmp) / "report.html"
            output = Path(tmp) / "report.json"
            input_path.write_text(
                json.dumps(
                    {"metadata": source.metadata, "transactions": source.transactions}
                ),
                encoding="utf-8",
            )
            args = [
                "investigate",
                "--input",
                str(input_path),
                "--address",
                A,
                "--output",
            ]
            with (
                patch("qan_tools.investigation_cli.Client", side_effect=AssertionError),
                patch("sys.stderr", new_callable=io.StringIO),
            ):
                self.assertEqual(main([*args, str(html)]), 2)
                self.assertEqual(main([*args, str(output)]), 2)
                self.assertEqual(main([*args, str(input_path)]), 1)
            self.assertIn("Address investigation", html.read_text(encoding="utf-8"))
            self.assertEqual(
                json.loads(output.read_text(encoding="utf-8"))["overview"]["address"], A
            )

    def test_cli_preserves_truncated_graph_source_coverage(self):
        source = document(build(dataset([tx(1)])))
        source["metadata"]["truncated"] = True
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "graph.json"
            path.write_text(json.dumps(source), encoding="utf-8")
            with (
                patch("sys.stdout", new_callable=io.StringIO) as stdout,
                patch("sys.stderr", new_callable=io.StringIO),
            ):
                code = main(
                    [
                        "investigate",
                        "--input",
                        str(path),
                        "--address",
                        A,
                        "--output",
                        "-",
                        "--format",
                        "json",
                    ]
                )
        self.assertEqual(code, 2)
        coverage = json.loads(stdout.getvalue())["coverage"]
        self.assertTrue(coverage["complete_collection"])
        self.assertTrue(coverage["source_truncated"])
