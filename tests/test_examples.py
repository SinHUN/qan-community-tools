"""Executable checks for the distributed offline examples."""

import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from qan_tools.cli import main
from qan_tools.graph_io import read_graph

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class ExampleTests(unittest.TestCase):
    def test_synthetic_commands_are_reproducible(self):
        source = str(EXAMPLES / "synthetic-transactions.json")
        address = "0x" + "a" * 40
        queries = [
            [
                "build",
                "--format",
                "html",
                "--labels",
                str(EXAMPLES / "synthetic-labels.json"),
            ],
            ["build", "--format", "graphml"],
            ["build", "--format", "gexf"],
            ["build", "--format", "dot"],
            ["trace", "--start-address", address, "--max-depth", "2"],
            [
                "dispersion",
                "--window-seconds",
                "180",
                "--min-counterparties",
                "2",
                "--max-depth",
                "2",
            ],
            [
                "consolidation",
                "--window-seconds",
                "180",
                "--min-counterparties",
                "2",
                "--max-depth",
                "1",
            ],
            [
                "exposure",
                "--reference",
                address,
                "--direction",
                "outgoing",
                "--max-depth",
                "2",
            ],
            ["patterns", "--kind", "circular", "--max-depth", "3"],
        ]
        with tempfile.TemporaryDirectory() as directory:
            for number, query in enumerate(queries):
                output = Path(directory) / f"result-{number}"
                with (
                    self.subTest(query=query),
                    redirect_stdout(StringIO()),
                    redirect_stderr(StringIO()),
                ):
                    code = main(
                        ["graph", *query, "--input", source, "--output", str(output)]
                    )
                    self.assertEqual(code, 0)
                    self.assertGreater(output.stat().st_size, 0)
            self.assertTrue(
                json.loads((Path(directory) / "result-8").read_text())["events"]
            )

    def test_recorded_samples_keep_exact_values_and_scope(self):
        graph = read_graph(EXAMPLES / "testnet-1352807.json")
        self.assertEqual(len(graph.transactions), 1)
        self.assertEqual(graph.transactions[0]["fee_atomic"], "96532450337863575")
        graph = read_graph(EXAMPLES / "testnet-path.json")
        self.assertEqual(len(graph.transactions), 2)
        self.assertEqual(graph.metadata["analysis"], "paths")
        self.assertTrue(graph.metadata["search_complete"])
        self.assertEqual(len(graph.metadata["dataset"]["scanned_blocks"]), 42)
