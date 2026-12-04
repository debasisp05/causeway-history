"""Command-line interface: python -m causeway <command> ..."""
from __future__ import annotations

import argparse
import json
import sys
import textwrap

from . import STORE

B, D, R, G, Y, C = "\033[1m", "\033[2m", "\033[0m", "\033[32m", "\033[33m", "\033[36m"
if not sys.stdout.isatty():
    B = D = R = G = Y = C = ""

ARROW = {"CAUSED": "caused", "LED_TO": "led to", "RESPONDED_TO": "was a response to", "PART_OF": "was part of",
         "PARTICIPATED_IN": "took part in", "MEMBER_OF": "was a member of", "INFLUENCED": "influenced", "ENACTED": "enacted"}


def wrap(text: str, indent: int = 6) -> str:
    return textwrap.fill(text or "", width=92, initial_indent=" " * indent, subsequent_indent=" " * indent)


def pick(g, text: str) -> str:
    hits = g.resolve(text)
    if not hits:
        sys.exit(f"No event, person or organisation matches '{text}'. Try: python -m causeway search '{text.split()[0]}'")
    return hits[0]["id"]


def cmd_connect(g, a, b, as_json=False):
    ia, ib = pick(g, a), pick(g, b)
    p = g.connect(ia, ib)
    if as_json:
        print(json.dumps(p and {"kind": p.kind, "nodes": p.nodes, "hops": [h.__dict__ for h in p.hops], "sources": p.sources}, indent=2, default=str))
        return
    na, nb = g.node(ia), g.node(ib)
    if not p:
        print(f"No path in the graph links {na['name']} and {nb['name']}. Causeway only answers from sourced links, so it will not guess.")
        return
    label = {"mentors": "a line of mentors", "forward": "a chain of causes", "causal": "linked events", "mixed": "through people and organisations"}[p.kind]
    print(f"\n{B}{na['name']} -> {nb['name']}{R}  {D}({len(p.hops)} link{"s" if len(p.hops) != 1 else ""}, {label}){R}\n")
    names = {n["id"]: n for n in p.nodes}
    for i, n in enumerate(p.nodes):
        year = f" {D}({n['start'][:4]}){R}" if n.get("start") else ""
        print(f"  {C}{i + 1}.{R} {B}{n['name']}{R}{year}")
        if i < len(p.hops):
            h = p.hops[i]
            forward = h.from_id == n["id"]
            verb = ARROW.get(h.type, h.type)
            rel = f"{verb} ->" if forward else f"<- {verb}"
            tag = f" {Y}[debated]{R}" if h.interpretation else ""
            print(f"      {G}{rel}{R}{tag}")
            if h.why:
                print(wrap(h.why))
            if h.source:
                print(f"      {D}source: {p.sources.get(h.source, {}).get('title', h.source)}{R}")
            elif h.role:
                print(f"      {D}role: {h.role}{R}")
    print()


def cmd_tree(g, x, depth, mode):
    ix = pick(g, x)
    n = g.node(ix)
    rows = g.causes(ix, depth) if mode == "causes" else g.consequences(ix, depth)
    title = "Why did it happen?" if mode == "causes" else "What did it lead to?"
    print(f"\n{B}{n['name']}{R} {D}({(n.get('start') or '')[:4]}){R}: {title}\n")
    if not rows:
        print("  The graph has no sourced links for this yet.\n")
        return
    srcs = g.sources(r["source"] for r in rows)
    children = {}
    for r in rows:
        children.setdefault(r["via"], []).append(r)
    ordered = []
    def visit(nid):
        for r in children.get(nid, []):
            ordered.append(r)
            visit(r["id"])
    visit(ix)
    for r in ordered:
        pad = "  " * r["level"]
        tag = f" {Y}[debated]{R}" if r.get("interpretation") else ""
        strength = f" {D}{(r.get('strength') or '').lower()}{R}" if r.get("strength") else ""
        print(f"{pad}{C}-{R} {B}{r['name']}{R} {D}({(r['start'] or '')[:4]}){R}{strength}{tag}")
        if r.get("why"):
            print(wrap(r["why"], indent=len(pad) + 4))
        if r.get("source"):
            print(f"{' ' * (len(pad) + 4)}{D}source: {srcs.get(r['source'], {}).get('title', r['source'])}{R}")
    print()


def cmd_practice(g, x, show_answers):
    ix = pick(g, x)
    q = g.practice(ix)
    srcs = g.sources(([q["mcq"]["source"]] if q["mcq"] else []) + [p["source"] for p in (q["mains"] or {}).get("points", [])])
    print(f"\n{B}UPSC practice: {q['topic']['name']}{R}\n")
    if q["mcq"]:
        m = q["mcq"]
        print(f"{B}Prelims-style{R}\n  {m['question']}")
        for i, o in enumerate(m["options"]):
            print(f"    ({'abcd'[i]}) {o}")
        if show_answers:
            print(f"  {G}Answer: ({'abcd'[m['answer']]}) {m['options'][m['answer']]}{R}")
            print(wrap(m["explanation"], 2))
            print(f"  {D}source: {srcs.get(m['source'], {}).get('title', m['source'])}{R}")
        print()
    if q["mains"]:
        print(f"{B}Mains-style{R}\n  {q['mains']['question']}")
        if show_answers:
            print(f"  {G}Model answer points, each a link in the graph:{R}")
            for p in q["mains"]["points"]:
                print(f"   - {p['step']}")
                print(wrap(p["why"], 5))
        print()
    if not show_answers:
        print(f"{D}Run again with --answers to see the answers and their sources.{R}\n")


def main(argv=None):
    import signal
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # quiet when piped to head
    ap = argparse.ArgumentParser(prog="causeway", description="Trace how Modern Indian History happened, one sourced link at a time.")
    ap.add_argument("--store", default=str(STORE), help="path to the Relate store (default data/history.rl)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("connect", help="How is X connected to Y?"); s.add_argument("a"); s.add_argument("b"); s.add_argument("--json", action="store_true")
    for name, help_ in (("causes", "Why did X happen?"), ("consequences", "What did X lead to?")):
        s = sub.add_parser(name, help=help_); s.add_argument("x"); s.add_argument("--depth", type=int, default=2)
    s = sub.add_parser("practice", help="UPSC-style practice questions on X"); s.add_argument("x"); s.add_argument("--answers", action="store_true")
    s = sub.add_parser("search", help="Find node ids by name"); s.add_argument("text")
    s = sub.add_parser("ask", help="Ask a question in plain English (Claude agent; needs ANTHROPIC_API_KEY)"); s.add_argument("question"); s.add_argument("--agent", action="store_true", help="use the Claude API tool-use agent"); s.add_argument("--show-cypher", action="store_true")
    sub.add_parser("ontology", help="Print the ontology digest the agent plans from")
    sub.add_parser("build", help="Rebuild data/history.rl from data/seed/*.csv")
    sub.add_parser("check", help="Check the store conforms to the ontology")
    sub.add_parser("stats", help="Count nodes and relationships")
    sub.add_parser("export-web", help="Write web/graph.json for the WASM explorer")
    sub.add_parser("mcp", help="Run the Causeway MCP server over stdio")
    a = ap.parse_args(argv)

    if a.cmd == "build":
        from .build import build
        build(a.store); return
    if a.cmd == "check":
        from .conform import check
        issues = check(a.store)
        print("\n".join(issues) if issues else "history.rl conforms to ontology/causeway.yaml")
        sys.exit(1 if issues else 0)
    if a.cmd == "ontology":
        from .ontology import digest
        print(digest()); return
    if a.cmd == "export-web":
        from .export import export
        export(a.store); return
    if a.cmd == "mcp":
        from .mcp_server import main as mcp_main
        mcp_main(); return

    from .queries import Graph
    g = Graph(a.store)
    try:
        if a.cmd == "connect":
            cmd_connect(g, a.a, a.b, a.json)
        elif a.cmd in ("causes", "consequences"):
            cmd_tree(g, a.x, a.depth, a.cmd)
        elif a.cmd == "practice":
            cmd_practice(g, a.x, a.answers)
        elif a.cmd == "search":
            for r in g.resolve(a.text):
                print(f"{r['id']:34} {r['name']}  {D}{'/'.join(r['labels'])} {(r['start'] or '')[:4]}{R}")
        elif a.cmd == "stats":
            for r in g.q("MATCH (n) UNWIND labels(n) AS l RETURN l AS label, count(*) AS n ORDER BY n DESC"):
                print(f"  :{r['label']:14} {r['n']}")
            for r in g.q("MATCH ()-[r]->() RETURN type(r) AS t, count(*) AS n ORDER BY n DESC"):
                print(f"  [:{r['t']}]{' ' * (14 - len(r['t']))} {r['n']}")
        elif a.cmd == "ask":
            from .agent import ask
            ask(g, a.question, use_api=a.agent, show_cypher=a.show_cypher)
    finally:
        g.close()
