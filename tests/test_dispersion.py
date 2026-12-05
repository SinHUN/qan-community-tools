"""Exact-value, time-windowed distribution and consolidation structures."""

import unittest

from qan_tools.dispersion import analyze
from qan_tools.graph import build
from tests.graph_helpers import A, B, C, D, E, dataset, tx


class DispersionTests(unittest.TestCase):
    def test_direct_distribution_values_and_unique_recipients(self):
        graph = build(
            dataset(
                [
                    tx(1, A, B, value=2**200),
                    tx(2, A, C, value=2**200),
                    tx(3, A, B, value=1),
                ]
            )
        )
        event = analyze(graph, window_seconds=300, min_counterparties=2)["events"][0]
        self.assertEqual(event["counterparties"], [B, C])
        self.assertEqual(event["successful_value_atomic"], str(2**201 + 1))
        self.assertEqual(event["transaction_count"], 3)

    def test_consolidation_and_failed_or_self_exclusions(self):
        graph = build(
            dataset(
                [tx(1, B, A), tx(2, C, A), tx(3, D, A, status="failed"), tx(4, A, A)]
            )
        )
        event = analyze(
            graph, window_seconds=300, min_counterparties=2, direction="incoming"
        )["events"][0]
        self.assertEqual(event["sources"], [B, C])
        self.assertEqual(event["transaction_count"], 2)

    def test_window_is_half_open_and_same_time_transactions_are_together(self):
        graph = build(
            dataset(
                [
                    tx(1, A, B, block=1, index=0),
                    tx(2, A, C, block=1, index=1),
                    tx(3, A, D, block=2),
                ]
            )
        )
        events = analyze(graph, window_seconds=60, min_counterparties=2)["events"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["counterparties"], [B, C])

    def test_multilevel_and_subsequent_consolidation(self):
        graph = build(dataset([tx(1, A, B), tx(2, A, C), tx(3, B, D), tx(4, C, D)]))
        report = analyze(graph, window_seconds=300, min_counterparties=2, max_depth=2)
        event = next(event for event in report["events"] if event["focal_address"] == A)
        self.assertEqual(event["graph_depth"], 2)
        self.assertEqual(event["subsequent_consolidations"][0]["destination"], D)
        self.assertEqual(
            event["subsequent_consolidations"][0]["first_hop_sources"], [B, C]
        )
        self.assertEqual(report["statistics"]["transaction_count"], 4)

    def test_repeated_patterns_use_nonoverlapping_windows(self):
        graph = build(dataset([tx(1, A, B), tx(2, A, C), tx(10, A, B), tx(11, A, C)]))
        report = analyze(graph, window_seconds=180, min_counterparties=2)
        self.assertEqual(report["repeated_patterns"][0]["count"], 2)

    def test_interleaved_counterparty_sets_have_independent_repeat_windows(self):
        graph = build(
            dataset(
                [
                    tx(index, A, recipient)
                    for index, recipient in enumerate([B, C, D, B, C, D], 1)
                ]
            )
        )
        report = analyze(graph, window_seconds=120, min_counterparties=2)
        repeated = {
            tuple(pattern["counterparties"]): pattern["count"]
            for pattern in report["repeated_patterns"]
        }
        self.assertEqual(repeated[(B, C)], 2)
        self.assertEqual(repeated[(C, D)], 2)

    def test_result_and_window_limits_are_visible(self):
        graph = build(dataset([tx(1, A, B), tx(2, A, C), tx(3, D, B), tx(4, D, C)]))
        report = analyze(graph, window_seconds=300, min_counterparties=2, max_results=1)
        self.assertTrue(report["metadata"]["truncated"])
        report = analyze(
            graph, window_seconds=300, min_counterparties=2, max_window_transactions=1
        )
        self.assertIn(
            "max_window_transactions", report["metadata"]["truncation_reasons"]
        )

    def test_numeric_string_limits_match_integer_limits(self):
        graph = build(dataset([tx(1, A, B), tx(2, A, C)]))
        for nodes, edges in ((3, 2), (2, 2), (3, 1)):
            with self.subTest(nodes=nodes, edges=edges):
                options = dict(window_seconds=300, min_counterparties=2)
                self.assertEqual(
                    analyze(
                        graph, max_nodes=str(nodes), max_edges=str(edges), **options
                    ),
                    analyze(graph, max_nodes=nodes, max_edges=edges, **options),
                )

    def test_later_window_can_gain_downstream_consolidation(self):
        graph = build(
            dataset(
                [
                    tx(1, A, B),
                    tx(2, A, C),
                    tx(3, A, D),
                    tx(4, C, E, block=4, index=0),
                    tx(5, D, E, block=4, index=1),
                ]
            )
        )
        report = analyze(graph, window_seconds=150, min_counterparties=2, max_depth=2)
        self.assertTrue(
            any(
                event["subsequent_consolidations"]
                for event in report["events"]
                if event["focal_address"] == A
            )
        )
