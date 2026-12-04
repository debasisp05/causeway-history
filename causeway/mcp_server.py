"""Causeway MCP server: the history graph and its ontology for any MCP host.

Run with `python -m causeway mcp` (stdio). Point Claude Desktop, Claude Code or any
other MCP host at it; see README "Use it from an agent".
"""
from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from . import tools
from .ontology import load

o = load()
INSTRUCTIONS = f"""Causeway is a cause-and-effect graph of Modern Indian History, 1757-1947, stored in a Relate database.
Before writing Cypher, call get_ontology: it says what each label and relationship means and how to plan a query.
Answer only from edges the tools return. Quote each link's `why` and cite its source title. If no edge supports a claim, say so.
Ontology: {o.id} v{o.version}."""

server = MCPServer(name="causeway", title="Causeway history graph", instructions=INSTRUCTIONS, version="0.1.0")


@server.tool(description="Return the ontology digest (Neo4j Ontology Graph Spec): node labels, relationship meanings and directions, aliases, required properties and planning rules. Call this first.")
def get_ontology() -> str:
    return tools.get_ontology()


@server.tool(description="Find node ids for a name or phrase, e.g. 'Rowlatt Act' or 'Gandhi'. Returns up to 5 matches with id, name, labels and start date.")
def find_nodes(text: str) -> str:
    return tools.dumps(tools.find_nodes(text))


@server.tool(description="Run a read-only Cypher query against the history graph (Relate). Use $params for values. Returns at most 200 rows.")
def read_cypher(query: str, params: dict | None = None) -> str:
    try:
        return tools.dumps(tools.read_cypher(query, params))
    except Exception as e:  # return the engine's message so the agent can fix its query
        return tools.dumps({"error": str(e)})


@server.tool(description="How is X connected to Y? Shortest chain of sourced links between two node ids, preferring cause-and-effect links, then people and organisations.")
def connect(from_id: str, to_id: str) -> str:
    return tools.dumps(tools.connect(from_id, to_id))


@server.tool(description="Why did X happen? Causes of an event up to `depth` steps back, each with its explanation and source.")
def causes(node_id: str, depth: int = 2) -> str:
    return tools.dumps(tools.causes(node_id, depth))


@server.tool(description="What did X lead to? Consequences of an event up to `depth` steps forward, each with its explanation and source.")
def consequences(node_id: str, depth: int = 2) -> str:
    return tools.dumps(tools.consequences(node_id, depth))


@server.tool(description="UPSC-style practice questions on an event: a Prelims multiple-choice question and a Mains 'trace how X led to Y' prompt, with answers built from graph paths.")
def practice_questions(node_id: str) -> str:
    return tools.dumps(tools.practice_questions(node_id))


@server.resource("causeway://ontology.yaml", name="ontology", description="The full ontology file (Neo4j Ontology Graph Spec 1.1.0)", mime_type="application/yaml")
def ontology_file() -> str:
    from . import ONTOLOGY
    return ONTOLOGY.read_text(encoding="utf-8")


def main():
    server.run("stdio")


if __name__ == "__main__":
    main()
