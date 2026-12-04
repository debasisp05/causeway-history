"""Export the Relate store for the browser.

Relate's WebAssembly build cannot open a .rl file directly, so we export every node
and relationship to web/graph.json. The page creates an in-memory RelateDb and
replays the export with a few UNWIND statements, then runs the same Cypher as the CLI.
"""
from __future__ import annotations

import json

import relate

from . import ROOT, STORE
from .ontology import digest, load


def export(path=STORE, out=None):
    out = out or ROOT / "web" / "graph.json"
    db = relate.connect(str(path), read_only=True)
    nodes = db.execute("MATCH (n) RETURN labels(n) AS labels, properties(n) AS props").fetchall()
    rels = db.execute("MATCH (a)-[r]->(b) RETURN a.id AS a, b.id AS b, type(r) AS type, properties(r) AS props").fetchall()
    db.close()
    o = load()
    legend = {
        "nodes": {n.label: {"description": n.description, "implied": n.implied} for n in o.nodes.values()},
        "relationships": {t: " ".join(dict.fromkeys(r.description for r in o.rels.values() if r.type == t)) for t in dict.fromkeys(r.type for r in o.rels.values())},
    }
    data = {"ontology": {"id": o.id, "version": o.version, "name": o.name, "legend": legend, "digest": digest(o)},
            "nodes": [{"labels": n["labels"], "props": n["props"]} for n in nodes],
            "relationships": rels}
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(data, default=str, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {out.relative_to(ROOT)}: {len(nodes)} nodes, {len(rels)} relationships ({out.stat().st_size:,} bytes)")
