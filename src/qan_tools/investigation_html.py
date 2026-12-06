"""Self-contained HTML presentation for an address investigation document."""

import json
import re
from html import escape
from importlib.resources import files

from qan_tools.core.network import TESTNET
from qan_tools.graph_html import render_document


def render(report):
    resources = files("qan_tools").joinpath("templates")
    overview = report["overview"]
    # The iframe and relationship data already carry the full graph.
    data = {key: value for key, value in report.items() if key != "graph"}
    graph = report["graph"]
    data["graph_details"] = {
        key: graph["metadata"][key]
        for key in (
            "node_count",
            "transaction_count",
            "depth_limited",
            "truncation_reasons",
        )
    } | {
        "paths": graph["paths"],
        "creator_funding_paths": graph.get("creator_funding_paths", []),
    }
    data["explorer_url"] = (
        TESTNET.explorer_url if report["metadata"]["allow_explorer"] else None
    )
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False).replace(
        "<", "\\u003c"
    )
    viewer = render_document(
        graph,
        aggregated=True,
        focus=overview["address"],
        allow_explorer=report["metadata"]["allow_explorer"],
    )
    replacements = {
        "__REPORT_STYLE__": resources.joinpath("investigation.css").read_text(
            encoding="utf-8"
        ),
        "__REPORT_SCRIPT__": resources.joinpath("investigation.js").read_text(
            encoding="utf-8"
        ),
        "__REPORT_DATA__": payload,
        "__GRAPH_FRAME__": escape(viewer, quote=True),
    }
    template = resources.joinpath("investigation.html").read_text(encoding="utf-8")
    # Expand only original tokens, so user data cannot trigger substitutions.
    return re.sub(
        "|".join(replacements), lambda match: replacements[match[0]], template
    )
