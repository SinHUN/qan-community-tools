"""CLI output separation, sidecars and honest exit codes."""

import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from qan_tools.cli import main
from tests.helpers import FakeClient


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.cache = self.directory / "cache.sqlite3"
        self.client = FakeClient()
        self.patch_client = patch(
            "qan_tools.cli_support.Client", return_value=self.client
        )
        self.patch_client.start()
        self.addCleanup(self.patch_client.stop)
        self.stdout, self.stderr = StringIO(), StringIO()

    def invoke(self, *args):
        with redirect_stdout(self.stdout), redirect_stderr(self.stderr):
            return main(["export", "--cache", str(self.cache), *args])

    def test_json_stdout_is_one_parseable_document(self):
        code = self.invoke("--last-blocks", "3", "--format", "json", "--output", "-")
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(self.stdout.getvalue())["transactions"]), 3)
        self.assertIn("complete:", self.stderr.getvalue())
        self.assertNotIn("Block 10/", self.stdout.getvalue())

    def test_csv_file_and_metadata_sidecar(self):
        output = self.directory / "data.csv"
        code = self.invoke("--last-blocks", "3", "--output", str(output))
        self.assertEqual(code, 0)
        self.assertEqual(len(output.read_text().splitlines()), 4)
        metadata = json.loads(Path(str(output) + ".metadata.json").read_text())
        self.assertTrue(metadata["complete"])
        self.assertNotIn("output_write_pending", metadata)

    def test_incomplete_scan_exit_status(self):
        self.client.fail_blocks.add(11)
        code = self.invoke("--last-blocks", "3", "--format", "json", "--output", "-")
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(self.stdout.getvalue())["metadata"]["complete"])
        self.assertIn("INCOMPLETE", self.stderr.getvalue())

    def test_interrupt_and_resume_exit_codes(self):
        self.client.interrupt_at = 11
        self.assertEqual(
            self.invoke("--last-blocks", "3", "--format", "json", "--output", "-"), 130
        )
        self.assertTrue(json.loads(self.stdout.getvalue())["metadata"]["interrupted"])
        self.client.interrupt_at = None
        self.stdout.seek(0)
        self.stdout.truncate()
        self.assertEqual(
            self.invoke("--resume", "--format", "json", "--output", "-"), 0
        )
        self.assertEqual(len(json.loads(self.stdout.getvalue())["transactions"]), 3)

    def test_investigation_resumes_export_cache_and_keeps_stdout_clean(self):
        output = self.directory / "transactions.json"
        recording = self.directory / "recording.json"
        self.assertEqual(
            self.invoke(
                "--last-blocks", "1", "--format", "json", "--output", str(output)
            ),
            0,
        )
        sender = json.loads(output.read_text())["transactions"][0]["sender"]
        with redirect_stdout(self.stdout), redirect_stderr(self.stderr):
            code = main(
                [
                    "investigate",
                    "--cache",
                    str(self.cache),
                    "--address",
                    sender,
                    "--resume",
                    "--no-state",
                    "--record",
                    str(recording),
                    "--format",
                    "json",
                    "--output",
                    "-",
                ]
            )
        self.assertEqual(code, 0)
        self.assertEqual(self.client.receipt_calls, [12])
        self.assertEqual(
            json.loads(self.stdout.getvalue())["overview"]["address"], sender
        )
        self.assertIsNone(json.loads(recording.read_text())["address_state"])
        self.assertIn("1 source transactions", self.stderr.getvalue())

    def test_stdout_csv_requires_sidecar(self):
        self.assertEqual(self.invoke("--last-blocks", "1", "--output", "-"), 1)
        self.assertEqual(self.stdout.getvalue(), "")

    def test_csv_stdout_with_sidecar(self):
        sidecar = self.directory / "metadata.json"
        self.assertEqual(
            self.invoke(
                "--last-blocks", "1", "--output", "-", "--metadata-output", str(sidecar)
            ),
            0,
        )
        self.assertEqual(len(self.stdout.getvalue().splitlines()), 2)
        self.assertTrue(json.loads(sidecar.read_text())["complete"])

    def test_colliding_output_paths_are_rejected(self):
        self.assertEqual(
            self.invoke("--last-blocks", "1", "--output", str(self.cache)), 1
        )
        self.assertFalse(self.client.block_calls)

    def test_file_write_error_leaves_sidecar_incomplete(self):
        output = self.directory / "data.csv"
        with patch("qan_tools.cli.write_csv", side_effect=OSError("disk full")):
            self.assertEqual(
                self.invoke("--last-blocks", "1", "--output", str(output)), 1
            )
        metadata = json.loads(Path(str(output) + ".metadata.json").read_text())
        self.assertFalse(metadata["complete"])
        self.assertTrue(metadata["output_write_pending"])
        self.assertFalse(output.exists())

    def test_missing_output_directory_fails_before_network(self):
        output = self.directory / "missing" / "file.json"
        self.assertEqual(
            self.invoke(
                "--last-blocks", "1", "--format", "json", "--output", str(output)
            ),
            1,
        )
        self.assertFalse(self.client.block_calls)

    def test_resume_rejects_replacement_filters(self):
        self.invoke("--last-blocks", "1", "--format", "json", "--output", "-")
        self.assertEqual(
            self.invoke(
                "--resume",
                "--address",
                "0x" + "a" * 40,
                "--format",
                "json",
                "--output",
                "-",
            ),
            1,
        )

    def invoke_wallet(self, *args):
        with redirect_stdout(self.stdout), redirect_stderr(self.stderr):
            return main(["wallet", "--cache", str(self.cache), *args])

    def test_wallet_cli_reuses_collection_and_reports_self_transfers(self):
        selected = self.client.blocks[10]["Transactions"][0]["From"]
        self.assertEqual(
            self.invoke_wallet(
                "--last-blocks",
                "3",
                "--address",
                selected,
                "--include-transactions",
                "--output",
                "-",
            ),
            0,
        )
        report = json.loads(self.stdout.getvalue())
        self.assertEqual(report["wallets"][0]["counts"]["self"]["success"], 3)
        self.assertEqual(len(report["transactions"]), 3)
        self.assertEqual(self.client.receipt_calls, [10, 11, 12])

    def test_wallet_resume_restores_saved_addresses(self):
        selected = self.client.blocks[10]["Transactions"][0]["From"]
        self.invoke_wallet("--last-blocks", "3", "--address", selected, "--output", "-")
        self.stdout.seek(0)
        self.stdout.truncate()
        self.client.receipt_calls.clear()
        self.assertEqual(self.invoke_wallet("--resume", "--output", "-"), 0)
        self.assertEqual(
            json.loads(self.stdout.getvalue())["metadata"]["addresses"], [selected]
        )
        self.assertEqual(self.client.receipt_calls, [])

    def test_wallet_can_analyze_resumed_unfiltered_export(self):
        self.invoke("--last-blocks", "3", "--format", "json", "--output", "-")
        self.stdout.seek(0)
        self.stdout.truncate()
        selected = self.client.blocks[10]["Transactions"][0]["From"]
        self.assertEqual(
            self.invoke_wallet("--resume", "--address", selected, "--output", "-"), 0
        )
        self.assertEqual(
            json.loads(self.stdout.getvalue())["wallets"][0]["transaction_count"], 3
        )

    def test_wallet_receipt_failure_marks_report_incomplete(self):
        self.client.fail_receipts.add(11)
        selected = self.client.blocks[10]["Transactions"][0]["From"]
        self.assertEqual(
            self.invoke_wallet(
                "--last-blocks", "3", "--address", selected, "--output", "-"
            ),
            2,
        )
        report = json.loads(self.stdout.getvalue())
        self.assertFalse(report["metadata"]["complete"])
        self.assertEqual(report["wallets"][0]["unknown_outgoing_fee_count"], 1)

    def test_wallet_without_addresses_fails_before_network(self):
        self.assertEqual(self.invoke_wallet("--last-blocks", "3", "--output", "-"), 1)
        self.assertFalse(self.client.block_calls)
