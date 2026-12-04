"""Link Causeway nodes to Wikidata and snapshot what Wikidata says about them.

Run on a machine with normal internet access:
    python scripts/enrich_wikidata.py            # find QIDs, fetch facts, write report
    python -m causeway build && make check       # rebuild with wikidata_qid set

How a QID is found, best first:
  1. Events whose source is a Wikipedia article: the article's own Wikidata item.
  2. Otherwise a Wikidata search on the name; the top hit is kept only if its
     dates agree with ours (within a year), and marked for review otherwise.

Writes (all committed, so the build stays offline and reproducible):
  data/wikidata/qids.csv       id, qid, label, description, method, review
  data/wikidata/snapshot.json  per QID: label, description, dates, coordinates
  data/wikidata/report.md      places where Wikidata's dates differ from ours
Review rows marked review=yes, fix or delete them, then rebuild.
"""
import csv
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED, OUT = ROOT / "data/seed", ROOT / "data/wikidata"
API = "https://www.wikidata.org/w/api.php"
UA = "causeway-history/0.1 (+https://github.com/debasisp05/causeway-history)"
DATE_PROPS = {"P585": "point in time", "P580": "start", "P582": "end", "P571": "inception", "P569": "born", "P570": "died", "P577": "published"}


def api(**params):
    params |= {"format": "json"}
    req = urllib.request.Request(API + "?" + urllib.parse.urlencode(params), headers={"User-Agent": UA})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception:
            time.sleep(2 ** attempt)
    raise SystemExit(f"Wikidata API failed for {params}")


def rows(name):
    return list(csv.DictReader(open(SEED / name, newline="")))


def from_wikipedia(urls):
    """Map Wikipedia article URLs to QIDs, 50 titles per call."""
    titles = {urllib.parse.unquote(u.rsplit("/wiki/", 1)[1]).replace("_", " "): u for u in urls}
    out, keys = {}, list(titles)
    for i in range(0, len(keys), 50):
        res = api(action="wbgetentities", sites="enwiki", titles="|".join(keys[i:i + 50]), props="sitelinks", sitefilter="enwiki", redirects="yes")
        for qid, ent in res.get("entities", {}).items():
            if qid.startswith("Q"):
                t = ent["sitelinks"]["enwiki"]["title"]
                for k in keys[i:i + 50]:
                    if k.lower() == t.lower():
                        out[titles[k]] = qid
        time.sleep(0.5)
    return out


def search(name):
    res = api(action="wbsearchentities", search=name, language="en", limit=1, type="item")
    hits = res.get("search", [])
    return (hits[0]["id"], hits[0].get("label", ""), hits[0].get("description", "")) if hits else (None, "", "")


def facts(qids):
    snap = {}
    qids = sorted(set(qids))
    for i in range(0, len(qids), 50):
        res = api(action="wbgetentities", ids="|".join(qids[i:i + 50]), props="labels|descriptions|claims", languages="en")
        for qid, ent in res.get("entities", {}).items():
            claims = ent.get("claims", {})
            f = {"label": ent.get("labels", {}).get("en", {}).get("value"), "description": ent.get("descriptions", {}).get("en", {}).get("value")}
            for p, name in DATE_PROPS.items():
                for c in claims.get(p, [])[:1]:
                    v = c["mainsnak"].get("datavalue", {}).get("value", {})
                    if "time" in v:
                        f[name] = v["time"].lstrip("+")[:10]
            for c in claims.get("P625", [])[:1]:
                v = c["mainsnak"].get("datavalue", {}).get("value", {})
                f["lat"], f["lon"] = v.get("latitude"), v.get("longitude")
            snap[qid] = f
        time.sleep(0.5)
    return snap


def year(s):
    try:
        return int(str(s)[:4])
    except (TypeError, ValueError):
        return None


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    sources = {r["id"]: r for r in rows("sources.csv")}
    events, people, orgs, places = rows("events.csv"), rows("people.csv"), rows("organisations.csv"), rows("places.csv")

    # 1. Events cited to their own Wikipedia article. Several events can share a
    # broad article (e.g. "Bhagat Singh"); only the first event per article keeps it.
    wp = {e["id"]: sources[e["source"]]["url"] for e in events if sources.get(e["source"], {}).get("kind") == "WIKIPEDIA"}
    by_url = from_wikipedia(set(wp.values()))
    found, used = {}, set()
    for eid, url in wp.items():
        qid = by_url.get(url)
        if qid and qid not in used:
            found[eid] = (qid, "wikipedia-article")
            used.add(qid)

    # 2. Everything else by search.
    ours = {}
    for kind, items, date_key in (("event", events, "start"), ("person", people, "born"), ("organisation", orgs, "founded"), ("place", places, None)):
        for r in items:
            ours[r["id"]] = (r["name"], r.get(date_key) if date_key else None)
            if r["id"] not in found:
                qid, _, _ = search(r["name"])
                if qid:
                    found[r["id"]] = (qid, "search")
                time.sleep(0.3)

    snap = facts(q for q, _ in found.values())
    report, out_rows = [], []
    for nid, (qid, method) in sorted(found.items()):
        f = snap.get(qid, {})
        name, our_date = ours[nid]
        theirs = next((f[k] for k in ("point in time", "start", "inception", "born", "published") if f.get(k)), None)
        mismatch = year(our_date) and year(theirs) and abs(year(our_date) - year(theirs)) > 1
        review = method == "search" and (mismatch or not theirs and nid in {e["id"] for e in events})
        out_rows.append([nid, qid, f.get("label", ""), f.get("description", ""), method, "yes" if review else ""])
        if mismatch:
            report.append(f"| {nid} | {name} | {our_date} | {qid} {f.get('label', '')} | {theirs} |")

    with open(OUT / "qids.csv", "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["id", "qid", "label", "description", "method", "review"])
        w.writerows(out_rows)
    (OUT / "snapshot.json").write_text(json.dumps(snap, indent=1, ensure_ascii=False, sort_keys=True))
    (OUT / "report.md").write_text("# Wikidata date check\n\nRows where Wikidata's year differs from the seed by more than one year. "
                                   "Either the match is wrong (fix or delete the row in qids.csv) or our date needs checking.\n\n"
                                   "| id | name | our date | Wikidata item | Wikidata date |\n|---|---|---|---|---|\n" + "\n".join(report) + "\n")
    missing = len(ours) - len(found)
    print(f"Linked {len(found)} of {len(ours)} nodes ({missing} without a match); {sum(1 for r in out_rows if r[5])} marked for review; {len(report)} date mismatches.")
    print("Next: review data/wikidata/qids.csv, then python -m causeway build && make check")


if __name__ == "__main__":
    main()
