"""Check that every source URL in data/seed/sources.csv resolves.

Run on a machine with normal internet access:
    python scripts/check_sources.py
Exits non-zero if any URL fails, and writes data/wikidata/source-check.csv.
"""
import csv
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UA = "causeway-history/0.1 (+https://github.com/debasisp05/causeway-history)"


def check(row):
    req = urllib.request.Request(row["url"], headers={"User-Agent": UA}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return row["id"], r.status, r.geturl()
    except urllib.error.HTTPError as e:
        return row["id"], e.code, row["url"]
    except Exception as e:  # DNS, TLS, timeout
        return row["id"], f"error: {e.__class__.__name__}", row["url"]


def main():
    rows = list(csv.DictReader(open(ROOT / "data/seed/sources.csv", newline="")))
    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(check, rows))
    bad = [r for r in results if r[1] != 200]
    out = ROOT / "data/wikidata/source-check.csv"
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "status", "final_url"])
        w.writerows(results)
    for sid, status, url in bad:
        print(f"FAIL {sid}: {status} {url}")
    print(f"{len(rows) - len(bad)}/{len(rows)} source URLs OK. Report: {out.relative_to(ROOT)}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
