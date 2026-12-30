#!/usr/bin/env python3
"""Puts the results of retime.py --batch next to the runs from board.py, as a spreadsheet for the board."""
import argparse
import csv

from retime import clock, seconds

COLUMNS = ["category", "place", "was", "runner", "date", "board time", "loads", "without loads", "margin", "rounded",
           "order", "verdict", "video", "run"]
CLOSE = "could be ahead of a run above"
RUN = "https://www.speedrun.com/lsw/runs/"  # as the board's own links are


def whole(t):
    """A time in whole seconds, the nearest: rounding up or down would move every old run the same way."""
    t = int(t + 0.5)
    return f"{t // 3600}:{t // 60 % 60:02}:{t % 60:02}"


def sheet(runs, results):
    """A line per run, by category and time without loads.

    Only a run that came out good gets a place and a time in whole seconds. The others follow in their category with
    what was measured and why it can't be trusted: like a run without a video, they keep their real time.
    "was" is the place by the board's time among these runs. A run whose time less its margin reaches into the time
    plus margin of one above it is marked, as the video can't tell which of the two was faster."""
    results = {r["run"]: r for r in results}
    lines, groups = [], {}
    for run in runs:
        groups.setdefault(run.get("category", ""), []).append(run)
    for category, group in sorted(groups.items()):
        was = {r["run"]: i for i, r in enumerate(sorted(group, key=lambda r: float(r["rta"])), 1)}
        timed, rest = [], []
        for run in group:
            result = results.get(run["run"])
            if result and result["without loads"] and result["verdict"].startswith("good"):
                timed.append((seconds(result["without loads"]), run, result))
            else:
                rest.append((run, result))
        reach = 0.0
        for place, (t, run, result) in enumerate(sorted(timed, key=lambda x: x[0]), 1):
            off = float(result["margin"])
            lines.append({"place": place, "loads": result["loads"], "without loads": clock(t), "margin": result["margin"],
                          "rounded": whole(t), "order": CLOSE if t - off < reach else "", "verdict": result["verdict"],
                          **about(run, was)})
            reach = max(reach, t + off)
        for run, result in sorted(rest, key=lambda x: was[x[0]["run"]]):
            measured = {k: result[k] for k in ("loads", "without loads", "margin")} if result else {}
            lines.append({**measured, "verdict": result["verdict"] if result else "not retimed", **about(run, was)})
    return lines


def about(run, was):
    return {"category": run.get("category", ""), "was": was[run["run"]], "runner": run.get("runner", ""),
            "date": run.get("date", ""), "board time": whole(float(run["rta"])), "video": run.get("video", ""),
            "run": RUN + run["run"]}


def read(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("runs", help="the runs, from board.py")
    ap.add_argument("summary", help="summary.csv from retime.py --batch")
    ap.add_argument("csv", help="write the spreadsheet here")
    a = ap.parse_args()
    lines = sheet(read(a.runs), read(a.summary))
    with open(a.csv, "w", newline="") as f:
        out = csv.DictWriter(f, COLUMNS, restval="")
        out.writeheader()
        out.writerows(lines)
    good = sum(bool(l.get("place")) for l in lines)
    print(f"{len(lines)} runs written: {good} have a time without loads, {sum(bool(l.get('order')) for l in lines)} of them "
          f"too close to order, and {len(lines) - good} keep their real time")


if __name__ == "__main__":
    main()
