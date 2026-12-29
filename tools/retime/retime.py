#!/usr/bin/env python3
"""Finds the loads in a video of LEGO Star Wars: The Video Game (PC) and adds up what a load
remover would have taken off, following the same rules as lsw1.asl. See README.md."""
import argparse
import base64
import csv
import html
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np

H, W = 120, 160  # the game picture is reduced to this
RB, CB = 8, 4  # row profiles are taken in RB columns bands, column profiles in CB row bands
TRIM = 4  # lines ignored at each side, where a crop is rarely exact
SPEEDS = (1.0, 2.0)  # screens per second: room to room, and everything else
GAIN = 4  # profiles are stored as uint8 * GAIN; brighter than 63 saturates, which is still "not blank"

# When the picture begins to change, measured against the game's memory (see README.md).
WIPE_OUT = 0.030
TEXT = 0.155
CUT = 0.002


@dataclass
class Load:
    start: float
    end: float
    kind: str = "load"
    notes: list = field(default_factory=list)

    @property
    def length(self):
        return self.end - self.start


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate,avg_frame_rate:format=duration", "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    info = json.loads(out)
    s = info["streams"][0]
    rate = lambda t: (lambda a, b: float(a) / float(b) if float(b) else 0.0)(*t.split("/"))
    fps = rate(s["r_frame_rate"])
    if not 10 <= fps <= 61:  # variable frame rate recordings report nonsense here
        fps = 60.0
    return s["width"], s["height"], fps, float(info["format"].get("duration", 0))


def reduce(v):
    """Brightness profiles of frames[t, H, W]: rows[t, line, band] and cols[t, line, band]."""
    v = v.astype(np.float32)
    rows, cols = v.reshape(-1, H, RB, W // RB).mean(3), v.reshape(-1, CB, H // CB, W).mean(2).transpose(0, 2, 1)
    return tuple(np.minimum(a * GAIN + 0.5, 255).astype(np.uint8) for a in (rows, cols))


def movement(v, last=None):
    """How much the most changed 8x8 block of each frame[t, H, W] differs from the frame before."""
    blocks = v.reshape(-1, H // 8, 8, W // 8, 8).mean((2, 4), dtype=np.float32)
    return np.abs(np.diff(blocks, axis=0, prepend=blocks[:1] if last is None else last)).max((1, 2)), blocks[-1:]


def profiles(path, fps, crop, begin, length):
    vf = (f"crop={crop}," if crop else "") + f"fps={fps},scale={W}:{H}:flags=area,format=gray"
    cmd = ["ffmpeg", "-v", "error"] + (["-ss", str(begin)] if begin else [])
    cmd += (["-t", str(length)] if length else []) + ["-i", path, "-an", "-sn", "-vf", vf, "-f", "rawvideo", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    rows, cols, moves, last = [], [], [], None
    while buf := p.stdout.read(H * W * 256):
        v = np.frombuffer(buf[: len(buf) // (H * W) * H * W], np.uint8).reshape(-1, H, W)
        r, c = reduce(v)
        m, last = movement(v, last)
        moves.append(m)
        rows.append(r)
        cols.append(c)
    if p.wait() or not rows:
        sys.exit("ffmpeg could not read the video")
    return np.concatenate(rows), np.concatenate(cols), np.concatenate(moves)


def runs(mask):
    edge = np.flatnonzero(np.diff(np.concatenate(([0], mask.astype(np.int8), [0]))))
    return [(int(a), int(b)) for a, b in zip(edge[::2], edge[1::2])]


class Finder:
    def __init__(self, rows, cols, moves, fps, game_fps=60):
        self.fps, self.n, self.game_fps = fps, len(rows), game_fps
        self.rows, self.cols, self.moves = rows, cols, moves
        self.late = max(0.0, 1 / fps - 1 / 60) / 2  # a change waits for the video's next frame
        parts = [self.scan(rows[i : i + 4096]) for i in range(0, self.n, 4096)]
        self.blank, self.bare = (np.concatenate(p) for p in zip(*parts))

    @staticmethod
    def scan(rows):
        """Blank: nothing but the star field. Bare: blank apart from the middle, where New Game shows two icons."""
        r = rows[:, TRIM:-TRIM].astype(np.int16)
        level = np.median(r[:, :, 1:-1], axis=(1, 2))[:, None, None]
        off = np.abs(r - level) > 3 * GAIN
        off[:, :, [0, -1]] = False
        dark = level[:, 0, 0] < 38 * GAIN
        blank = dark & (off.mean((1, 2)) < 0.004)
        bare = dark & ~off[:, :22].any((1, 2)) & ~off[:, -28:].any((1, 2)) & ~off[:, :, [1, 6]].any((1, 2))
        return blank, bare

    def background(self, a, b):
        # The first half only: the wipe that ends a load starts before the picture counts as not blank.
        # Its first frames may hold the end of the wipe before it.
        half = max(1, (b - a) // 2)
        m = slice(a + min(2, half - 1), a + min(half, 90))
        return np.median(self.rows[m], 0).astype(np.float32), np.median(self.cols[m], 0).astype(np.float32)

    def wipe(self, a, b, back, sign):
        """Fits the moving edge of a wipe in frames a..b, returning (when it leaves the screen's edge, quality).

        sign +1: the picture wipes in after a. sign -1: it wipes out before b."""
        best = (0, None)
        for P, B in ((self.rows, back[0]), (self.cols, back[1])):
            d = np.abs(P[a:b].astype(np.float32) - B)  # t, line, band
            if sign < 0:
                d = d[::-1]
            n = d.shape[1]
            d = d[:, TRIM:-TRIM].mean(2) / GAIN  # t, line
            x = (np.arange(TRIM, n - TRIM) + 0.5) / n
            for flip in (False, True):
                pos = 1 - x if flip else x
                for speed in SPEEDS:
                    got = self.fit(d, pos, speed)
                    if got and got[0] > best[0]:
                        best = got
        return best

    def fit(self, d, pos, speed):
        """d[t, line]: how far each line is from blank. A line at pos turns on at t0 + pos / speed."""
        f, T = self.fps, len(d)
        ramp = max(2, round(0.12 / speed * f))
        cross, weight = [], []
        for i, p in enumerate(pos):
            s = d[:, i]
            on = np.flatnonzero(s > 1.5)
            if not len(on):
                continue
            k = on[0]
            plate = np.median(s[k + ramp // 2 : k + 2 * ramp]) if k + ramp < T else 0
            if plate < 3:
                continue
            j = k + int(np.argmax(s[k:] >= plate / 2))
            if j == 0:
                continue
            lo, hi = s[j - 1], s[j]
            cross.append((j - 1 + (plate / 2 - lo) / max(hi - lo, 1e-3)) / f - p / speed)
            weight.append(p)
        if len(cross) < 12:
            return None
        c, w = np.array(cross), np.array(weight)
        votes = np.abs(c[:, None] - c[None]) < 0.025
        i = int(np.argmax(votes.sum(1)))
        ok = votes[i]
        spread = np.ptp(w[ok])
        return ok.sum() / len(pos) * min(1, spread / 0.3), float(np.mean(c[ok]))

    def prompt(self, a, b, back):
        """The frame in a..b where "press START" shows on its own at the top of a crawl."""
        d = np.abs(self.rows[a:b].astype(np.float32) - back[0]) / GAIN
        top = d[:, 8:24]
        mark = top[:, :, 3:5].max((1, 2))
        rest = np.maximum(top[:, :, [0, 1, 6, 7]].max((1, 2)), d[:, 26:60].max((1, 2)))
        hit = (mark > 8) & (rest < 0.4 * mark)
        k = int(np.argmax(hit))
        return a + k if hit[k : k + 2].all() else None

    def text_gone(self, a, back):
        """When crawl text that is fading has gone, for a blank starting at a."""
        f = self.fps
        lo = max(0, a - round(1.4 * f))
        d = np.maximum(np.abs(self.rows[lo : a + 1, 26:-TRIM].astype(np.float32) - back[0][26:-TRIM]) / GAIN - 0.75, 0).sum((1, 2))
        full = np.percentile(d, 90)
        if full < 40:
            return None
        part = np.arange(max(0, len(d) - 1 - round(0.4 * f)), len(d))
        part = part[d[part] > 0.03 * full]
        if len(part) < 0.15 * f:
            return None
        slope, base = np.polyfit((lo + part) / f, d[part] / full, 1)
        gone = -base / slope if slope < -0.5 else 0
        return gone if abs(gone - a / f) < 0.1 else None

    def shown(self, k, back):
        """Whether frame k shows any of the picture: a line that is clearly not the star field."""
        for P, B in ((self.rows, back[0]), (self.cols, back[1])):
            d = (P[k, TRIM:-TRIM].astype(np.float32) - B[TRIM:-TRIM]) / GAIN
            d = np.abs(d - np.median(d)).mean(1)  # the star field slowly changes its brightness
            if (d > 1.0).sum() >= 3:
                return True
        return False

    def still(self, a):
        """How long the picture before frame a has not changed."""
        moved = np.flatnonzero(self.moves[max(0, a - round(15 * self.fps)) : a] > 1.5)
        return (a - max(0, a - round(15 * self.fps)) - (moved[-1] + 1 if len(moved) else 0)) / self.fps

    def icons(self, before, a):
        """Whether only New Game's two icons, which fade in and out, are between a blank and the next one."""
        b = before[1]
        if a - b > 60 * self.fps or not self.bare[b:a].all():
            return False
        end = min(b + round(1.15 * self.fps), self.n)
        return self.wipe(max(b - 3, 0), end, self.background(*before[:2]), 1)[0] < 0.2

    def loads(self):
        f, found = self.fps, []
        spans = [s for s in runs(self.blank) if s[1] - s[0] >= max(1, round(0.03 * f))]
        joined = []
        for a, b in spans:
            if joined and self.icons(joined[-1], a):
                joined[-1] = (joined[-1][0], b, True)
            else:
                joined.append((a, b, False))
        in_crawl = False
        for a, b, icons in joined:
            first = next(((x, y) for x, y in spans if x == a), (a, b))
            last = next(((x, y) for x, y in spans if y == b), (a, b))
            notes, cut, still, back, tail = [], False, 0.0, self.background(*first), self.background(*last)
            text = self.text_gone(a, back) if in_crawl else None
            q, t = self.wipe(max(0, a - round(1.15 * f)), min(a + 3, self.n), back, -1)
            if text is not None:
                start, kind = text + TEXT, "after crawl"
            elif q > 0.25:
                start, kind = (min(a + 3, self.n) - 1) / f - t + WIPE_OUT, "load"
            elif in_crawl:
                continue  # the prompt blinking or the text not up yet
            else:
                start, kind = a / f - self.late - CUT - 1 / self.game_fps, "room"
                cut = True
                still = self.still(a)
            at = self.prompt(max(a, b - 2), min(b + 3, self.n), tail)
            q, t = self.wipe(max(b - 3, a), min(b + round(1.15 * f), self.n), tail, 1)
            if at is not None and q < 0.4:
                end, kind, in_crawl = at / f - self.late, "before crawl", True
            else:
                in_crawl = False
                if q > 0.25:
                    k = b
                    while k - 1 > max(a, last[0]) and self.shown(k - 1, tail):
                        k -= 1
                    end = k / f - self.late
                else:
                    end = b / f
                    notes.append("no wipe after it")
            if icons:
                kind = "New Game"
            if cut and notes:
                continue  # a dark scene, not a load
            if end <= start:
                notes.append("too short to measure")
                end = start
            if still > 0.25:
                notes.append(f"the picture stands still for {still:.2f} s before it, maybe a door that waits")
            found.append(Load(start, end, kind, notes))
        for kind in {l.kind for l in found}:
            same = [l for l in found if l.kind == kind]
            usual = float(np.median([l.length for l in same]))
            for l in same:
                if l.length > max(3 * usual, usual + 0.4):
                    l.notes.append(f"much longer than the usual {usual:.2f} s")
        return found


def clock(t):
    sign, t = "-" if t < 0 else "", abs(t)
    return f"{sign}{int(t // 3600)}:{int(t // 60 % 60):02}:{t % 60:06.3f}"


def seconds(text):
    """Reads 83.5, 1:23.5 or 1:02:03.5."""
    total = 0.0
    for part in text.split(":"):
        total = total * 60 + float(part)
    return total


FIELDS = ["use", "start", "end", "length", "kind", "check"]


def write_csv(path, loads):
    with open(path, "w", newline="") as f:
        out = csv.writer(f)
        out.writerow(FIELDS)
        for l in loads:
            out.writerow(["yes", f"{l.start:.3f}", f"{l.end:.3f}", f"{l.length:.3f}", l.kind, "; ".join(l.notes)])


def read_csv(path):
    with open(path, newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["use"].strip().lower() != "no"]
    return [Load(seconds(r["start"]), seconds(r["end"]), r["kind"], [r["check"]] if r["check"] else []) for r in rows]


def within(loads, begin, end):
    """The parts of the loads that are inside the run."""
    cut = [Load(max(l.start, begin), min(l.end, end), l.kind, l.notes) for l in loads]
    return [l for l in cut if l.end > l.start or (l.notes and begin <= l.start <= end)]


def split_loads(path):
    """Per split of the newest finished attempt: (name, real time, time removed), from a LiveSplit file."""
    root = ET.parse(path).getroot()
    done = [a for a in root.iterfind("AttemptHistory/Attempt") if a.find("RealTime") is not None and a.find("GameTime") is not None]
    if not done:
        sys.exit(f"{path} has no finished attempt with Game Time")
    ident, out = done[-1].get("id"), []
    for seg in root.iterfind("Segments/Segment"):
        t = next((t for t in seg.iterfind("SegmentHistory/Time") if t.get("id") == ident), None)
        real, game = (t.find(k) if t is not None else None for k in ("RealTime", "GameTime"))
        if real is None or game is None:
            sys.exit(f"the attempt skipped the split {seg.findtext('Name')!r}, so it can't be compared")
        out.append((seg.findtext("Name"), seconds(real.text), seconds(real.text) - seconds(game.text)))
    return out


def picture(video, crop, t):
    """Two frames, from just before and just after t, side by side."""
    vf = (f"crop={crop}," if crop else "") + "scale=200:150,tile=2x1"
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{max(0, t - 0.09):.3f}", "-i", video, "-an", "-vf", "fps=8," + vf,
           "-frames:v", "1", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "6", "-"]
    return base64.b64encode(subprocess.run(cmd, capture_output=True).stdout).decode()


PAGE = """<!doctype html><meta charset=utf-8><title>Loads</title><style>
body{font:15px system-ui;margin:2em auto;max-width:1000px;padding:0 1em;background:#16181d;color:#e4e6ea}
table{border-collapse:collapse;width:100%}td,th{padding:.4em .6em;text-align:left;border-bottom:1px solid #333842}
img{display:block;width:266px;height:100px}.check{background:#4a3413}b{font-size:1.2em}</style>
"""


def write_report(path, video, crop, loads, summary):
    with ThreadPoolExecutor(4) as pool:
        shots = list(pool.map(lambda t: picture(video, crop, t), [t for l in loads for t in (l.start, l.end)]))
    out = [PAGE, *(f"<p>{html.escape(line)}" for line in summary)]
    out.append("<table><tr><th>#<th>Load<th>Kind<th>Start: before, after<th>End: before, after")
    for i, l in enumerate(loads):
        note = "<br>Check: " + html.escape("; ".join(l.notes)) if l.notes else ""
        a, b = (f'<img alt="" src="data:image/jpeg;base64,{x}">' for x in shots[2 * i : 2 * i + 2])
        out.append(f"<tr{' class=check' if l.notes else ''}><td>{i + 1}<td>{clock(l.start)}<br><b>{l.length:.3f} s</b>"
                   f"<td>{html.escape(l.kind)}{note}<td>{a}<td>{b}")
    with open(path, "w") as f:
        f.write("\n".join(out) + "</table>\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("video")
    ap.add_argument("--crop", help="the game's picture as WIDTH:HEIGHT:X:Y in the video, with its own black bars")
    ap.add_argument("--start", type=seconds, default=0.0, help="when the run starts in the video")
    ap.add_argument("--end", type=seconds, help="when the run ends in the video")
    ap.add_argument("--rta", type=seconds, help="the run's time on the board (default: --end minus --start)")
    ap.add_argument("--fps", type=float, help="the video's frame rate, if it is not found right")
    ap.add_argument("--game-fps", type=float, default=60, help="the frame rate the game ran at (default 60)")
    ap.add_argument("--csv", help="write the loads here")
    ap.add_argument("--from-csv", help="don't look for loads, use this list (after correcting it by hand)")
    ap.add_argument("--report", help="write a page with pictures of every load here")
    ap.add_argument("--splits", help="compare with the loads the autosplitter removed, from a LiveSplit .lss")
    a = ap.parse_args()

    *_, fps, length = probe(a.video)
    fps, end = a.fps or fps, a.end or length
    if a.from_csv:
        loads = within(read_csv(a.from_csv), a.start, end)
    else:
        begin = max(0.0, a.start - 5)
        found = Finder(*profiles(a.video, fps, a.crop, begin, end + 3 - begin), fps, a.game_fps).loads()
        loads = within([Load(l.start + begin, l.end + begin, l.kind, l.notes) for l in found], a.start, end)
    for l in loads:
        print(f"{clock(l.start)}  {l.length:7.3f}  {l.kind:12}  {'; '.join(l.notes)}")

    removed, rta = sum(l.length for l in loads), a.rta or end - a.start
    summary = [f"Real time {clock(rta)}, loads {removed:.3f} s, without loads {clock(rta - removed)}",
               f"{len(loads)} loads, {sum(bool(l.notes) for l in loads)} to check by hand"]
    if a.splits:
        at = a.start
        for name, real, truth in split_loads(a.splits):
            mine = sum(l.length for l in within(loads, at, at + real))
            summary.append(f"{name}: video {mine:.3f} s, autosplitter {truth:.3f} s, difference {mine - truth:+.3f} s")
            at += real
        truth = sum(t for *_, t in split_loads(a.splits))
        summary.append(f"Difference over the run: {removed - truth:+.3f} s")
    print("\n" + "\n".join(summary))
    if a.csv:
        write_csv(a.csv, loads)
    if a.report:
        write_report(a.report, a.video, a.crop, loads, summary)


if __name__ == "__main__":
    main()
