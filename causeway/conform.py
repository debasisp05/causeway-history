"""Check the data in the Relate store against the ontology.

The JSON Schema and the official spec library validate the ontology file itself;
this module checks that the graph actually obeys it.
"""
from __future__ import annotations

import re

import relate

from . import STORE
from .ontology import load


def check(path=STORE) -> list[str]:
    o = load()
    db = relate.connect(str(path), read_only=True)
    q = lambda c, p=None: db.execute(c, p or {}).fetchall()
    issues: list[str] = []
    known_labels = {n.label for n in o.nodes.values()} | {l for n in o.nodes.values() for l in n.implied}

    # 1. every label and relationship type is declared in the ontology
    for row in q("MATCH (n) UNWIND labels(n) AS l RETURN DISTINCT l"):
        if row["l"] not in known_labels:
            issues.append(f"label :{row['l']} is not declared in the ontology")
    declared = {(o.label_of(r.from_node), r.type, o.label_of(r.to_node)) for r in o.rels.values()}
    for row in q("MATCH (a)-[r]->(b) RETURN DISTINCT type(r) AS t, labels(a) AS la, labels(b) AS lb"):
        ok = any((x, row["t"], y) in declared for x in row["la"] for y in row["lb"])
        if not ok:
            issues.append(f"relationship {row['la']}-[:{row['t']}]->{row['lb']} is not declared in the ontology")

    # 2. node properties: must_exist, key uniqueness, one_of, pattern
    for n in o.nodes.values():
        for p in n.props.values():
            if p.must_exist:
                bad = q(f"MATCH (n:{n.label}) WHERE n.{p.name} IS NULL RETURN n.id AS id LIMIT 5")
                issues += [f":{n.label} {b['id']} is missing required property {p.name}" for b in bad]
            if p.unique:
                dup = q(f"MATCH (n:{n.label}) WITH n.{p.name} AS v, count(*) AS c WHERE v IS NOT NULL AND c > 1 RETURN v LIMIT 5")
                issues += [f":{n.label}.{p.name} value {d['v']} is not unique" for d in dup]
            if p.one_of:
                bad = q(f"MATCH (n:{n.label}) WHERE n.{p.name} IS NOT NULL AND NOT n.{p.name} IN $vals RETURN n.id AS id, n.{p.name} AS v LIMIT 5", {"vals": p.one_of})
                issues += [f":{n.label} {b['id']} has {p.name}={b['v']}, not one of {p.one_of}" for b in bad]
            if p.pattern:
                for b in q(f"MATCH (n:{n.label}) WHERE n.{p.name} IS NOT NULL RETURN n.id AS id, n.{p.name} AS v"):
                    if not re.fullmatch(p.pattern, str(b["v"])):
                        issues.append(f":{n.label} {b['id']} has {p.name}={b['v']}, which does not match {p.pattern}")

    # 3. relationship properties, matched on the declared start and end labels
    for r in o.rels.values():
        a, b = o.label_of(r.from_node), o.label_of(r.to_node)
        for p in r.props.values():
            if p.must_exist:
                bad = q(f"MATCH (x:{a})-[r:{r.type}]->(y:{b}) WHERE r.{p.name} IS NULL RETURN x.id AS a, y.id AS b LIMIT 5")
                issues += [f"{x['a']} -[:{r.type}]-> {x['b']} is missing required property {p.name}" for x in bad]
            if p.one_of:
                bad = q(f"MATCH (x:{a})-[r:{r.type}]->(y:{b}) WHERE r.{p.name} IS NOT NULL AND NOT r.{p.name} IN $vals RETURN x.id AS a, y.id AS b, r.{p.name} AS v LIMIT 5", {"vals": p.one_of})
                issues += [f"{x['a']} -[:{r.type}]-> {x['b']} has {p.name}={x['v']}, not one of {p.one_of}" for x in bad]

    # 4. every source_id on a link names a real :Source node
    for row in q("MATCH ()-[r]->() WHERE r.source_id IS NOT NULL AND NOT EXISTS { MATCH (s:Source {id: r.source_id}) } RETURN DISTINCT r.source_id AS s"):
        issues.append(f"source_id {row['s']} does not name a :Source node")
    db.close()
    return issues
