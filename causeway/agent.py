"""`causeway ask`: answer a plain-English question.

Without --agent, a small rule-based router handles the three common shapes
("how is X connected to Y", "why did X happen", "what did X lead to") with no API key.
With --agent, Claude plans from the ontology and calls the same tools the MCP server
exposes, through the Anthropic SDK's tool runner. It needs ANTHROPIC_API_KEY (or
`ant auth login`).
"""
from __future__ import annotations

import json
import re
import sys

from . import tools

MODEL = "claude-opus-5-5"

SYSTEM = """You are Causeway, a history tutor for Indian students preparing for UPSC and board exams.
You answer questions about Modern Indian History (1757-1947) ONLY from a cause-and-effect graph stored in a Relate database.

How to work:
1. Read the ontology digest below. It tells you what every label and relationship means and which direction to walk.
2. Use find_nodes to turn names into ids, then the connect / causes / consequences tools, or read_cypher for anything else.
3. Answer in short numbered steps. Each step quotes the link's `why` in your own words and names its source title in brackets.
4. If a link is marked interpretation=true, say that historians debate it.
5. If the graph has no supporting edge, say so plainly. Never fill gaps from memory.
End with one line: "Ontology terms used:" followed by the relationship types you relied on.

Ontology digest:
{digest}"""


def _route(question: str):
    q = question.strip().rstrip("?")
    m = re.match(r"(?i)how (?:is|are|was|were) (.+?) (?:connected|linked|related) to (.+)", q)
    if m:
        return "connect", m.group(1), m.group(2)
    m = re.match(r"(?i)(?:why did|why was|what caused|what led to) (?:the )?(.+?)(?: happen| take place| occur)?$", q)
    if m:
        return "causes", m.group(1), None
    m = re.match(r"(?i)what (?:did|were the consequences of|were the results of) (?:the )?(.+?)(?: lead to| result in| cause)?$", q)
    if m:
        return "consequences", m.group(1), None
    return None


def ask(g, question: str, use_api: bool = False, show_cypher: bool = False):
    if use_api:
        return ask_claude(question, show_cypher)
    from .cli import cmd_connect, cmd_tree
    r = _route(question)
    if not r:
        print("I can answer 'How is X connected to Y?', 'Why did X happen?' and 'What did X lead to?' without an API key.\n"
              "For other questions, run with --agent (uses Claude) or connect an MCP host: python -m causeway mcp")
        return
    kind, a, b = r
    if kind == "connect":
        cmd_connect(g, a, b)
    else:
        cmd_tree(g, a, 2, kind)


def ask_claude(question: str, show_cypher: bool = False):
    try:
        import anthropic
        from anthropic import beta_tool
    except ImportError:
        sys.exit("pip install anthropic to use --agent")

    def log(name, args):
        if show_cypher or name != "read_cypher":
            print(f"  \033[2m-> {name}({json.dumps(args, ensure_ascii=False)[:160]})\033[0m", file=sys.stderr)

    @beta_tool
    def find_nodes(text: str) -> str:
        """Find node ids for a name or phrase (event, law, person, organisation). Returns up to 5 matches.

        Args:
            text: A name or phrase, e.g. 'Rowlatt Act' or 'Gandhi'.
        """
        log("find_nodes", {"text": text})
        return tools.dumps(tools.find_nodes(text))

    @beta_tool
    def read_cypher(query: str) -> str:
        """Run a read-only Cypher query against the history graph. Returns at most 200 rows.

        Args:
            query: A Cypher query. Inline literal values; the store is read-only.
        """
        log("read_cypher", {"query": query})
        try:
            return tools.dumps(tools.read_cypher(query))
        except Exception as e:
            return tools.dumps({"error": str(e)})

    @beta_tool
    def connect(from_id: str, to_id: str) -> str:
        """Shortest chain of sourced links between two node ids, preferring cause-and-effect links.

        Args:
            from_id: Node id of the start (from find_nodes).
            to_id: Node id of the end (from find_nodes).
        """
        log("connect", {"from_id": from_id, "to_id": to_id})
        return tools.dumps(tools.connect(from_id, to_id))

    @beta_tool
    def causes(node_id: str, depth: int = 2) -> str:
        """Why did it happen? The causes of an event, up to `depth` steps back, with explanations and sources.

        Args:
            node_id: Node id of the event.
            depth: How many steps back to walk (1-3).
        """
        log("causes", {"node_id": node_id, "depth": depth})
        return tools.dumps(tools.causes(node_id, min(max(depth, 1), 3)))

    @beta_tool
    def consequences(node_id: str, depth: int = 2) -> str:
        """What did it lead to? The consequences of an event, up to `depth` steps forward, with explanations and sources.

        Args:
            node_id: Node id of the event.
            depth: How many steps forward to walk (1-3).
        """
        log("consequences", {"node_id": node_id, "depth": depth})
        return tools.dumps(tools.consequences(node_id, min(max(depth, 1), 3)))

    client = anthropic.Anthropic()
    runner = client.beta.messages.tool_runner(
        model=MODEL,
        max_tokens=16000,
        output_config={"effort": "medium"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=SYSTEM.format(digest=tools.get_ontology()),
        tools=[find_nodes, read_cypher, connect, causes, consequences],
        messages=[{"role": "user", "content": question}],
        max_iterations=12,
    )
    try:
        final = runner.until_done()
    except anthropic.AuthenticationError:
        sys.exit("No Claude credentials found. Run `ant auth login` or set ANTHROPIC_API_KEY.")
    except anthropic.APIConnectionError:
        sys.exit("Could not reach the Claude API. Check your network connection.")
    except anthropic.APIStatusError as e:
        sys.exit(f"Claude API error ({e.status_code}): {e.message}")
    if final.stop_reason == "refusal":
        print("Claude declined to answer this question.")
        return
    print()
    for block in final.content:
        if block.type == "text":
            print(block.text)
    print()
