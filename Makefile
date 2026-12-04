PY ?= .venv/bin/python

.PHONY: setup build check validate conform export demo serve sources wikidata

setup:            ## create .venv and install Python + Node tooling
	python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
	cd tools && npm ci --silent

build:            ## rebuild data/history.rl from data/seed/*.csv
	$(PY) -m causeway build

validate:         ## validate the ontology file (JSON Schema + Neo4j's spec library)
	.venv/bin/check-jsonschema --schemafile ontology/vendor/ontology-graph-spec-1.1.0.schema.json ontology/causeway.yaml
	cd tools && node validate-ontology.mjs ../ontology/causeway.yaml

conform:          ## check the graph obeys the ontology
	$(PY) -m causeway check

check: validate conform   ## all three checks

export:           ## write web/graph.json for the WASM explorer, then smoke-test it
	$(PY) -m causeway export-web
	cd tools && node wasm-smoke.mjs | head -3

demo:
	$(PY) -m causeway connect "Revolt of 1857" "Government of India Act 1935"

serve:            ## open the web explorer at http://localhost:8000
	$(PY) -m http.server 8000 -d web

sources:          ## check every source URL resolves (needs internet)
	$(PY) scripts/check_sources.py

wikidata:         ## link nodes to Wikidata and snapshot their facts (needs internet)
	$(PY) scripts/enrich_wikidata.py
