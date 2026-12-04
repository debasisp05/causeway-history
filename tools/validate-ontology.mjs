// Validates ontology/causeway.yaml with Neo4j's official Ontology Graph Spec
// library (@neo4j/ontology-graph-spec). Runs the Core, Labelled and Consistent
// Schema validator sets, which catch what JSON Schema cannot (for example a
// relationship that points at a node id that does not exist).
import { readFileSync } from "node:fs";
import { GraphSpec, GraphModel, Validations } from "@neo4j/ontology-graph-spec";

const path = process.argv[2] ?? "../ontology/causeway.yaml";
const model = GraphSpec.Yaml.decodeFromString(readFileSync(path, "utf8"));
const sets = { core: Validations.core, labelled: Validations.labelled, consistentSchema: Validations.consistentSchema, wellConstrained: Validations.wellConstrained };
let failed = 0;
for (const [name, set] of Object.entries(sets)) {
  const issues = GraphModel.validate(model, set).asJsReadonlyArrayView();
  console.log(`${name}: ${issues.length === 0 ? "ok" : issues.length + " issue(s)"}`);
  for (const i of issues) console.log(`  ${i.code}: ${i.message}${i.path ? " (" + i.path + ")" : ""}`);
  if (name !== "wellConstrained") failed += issues.length;
}
const nodes = model.nodes.asJsReadonlyMapView(), rels = model.relationships.asJsReadonlyMapView();
console.log(`model ${model.id} v${model.version}: ${nodes.size} node types, ${rels.size} relationship definitions`);
process.exit(failed ? 1 : 0);
