"""The four questions Causeway answers, each one graph operation on the Relate store."""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field

import relate

from . import STORE

CAUSAL = "CAUSED|LED_TO|RESPONDED_TO|PART_OF"
PEOPLE = "PARTICIPATED_IN|MEMBER_OF|INFLUENCED|ENACTED"
HOP_FIELDS = "[r IN relationships(p) | {type: type(r), from: startNode(r).id, to: endNode(r).id, why: r.why, source: r.source_id, strength: r.strength, interpretation: r.interpretation, role: r.role}]"
NODE_FIELDS = "[n IN nodes(p) | {id: n.id, name: n.name, labels: labels(n), start: toString(n.start)}]"


@dataclass
class Hop:
    type: str
    from_id: str
    to_id: str
    why: str | None
    source: str | None
    strength: str | None = None
    interpretation: bool | None = None
    role: str | None = None


@dataclass
class Path:
    nodes: list[dict]
    hops: list[Hop]
    kind: str  # "forward", "causal", "mixed"
    sources: dict[str, dict] = field(default_factory=dict)


class Graph:
    def __init__(self, path=STORE):
        self.db = relate.connect(str(path), read_only=True)

    def q(self, cypher: str, params: dict | None = None) -> list[dict]:
        return self.db.execute(cypher, params or {}).fetchall()

    def close(self):
        self.db.close()

    # ---- finding nodes -------------------------------------------------
    def resolve(self, text: str, labels: tuple[str, ...] = ("Event", "Person", "Organisation", "Place")) -> list[dict]:
        """Match free text to node ids: exact id, exact name, then word overlap."""
        rows = self.q("MATCH (n) WHERE any(l IN labels(n) WHERE l IN $labels) RETURN n.id AS id, n.name AS name, labels(n) AS labels, toString(n.start) AS start", {"labels": list(labels)})
        t = text.strip().lower()
        words = set(re.findall(r"[a-z0-9]+", t))

        def score(r):
            name = (r["name"] or "").lower()
            if t == r["id"] or t == name:
                return 100
            nw = set(re.findall(r"[a-z0-9]+", name + " " + r["id"].replace("-", " ")))
            overlap = len(words & nw) / max(len(words), 1)
            precision = len(words & nw) / max(len(nw), 1)
            return overlap * 50 + precision * 30 + (20 if t in name else 0) + (5 if "Event" in r["labels"] else 0)

        ranked = sorted(rows, key=score, reverse=True)
        return [r for r in ranked if score(r) > 20][:5]

    def node(self, node_id: str) -> dict:
        r = self.q("MATCH (n {id: $id}) RETURN n.id AS id, n.name AS name, labels(n) AS labels, toString(n.start) AS start, toString(n.end) AS end, n.summary AS summary, n.kind AS kind, n.role AS role", {"id": node_id})
        return r[0] if r else {}

    def sources(self, ids) -> dict[str, dict]:
        ids = sorted({i for i in ids if i})
        return {r["id"]: r for r in self.q("MATCH (s:Source) WHERE s.id IN $ids RETURN s.id AS id, s.title AS title, s.url AS url", {"ids": ids})}

    # ---- 1. how is A connected to B? -------------------------------------
    def connect(self, a: str, b: str, max_hops: int = 10) -> Path | None:
        both_people = self.q("MATCH (a {id: $a}), (b {id: $b}) RETURN a:Person AND b:Person AS ok", {"a": a, "b": b})
        attempts = ((
            ("mentors", f"MATCH (a {{id: $a}}), (b {{id: $b}}) MATCH p = SHORTEST 1 (a)-[:INFLUENCED]-{{1,6}}(b) RETURN {NODE_FIELDS} AS nodes, {HOP_FIELDS} AS hops"),
        ) if both_people and both_people[0]["ok"] else ()) + (
            ("forward", f"MATCH (a {{id: $a}}), (b {{id: $b}}) MATCH p = SHORTEST 1 (a)-[:{CAUSAL}]->{{1,{max_hops}}}(b) RETURN {NODE_FIELDS} AS nodes, {HOP_FIELDS} AS hops"),
            ("forward", f"MATCH (a {{id: $a}}), (b {{id: $b}}) MATCH p = SHORTEST 1 (b)-[:{CAUSAL}]->{{1,{max_hops}}}(a) RETURN {NODE_FIELDS} AS nodes, {HOP_FIELDS} AS hops"),
            ("causal", f"MATCH (a {{id: $a}}), (b {{id: $b}}) MATCH p = SHORTEST 1 (a)-[:{CAUSAL}]-{{1,{max_hops}}}(b) RETURN {NODE_FIELDS} AS nodes, {HOP_FIELDS} AS hops"),
            ("mixed", f"MATCH (a {{id: $a}}), (b {{id: $b}}) MATCH p = SHORTEST 1 (a)-[:{CAUSAL}|{PEOPLE}]-{{1,{max_hops}}}(b) RETURN {NODE_FIELDS} AS nodes, {HOP_FIELDS} AS hops"),
        )
        for kind, cypher in attempts:
            rows = self.q(cypher, {"a": a, "b": b})
            if rows:
                hops = [Hop(h["type"], h["from"], h["to"], h["why"], h["source"], h["strength"], h["interpretation"], h["role"]) for h in rows[0]["hops"]]
                path = Path(rows[0]["nodes"], hops, kind)
                path.sources = self.sources(h.source for h in hops)
                return path
        return None

    # ---- 2 and 3. causes and consequences -----------------------------
    def causes(self, x: str, depth: int = 2) -> list[dict]:
        """Why did X happen? Incoming CAUSED, plus events X responded to."""
        return self._walk(x, depth, "MATCH (c:Event)-[r:CAUSED]->(x {id: $id}) RETURN c.id AS id, c.name AS name, toString(c.start) AS start, r.why AS why, r.source_id AS source, r.strength AS strength, r.interpretation AS interpretation, 'CAUSED' AS type "
                                    "UNION MATCH (x {id: $id})-[r:RESPONDED_TO]->(c:Event) RETURN c.id AS id, c.name AS name, toString(c.start) AS start, r.why AS why, r.source_id AS source, 'DIRECT' AS strength, null AS interpretation, 'RESPONDED_TO' AS type")

    def consequences(self, x: str, depth: int = 2) -> list[dict]:
        """What did X lead to? Outgoing CAUSED and LED_TO, plus reactions to X."""
        return self._walk(x, depth, "MATCH (x {id: $id})-[r:CAUSED|LED_TO]->(c:Event) RETURN c.id AS id, c.name AS name, toString(c.start) AS start, r.why AS why, r.source_id AS source, r.strength AS strength, r.interpretation AS interpretation, type(r) AS type "
                                    "UNION MATCH (c:Event)-[r:RESPONDED_TO]->(x {id: $id}) RETURN c.id AS id, c.name AS name, toString(c.start) AS start, r.why AS why, r.source_id AS source, 'DIRECT' AS strength, null AS interpretation, 'RESPONDED_TO' AS type")

    def _walk(self, x: str, depth: int, cypher: str) -> list[dict]:
        seen, frontier, out = {x}, [(x, 0, None)], []
        while frontier:
            nid, d, parent = frontier.pop(0)
            if d >= depth:
                continue
            for r in sorted(self.q(cypher, {"id": nid}), key=lambda r: r["start"] or ""):
                if r["id"] in seen:
                    continue
                seen.add(r["id"])
                out.append({**r, "level": d + 1, "via": nid})
                frontier.append((r["id"], d + 1, nid))
        return out

    # ---- 4. UPSC-style practice questions --------------------------------
    def practice(self, x: str, seed: int | None = None) -> dict:
        rnd = random.Random(seed if seed is not None else x)
        target = self.node(x)
        direct = [c for c in self.causes(x, depth=1) if c["type"] == "CAUSED"]
        questions = {"topic": target, "mcq": None, "mains": None}
        if direct:
            answer = rnd.choice(direct)
            year = int((target.get("start") or "1900")[:4])
            linked = {c["id"] for c in self.causes(x, depth=3)} | {c["id"] for c in self.consequences(x, depth=3)} | {x}
            pool = [r for r in self.q("MATCH (e:Event) RETURN e.id AS id, e.name AS name, toString(e.start) AS start") if r["id"] not in linked and r["start"] and abs(int(r["start"][:4]) - year) <= 25]
            rnd.shuffle(pool)
            options = [answer, *pool[:3]]
            rnd.shuffle(options)
            questions["mcq"] = {
                "question": f"Which of the following was a direct or contributing cause of the {target['name']} ({year})?",
                "options": [o["name"] for o in options],
                "answer": options.index(answer),
                "explanation": answer["why"],
                "source": answer["source"],
            }
        chain = self._longest_forward(x)
        if len(chain) >= 3:
            questions["mains"] = {
                "question": f"Trace how the {chain[0]['name']} led to the {chain[-1]['name']}. (150 words)",
                "points": [{"step": f"{chain[i]['name']} -> {chain[i + 1]['name']}", "why": chain[i + 1]["why"], "source": chain[i + 1]["source"]} for i in range(len(chain) - 1)],
            }
        return questions

    def _longest_forward(self, x: str, max_len: int = 5) -> list[dict]:
        rows = self.q(f"MATCH p = (a {{id: $id}})-[:CAUSED|LED_TO]->{{2,{max_len}}}(b:Event) RETURN {NODE_FIELDS} AS nodes, {HOP_FIELDS} AS hops ORDER BY length(p) DESC LIMIT 20", {"id": x})
        rows = [r for r in rows if len({n["id"] for n in r["nodes"]}) == len(r["nodes"])]
        if not rows:
            return []
        best = random.Random(x).choice(rows[: max(1, min(5, len(rows)))])
        chain = [{"id": best["nodes"][0]["id"], "name": best["nodes"][0]["name"], "why": None, "source": None}]
        for n, h in zip(best["nodes"][1:], best["hops"]):
            chain.append({"id": n["id"], "name": n["name"], "why": h["why"], "source": h["source"]})
        return chain
