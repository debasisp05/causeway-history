// Causeway web explorer. Loads web/graph.json (exported from data/history.rl)
// into Relate's WebAssembly build and answers every view with Cypher.
import init, { RelateDb } from "https://cdn.jsdelivr.net/npm/@relate/relate-wasm@1.5.0/relate.js";
import { loadGraph } from "./load-graph.js";

const CAUSAL = "CAUSED|LED_TO|RESPONDED_TO|PART_OF";
const PEOPLE = "PARTICIPATED_IN|MEMBER_OF|INFLUENCED|ENACTED";
const HOP_FIELDS = "[r IN relationships(p) | {type: type(r), from: startNode(r).id, to: endNode(r).id, why: r.why, source: r.source_id, strength: r.strength, interpretation: r.interpretation, role: r.role}]";
const NODE_FIELDS = "[n IN nodes(p) | {id: n.id, name: n.name, labels: labels(n), start: toString(n.start)}]";
const CAUSES = `MATCH (c:Event)-[r:CAUSED]->(x {id: $id}) RETURN c.id AS id, c.name AS name, toString(c.start) AS start, r.why AS why, r.source_id AS source, r.strength AS strength, r.interpretation AS interpretation, 'CAUSED' AS type
UNION MATCH (x {id: $id})-[r:RESPONDED_TO]->(c:Event) RETURN c.id AS id, c.name AS name, toString(c.start) AS start, r.why AS why, r.source_id AS source, 'DIRECT' AS strength, null AS interpretation, 'RESPONDED_TO' AS type`;
const CONSEQUENCES = `MATCH (x {id: $id})-[r:CAUSED|LED_TO]->(c:Event) RETURN c.id AS id, c.name AS name, toString(c.start) AS start, r.why AS why, r.source_id AS source, r.strength AS strength, r.interpretation AS interpretation, type(r) AS type
UNION MATCH (c:Event)-[r:RESPONDED_TO]->(x {id: $id}) RETURN c.id AS id, c.name AS name, toString(c.start) AS start, r.why AS why, r.source_id AS source, 'DIRECT' AS strength, null AS interpretation, 'RESPONDED_TO' AS type`;
const REL_WORDS = { CAUSED: "caused", LED_TO: "led to", RESPONDED_TO: "responded to", PART_OF: "part of", PARTICIPATED_IN: "took part in", MEMBER_OF: "member of", INFLUENCED: "influenced", ENACTED: "enacted" };
const LANES = [
  { name: "Wars, revolts and crises", kinds: ["BATTLE", "WAR", "REVOLT", "MASSACRE", "FAMINE"] },
  { name: "Laws and policy", kinds: ["LAW", "POLICY", "AGREEMENT", "PARTITION"] },
  { name: "Movements", kinds: ["MOVEMENT"] },
  { name: "Sessions, commissions, talks", kinds: ["SESSION", "COMMISSION", "CONFERENCE"] },
  { name: "Other turning points", kinds: ["OTHER"] },
];

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const yr = (d) => (d ? d.slice(0, 4) : "");

let db, nodes = new Map(), sources = new Map(), events = [], causalEdges = [], log = [];
const view = { path: null, selected: null };

function q(cypher, params = null, note = "") {
  const res = JSON.parse(db.execute(cypher, params ? JSON.stringify(params) : null));
  if (res.error) throw new Error(`${res.error.message || JSON.stringify(res.error)}\n${cypher}`);
  if (note) log.push({ note, cypher, params });
  return res.rows;
}
function flushLog() {
  $("#cypher-log").textContent = log.map((l) => `// ${l.note}${l.params ? "  params: " + JSON.stringify(l.params) : ""}\n${l.cypher.trim()}\n`).join("\n");
}

// ---- name resolution (same scoring as causeway/queries.py) -------------
function resolve(text) {
  const t = text.trim().toLowerCase();
  if (nodes.has(t)) return t;
  const words = new Set(t.match(/[a-z0-9]+/g) || []);
  let best = null, bestScore = 20;
  for (const n of nodes.values()) {
    if (n.labels.includes("Source")) continue;
    const name = (n.name || "").toLowerCase();
    let s;
    if (name === t) s = 100;
    else {
      const nw = new Set((name + " " + n.id.replace(/-/g, " ")).match(/[a-z0-9]+/g) || []);
      const hit = [...words].filter((w) => nw.has(w)).length;
      s = (hit / Math.max(words.size, 1)) * 50 + (hit / Math.max(nw.size, 1)) * 30 + (name.includes(t) ? 20 : 0) + (n.labels.includes("Event") ? 5 : 0);
    }
    if (s > bestScore) { best = n.id; bestScore = s; }
  }
  return best;
}

// ---- 1. How is X connected to Y? --------------------------------------
function connect(a, b) {
  const both = nodes.get(a).labels.includes("Person") && nodes.get(b).labels.includes("Person");
  const attempts = [
    ...(both ? [["a line of mentors", `MATCH (a {id: $a}), (b {id: $b}) MATCH p = SHORTEST 1 (a)-[:INFLUENCED]-{1,6}(b) RETURN ${NODE_FIELDS} AS nodes, ${HOP_FIELDS} AS hops`]] : []),
    ["a chain of causes", `MATCH (a {id: $a}), (b {id: $b}) MATCH p = SHORTEST 1 (a)-[:${CAUSAL}]->{1,10}(b) RETURN ${NODE_FIELDS} AS nodes, ${HOP_FIELDS} AS hops`],
    ["a chain of causes (read backwards)", `MATCH (a {id: $a}), (b {id: $b}) MATCH p = SHORTEST 1 (b)-[:${CAUSAL}]->{1,10}(a) RETURN ${NODE_FIELDS} AS nodes, ${HOP_FIELDS} AS hops`],
    ["linked events", `MATCH (a {id: $a}), (b {id: $b}) MATCH p = SHORTEST 1 (a)-[:${CAUSAL}]-{1,10}(b) RETURN ${NODE_FIELDS} AS nodes, ${HOP_FIELDS} AS hops`],
    ["through people and organisations", `MATCH (a {id: $a}), (b {id: $b}) MATCH p = SHORTEST 1 (a)-[:${CAUSAL}|${PEOPLE}]-{1,10}(b) RETURN ${NODE_FIELDS} AS nodes, ${HOP_FIELDS} AS hops`],
  ];
  for (const [kind, cypher] of attempts) {
    const rows = q(cypher, { a, b }, `connect: try ${kind}`);
    if (rows.length) return { kind, ...rows[0] };
  }
  return null;
}

function srcHtml(id) {
  const s = sources.get(id);
  return s ? `<div class="src">Source: <a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a></div>` : "";
}
function strengthPills(h) {
  return `${h.strength === "CONTRIBUTING" ? '<span class="pill">contributing</span>' : h.strength === "DIRECT" ? '<span class="pill">direct</span>' : ""}${h.interpretation ? '<span class="pill">debated</span>' : ""}`;
}

function showChain(a, b) {
  log = [];
  const el = $("#chain");
  const p = connect(a, b);
  view.path = p;
  location.hash = `connect=${a},${b}`;
  if (!p) {
    el.innerHTML = `<h2>The chain</h2><p>No path in the graph links <b>${esc(nodes.get(a).name)}</b> and <b>${esc(nodes.get(b).name)}</b>. Causeway answers only from sourced links, so it will not guess.</p>`;
  } else {
    const n = p.hops.length;
    let html = `<h2>${esc(p.nodes[0].name)} → ${esc(p.nodes.at(-1).name)}</h2><p class="muted summary-line">${n} link${n === 1 ? "" : "s"}, ${esc(p.kind)}.</p><ol class="steps">`;
    p.nodes.forEach((node, i) => {
      html += `<li class="step"><button class="name" data-open="${esc(node.id)}">${esc(node.name)}</button> <span class="yr">${yr(node.start)}</span>`;
      const h = p.hops[i];
      if (h) {
        const forward = h.from === node.id;
        const word = REL_WORDS[h.type] || h.type.toLowerCase();
        html += `<div class="link"><span class="rel">${forward ? word + " ↓" : "↑ " + word}</span>${strengthPills(h)}`;
        if (h.why) html += `<div>${esc(h.why)}</div>`;
        else if (h.role) html += `<div class="muted">Role: ${esc(h.role)}</div>`;
        html += `${srcHtml(h.source)}</div>`;
      }
      html += "</li>";
    });
    el.innerHTML = html + "</ol>";
  }
  drawTimeline();
  flushLog();
}

// ---- 2 and 3. Why did X happen? What did it lead to? ------------------
function treeItems(id, cypher, label) {
  const rows = q(cypher, { id }, `${label} of ${id}`).sort((x, y) => (x.start || "").localeCompare(y.start || ""));
  if (!rows.length) return `<p class="muted">None in the graph yet.</p>`;
  return `<ul class="tree">${rows.map((r) => `<li data-id="${esc(r.id)}" data-kind="${label}">
    <div class="head"><button class="expand" title="Expand ${label}" aria-label="Expand ${label} of ${esc(r.name)}">+</button>
    <button class="linkish" data-open="${esc(r.id)}">${esc(r.name)}</button> <span class="yr">${yr(r.start)}</span>${r.type === "RESPONDED_TO" ? '<span class="pill">reaction</span>' : r.type === "LED_TO" ? '<span class="pill">sequence</span>' : ""}${strengthPills(r)}</div>
    <p class="why">${esc(r.why)}</p>${srcHtml(r.source)}</li>`).join("")}</ul>`;
}

function showDetail(id) {
  log = [];
  view.selected = id;
  const n = nodes.get(id);
  const el = $("#detail");
  if (!n.labels.includes("Event")) { showEntity(id); return; }
  const [info] = q(`MATCH (n {id: $id}) OPTIONAL MATCH (n)-[:HAPPENED_AT]->(pl:Place) OPTIONAL MATCH (n)-[:CITED_IN]->(s:Source)
RETURN n.name AS name, n.kind AS kind, toString(n.start) AS start, toString(n.end) AS end, n.summary AS summary, labels(n) AS labels, pl.name AS place, collect({title: s.title, url: s.url}) AS sources`, { id }, "event details");
  const people = q(`MATCH (x)-[r:PARTICIPATED_IN|ENACTED]->(n {id: $id}) RETURN x.id AS id, x.name AS name, coalesce(r.role, 'enacted') AS role ORDER BY name`, { id }, "people and organisations involved");
  const when = info.end && info.end !== "null" ? `${yr(info.start)}-${yr(info.end)}` : yr(info.start);
  el.innerHTML = `<h2>${esc(info.name)} <span class="yr">${when}</span></h2>
    <p class="summary-line">${esc(info.summary)}</p>
    <p class="muted" style="font-size:13px;margin:-6px 0 8px">${esc(info.kind.toLowerCase())}${info.place ? " · " + esc(info.place) : ""}
      ${info.sources.filter((s) => s.url).map((s) => ` · <a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a>`).join("")}</p>
    ${people.length ? `<ul class="people">${people.map((p) => `<li><button class="linkish" data-open="${esc(p.id)}">${esc(p.name)}</button> <span class="muted">${esc(p.role)}</span></li>`).join("")}</ul>` : ""}
    <h3>Why did it happen?</h3>${treeItems(id, CAUSES, "causes")}
    <h3>What did it lead to?</h3>${treeItems(id, CONSEQUENCES, "consequences")}
    <h3>Practise</h3><div id="practice"><button class="primary" id="quiz">Quiz me on this</button></div>`;
  $("#quiz").onclick = () => showPractice(id);
  location.hash = `node=${id}`;
  drawTimeline();
  flushLog();
}

function showEntity(id) {
  const n = nodes.get(id);
  const rows = q(`MATCH (n {id: $id})-[r]-(m) WHERE type(r) <> 'CITED_IN'
RETURN type(r) AS type, startNode(r).id = $id AS out, m.id AS id, m.name AS name, labels(m) AS labels, toString(m.start) AS start, r.role AS role, r.why AS why ORDER BY start`, { id }, "everything linked to this node");
  const group = (title, f) => {
    const g = rows.filter(f);
    return g.length ? `<h3>${title}</h3><ul class="tree">${g.map((r) => `<li><div class="head"><button class="linkish" data-open="${esc(r.id)}">${esc(r.name)}</button> <span class="yr">${yr(r.start)}</span>${r.role ? ` <span class="muted">${esc(r.role)}</span>` : ""}</div>${r.why ? `<p class="why">${esc(r.why)}</p>` : ""}</li>`).join("")}</ul>` : "";
  };
  $("#detail").innerHTML = `<h2>${esc(n.name)}</h2><p class="summary-line">${esc(n.role || n.summary || "")}</p>
    ${group("Influenced by", (r) => r.type === "INFLUENCED" && !r.out)}
    ${group("Influenced", (r) => r.type === "INFLUENCED" && r.out)}
    ${group("Member of", (r) => r.type === "MEMBER_OF" && r.out)}
    ${group("Members", (r) => r.type === "MEMBER_OF" && !r.out)}
    ${group("Laws enacted", (r) => r.type === "ENACTED")}
    ${group("Events", (r) => r.type === "PARTICIPATED_IN" || r.type === "HAPPENED_AT")}`;
  location.hash = `node=${id}`;
  drawTimeline();
  flushLog();
}

function expand(li) {
  if (li.querySelector(":scope > .tree, :scope > p.muted.sub")) { li.querySelector(":scope > .tree, :scope > p.muted.sub").remove(); li.querySelector(".expand").textContent = "+"; return; }
  const kind = li.dataset.kind;
  const html = treeItems(li.dataset.id, kind === "causes" ? CAUSES : CONSEQUENCES, kind).replace('<p class="muted">', '<p class="muted sub">');
  li.insertAdjacentHTML("beforeend", html);
  li.querySelector(".expand").textContent = "−";
  flushLog();
}

// ---- 4. UPSC-style practice -------------------------------------------
const shuffle = (a) => { for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };

function showPractice(id) {
  const target = nodes.get(id);
  const year = +yr(target.start);
  const direct = q(`MATCH (c:Event)-[r:CAUSED]->(x {id: $id}) RETURN c.id AS id, c.name AS name, r.why AS why, r.source_id AS source`, { id }, "practice: direct causes (the right answers)");
  const linked = new Set(q(`MATCH (x {id: $id})-[:${CAUSAL}]-{1,3}(m) RETURN DISTINCT m.id AS id`, { id }, "practice: everything within 3 links (never a distractor)").map((r) => r.id));
  linked.add(id);
  const pool = q(`MATCH (e:Event) WHERE e.start >= date($lo) AND e.start <= date($hi) RETURN e.id AS id, e.name AS name`, { lo: `${year - 25}-01-01`, hi: `${year + 25}-12-31` }, "practice: unlinked events within 25 years (distractors)").filter((r) => !linked.has(r.id));
  const chains = q(`MATCH p = (a {id: $id})-[:CAUSED|LED_TO]->{2,5}(b:Event) RETURN ${NODE_FIELDS} AS nodes, ${HOP_FIELDS} AS hops ORDER BY length(p) DESC LIMIT 20`, { id }, "practice: longest forward chains (Mains question)")
    .filter((r) => new Set(r.nodes.map((n) => n.id)).size === r.nodes.length);
  let html = "";
  if (direct.length && pool.length >= 3) {
    const answer = direct[Math.floor(Math.random() * direct.length)];
    const options = shuffle([answer, ...shuffle(pool).slice(0, 3)]);
    html += `<div class="mcq"><p><b>Prelims.</b> Which of these was a cause of the ${esc(target.name)} (${year})?</p><ol>${options.map((o) => `<li><button data-right="${o.id === answer.id}">${esc(o.name)}</button></li>`).join("")}</ol>
      <div class="explain" hidden><p>${esc(answer.why)}</p>${srcHtml(answer.source)}</div></div>`;
  } else {
    html += `<p class="muted">No Prelims question here: the graph has no direct cause for this event yet.</p>`;
  }
  if (chains.length) {
    const c = chains[Math.floor(Math.random() * Math.min(5, chains.length))];
    html += `<p style="margin-top:14px"><b>Mains.</b> Trace how the ${esc(c.nodes[0].name)} led to the ${esc(c.nodes.at(-1).name)}. (150 words)</p>
      <details><summary>Answer points from the graph</summary><ol>${c.hops.map((h, i) => `<li><b>${esc(c.nodes[i].name)} → ${esc(c.nodes[i + 1].name)}.</b> ${esc(h.why)}${srcHtml(h.source)}</li>`).join("")}</ol></details>`;
  }
  html += `<p><button class="ghost" id="again">Another question</button></p>`;
  $("#practice").innerHTML = html;
  $("#practice").querySelectorAll(".mcq button").forEach((b) => b.onclick = () => {
    $("#practice").querySelectorAll(".mcq button").forEach((x) => { x.disabled = true; if (x.dataset.right === "true") x.classList.add("right"); });
    if (b.dataset.right !== "true") b.classList.add("wrong");
    $("#practice .explain").hidden = false;
  });
  $("#again").onclick = () => showPractice(id);
  flushLog();
}

// ---- Timeline ----------------------------------------------------------
const W = 1000, PAD = 18, LANE_H = 46, TOP = 10, X0 = 1757, X1 = 1948;
const xOf = (d) => PAD + ((+d.slice(0, 4) + (+d.slice(5, 7) - 1) / 12 - X0) / (X1 - X0)) * (W - 2 * PAD);
const laneOf = (kind) => Math.max(0, LANES.findIndex((l) => l.kinds.includes(kind)));
const pos = new Map();

function layout() {
  const lastX = LANES.map(() => [-99, -99, -99]);
  for (const e of [...events].sort((a, b) => a.start.localeCompare(b.start))) {
    const lane = laneOf(e.kind), x = xOf(e.start);
    let sub = lastX[lane].findIndex((lx) => x - lx >= 9);
    if (sub < 0) sub = lastX[lane].indexOf(Math.min(...lastX[lane]));
    lastX[lane][sub] = x;
    pos.set(e.id, { x, y: TOP + lane * LANE_H + 10 + sub * 12, lane });
  }
}

function drawTimeline() {
  const H = TOP + LANES.length * LANE_H + 24;
  const svg = $("#timeline");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const onPath = new Set(view.path ? view.path.nodes.map((n) => n.id) : []);
  const focus = view.selected && pos.has(view.selected) ? view.selected : null;
  let s = `<g class="axis">`;
  for (let y = 1760; y <= 1940; y += 20) s += `<line x1="${xOf(y + "-01")}" x2="${xOf(y + "-01")}" y1="${TOP}" y2="${H - 20}"/><text x="${xOf(y + "-01")}" y="${H - 6}" text-anchor="middle">${y}</text>`;
  s += `</g>`;
  if (focus) {
    for (const e of causalEdges) if (e.a === focus || e.b === focus) {
      const p = pos.get(e.a), q2 = pos.get(e.b);
      if (p && q2) s += `<path class="edge" d="M${p.x},${p.y} C${(p.x + q2.x) / 2},${p.y - 30} ${(p.x + q2.x) / 2},${q2.y - 30} ${q2.x},${q2.y}"/>`;
    }
  }
  const dim = onPath.size > 0;
  for (const e of events) {
    const p = pos.get(e.id);
    s += `<circle class="dot${dim && !onPath.has(e.id) ? " dim" : ""}" data-open="${esc(e.id)}" cx="${p.x.toFixed(1)}" cy="${p.y}" r="4.5" fill="var(--lane-${p.lane})"><title>${esc(e.name)} (${yr(e.start)})</title></circle>`;
  }
  if (view.path) {
    const pts = view.path.nodes.map((n) => pos.get(n.id)).filter(Boolean);
    if (pts.length > 1) s += `<polyline class="path-line" points="${pts.map((p) => `${p.x},${p.y}`).join(" ")}"/>`;
    view.path.nodes.forEach((n, i) => { const p = pos.get(n.id); if (p) s += `<g class="badge" data-open="${esc(n.id)}"><circle cx="${p.x}" cy="${p.y}" r="8"/><text x="${p.x}" y="${p.y}">${i + 1}</text><title>${esc(n.name)}</title></g>`; });
  }
  if (focus) { const p = pos.get(focus); s += `<circle class="sel" cx="${p.x}" cy="${p.y}" r="9"/>`; }
  svg.innerHTML = s;
}

// ---- wiring ------------------------------------------------------------
document.addEventListener("click", (ev) => {
  const open = ev.target.closest("[data-open]");
  if (open) { showDetail(open.dataset.open); if (window.innerWidth < 760) $("#detail").scrollIntoView({ behavior: "smooth" }); return; }
  const ex = ev.target.closest(".expand");
  if (ex) expand(ex.closest("li"));
});

$("#connect-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const a = resolve($("#from").value), b = resolve($("#to").value);
  if (!a || !b) { $("#chain").innerHTML = `<h2>The chain</h2><p>Couldn't find ${!a ? `“${esc($("#from").value)}”` : `“${esc($("#to").value)}”`} in the graph. Try a name from the suggestions.</p>`; return; }
  showChain(a, b);
});
$("#demos").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-a]");
  if (!b) return;
  $("#from").value = nodes.get(b.dataset.a).name;
  $("#to").value = nodes.get(b.dataset.b).name;
  showChain(b.dataset.a, b.dataset.b);
});

function fromHash() {
  const h = decodeURIComponent(location.hash.slice(1));
  if (h.startsWith("connect=")) {
    const [a, b] = h.slice(8).split(",");
    if (nodes.has(a) && nodes.has(b)) { $("#from").value = nodes.get(a).name; $("#to").value = nodes.get(b).name; showChain(a, b); }
  } else if (h.startsWith("node=") && nodes.has(h.slice(5))) showDetail(h.slice(5));
}

async function main() {
  try {
    const t0 = performance.now();
    await init({ module_or_path: new URL("https://cdn.jsdelivr.net/npm/@relate/relate-wasm@1.5.0/relate_bg.wasm") });
    db = new RelateDb();
    const data = await (await fetch("graph.json")).json();
    loadGraph(db, data);
    const ms = Math.round(performance.now() - t0);
    for (const r of q(`MATCH (n) RETURN n.id AS id, n.name AS name, labels(n) AS labels, toString(n.start) AS start, n.role AS role, n.summary AS summary, n.title AS title, n.url AS url`, null, "load every node for search")) {
      if (r.labels.includes("Source")) sources.set(r.id, r);
      nodes.set(r.id, r);
    }
    events = q(`MATCH (e:Event) RETURN e.id AS id, e.name AS name, e.kind AS kind, toString(e.start) AS start`, null, "events for the timeline");
    causalEdges = q(`MATCH (a:Event)-[r:${CAUSAL}]->(b:Event) RETURN a.id AS a, b.id AS b, type(r) AS type`, null, "causal links for the timeline");
    const [count] = q(`MATCH ()-[r]->() RETURN count(r) AS n`);
    $("#status").textContent = `Relate ${"1.5.0"} (WebAssembly) loaded ${nodes.size} nodes and ${count.n} relationships in ${ms} ms. Every answer below is a Cypher query running in this tab.`;
    $("#names").innerHTML = [...nodes.values()].filter((n) => !n.labels.includes("Source") && !n.labels.includes("Place")).sort((a, b) => a.name.localeCompare(b.name)).map((n) => `<option value="${esc(n.name)}">`).join("");
    $("#lanes").innerHTML = LANES.map((l, i) => `<li><i style="background:var(--lane-${i})"></i>${l.name}</li>`).join("");
    const lg = data.ontology.legend;
    $("#legend").innerHTML = `<dl>${Object.entries(lg.nodes).map(([k, v]) => `<dt>(:${k}${v.implied.length ? ":" + v.implied.join(":") : ""})</dt><dd>${esc(v.description)}</dd>`).join("")}</dl>
      <dl>${Object.entries(lg.relationships).filter(([k]) => k !== "CITED_IN").map(([k, v]) => `<dt>-[:${k}]-></dt><dd>${esc(v)}</dd>`).join("")}</dl>`;
    layout();
    drawTimeline();
    flushLog();
    if (location.hash) fromHash();
    else $("#demos button").click();
  } catch (err) {
    $("#status").textContent = `Could not start: ${err.message}`;
    console.error(err);
  }
}
main();
