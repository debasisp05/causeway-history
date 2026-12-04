// Replays web/graph.json (exported from data/history.rl) into an in-memory
// Relate WASM database. Shared by the web page and the Node smoke test.
export function loadGraph(db, data) {
  const byLabels = new Map();
  for (const n of data.nodes) {
    const key = n.labels.slice().sort().join(":");
    if (!byLabels.has(key)) byLabels.set(key, []);
    byLabels.get(key).push(n.props);
  }
  for (const [labels, rows] of byLabels) {
    db.execute(
      `UNWIND $rows AS row CREATE (n:${labels}) SET n += row,
         n.start = CASE WHEN row.start IS NULL THEN NULL ELSE date(row.start) END,
         n.end = CASE WHEN row.end IS NULL THEN NULL ELSE date(row.end) END`,
      JSON.stringify({ rows })
    );
  }
  db.execute("CREATE INDEX node_id IF NOT EXISTS FOR (n:Event) ON (n.id)", null);
  const byType = new Map();
  for (const r of data.relationships) {
    if (!byType.has(r.type)) byType.set(r.type, []);
    byType.get(r.type).push({ a: r.a, b: r.b, props: r.props });
  }
  for (const [type, pairs] of byType) {
    db.execute(
      `UNWIND $pairs AS p MATCH (x {id: p.a}), (y {id: p.b}) CREATE (x)-[r:${type}]->(y) SET r += p.props`,
      JSON.stringify({ pairs })
    );
  }
}

export function rows(db, cypher, params = null) {
  const res = JSON.parse(db.execute(cypher, params ? JSON.stringify(params) : null));
  return res;
}
