"""Explicitly opt-in, bounded verification; skipped in ordinary offline CI."""

import os
import tempfile
import unittest
from pathlib import Path

from qan_tools.core.cache import Cache
from qan_tools.core.client import Client
from qan_tools.transactions import collect


@unittest.skipUnless(
    os.environ.get("QAN_TOOLS_LIVE") == "1", "set QAN_TOOLS_LIVE=1 to query TestNet"
)
class LiveTests(unittest.TestCase):
    def test_recorded_nonempty_block_against_current_api(self):
        client = Client()
        with tempfile.TemporaryDirectory() as directory:
            with Cache(
                Path(directory) / "live.sqlite3",
                {"rpc_url": client.base_url, "chain_id": 1121},
            ) as cache:
                result = collect(client, cache, from_block=4262098, to_block=4262098)
        self.assertTrue(result.metadata["complete"], result.metadata)
        self.assertEqual(len(result.transactions), 4)
        row = result.transactions[0]
        self.assertEqual(
            row["transaction_hash"],
            "0x3cdbb5ee93da5a02179a64589b0cc667431426690580672baf3e6b1e04799450",
        )
        self.assertEqual(row["fee_atomic"], "16800000000000")
        self.assertEqual(row["status"], "success")
