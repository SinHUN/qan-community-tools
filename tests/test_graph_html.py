"""Self-contained, exact-value and escaped local investigation artifacts."""

import json
import re
import shutil
import subprocess
import unittest
from importlib.resources import files
from io import StringIO

from qan_tools.core.errors import QanError
from qan_tools.graph import build
from qan_tools.graph_html import write_html
from tests.graph_helpers import A, dataset, tx


class HtmlTests(unittest.TestCase):
    def test_self_contained_payload_escapes_script_and_preserves_exact_values(self):
        label = "</script><script>window.__pwned=true</script>"
        graph = build(
            dataset([tx(1, value=2**256 - 1)]),
            labels={A: {"label": label, "category": "reference"}},
        )
        stream = StringIO()
        write_html(graph, stream)
        html = stream.getvalue()
        self.assertNotIn(label, html)
        self.assertNotIn("<script src=", html)
        self.assertNotIn("<link ", html)
        self.assertIn("connect-src 'none'", html)
        payload = json.loads(
            re.search(
                r'<script id="graph-data" type="application/json">(.*?)</script>',
                html,
                re.S,
            ).group(1)
        )
        self.assertEqual(payload["nodes"][0]["label"], label)
        self.assertEqual(payload["transactions"][0]["value_atomic"], str(2**256 - 1))
        self.assertFalse(payload["viewer"]["allow_explorer"])
        self.assertIn("BigInt", html)

    def test_size_limits_do_not_silently_truncate(self):
        graph = build(dataset([tx(1), tx(2)]))
        for options in ({"max_nodes": 1}, {"max_transactions": 1}):
            with self.assertRaises(QanError):
                write_html(graph, StringIO(), **options)

    def test_initial_representation_and_deterministic_artifact(self):
        graph = build(dataset([tx(1)]))
        first, second = StringIO(), StringIO()
        write_html(graph, first, aggregated=True)
        write_html(graph, second, aggregated=True)
        self.assertEqual(first.getvalue(), second.getvalue())
        self.assertIn('"initial_mode": "aggregated"', first.getvalue())

    @unittest.skipUnless(shutil.which("node"), "Node.js syntax check is optional")
    def test_javascript_syntax(self):
        result = subprocess.run(
            ["node", "--check", str(files("qan_tools").joinpath("templates/graph.js"))],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
