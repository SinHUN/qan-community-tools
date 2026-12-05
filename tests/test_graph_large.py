"""Bounded traversal and exact aggregation on reproducible larger inputs."""

import unittest

from qan_tools.core.errors import QanError
from qan_tools.flow import trace
from qan_tools.graph import build
from qan_tools.relationships import centrality, components
from tests.graph_helpers import A, B, dataset, tx


class LargeGraphTests(unittest.TestCase):
    def test_ten_thousand_parallel_transactions_keep_exact_totals_and_budgets(self):
        count, value = 10000, 2**200 + 1
        rows = [
            tx(number, value=value, block=1, index=number - 1)
            for number in range(1, count + 1)
        ]
        graph = build(dataset(rows))
        self.assertEqual(graph.to_networkx().number_of_edges(A, B), count)
        self.assertEqual(
            graph.aggregate()[0]["successful_value_atomic"], str(count * value)
        )
        report = trace(graph, start_address=A, max_paths=13)
        self.assertEqual(len(report["transactions"]), 13)
        self.assertEqual(report["metadata"]["truncation_reasons"], ["max_paths"])
        self.assertEqual(
            report["statistics"]["successful_value_atomic"], str(13 * value)
        )

    def test_long_chain_stops_at_depth_and_exact_centrality_guard(self):
        addresses = ["0x" + f"{number:040x}" for number in range(5001)]
        rows = [
            tx(number + 1, addresses[number], addresses[number + 1])
            for number in range(5000)
        ]
        graph = build(dataset(rows))
        report = trace(graph, start_address=addresses[0], max_depth=10)
        self.assertEqual(len(report["transactions"]), 10)
        self.assertEqual(len(report["addresses"]), 11)
        self.assertTrue(report["metadata"]["depth_limited"])
        self.assertTrue(report["metadata"]["search_complete"])
        self.assertEqual(len(components(graph)["components"]), 1)
        with self.assertRaises(QanError):
            centrality(graph, metric="betweenness")
