# Causeway

**How is X connected to Y?** Causeway is a connected history tutor for Modern
Indian History, 1757-1947. Ask how the Revolt of 1857 is connected to the
Government of India Act 1935 and it answers with a chain of five sourced
links, each with one sentence you can quote in an exam answer.

It is built for students preparing for UPSC (GS Paper 1) and Class 8-12
board exams, where the hard part is not memorising dates but explaining
*why* one thing led to another.

- **Web explorer** (no install): https://debasisp05.github.io/causeway-history/
- **CLI**: `causeway connect`, `causes`, `consequences`, `practice`
- **MCP server** for Claude Desktop, Claude Code or any MCP host
- **Agent**: `causeway ask --agent "..."` plans Cypher from the ontology

Built for the Relate by Neo4j hackathon ("Context, connected").

```
$ causeway connect "Revolt of 1857" "Government of India Act 1935"

Revolt of 1857 -> Government of India Act 1935  (5 links, a chain of causes)

  1. Revolt of 1857 (1857)
      caused ->
      The revolt was blamed partly on the lack of Indian voices in government,
      so the 1861 Act added Indian non-official members.
      source: Wikipedia: Indian Councils Act 1861
  2. Indian Councils Act 1861 (1861)
      led to ->
  ...
```

## How it uses Relate

**Mode: embedded, single file.** The whole graph is one Relate store,
[`data/history.rl`](data/history.rl), committed to this repo. The CLI, the MCP
server and the agent open it read-only with `relate.connect(path,
read_only=True)`. The web explorer loads the same graph into
**`@relate/relate-wasm`** and runs the same Cypher in the browser.

**Why this mode:**

- *A student's tutor should work offline and install in one line.* There is no
  server to run and no account to create. The store is 370 KB.
- *The data is the product, so it should be versioned like code.* The store is
  rebuilt from reviewable CSVs in `data/seed/` and committed, so anyone can
  diff a change to history and reproduce the exact graph.
- *One graph, three front ends.* Python (CLI, MCP, agent) and the browser
  (WASM) answer the same questions with the same queries.
- *Read-only by default.* The tutor and the agent can never change the
  history; writes are refused by the database, not just by convention.

**Relate features used:** Cypher `SHORTEST 1` path selection and quantified
path patterns (`-[:CAUSED|LED_TO]->{1,10}`) for "how is X connected to Y",
`UNION` queries for causes and reactions, `UNIQUE` and `IS NOT NULL`
constraints created from the ontology, `date()` values, read-only
connections, and the WebAssembly build.

## The ontology

The schema is written to the **Neo4j Ontology Graph Specification 1.1.0**:
[`ontology/causeway.yaml`](ontology/causeway.yaml). It is the single source
of truth, and everything is derived from it:

| What | How it uses the ontology |
|---|---|
| Build | creates a `UNIQUE` constraint for every `key` and `IS NOT NULL` for every `must_exist` |
| Conformance check | `causeway check` verifies labels, relationship endpoints, `one_of`, `pattern` and required properties, and that every `source_id` names a `:Source` |
| Agent and MCP | `get_ontology` returns a planning digest (labels, directions, aliases, rules) that the model plans its Cypher from |
| Web | the legend is generated from the node and relationship descriptions |

Nodes: `Event`, `Law` (also an `Event`), `Person`, `Organisation`, `Place`,
`Source`. Relationships: `CAUSED`, `LED_TO`, `RESPONDED_TO`, `PART_OF`,
`PARTICIPATED_IN`, `ENACTED`, `MEMBER_OF`, `INFLUENCED`, `HAPPENED_AT`,
`CITED_IN`. Every `CAUSED` link carries `why`, `strength` (`DIRECT` or
`CONTRIBUTING`), `source_id` and an `interpretation` flag for links historians
debate.

`make validate` checks the file twice: against the spec's JSON Schema
(vendored in `ontology/vendor/`) and with Neo4j's `@neo4j/ontology-graph-spec`
library (core, labelled, consistent-schema and well-constrained rules).

## Setup and run

Needs Python 3.11+ and (for validation and the WASM test) Node 20+.

```sh
git clone https://github.com/debasisp05/causeway-history
cd causeway-history
make setup                 # .venv with relate-db, mcp, anthropic; npm tools
make check                 # validate the ontology and check the graph conforms
.venv/bin/python -m causeway connect "Rowlatt Act" "Non-Cooperation Movement"
```

CLI commands (`python -m causeway <command>`):

| Command | Question |
|---|---|
| `connect A B [--json]` | How is A connected to B? |
| `causes X [--depth N]` | Why did X happen? |
| `consequences X [--depth N]` | What did X lead to? |
| `practice X [--answers]` | UPSC Prelims MCQ and Mains question on X |
| `search TEXT` | Find node ids by name |
| `ask "QUESTION" [--agent]` | Plain-English question (see below) |
| `ontology` | Print the digest the agent plans from |
| `build` / `check` / `stats` / `export-web` | Rebuild, verify, count, export |

Names are matched loosely, so `"1857"`, `"Gandhi"` or `"Rowlatt"` work.

### Web explorer

`make serve` and open http://localhost:8000. The page loads
`web/graph.json` (exported from the store by `make export`) into Relate WASM.
You can connect two nodes on a 1757-1947 timeline, click any event to expand
its causes and consequences, quiz yourself, and open "Cypher behind this view"
to see every query that ran. It is published to GitHub Pages by
`.github/workflows/pages.yml`.

### MCP server (Claude Desktop, Claude Code, Cursor)

`python -m causeway mcp` runs a stdio MCP server over the read-only store with
seven tools: `get_ontology`, `find_nodes`, `read_cypher`, `connect`, `causes`,
`consequences` and `practice_questions`, plus the resource
`causeway://ontology.yaml`.

- **Claude Code**: this repo ships a `.mcp.json`, so run `claude` in the repo
  folder and approve the `causeway` server.
- **Claude Desktop and others**: copy
  [`agent/mcp-config.example.json`](agent/mcp-config.example.json) into the
  host's MCP config and fill in the absolute path.
- Add [`agent/TUTOR.md`](agent/TUTOR.md) as project instructions so answers
  come as numbered, sourced chains.

### Agent (`--agent`)

```sh
export ANTHROPIC_API_KEY=...        # or: ant auth login
.venv/bin/python -m causeway ask --agent --show-cypher \
  "Which laws did viceroys enact in the 1870s, and what did they lead to?"
```

The agent is Claude with the same tools as the MCP server. Its system prompt
is the ontology digest, so it plans Cypher from the declared labels and
directions instead of guessing the schema. Without `--agent`, `ask` routes
"how is X connected to Y", "why did X happen" and "what did X lead to" to
the built-in queries, with no key needed.

## Where the data lives

| Path | What |
|---|---|
| `data/history.rl` | The Relate store (committed). Rebuild with `make build`. |
| `data/seed/*.csv` | The source of the graph: events, people, organisations, places, sources, links |
| `data/wikidata/` | Wikidata QIDs and a facts snapshot, from `make wikidata` |
| `web/graph.json` | Browser export of the store, from `make export` |

The slice: 102 events (17 of them laws), 57 people, 10 organisations,
25 places and 77 sources, joined by about 310 typed links. Every causal link
names its source: NCERT textbook chapters (Class 8, 10 and 12) and Wikipedia
articles. Summaries and `why` sentences are written in our own words.
Links marked `interpretation: true` are ones historians debate, and the
tutor says so.

To add history, edit the CSVs and run `make build check export`. The build
refuses links to unknown ids, and `check` refuses anything the ontology does
not allow.

## Checking the data

- `make check`: the ontology is valid and the graph conforms to it.
- `make sources`: every source URL resolves.
- `make wikidata`: links nodes to Wikidata, snapshots their dates and lists
  any date that disagrees with ours in `data/wikidata/report.md`.

## Repository layout

```
ontology/   causeway.yaml (the ontology) and the vendored spec schema
data/       history.rl, seed CSVs, Wikidata snapshot
causeway/   Python package: build, conform, queries, CLI, MCP server, agent, export
web/        static explorer (Relate WASM)
agent/      TUTOR.md prompt and MCP host config
scripts/    source-link checker and Wikidata enrichment
tools/      Node: ontology validation with Neo4j's library, WASM smoke test
```

## Limits

Causeway covers a curated slice, not all of Indian history, and it answers
only from links in the graph. If no path exists, it says so rather than
guessing. Causal claims simplify; the `why` sentences are a starting point
for an answer, not a substitute for the textbook.

## License

Code: MIT. Data: CC BY-SA 4.0 (it draws on Wikipedia).
