#!/usr/bin/env python3
"""Lists the full-game PC runs of LEGO Star Wars: The Video Game on speedrun.com, as a CSV for retime.py --batch."""
import argparse
import csv
import json
import sys
import urllib.request

RUNS = "https://www.speedrun.com/api/v1/runs?game=yd4oog1e&platform=8gej2n93&status=verified&embed=category,players&max=200"


def pages(url):
    while url:
        with urllib.request.urlopen(url, timeout=60) as f:
            page = json.load(f)
        yield from page["data"]
        url = next((l["uri"] for l in page["pagination"]["links"] if l["rel"] == "next"), None)


def row(run):
    """A line for retime.py. A run in several videos can't be measured, so it has no video."""
    links = [v["uri"] for v in (run["videos"] or {}).get("links") or [] if v.get("uri")]
    names = [p["names"]["international"] if p["rel"] == "user" else p["name"] for p in run["players"]["data"]]
    return {"run": run["id"], "runner": " & ".join(names), "date": run["date"], "category": run["category"]["data"]["name"],
            "rta": run["times"]["realtime_t"] or run["times"]["primary_t"], "video": links[0] if len(links) == 1 else ""}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("csv", help="write the runs here")
    ap.add_argument("--category", help="only this category")
    a = ap.parse_args()
    rows = [row(r) for r in pages(RUNS) if not r["level"]]
    if a.category:
        rows = [r for r in rows if r["category"] == a.category]
    rows.sort(key=lambda r: (r["category"], r["rta"]))
    left = [r for r in rows if not r["video"]]
    with open(a.csv, "w", newline="") as f:
        out = csv.DictWriter(f, list(rows[0]) if rows else ["run"])
        out.writeheader()
        out.writerows(r for r in rows if r["video"])
    print(f"{len(rows) - len(left)} runs written")
    for r in left:
        print(f"left out, as it has no video or several: {r['run']} {r['category']} by {r['runner']}", file=sys.stderr)


if __name__ == "__main__":
    main()
