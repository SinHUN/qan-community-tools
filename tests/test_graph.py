"""Graph identity, coverage, exact arithmetic and deterministic construction."""

import unittest
from copy import deepcopy

import networkx as nx

from qan_tools.core.errors import QanError
from qan_tools.graph import build, follows, select
from tests.graph_helpers import A, B, C, dataset, tx


class GraphTests(unittest.TestCase):
    def test_parallel_transactions_remain_distinct(self):
        graph = build(dataset([tx(1), tx(2)]))
        network = graph.to_networkx()
        self.assertIsInstance(network, nx.MultiDiGraph)
        self.assertEqual(network.number_of_edges(A, B), 2)
        self.assertEqual(
            set(network[A][B]), {tx(1)["transaction_hash"], tx(2)["transaction_hash"]}
        )

    def test_duplicate_prevention_and_conflicts(self):
        first = tx(1)
        self.assertEqual(len(build(dataset([first, deepcopy(first)])).transactions), 1)
        with self.assertRaises(QanError):
            build(
                dataset(
                    [
                        first,
                        dict(
                            first, value_atomic="2", value_native="0.000000000000000002"
                        ),
                    ]
                )
            )

    def test_aggregate_preserves_exact_values_and_status(self):
        value = 2**256 - 1
        graph = build(
            dataset(
                [
                    tx(1, value=value),
                    tx(2, value=value),
                    tx(3, value=value, status="failed"),
                    tx(4, status=None, fee=None),
                ]
            )
        )
        edge = graph.aggregate()[0]
        self.assertEqual(edge["successful_value_atomic"], str(value * 2))
        self.assertEqual(edge["requested_value_atomic"], str(value * 3 + 1))
        self.assertEqual(
            (edge["success_count"], edge["failed_count"], edge["unknown_count"]),
            (2, 1, 1),
        )
        self.assertEqual(edge["unknown_fee_count"], 1)
        self.assertEqual(len(graph.to_networkx(aggregated=True).edges), 1)

    def test_failed_value_never_becomes_successful_value(self):
        row = build(dataset([tx(1, status="failed", value=999)])).transactions[0]
        self.assertEqual(row["value_atomic"], "999")
        self.assertIsNone(row["successful_value_atomic"])

    def test_creation_and_unresolved_destination_are_preserved(self):
        graph = build(
            dataset(
                [
                    tx(1, recipient=None, created=C),
                    tx(2, recipient=None, status="failed"),
                ]
            )
        )
        self.assertEqual(graph.transactions[0]["target"], C)
        self.assertEqual(
            next(node for node in graph.nodes if node["address"] == C)["kind"],
            "contract",
        )
        self.assertEqual(graph.metadata["edge_count"], 1)
        self.assertEqual(
            graph.metadata["unresolved_transaction_hashes"], [tx(2)["transaction_hash"]]
        )
        self.assertNotIn(None, graph.to_networkx())

    def test_labels_are_explicit_and_unobserved_labels_do_not_add_nodes(self):
        graph = build(
            dataset([tx(1)]),
            labels={
                A: {"label": "Research <A>", "category": "reference"},
                C: {"label": "Elsewhere"},
            },
        )
        self.assertEqual(graph.nodes[0]["label"], "Research <A>")
        self.assertEqual(graph.nodes[0]["label_source"], "analyst")
        self.assertEqual(graph.metadata["unmatched_label_addresses"], [C])
        self.assertEqual(len(graph.nodes), 2)

    def test_deterministic_order_and_input_immutability(self):
        rows = [tx(2), tx(1)]
        original = deepcopy(rows)
        left = build(dataset(rows))
        right = build(dataset(list(reversed(rows))))
        self.assertEqual(left, right)
        self.assertEqual(rows, original)

    def test_coverage_and_partial_data(self):
        source = dataset([tx(1)], complete=False)
        source.metadata["missing_receipts"] = [tx(1)["transaction_hash"]]
        self.assertFalse(build(source).metadata["dataset"]["complete"])
        for mutate in (
            lambda data: data.metadata.update(chain_id=1),
            lambda data: data.metadata.update(scanned_blocks=[]),
            lambda data: data.metadata.update(missing_receipts=["missing"]),
        ):
            source = dataset([tx(1)])
            mutate(source)
            with self.assertRaises(QanError):
                build(source)

    def test_conflicting_block_identity_and_index(self):
        with self.assertRaises(QanError):
            build(dataset([tx(1, block=1), tx(2, block=1)]))
        with self.assertRaises(QanError):
            build(
                dataset(
                    [tx(1), dict(tx(2, block=1, index=1), block_hash="0x" + "f" * 64)]
                )
            )

    def test_limits_fail_without_silently_truncating(self):
        for options in ({"max_nodes": 1}, {"max_transactions": 1}, {"max_nodes": 0}):
            with self.subTest(options=options), self.assertRaises(QanError):
                build(dataset([tx(1), tx(2)]), **options)

    def test_half_open_dates_and_inclusive_blocks(self):
        graph = build(dataset([tx(1), tx(2), tx(3)]))
        result = select(
            graph,
            from_time=tx(1)["timestamp_utc"],
            to_time=tx(3)["timestamp_utc"],
            from_block=2,
        )
        self.assertEqual([row["block_number"] for row in result.transactions], [2])
        self.assertEqual(result.metadata["dataset"], graph.metadata["dataset"])

    def test_order_does_not_invent_unknown_same_block_indices(self):
        early = tx(1, block=1, index=0)
        late = tx(2, block=1, index=1)
        self.assertTrue(follows(early, late))
        self.assertFalse(follows(late, early))
        self.assertFalse(follows(dict(early, transaction_index=None), late))
        self.assertTrue(follows(dict(early, transaction_index=None), tx(3)))

    def test_value_and_fee_inconsistencies_are_rejected(self):
        for row in (
            dict(tx(1), value_native="1.0"),
            dict(tx(1), fee_atomic="999"),
            dict(tx(1), value_atomic=1.5),
        ):
            with self.subTest(row=row), self.assertRaises(QanError):
                build(dataset([row]))

    def test_asset_coverage_and_xml_text_validation(self):
        for changes in (
            {"native_decimals": 6},
            {"scanned_blocks": [1, 1]},
            {"requested_range": None},
        ):
            source = dataset([tx(1)])
            source.metadata.update(changes)
            with self.subTest(changes=changes), self.assertRaises(QanError):
                build(source)
        with self.assertRaises(QanError):
            build(dataset([dict(tx(1), asset_id="token:unavailable")]))
        for text in ("invalid\ud800", "invalid\uffff", "invalid\x00"):
            with self.subTest(text=repr(text)), self.assertRaises(QanError):
                build(dataset([tx(1)]), labels={A: {"label": text}})
