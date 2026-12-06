import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from qan_tools import exposure, investigation, wallet
from qan_tools.cli import main
from qan_tools.core.cache import Cache
from qan_tools.core.errors import QanError
from qan_tools.graph import build
from qan_tools.graph_io import document, load_graph
from qan_tools.registry import AddressRegistry, load_registry
from qan_tools.transactions import collect, write_csv
from tests.graph_helpers import A, B, C, dataset, tx
from tests.helpers import FakeClient


def entry(value, *, chain_id=1121, label="Fixture entity"):
    return {
        "chain_id": chain_id,
        "address": value,
        "label": label,
        "category": "fixture",
        "source": "Synthetic test evidence",
        "added_date": "2026-01-01",
        "last_reviewed_date": "2026-01-02",
        "notes": '</script><img src=x onerror="alert(1)">',
    }


class RegistryTests(unittest.TestCase):
    def test_normalization_validation_and_deterministic_export(self):
        testnet = entry(A)
        other = entry(A, chain_id=1, label="Other network")
        mixed = dict(testnet, address="0x" + A[2:].upper())
        registry = AddressRegistry([testnet, other, mixed])
        self.assertEqual(registry.document()["entries"], [other, testnet])
        self.assertEqual(registry.lookup(1121, mixed["address"]), testnet)
        self.assertEqual(registry.lookup(1, A), other)
        self.assertIsNone(registry.lookup(2, A))
        with self.assertRaisesRegex(QanError, "Conflicting"):
            AddressRegistry([testnet, dict(mixed, label="Conflict")])
        with self.assertRaisesRegex(QanError, "precedes"):
            AddressRegistry([dict(testnet, last_reviewed_date="2025-12-31")])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "registry.json"
            with path.open("w", encoding="utf-8") as stream:
                registry.write_json(stream)
            self.assertEqual(load_registry(path).document(), registry.document())
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(
                    main(
                        ["registry", "export", "--registry", str(path), "--output", "-"]
                    ),
                    0,
                )
            self.assertEqual(output.getvalue(), path.read_text(encoding="utf-8"))

    def test_graph_reload_override_and_unobserved_labels(self):
        source = dataset([tx(1)])
        registry = AddressRegistry([entry(A), entry(B, chain_id=1), entry(C)])
        graph = build(source, registry=registry)
        self.assertEqual(graph.nodes[0]["label_provenance"], entry(A))
        self.assertEqual(graph.nodes[1]["label"], "")
        self.assertEqual(load_graph(document(graph)).nodes, graph.nodes)
        replaced = load_graph(document(graph), labels={A: {"label": "Analyst"}})
        self.assertEqual(replaced.nodes[0]["label_source"], "analyst")
        self.assertNotIn("label_provenance", replaced.nodes[0])
        references = exposure.analyze(graph, [C], registry=registry)["references"]
        self.assertEqual(references[0]["label_provenance"], entry(C))
        self.assertFalse(references[0]["selected_activity"])
        report = investigation.investigate(source, C, registry=registry)
        self.assertEqual(report["address_labels"][C]["label_provenance"], entry(C))
        self.assertEqual(report["graph"]["nodes"][0]["label"], "Fixture entity")
        html = io.StringIO()
        investigation.write_html(report, html)
        self.assertNotIn(entry(C)["notes"], html.getvalue())
        self.assertIn(r"\u003c/script>", html.getvalue())

    def test_wallet_and_graph_consume_transaction_metadata(self):
        source = dataset([tx(1)])
        registry = AddressRegistry([entry(B)])
        annotations = wallet.analyze(source, [A], registry=registry)["metadata"][
            "address_labels"
        ]
        source.metadata["address_labels"] = annotations
        self.assertEqual(build(source).nodes[1]["label_provenance"], entry(B))
        self.assertEqual(
            wallet.analyze(source, [A])["metadata"]["address_labels"], annotations
        )
        output = io.StringIO()
        with (
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(main(["registry", "export", "--output", "-"]), 0)
        self.assertEqual(json.loads(output.getvalue())["schema_version"], 1)

    def test_collection_applies_labels_without_changing_transaction_columns(self):
        client = FakeClient()
        sender = client.blocks[10]["Transactions"][0]["From"].lower()
        registry = AddressRegistry([entry(sender), entry(C)])
        with (
            tempfile.TemporaryDirectory() as tmp,
            Cache(
                Path(tmp) / "cache.sqlite3",
                {"rpc_url": client.base_url, "chain_id": 1121},
            ) as cache,
        ):
            result = collect(
                client, cache, from_block=10, to_block=10, registry=registry
            )
        self.assertEqual(set(result.metadata["address_labels"]), {sender})
        self.assertEqual(
            result.metadata["address_labels"][sender]["label_provenance"], entry(sender)
        )
        csv = io.StringIO()
        write_csv(result, csv)
        self.assertNotIn("label", csv.getvalue())
