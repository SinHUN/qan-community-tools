"""Interoperability and exact-value round trips for local graph artifacts."""

import csv
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import networkx as nx

from qan_tools.cli import main
from qan_tools.core.errors import QanError
from qan_tools.flow import trace
from qan_tools.graph import TransactionGraph, build, select
from qan_tools.graph_io import (
    read_graph,
    read_json,
    write_csv_tables,
    write_dot,
    write_gexf,
    write_graph_json,
    write_graphml,
)
from qan_tools.transactions import write_json
from tests.graph_helpers import A, B, C, dataset, tx


class GraphExportTests(unittest.TestCase):
    def test_gexf_round_trip_preserves_parallel_hashes_and_exact_values(self):
        graph = build(dataset([tx(1, value=2**256 - 1), tx(2), tx(3, recipient=None)]))
        first, second = StringIO(), StringIO()
        write_gexf(graph, first)
        write_gexf(graph, second)
        self.assertEqual(first.getvalue(), second.getvalue())
        parsed = nx.read_gexf(StringIO(first.getvalue()))
        self.assertEqual(parsed.number_of_edges(A, B), 2)
        attrs = next(
            attrs
            for _, _, attrs in parsed.edges(data=True)
            if attrs["transaction_hash"] == tx(1)["transaction_hash"]
        )
        self.assertEqual(attrs["value_atomic"], str(2**256 - 1))
        self.assertEqual(attrs["id"], tx(1)["transaction_hash"])
        root = ET.fromstring(first.getvalue())
        description = root.find("{*}meta/{*}description")
        provenance = json.loads(description.text)
        self.assertEqual(provenance["metadata_json"]["dataset"]["chain_id"], 1121)
        self.assertEqual(len(provenance["unresolved_transactions_json"]), 1)
        aggregate = StringIO()
        write_gexf(graph, aggregate, aggregated=True)
        parsed = nx.read_gexf(StringIO(aggregate.getvalue()))
        self.assertEqual(parsed[A][B]["transaction_count"], 2)
        self.assertEqual(parsed[A][B]["successful_value_atomic"], str(2**256))

    def test_dot_escapes_attributes_and_preserves_parallel_edges(self):
        graph = build(
            dataset([tx(1), tx(2)]),
            labels={A: {"label": 'Quoted "label"\\path\nnext Café'}},
        )
        output = StringIO()
        write_dot(graph, output)
        content = output.getvalue()
        self.assertTrue(content.startswith("digraph transactions {"))
        self.assertEqual(content.count(f'"{A}" -> "{B}"'), 2)
        self.assertIn(
            json.dumps('Quoted "label"\\path\nnext Café', ensure_ascii=False), content
        )
        self.assertIn(tx(1)["transaction_hash"], content)
        self.assertIn("metadata_json", content)

    def test_import_node_types_limits_and_invalid_nodes(self):
        graph = build(dataset([tx(1)]))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "graph.json"
            data = {
                "metadata": graph.metadata,
                "transactions": list(graph.transactions),
                "nodes": [{"address": C, "kind": "contract"}],
            }
            path.write_text(json.dumps(data))
            recovered = read_graph(path)
            self.assertEqual(recovered.nodes[-1]["kind"], "contract")
            with self.assertRaises(QanError):
                read_graph(path, max_nodes=2)
            data["nodes"] = None
            path.write_text(json.dumps(data))
            with self.assertRaises(QanError):
                read_graph(path)
            for value in (0, -1, True):
                with self.assertRaises(QanError):
                    read_json(path, max_bytes=value)

    def test_graphml_networkx_round_trip_keeps_parallel_edges_and_big_amounts(self):
        value = 2**256 - 1
        graph = build(
            dataset(
                [
                    tx(1, value=value),
                    tx(2, value=value),
                    tx(3, recipient=None, status="failed"),
                ]
            )
        )
        stream = StringIO()
        write_graphml(graph, stream)
        parsed = nx.parse_graphml(stream.getvalue(), force_multigraph=True)
        self.assertEqual(parsed.number_of_edges(A, B), 2)
        self.assertEqual(
            parsed[A][B][tx(1)["transaction_hash"]]["value_atomic"], str(value)
        )
        self.assertEqual(
            len(json.loads(parsed.graph["unresolved_transactions_json"])), 1
        )
        self.assertEqual(
            json.loads(parsed.graph["metadata_json"])["dataset"]["chain_id"], 1121
        )

    def test_aggregate_xml_retains_hashes_and_exact_sums(self):
        graph = build(dataset([tx(1, value=2**200), tx(2, value=2**200)]))
        stream = StringIO()
        with patch.object(
            TransactionGraph,
            "aggregate",
            autospec=True,
            side_effect=TransactionGraph.aggregate,
        ) as aggregate:
            write_graphml(graph, stream, aggregated=True)
        aggregate.assert_called_once_with(graph)
        parsed = nx.parse_graphml(stream.getvalue())
        self.assertEqual(parsed[A][B]["successful_value_atomic"], str(2**201))
        self.assertEqual(len(json.loads(parsed[A][B]["transaction_hashes"])), 2)

    def test_json_round_trip_and_analysis_provenance(self):
        graph = build(
            dataset([tx(1), tx(2, B, A)]),
            labels={A: {"label": "Analyst", "category": "reference"}},
        )
        report = trace(graph, start_address=A, max_paths=1)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "graph.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            recovered = read_graph(path)
            self.assertTrue(recovered.metadata["source_truncated"])
            self.assertEqual(recovered.nodes[0]["label"], "Analyst")
            path.write_text("", encoding="utf-8")
            with path.open("w", encoding="utf-8") as stream:
                write_graph_json(graph, stream, aggregated=True)
            recovered = read_graph(path)
            self.assertEqual(recovered.transactions, graph.transactions)

    def test_isolated_trace_seed_is_preserved_in_json(self):
        graph = build(dataset([tx(1, value=0)]))
        report = trace(graph, start_address=A)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trace.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(read_graph(path).nodes[0]["address"], A)
            self.assertEqual(select(read_graph(path)).nodes[0]["address"], A)

    def test_csv_quotes_labels_and_preserves_nulls(self):
        graph = build(
            dataset([tx(1), tx(2, recipient=None, status="failed")]),
            labels={A: {"label": 'A, "quoted"\nlabel'}},
        )
        nodes, edges, unresolved = StringIO(), StringIO(), StringIO()
        write_csv_tables(graph, nodes, edges, unresolved)
        self.assertEqual(
            list(csv.DictReader(StringIO(nodes.getvalue())))[0]["label"],
            'A, "quoted"\nlabel',
        )
        self.assertEqual(
            list(csv.DictReader(StringIO(edges.getvalue())))[0]["value_atomic"], "1"
        )
        self.assertEqual(
            list(csv.DictReader(StringIO(unresolved.getvalue())))[0]["recipient"], ""
        )

    def test_empty_graph_formats_and_deterministic_xml(self):
        graph = build(dataset([]))
        first, second = StringIO(), StringIO()
        write_graphml(graph, first)
        write_graphml(graph, second)
        self.assertEqual(first.getvalue(), second.getvalue())
        self.assertEqual(nx.parse_graphml(first.getvalue()).number_of_nodes(), 0)
        nodes, edges, unresolved = StringIO(), StringIO(), StringIO()
        write_csv_tables(graph, nodes, edges, unresolved)
        self.assertTrue(edges.getvalue().startswith("source,target"))

    def test_cli_build_and_csv_sidecar(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "input.json"
            with source.open("w", encoding="utf-8") as stream:
                write_json(dataset([tx(1)]), stream)
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                code = main(
                    [
                        "graph",
                        "build",
                        "--input",
                        str(source),
                        "--format",
                        "csv",
                        "--output",
                        str(root / "graph"),
                    ]
                )
            self.assertEqual(code, 0)
            self.assertTrue((root / "graph.edges.csv").exists())
            self.assertNotIn(
                "output_write_pending",
                json.loads((root / "graph.metadata.json").read_text()),
            )

    def test_aggregated_csv_reuses_edges_for_the_sidecar(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "input.json"
            with source.open("w", encoding="utf-8") as stream:
                write_json(dataset([tx(1), tx(2)]), stream)
            with (
                redirect_stdout(StringIO()),
                redirect_stderr(StringIO()),
                patch.object(
                    TransactionGraph,
                    "aggregate",
                    autospec=True,
                    side_effect=TransactionGraph.aggregate,
                ) as aggregate,
            ):
                code = main(
                    [
                        "graph",
                        "build",
                        "--input",
                        str(source),
                        "--format",
                        "csv",
                        "--aggregate",
                        "--output",
                        str(root / "graph"),
                    ]
                )
            self.assertEqual(code, 0)
            aggregate.assert_called_once()
            with (root / "graph.edges.csv").open(
                newline="", encoding="utf-8"
            ) as stream:
                edges = list(csv.DictReader(stream))
            metadata = json.loads((root / "graph.metadata.json").read_text())
            self.assertEqual(metadata["edge_count"], len(edges))
            self.assertEqual(metadata["individual_edge_count"], 2)
            self.assertEqual(edges[0]["transaction_count"], "2")

    def test_invalid_json_and_input_size_are_explicit_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.json"
            for content in ("[]", '{"amount":NaN}', "broken"):
                source.write_text(content)
                with self.assertRaises(QanError):
                    read_json(source)
            source.write_text('{"valid":true}')
            with self.assertRaises(QanError):
                read_json(source, max_bytes=3)
