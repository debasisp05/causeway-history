"""Read the Neo4j Ontology Graph Spec file and derive what the rest of Causeway needs.

The official spec libraries cover JVM, JS/TS, Go and Rust, not Python, so this module
reads the YAML directly. It relies only on the documented shorthand forms used in
ontology/causeway.yaml (label, labels.identifier/implied, key, unique, must_exist,
one_of, pattern). Format and rule validation is done by the official tooling; see
`make check`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import yaml

from . import ONTOLOGY


@dataclass
class Prop:
    id: str
    name: str
    type: str
    must_exist: bool = False
    key: bool = False
    unique: bool = False
    one_of: list | None = None
    pattern: str | None = None
    description: str = ""


@dataclass
class NodeType:
    id: str
    label: str
    implied: list[str]
    description: str
    aliases: list[str]
    props: dict[str, Prop]


@dataclass
class RelType:
    id: str
    type: str
    from_node: str
    to_node: str
    description: str
    aliases: list[str]
    props: dict[str, Prop] = field(default_factory=dict)


@dataclass
class Ontology:
    id: str
    version: str
    name: str
    description: str
    nodes: dict[str, NodeType]
    rels: dict[str, RelType]

    def label_of(self, node_id: str) -> str:
        return self.nodes[node_id].label

    def labels_of(self, node_id: str) -> list[str]:
        n = self.nodes[node_id]
        return [n.label, *n.implied]

    def node_for_label(self, label: str) -> NodeType | None:
        return next((n for n in self.nodes.values() if n.label == label), None)

    def rel_types(self) -> list[str]:
        return sorted({r.type for r in self.rels.values()})

    def causal_types(self) -> list[str]:
        """Relationship types that carry a `why` explanation and a `source_id`."""
        return sorted({r.type for r in self.rels.values() if "why" in r.props and "source_id" in r.props and r.from_node == r.to_node == "event"})


def _props(raw: dict | None) -> dict[str, Prop]:
    out = {}
    for pid, p in (raw or {}).items():
        out[pid] = Prop(
            id=pid,
            name=p.get("name") or pid,
            type=p.get("type", "ANY"),
            must_exist=bool(p.get("must_exist") or p.get("key")),
            key=bool(p.get("key")),
            unique=bool(p.get("unique") or p.get("key")),
            one_of=p.get("one_of"),
            pattern=p.get("pattern"),
            description=p.get("description", ""),
        )
    return out


@lru_cache(maxsize=4)
def load(path: str | None = None) -> Ontology:
    raw = yaml.safe_load(open(path or ONTOLOGY, encoding="utf-8"))
    nodes = {}
    for nid, n in raw.get("nodes", {}).items():
        labels = n.get("labels") or {}
        nodes[nid] = NodeType(
            id=nid,
            label=n.get("label") or labels.get("identifier"),
            implied=list(labels.get("implied", [])),
            description=" ".join((n.get("description") or "").split()),
            aliases=n.get("aliases", []),
            props=_props(n.get("properties")),
        )
    rels = {}
    for rid, r in raw.get("relationships", {}).items():
        rels[rid] = RelType(
            id=rid,
            type=r["type"],
            from_node=r["from"]["node"],
            to_node=r["to"]["node"],
            description=" ".join((r.get("description") or "").split()),
            aliases=r.get("aliases", []),
            props=_props(r.get("properties")),
        )
    return Ontology(raw["id"], raw["version"], raw.get("name", ""), " ".join(raw.get("description", "").split()), nodes, rels)


def constraint_statements(o: Ontology) -> list[str]:
    """Cypher DDL derived from the ontology's key / unique / must_exist flags."""
    out = []
    for n in o.nodes.values():
        for p in n.props.values():
            base = f"{n.id}_{p.name}".replace("-", "_")
            if p.unique:
                out.append(f"CREATE CONSTRAINT {base}_unique IF NOT EXISTS FOR (n:{n.label}) REQUIRE n.{p.name} IS UNIQUE")
            if p.must_exist:
                out.append(f"CREATE CONSTRAINT {base}_exists IF NOT EXISTS FOR (n:{n.label}) REQUIRE n.{p.name} IS NOT NULL")
    return out


def digest(o: Ontology | None = None) -> str:
    """A compact, agent-facing summary of the ontology used for query planning."""
    o = o or load()
    lines = [f"# Ontology: {o.name} (id {o.id}, v{o.version})", o.description, "", "## Node labels"]
    for n in o.nodes.values():
        extra = f" (also labelled {', '.join(n.implied)})" if n.implied else ""
        lines.append(f"- :{n.label}{extra}: {n.description}")
        if n.aliases:
            lines.append(f"  aliases: {', '.join(n.aliases)}")
        props = []
        for p in n.props.values():
            flag = "*" if p.must_exist else ""
            enum = f" one of {p.one_of}" if p.one_of else ""
            props.append(f"{p.name}{flag}: {p.type}{enum}")
        lines.append("  properties: " + "; ".join(props))
    lines += ["", "## Relationships (start)-[:TYPE]->(end)"]
    for r in o.rels.values():
        lines.append(f"- (:{o.label_of(r.from_node)})-[:{r.type}]->(:{o.label_of(r.to_node)}): {r.description}")
        if r.aliases:
            lines.append(f"  phrases that mean this: {', '.join(r.aliases)}")
        if r.props:
            lines.append("  properties: " + "; ".join(f"{p.name}{'*' if p.must_exist else ''}: {p.type}{' one of ' + str(p.one_of) if p.one_of else ''}" for p in r.props.values()))
    lines += [
        "",
        "## Planning rules",
        "- 'Why did X happen?' = walk CAUSED (and RESPONDED_TO) edges INTO X, i.e. (cause)-[:CAUSED]->(x).",
        "- 'What did X lead to?' = walk CAUSED and LED_TO edges OUT of X.",
        "- 'How is X connected to Y?' = SHORTEST path over CAUSED|LED_TO|RESPONDED_TO first, then add people and organisations.",
        "- Every causal claim in an answer must come from an edge's `why` and cite its `source_id` (a :Source node id).",
        "- If no edge supports a claim, say the graph has no link rather than guessing.",
        "(* = must exist)",
    ]
    return "\n".join(lines)
