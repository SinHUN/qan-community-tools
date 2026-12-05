"""Established topology metrics and bounded temporal path semantics."""

import unittest

from qan_tools.core.errors import QanError
from qan_tools.graph import build
from qan_tools.relationships import (
    centrality,
    common_counterparties,
    components,
    frequency,
    paths,
)
from tests.graph_helpers import A, B, C, D, E, dataset, tx


class RelationshipTests(unittest.TestCase):
    def test_directed_shortest_path(self):
        graph = build(dataset([tx(1, A, B), tx(2, B, C), tx(3, A, C)]))
        report = paths(graph, A, C, shortest=True)
        self.assertEqual(report["paths"][0]["addresses"], [A, C])
        self.assertFalse(paths(graph, C, A, shortest=True)["found"])
        self.assertTrue(paths(graph, A, A, shortest=True)["found"])
        self.assertEqual(paths(graph, A, A)["nodes"][0]["address"], A)

    def test_chronological_shortest_differs_from_static_path(self):
        graph = build(dataset([tx(1, B, C), tx(2, A, B)]))
        self.assertTrue(paths(graph, A, C, shortest=True)["found"])
        self.assertFalse(paths(graph, A, C, shortest=True, chronological=True)["found"])

    def test_parallel_transaction_paths_and_depth_boundary(self):
        graph = build(dataset([tx(1, A, B), tx(2, A, B), tx(3, B, C)]))
        self.assertEqual(len(paths(graph, A, C, max_depth=2)["paths"]), 2)
        self.assertFalse(paths(graph, A, C, max_depth=1)["found"])

    def test_common_counterparties_are_directional(self):
        graph = build(dataset([tx(1, A, C), tx(2, B, C), tx(3, D, A), tx(4, D, B)]))
        self.assertEqual(
            common_counterparties(graph, [A, B], direction="outgoing")[
                "counterparties"
            ],
            [C],
        )
        self.assertEqual(
            common_counterparties(graph, [A, B], direction="incoming")[
                "counterparties"
            ],
            [D],
        )

    def test_weak_and_strong_components(self):
        graph = build(dataset([tx(1, A, B), tx(2, B, A), tx(3, B, C), tx(4, D, E)]))
        self.assertEqual(components(graph)["components"], [[A, B, C], [D, E]])
        self.assertIn([A, B], components(graph, kind="strong")["components"])

    def test_centrality_uses_binary_projection_and_deterministic_sampling(self):
        graph = build(dataset([tx(1, A, B), tx(2, A, B), tx(3, B, C), tx(4, A, A)]))
        values = {
            row["address"]: row["value"]
            for row in centrality(graph, metric="out_degree")["metrics"]
        }
        self.assertEqual(values[A], 0.5)
        self.assertEqual(
            centrality(graph, metric="betweenness", sample_size=2),
            centrality(graph, metric="betweenness", sample_size=2),
        )
        with self.assertRaises(QanError):
            centrality(graph, metric="betweenness", max_exact_nodes=1)

    def test_frequency_values_statuses_and_temporal_bins(self):
        graph = build(
            dataset(
                [
                    tx(1, A, B, value=2**200),
                    tx(2, A, B, value=2**200),
                    tx(3, B, C, status="failed"),
                ]
            )
        )
        report = frequency(graph, focus=A, direction="outgoing", bucket_seconds=120)
        self.assertEqual(
            report["relationships"][0]["successful_value_atomic"], str(2**201)
        )
        self.assertEqual(
            sum(bucket["transaction_count"] for bucket in report["time_buckets"]), 2
        )
        with self.assertRaises(QanError):
            frequency(graph, bucket_seconds=2**100)

    def test_limits_and_source_coverage_remain_visible(self):
        graph = build(dataset([tx(1, A, B), tx(2, B, C)], complete=False))
        report = paths(graph, A, C, max_paths=1)
        self.assertFalse(report["metadata"]["search_complete"])
        self.assertFalse(report["metadata"]["dataset"]["complete"])

    def test_temporal_shortest_stops_after_first_breadth_first_match(self):
        graph = build(
            dataset([tx(1, A, B), tx(2, B, C), tx(3, C, D), tx(4, D, E), tx(5, E, A)])
        )
        report = paths(
            graph, A, C, shortest=True, chronological=True, max_paths=2, max_depth=5
        )
        self.assertTrue(report["found"])
        self.assertTrue(report["metadata"]["search_complete"])
        self.assertEqual(report["paths"][0]["addresses"], [A, B, C])
