"""Self-contained local SVG investigation artifacts, with no external assets."""

import json
from importlib.resources import files

from qan_tools.core.errors import QanError
from qan_tools.graph import positive
from qan_tools.graph_io import document


def write_html(
    graph, stream, *, aggregated=False, max_nodes=2000, max_transactions=10000
):
    if len(graph.nodes) > positive(max_nodes, "html_node_limit") or len(
        graph.transactions
    ) > positive(max_transactions, "html_transaction_limit"):
        raise QanError(
            "HTML size limit exceeded; narrow the graph selection or increase the HTML limits"
        )
    data = document(graph, aggregated=aggregated)
    data["viewer"] = {
        "initial_mode": "aggregated" if aggregated else "individual",
        "allow_explorer": not str(
            graph.metadata["dataset"].get("data_origin", "")
        ).startswith("synthetic"),
        "address_url": "https://testnet.qanscan.com/address/",
        "transaction_url": "https://testnet.qanscan.com/tx/",
    }
    payload = json.dumps(
        data, sort_keys=True, ensure_ascii=True, allow_nan=False
    ).replace("<", "\\u003c")
    template = (
        files("qan_tools").joinpath("templates/graph.html").read_text(encoding="utf-8")
    )
    resources = files("qan_tools").joinpath("templates")
    template = template.replace(
        "__GRAPH_STYLE__", resources.joinpath("graph.css").read_text(encoding="utf-8")
    )
    template = template.replace(
        "__GRAPH_SCRIPT__", resources.joinpath("graph.js").read_text(encoding="utf-8")
    )
    stream.write(template.replace("__GRAPH_DATA__", payload))
