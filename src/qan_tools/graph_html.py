"""Self-contained local SVG investigation artifacts, with no external assets."""

import json
from importlib.resources import files

from qan_tools.core.errors import QanError
from qan_tools.core.network import TESTNET
from qan_tools.core.parsing import positive
from qan_tools.graph_io import document


def script_json(data, *, sort_keys=False):
    """Encode JSON for a script element without allowing markup to close it."""
    return json.dumps(
        data, sort_keys=sort_keys, ensure_ascii=True, allow_nan=False
    ).replace("<", "\\u003c")


def write_html(
    graph, stream, *, aggregated=False, max_nodes=2000, max_transactions=10000
):
    if len(graph.nodes) > positive(max_nodes, "html_node_limit") or len(
        graph.transactions
    ) > positive(max_transactions, "html_transaction_limit"):
        raise QanError(
            "HTML size limit exceeded; narrow the graph selection or increase the HTML limits"
        )
    stream.write(
        render_document(document(graph, aggregated=aggregated), aggregated=aggregated)
    )


def render_document(data, *, aggregated=False, focus=None, allow_explorer=None):
    """Render the shared viewer as a standalone page or as an embedded frame."""
    data = dict(data)
    if allow_explorer is None:
        allow_explorer = not str(
            data["metadata"]["dataset"].get("data_origin", "")
        ).startswith("synthetic")
    data["viewer"] = {
        "initial_mode": "aggregated" if aggregated else "individual",
        "focus": focus,
        "allow_explorer": allow_explorer,
        "address_url": TESTNET.explorer_url + "/address/",
        "transaction_url": TESTNET.explorer_url + "/tx/",
    }
    resources = files("qan_tools").joinpath("templates")
    template = resources.joinpath("graph.html").read_text(encoding="utf-8")
    template = template.replace(
        "__GRAPH_STYLE__", resources.joinpath("graph.css").read_text(encoding="utf-8")
    )
    template = template.replace(
        "__GRAPH_SCRIPT__", resources.joinpath("graph.js").read_text(encoding="utf-8")
    )
    return template.replace("__GRAPH_DATA__", script_json(data, sort_keys=True))
