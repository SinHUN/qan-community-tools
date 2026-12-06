"""Configurable patterns and strict absence/temporal coverage semantics."""

import unittest

from qan_tools.core.errors import QanError
from qan_tools.graph import build, select
from qan_tools.graph_io import document, load_graph
from qan_tools.patterns import activity_change, circular, rapid, reactivation, windowed
from tests.graph_helpers import A, B, C, D, dataset, tx


class PatternTests(unittest.TestCase):
    def test_omitted_source_rows_block_absence_inferences(self):
        source = dataset([tx(1, A, B), tx(10, A, B)])
        source.metadata["result_count"] = 3
        graph = build(source)
        with self.assertRaisesRegex(QanError, "complete, unfiltered"):
            reactivation(graph, inactive_seconds=60, addresses=[A])

    def test_round_tripped_block_selection_keeps_outgoing_coverage(self):
        source = dataset([tx(1, A, B), tx(10, A, B), tx(11, A, B)])
        source.metadata["result_count"] = 3
        saved = document(select(build(source), from_block=2))
        del saved["metadata"]["source_rows_omitted"]
        report = reactivation(load_graph(saved), inactive_seconds=60, addresses=[A])
        self.assertEqual(len(report["events"]), 1)

    def test_chronological_cycle_and_duplicate_prevention(self):
        graph = build(dataset([tx(1, A, B), tx(2, B, C), tx(3, C, A), tx(4, A, A)]))
        report = circular(graph, max_depth=3)
        self.assertEqual(len(report["events"]), 1)
        self.assertEqual(report["events"][0]["addresses"], [A, B, C, A])
        self.assertEqual(report["statistics"]["transaction_count"], 3)
        self.assertEqual(circular(graph, window_seconds=120)["events"], [])

    def test_circular_numeric_string_limits_match_integer_limits(self):
        graph = build(dataset([tx(1, A, B), tx(2, B, A)]))
        for nodes, edges in ((2, 2), (1, 2), (2, 1)):
            with self.subTest(nodes=nodes, edges=edges):
                self.assertEqual(
                    circular(graph, max_nodes=str(nodes), max_edges=str(edges)),
                    circular(graph, max_nodes=nodes, max_edges=edges),
                )

    def test_repeated_amounts_use_exact_atomic_values(self):
        graph = build(
            dataset([tx(1, value=2**200), tx(2, value=2**200), tx(3, value=2**200 + 1)])
        )
        events = windowed(
            graph, "repeated_amount", window_seconds=300, min_transactions=2
        )["events"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["repeated_value_atomic"], str(2**200))
        self.assertEqual(events[0]["successful_value_atomic"], str(2**201))

    def test_frequency_window_boundary_and_failed_attempts(self):
        graph = build(dataset([tx(1, status="failed"), tx(2)]))
        self.assertEqual(
            windowed(graph, "high_frequency", window_seconds=60, min_transactions=2)[
                "events"
            ],
            [],
        )
        event = windowed(
            graph, "high_frequency", window_seconds=61, min_transactions=2
        )["events"][0]
        self.assertEqual(event["transaction_count"], 2)
        self.assertEqual(event["successful_value_atomic"], "1")

    def test_reactivation_uses_outgoing_activity_not_incoming_dust(self):
        graph = build(dataset([tx(1, A, B), tx(9, C, A), tx(10, A, B)]))
        event = reactivation(graph, inactive_seconds=500)["events"][0]
        self.assertEqual(event["address"], A)
        self.assertEqual(event["inactivity_seconds"], 540)
        self.assertEqual(
            reactivation(build(dataset([tx(1)])), inactive_seconds=1)["events"], []
        )

    def test_failed_outgoing_activity_resets_gap(self):
        graph = build(
            dataset([tx(1, A, B), tx(8, A, B, status="failed"), tx(10, A, B)])
        )
        self.assertEqual(reactivation(graph, inactive_seconds=500)["events"], [])

    def test_absence_requires_complete_unfiltered_coverage(self):
        for graph in (
            build(dataset([tx(1), tx(10)], complete=False)),
            select(build(dataset([tx(1), tx(10)])), status="success"),
            select(build(dataset([tx(1), tx(10)])), min_value_atomic=1),
        ):
            with self.assertRaises(QanError):
                reactivation(graph, inactive_seconds=1)
        graph = build(
            dataset(
                [tx(1, C, A), tx(10, C, A)],
                filters={"addresses": [A], "direction": "any", "status": "any"},
            )
        )
        self.assertEqual(reactivation(graph, inactive_seconds=1)["events"], [])
        with self.assertRaises(QanError):
            reactivation(graph, inactive_seconds=1, addresses=[C])

    def test_activity_increase_and_drop_use_complete_bins(self):
        graph = build(
            dataset(
                [
                    tx(1, D, B),
                    tx(2, A, B, block=2, index=0),
                    tx(3, A, C, block=2, index=1),
                    tx(4, A, B, block=2, index=2),
                    tx(5, D, B, block=5),
                ]
            )
        )
        report = activity_change(
            graph,
            window_seconds=60,
            baseline_windows=1,
            change_factor="2",
            min_transactions=2,
        )
        events = [event for event in report["events"] if event["address"] == A]
        self.assertEqual(
            [event["change"] for event in events], ["increase_from_zero", "decrease"]
        )
        self.assertIsNone(events[0]["ratio_denominator"])
        self.assertEqual(events[1]["current_transaction_count"], 0)

    def test_activity_short_interval_and_explicit_parameters(self):
        graph = build(dataset([tx(1)]))
        report = activity_change(
            graph,
            window_seconds=3600,
            baseline_windows=2,
            change_factor="1.5",
            min_transactions=2,
        )
        self.assertEqual(report["events"], [])
        self.assertIsNone(report["observation_interval"])
        with self.assertRaises(QanError):
            activity_change(
                graph,
                window_seconds=60,
                baseline_windows=1,
                change_factor="1",
                min_transactions=2,
            )

    def test_pattern_resource_boundaries_are_explicit(self):
        graph = build(dataset([tx(1), tx(2), tx(3)]))
        report = windowed(
            graph,
            "high_frequency",
            window_seconds=70,
            min_transactions=2,
            max_windows=1,
        )
        self.assertTrue(report["metadata"]["truncated"])
        report = circular(build(dataset([tx(1, A, B), tx(2, B, A)])), max_nodes=1)
        self.assertTrue(report["metadata"]["truncated"])

    def test_rapid_patterns_reuse_positive_successful_distribution(self):
        graph = build(dataset([tx(1, A, B), tx(2, A, C), tx(3, A, D, status="failed")]))
        report = rapid(
            graph,
            direction="outgoing",
            window_seconds=300,
            min_counterparties=2,
            min_value_atomic=0,
        )
        self.assertEqual(report["metadata"]["analysis"], "pattern:rapid_dispersion")
        self.assertEqual(report["events"][0]["transaction_count"], 2)
