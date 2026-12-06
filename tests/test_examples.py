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
    def test_address_investigation_artifacts_are_reproducible(self):
        args = [
            "investigate",
            "--address",
            "0xdb9eb226f658f39a8a998e278f195ea5780fe228",
            "--input",
            str(EXAMPLES / "address-investigation-data.json"),
            "--labels",
            str(EXAMPLES / "testnet-multistep-labels.json"),
            "--window-seconds",
            "30",
            "--max-depth",
            "2",
        ]
        with tempfile.TemporaryDirectory() as directory:
            for name in (
                "address-investigation.json",
                "html/address-investigation.html",
            ):
                expected = EXAMPLES / name
                output = Path(directory) / expected.name
                with redirect_stderr(StringIO()) as stderr:
                    self.assertEqual(main([*args, "--output", str(output)]), 2)
                self.assertIn("incomplete source transactions", stderr.getvalue())
                self.assertEqual(
                    output.read_text(encoding="utf-8"),
                    expected.read_text(encoding="utf-8"),
                )
            report = json.loads(
                (Path(directory) / "address-investigation.json").read_text(
                    encoding="utf-8"
                )
            )
        coverage = report["coverage"]
        self.assertEqual(coverage["scanned_ranges"], [[3072781, 3072791]])
        self.assertTrue(coverage["complete_collection"])
        self.assertFalse(coverage["source_truncated"])
        self.assertTrue(coverage["source_rows_omitted"])
        self.assertTrue(coverage["selected_transactions"])
        self.assertEqual(coverage["source_transaction_count"], 47)
        self.assertEqual(report["graph"]["metadata"]["dataset"]["result_count"], 240)
        for pattern in ("reactivation", "activity_change"):
            self.assertEqual(
                report["patterns"][pattern]["unavailable"],
                "Requires complete outgoing coverage",
            )
        self.assertEqual(report["activity"]["transaction_count"], 27)
        self.assertEqual(report["activity"]["zero_value_count"], 3)
        self.assertEqual(
            report["activity"]["successful_outgoing_value_atomic"], "11500000000000000"
        )
        self.assertEqual(report["graph"]["metadata"]["transaction_count"], 42)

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

    def test_recorded_flow_visual_commands_and_bundled_artifacts(self):
        source = EXAMPLES / "testnet-flow.json"
        labels = str(EXAMPLES / "testnet-flow-labels.json")
        graph = read_graph(source)
        recorded = json.loads(source.read_text(encoding="utf-8"))
        focal = "0xdb9eb226f658f39a8a998e278f195ea5780fe228"
        destination = "0x3f56f075484b2a85bc556b03120157d05d2ecb66"
        self.assertEqual(len(graph.nodes), 5)
        self.assertEqual(len(graph.transactions), 6)
        self.assertEqual(len(recorded["paths"]), 3)
        self.assertEqual(len(graph.metadata["dataset"]["scanned_blocks"]), 42)
        self.assertEqual(graph.metadata["dataset"]["result_count"], 976)
        self.assertEqual(
            {row["block_number"] for row in graph.transactions},
            {3072788, 3072789, 3072791},
        )
        self.assertTrue(
            all(
                row["status"] == "success" and row["value_atomic"] == "500000000000000"
                for row in graph.transactions
            )
        )
        for path in recorded["paths"]:
            self.assertEqual(path["depth"], 2)
            self.assertEqual(path["addresses"][0], focal)
            self.assertEqual(path["addresses"][-1], destination)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def run(action, name, *options, input_path=source):
                output = root / name
                with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                    code = main(
                        [
                            "graph",
                            action,
                            "--input",
                            str(input_path),
                            "--output",
                            str(output),
                            *options,
                        ]
                    )
                self.assertEqual(code, 0, (action, options))
                return output

            def html(input_path, name):
                output = run(
                    "build",
                    name,
                    "--labels",
                    labels,
                    "--format",
                    "html",
                    input_path=input_path,
                )
                self.assertEqual(
                    output.read_text(encoding="utf-8"),
                    (EXAMPLES / "html" / name).read_text(encoding="utf-8"),
                    "Regenerate the bundled HTML using its documented command",
                )

            html(source, "testnet-flow.html")
            for kind in ("dispersion", "consolidation"):
                output = run(
                    kind,
                    kind + ".json",
                    "--window-seconds",
                    "30",
                    "--min-counterparties",
                    "3",
                    "--max-depth",
                    "1",
                )
                report = json.loads(output.read_text())
                self.assertEqual(len(report["events"]), 1)
                self.assertEqual(len(report["transactions"]), 3)
                self.assertEqual(
                    report["events"][0]["successful_value_atomic"], "1500000000000000"
                )
                html(output, kind + ".html")
            traced = run(
                "trace",
                "trace.json",
                "--start-address",
                focal,
                "--direction",
                "outgoing",
                "--max-depth",
                "2",
            )
            trace = json.loads(traced.read_text())
            self.assertEqual(len(trace["transactions"]), 6)
            two_hop = run(
                "dispersion",
                "two-hop.json",
                "--window-seconds",
                "30",
                "--min-counterparties",
                "3",
                "--max-depth",
                "2",
            )
            event = json.loads(two_hop.read_text())["events"][0]
            self.assertEqual(event["successful_value_atomic"], "3000000000000000")
            self.assertEqual(len(event["subsequent_consolidations"]), 1)
            self.assertEqual(
                event["subsequent_consolidations"][0]["destination"], destination
            )
