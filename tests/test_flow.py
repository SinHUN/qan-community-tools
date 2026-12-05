"""Temporal walks retain path states and stop explicitly at resource limits."""

import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from qan_tools.cli import main
from qan_tools.core.errors import QanError
from qan_tools.flow import trace
from qan_tools.graph import TransactionGraph, build
from qan_tools.transactions import write_json
from tests.graph_helpers import A, B, C, D, dataset, tx


class FlowTests(unittest.TestCase):
    def test_forward_and_backward_chronology(self):
        graph = build(dataset([tx(1, A, B), tx(2, B, C), tx(3, C, D)]))
        forward = trace(graph, start_address=A, max_depth=3)
        backward = trace(graph, start_address=D, direction="incoming", max_depth=3)
        self.assertEqual(forward["paths"][-1]["addresses"], [A, B, C, D])
        self.assertEqual(backward["paths"][-1]["addresses"], [D, C, B, A])
        self.assertEqual(len(forward["transactions"]), 3)
        self.assertEqual(forward["statistics"]["successful_value_atomic"], "3")

    def test_no_backward_time_join(self):
        graph = build(dataset([tx(1, B, C), tx(2, A, B)]))
        self.assertEqual(trace(graph, start_address=A)["addresses"], [A, B])
        self.assertEqual(
            trace(graph, start_address=C, direction="incoming")["addresses"], [B, C]
        )

    def test_same_block_order_and_unknown_index(self):
        graph = build(
            dataset([tx(1, A, B, block=1, index=1), tx(2, B, C, block=1, index=0)])
        )
        self.assertEqual(trace(graph, start_address=A)["addresses"], [A, B])
        graph = build(
            dataset([tx(1, A, B, block=1, index=0), tx(2, B, C, block=1, index=1)])
        )
        self.assertEqual(trace(graph, start_address=A)["addresses"], [A, B, C])
        graph = build(
            dataset([tx(1, A, B, block=1, index=None), tx(2, B, C, block=1, index=1)])
        )
        self.assertEqual(trace(graph, start_address=A)["addresses"], [A, B])

    def test_repeated_address_visits_and_cycles_are_not_collapsed(self):
        graph = build(dataset([tx(1, A, B), tx(2, B, A), tx(3, A, C)]))
        report = trace(graph, start_address=A, max_depth=3)
        self.assertIn([A, B, A, C], [path["addresses"] for path in report["paths"]])
        self.assertEqual(report["statistics"]["transaction_count"], 3)
        self.assertEqual(report["statistics"]["successful_value_atomic"], "3")
        for path in report["paths"]:
            self.assertEqual(
                len(path["transaction_hashes"]), len(set(path["transaction_hashes"]))
            )

    def test_different_arrival_times_to_one_address_remain_separate(self):
        graph = build(dataset([tx(1, A, B), tx(2, B, C), tx(3, A, B)]))
        report = trace(graph, start_address=A)
        self.assertIn(
            [tx(1)["transaction_hash"], tx(2)["transaction_hash"]],
            [path["transaction_hashes"] for path in report["paths"]],
        )
        self.assertNotIn(
            [tx(3)["transaction_hash"], tx(2)["transaction_hash"]],
            [path["transaction_hashes"] for path in report["paths"]],
        )

    def test_transaction_seed_includes_seed_and_boundary(self):
        graph = build(dataset([tx(1, A, B), tx(2, B, C), tx(3, C, D)]))
        report = trace(graph, start_transaction=tx(2)["transaction_hash"])
        self.assertEqual(report["paths"][-1]["addresses"], [B, C, D])
        report = trace(
            graph, start_transaction=tx(2)["transaction_hash"], direction="incoming"
        )
        self.assertEqual(report["paths"][-1]["addresses"], [C, B, A])

    def test_status_minimum_and_exclusions(self):
        graph = build(
            dataset(
                [
                    tx(1, A, B, value=100, status="failed"),
                    tx(2, A, C, value=0),
                    tx(3, A, D, value=2),
                ]
            )
        )
        self.assertEqual(trace(graph, start_address=A)["addresses"], [A, D])
        report = trace(
            graph, start_address=A, min_value_atomic=0, status="any", exclude=[D]
        )
        self.assertEqual(report["addresses"], [A, B, C])
        self.assertEqual(report["statistics"]["successful_value_atomic"], "0")

    def test_resource_limits_mark_truncation(self):
        graph = build(dataset([tx(1, A, B), tx(2, B, C), tx(3, C, D)]))
        for limits, reason in [
            ({"max_nodes": 1}, "max_nodes"),
            ({"max_edges": 0}, "max_edges"),
            ({"max_paths": 1}, "max_paths"),
            ({"max_states": 1}, "max_states"),
        ]:
            report = trace(graph, start_address=A, **limits)
            self.assertTrue(report["metadata"]["truncated"])
            self.assertIn(reason, report["metadata"]["truncation_reasons"])
        report = trace(graph, start_address=A, max_depth=1)
        self.assertTrue(report["metadata"]["depth_limited"])
        self.assertTrue(report["metadata"]["search_complete"])

    def test_both_directions_do_not_zigzag(self):
        graph = build(dataset([tx(1, B, A), tx(2, A, C), tx(3, D, C)]))
        report = trace(graph, start_address=A, direction="both")
        self.assertEqual(report["addresses"], [A, B, C])
        self.assertEqual(
            {path["direction"] for path in report["paths"]}, {"incoming", "outgoing"}
        )

    def test_in_memory_retrace_preserves_source_truncation(self):
        graph = build(dataset([tx(1, A, B), tx(2, B, C)]))
        bounded = trace(graph, start_address=A, max_paths=1)
        subset = TransactionGraph(
            bounded["metadata"], tuple(bounded["nodes"]), tuple(bounded["transactions"])
        )
        report = trace(subset, start_address=A)
        self.assertTrue(report["metadata"]["source_truncated"])
        self.assertTrue(report["metadata"]["search_complete"])
        self.assertFalse(report["metadata"]["truncated"])
        self.assertTrue(subset.metadata["truncated"])

    def test_partial_source_and_date_boundaries_are_retained(self):
        graph = build(dataset([tx(1), tx(2, B, C)], complete=False))
        report = trace(graph, start_address=A, to_time=tx(2)["timestamp_utc"])
        self.assertEqual(len(report["transactions"]), 1)
        self.assertFalse(report["metadata"]["dataset"]["complete"])

    def test_cli_local_json_and_stdout_separation(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.json"
            with source.open("w", encoding="utf-8") as stream:
                write_json(dataset([tx(1), tx(2, B, C)]), stream)
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = main(
                    [
                        "graph",
                        "trace",
                        "--input",
                        str(source),
                        "--start-address",
                        A,
                        "--output",
                        "-",
                    ]
                )
            self.assertEqual(code, 0)
            self.assertEqual(len(json.loads(stdout.getvalue())["transactions"]), 2)
            self.assertIn("complete:", stderr.getvalue())

    def test_invalid_seed_or_limits_fail_explicitly(self):
        graph = build(dataset([tx(1)]))
        for options in (
            {"start_address": A, "start_transaction": tx(1)["transaction_hash"]},
            {"start_address": D},
            {"start_address": A, "exclude": [A]},
            {"start_address": A, "max_depth": -1},
            {"start_transaction": tx(1)["transaction_hash"], "max_depth": 0},
        ):
            with self.subTest(options=options), self.assertRaises(QanError):
                trace(graph, **options)
