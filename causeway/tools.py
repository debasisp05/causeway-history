"""Tool functions shared by the MCP server and the --agent mode.

Each returns plain JSON-serialisable data. The store is opened read-only, so the
agent can explore the graph freely but can never change the committed history.rl.
"""
from __future__ import annotations

import json
import threading

from .ontology import digest, load
from .queries import Graph

_local = threading.local()
MAX_ROWS = 200


def graph() -> Graph:
    if not hasattr(_local, "g"):
        _local.g = Graph()
    return _local.g


def get_ontology() -> str:
    """The ontology digest: labels, relationship meanings, aliases and planning rules."""
    return digest(load())


def find_nodes(text: str) -> list[dict]:
    """Resolve free text (an event, law, person or organisation name) to node ids."""
    return graph().resolve(text)


def read_cypher(query: str, params: dict | None = None) -> dict:
    """Run a read-only Cypher query; at most MAX_ROWS rows are returned."""
    rows = graph().q(query, params or {})
    return {"rows": rows[:MAX_ROWS], "truncated": len(rows) > MAX_ROWS, "row_count": len(rows)}


def connect(from_id: str, to_id: str) -> dict:
    p = graph().connect(from_id, to_id)
    if not p:
        return {"found": False, "message": "No path links these nodes in the graph."}
    return {"found": True, "kind": p.kind, "nodes": p.nodes, "hops": [h.__dict__ for h in p.hops], "sources": p.sources}


def causes(node_id: str, depth: int = 2) -> dict:
    rows = graph().causes(node_id, depth)
    return {"node": graph().node(node_id), "causes": rows, "sources": graph().sources(r["source"] for r in rows)}


def consequences(node_id: str, depth: int = 2) -> dict:
    rows = graph().consequences(node_id, depth)
    return {"node": graph().node(node_id), "consequences": rows, "sources": graph().sources(r["source"] for r in rows)}


def practice_questions(node_id: str) -> dict:
    return graph().practice(node_id)


def dumps(x) -> str:
    return json.dumps(x, default=str, ensure_ascii=False)
