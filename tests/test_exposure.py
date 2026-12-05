"""Reference address relationships retain direction, time and user annotations."""

import unittest

from qan_tools.exposure import analyze
from qan_tools.graph import build
from tests.graph_helpers import A, B, C, D, dataset, tx


class ExposureTests(unittest.TestCase):
    def test_direct_and_multihop_reference_relationships(self):
        graph = build(
            dataset([tx(1, A, B), tx(2, B, C)]),
            labels={A: {"label": "Reference", "category": "research"}},
        )
        report = analyze(graph, [A], subjects=[C], direction="outgoing")
        entry = report["relationships"][0]
        self.assertEqual(entry["minimum_depth"], 2)
        self.assertEqual(entry["direction"], "outgoing")
        self.assertEqual(entry["transaction_count"], 2)
        self.assertEqual(report["references"][0]["label"], "Reference")

    def test_incoming_paths_and_static_option(self):
        graph = build(dataset([tx(1, B, C), tx(2, A, B)]))
        self.assertEqual(
            analyze(graph, [A], subjects=[C], direction="outgoing")["relationships"], []
        )
        self.assertEqual(
            analyze(
                graph, [A], subjects=[C], direction="outgoing", chronological=False
            )["relationships"][0]["minimum_depth"],
            2,
        )
        self.assertEqual(
            analyze(graph, [C], subjects=[B], direction="incoming")["relationships"][0][
                "direction"
            ],
            "incoming",
        )

    def test_multiple_references_do_not_double_count_transactions(self):
        graph = build(dataset([tx(1, A, B), tx(2, B, C)]))
        report = analyze(graph, [A, B, A], direction="outgoing")
        self.assertEqual(report["statistics"]["transaction_count"], 2)
        self.assertEqual(report["statistics"]["successful_value_atomic"], "2")

    def test_unobserved_reference_retains_supplied_label_without_activity_claim(self):
        graph = build(dataset([tx(1)]))
        report = analyze(
            graph, [D], reference_labels={D: {"label": "Analyst reference"}}
        )
        self.assertEqual(report["references_without_selected_activity"], [D])
        self.assertFalse(report["references"][0]["selected_activity"])
        self.assertEqual(report["references"][0]["label"], "Analyst reference")

    def test_failed_attempts_are_relationships_not_successful_value(self):
        graph = build(dataset([tx(1, A, B, status="failed", value=99)]))
        report = analyze(graph, [A], direction="outgoing")
        self.assertEqual(len(report["relationships"]), 1)
        self.assertEqual(report["statistics"]["successful_value_atomic"], "0")

    def test_global_path_budget_and_partial_source(self):
        graph = build(dataset([tx(1), tx(2, B, C)], complete=False))
        report = analyze(graph, [A, B], direction="outgoing", max_paths=1)
        self.assertFalse(report["metadata"]["search_complete"])
        self.assertFalse(report["metadata"]["dataset"]["complete"])

    def test_exact_budget_does_not_hide_unexamined_references(self):
        report = analyze(build(dataset([tx(1)])), [A, B], direction="both", max_paths=1)
        self.assertFalse(report["metadata"]["search_complete"])
