"""Build data/history.rl from the seed CSVs, shaped by the ontology."""
from __future__ import annotations

import csv
import os
from collections import defaultdict
from pathlib import Path

import relate

from . import ROOT, SEED, STORE
from .ontology import Ontology, constraint_statements, load

# Which ontology node id each seed file maps to.
FILES = {"sources.csv": "source", "places.csv": "place", "organisations.csv": "organisation", "people.csv": "person", "events.csv": "event"}


def _rows(name: str) -> list[dict]:
    with open(SEED / name, newline="", encoding="utf-8") as f:
        return [{k: v.strip() for k, v in r.items()} for r in csv.DictReader(f)]


def _typed(row: dict, node_type, drop=()) -> dict:
    """Convert CSV strings to the ontology's property types; drop empty cells."""
    out = {}
    for k, v in row.items():
        if k in drop or v == "":
            continue
        p = node_type.props.get(k)
        t = p.type if p else "STRING"
        if t == "INTEGER":
            out[k] = int(v)
        elif t == "FLOAT":
            out[k] = float(v)
        elif t == "BOOLEAN":
            out[k] = v.lower() == "true"
        elif t.startswith("LIST"):
            out[k] = [x for x in v.split("|") if x]
        else:
            out[k] = v
    return out


def build(path: Path = STORE, verbose: bool = True) -> dict:
    o: Ontology = load()
    path = Path(path)
    if path.exists():
        path.unlink()
    for side in (path.with_suffix(".rl-wal"), Path(str(path) + "-wal")):
        if side.exists():
            side.unlink()
    db = relate.connect(str(path))
    for stmt in constraint_statements(o):
        db.execute(stmt)
    db.commit()

    id_label: dict[str, str] = {}
    counts = defaultdict(int)
    for fname, node_id in FILES.items():
        nt = o.nodes[node_id]
        rows = _rows(fname)
        if node_id == "event":
            plain = [r for r in rows if r["kind"] != "LAW"]
            laws = [r for r in rows if r["kind"] == "LAW"]
            for group, labels, nt2 in ((plain, ["Event"], nt), (laws, o.labels_of("law"), o.nodes["law"])):
                data = []
                for r in group:
                    d = _typed(r, nt2, drop=("place", "source", "start", "end"))
                    if nt2 is not nt:
                        d["year"] = int(r["start"][:4])
                    d["start"], d["end"] = r["start"], r["end"] or None
                    data.append(d)
                    id_label[r["id"]] = "Event"
                lbl = ":".join(labels)
                db.execute(f"UNWIND $rows AS row CREATE (n:{lbl}) SET n += row, n.start = date(row.start), n.end = CASE WHEN row.end IS NULL THEN NULL ELSE date(row.end) END", {"rows": data})
                counts[labels[0]] += len(data)
            # place and source columns become HAPPENED_AT and CITED_IN links
            for col, rtype, target in (("place", "HAPPENED_AT", "Place"), ("source", "CITED_IN", "Source")):
                pairs = [{"a": r["id"], "b": r[col]} for r in rows if r.get(col)]
                db.execute(f"UNWIND $pairs AS p MATCH (a:Event {{id: p.a}}), (b:{target} {{id: p.b}}) CREATE (a)-[:{rtype}]->(b)", {"pairs": pairs})
                counts[rtype] += len(pairs)
        else:
            data = [_typed(r, nt) for r in rows]
            db.execute(f"UNWIND $rows AS row CREATE (n:{nt.label}) SET n += row", {"rows": data})
            for r in rows:
                id_label[r["id"]] = nt.label
            counts[nt.label] += len(data)
    db.commit()

    links = _rows("links.csv")
    by_key = defaultdict(list)
    missing = []
    for r in links:
        a, b = id_label.get(r["from"]), id_label.get(r["to"])
        if not a or not b:
            missing.append(r)
            continue
        props = {k: r[k] for k in ("why", "strength", "source_id", "role") if r.get(k)}
        if r.get("interpretation"):
            props["interpretation"] = r["interpretation"].lower() == "true"
        by_key[(a, r["type"], b)].append({"a": r["from"], "b": r["to"], "props": props})
    if missing:
        raise SystemExit("links.csv names unknown ids: " + ", ".join(f"{m['from']}->{m['to']}" for m in missing))
    for (a, t, b), pairs in by_key.items():
        db.execute(f"UNWIND $pairs AS p MATCH (x:{a} {{id: p.a}}), (y:{b} {{id: p.b}}) CREATE (x)-[r:{t}]->(y) SET r += p.props", {"pairs": pairs})
        counts[t] += len(pairs)
    qids = ROOT / "data" / "wikidata" / "qids.csv"  # written by scripts/enrich_wikidata.py
    if qids.exists():
        links = [{"id": r["id"], "qid": r["qid"]} for r in csv.DictReader(open(qids, newline="")) if r.get("qid")]
        db.execute("UNWIND $rows AS row MATCH (n {id: row.id}) SET n.wikidata_qid = row.qid", {"rows": links})
        counts["wikidata_qid"] = len(links)
    db.commit()
    db.close()
    if verbose:
        print(f"Built {path.name} ({os.path.getsize(path):,} bytes)")
        for k in sorted(counts):
            print(f"  {k:16} {counts[k]}")
    return dict(counts)
