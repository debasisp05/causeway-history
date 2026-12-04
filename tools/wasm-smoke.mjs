// Proves the committed graph loads into Relate's WebAssembly build and answers
// the same path query as the CLI. Run: node tools/wasm-smoke.mjs
import { readFileSync } from "node:fs";
import init, { RelateDb } from "@relate/relate-wasm";
import { loadGraph, rows } from "../web/load-graph.js";

const wasm = readFileSync(new URL("./node_modules/@relate/relate-wasm/relate_bg.wasm", import.meta.url));
await init({ module_or_path: wasm });
const db = new RelateDb();
const data = JSON.parse(readFileSync(new URL("../web/graph.json", import.meta.url), "utf8"));
const t0 = performance.now();
loadGraph(db, data);
const ms = (performance.now() - t0).toFixed(0);
const count = rows(db, "MATCH (n) RETURN count(n) AS n");
const path = rows(db, "MATCH (a {id: $a}), (b {id: $b}) MATCH p = SHORTEST 1 (a)-[:CAUSED|LED_TO|RESPONDED_TO|PART_OF]->{1,10}(b) RETURN [n IN nodes(p) | n.name] AS chain", { a: "revolt-1857", b: "goi-act-1935" });
console.log(`loaded in ${ms} ms`, JSON.stringify(count));
console.log(JSON.stringify(path, null, 1));
