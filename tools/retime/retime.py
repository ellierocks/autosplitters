#!/usr/bin/env python3
"""Finds the loads in a video of LEGO Star Wars: The Video Game (PC) and adds up what a load
remover would have taken off, following the same rules as lsw1.asl. See README.md."""
import argparse
import base64
import csv
import html
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np

H, W = 120, 160  # the game picture is reduced to this
RB, CB = 8, 4  # row profiles are taken in RB columns bands, column profiles in CB row bands
TRIM = 6  # lines ignored at each side, where a crop is rarely exact
SPEEDS = (1.0, 2.0)  # screens per second: room to room, and everything else
GAIN = 4  # profiles are stored as uint8 * GAIN; brighter than 63 saturates, which is still "not blank"

# When the picture begins to change, measured against the game's memory (see README.md).
WIPE_OUT = 0.030
TEXT = 0.160  # the last of the crawl's fade is too dark to see
CUT = 0.002
BEFORE_NEW_GAME = 0.555  # from the timer's start to the end of the wipe that New Game starts with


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


def find_picture(path, w, h, length):
    """The game's picture in the video, as (x, y, width, height): the biggest area where the picture changes.

    A black bar of the game counts as soon as a load shows the star field in it. The layout around it stays still."""
    pw = 480
    ph = round(h * pw / w / 2) * 2

    def frame(t):
        cmd = ["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-an", "-frames:v", "1", "-vf",
               f"scale={pw}:{ph}:flags=area,format=gray", "-f", "rawvideo", "-"]
        out = subprocess.run(cmd, capture_output=True).stdout
        return np.frombuffer(out, np.uint8).reshape(ph, pw) if len(out) == pw * ph else None

    with ThreadPoolExecutor(4) as pool:
        shots = [s for s in pool.map(frame, np.linspace(0, length, 162)[1:-1]) if s is not None]
    if len(shots) < 20:
        return None
    v = np.stack(shots).astype(np.float32)
    # Typical change, so that something that covers the video for a moment, like an intro, doesn't count.
    change = np.percentile(np.abs(v - np.median(v, 0)), 75, axis=0) > 3
    best = None
    x0, x1, y0, y1 = 0, pw, 0, ph
    for _ in range(8):  # narrow the columns and rows in turn until they stay the same
        cols = runs(change[y0:y1].mean(0) > 0.5)
        if not cols:
            return None
        x0, x1 = max(cols, key=lambda r: r[1] - r[0])
        rows = runs(change[:, x0:x1].mean(1) > 0.5)
        if not rows:
            return None
        y0, y1 = max(rows, key=lambda r: r[1] - r[0])
        if best == (x0, x1, y0, y1):
            break
        best = (x0, x1, y0, y1)
    k = w / pw
    x, y = round(x0 * k), round(y0 * k)
    return x, y, min(round((x1 - x0) * k), w - x), min(round((y1 - y0) * k), h - y)


def runs(mask):
    edge = np.flatnonzero(np.diff(np.concatenate(([0], mask.astype(np.int8), [0]))))
    return [(int(a), int(b)) for a, b in zip(edge[::2], edge[1::2])]


class Finder:
    def __init__(self, rows, cols, moves, fps, game_fps=None):
        self.fps, self.n = fps, len(rows)
        self.game_fps = game_fps or self.guess_fps(moves, fps)
        self.rows, self.cols, self.moves = rows, cols, moves
        self.late = max(0.0, 1 / fps - 1 / 60) / 2  # a change waits for the video's next frame
        parts = [self.scan(rows[i : i + 4096]) for i in range(0, self.n, 4096)]
        self.blank, self.bare = (np.concatenate(p) for p in zip(*parts))

    @staticmethod
    def guess_fps(moves, fps):
        """A game at 30 fps shows every picture twice in a video at 60. A slower video can't tell, so 60 then."""
        if fps < 50:
            return 60
        moving = moves > 0.5
        near = np.convolve(moving, np.ones(6), "same") >= 3  # something moves around this time
        return 30 if near.any() and moving[near].mean() < 0.65 else 60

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

    def text_before(self, a, back):
        """Whether crawl text has just faded, for a blank starting at a."""
        part = self.rows[max(0, a - round(0.5 * self.fps)) : max(0, a - round(0.2 * self.fps)), 26:-TRIM]
        if not len(part):
            return False
        d = np.maximum(np.abs(part.astype(np.float32) - back[0][26:-TRIM]) / GAIN - 0.75, 0).sum((1, 2))
        return bool(np.median(d) > 40)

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
            if in_crawl:
                if self.wipe(max(b - 3, a), min(b + round(1.15 * f), self.n), tail, 1)[0] <= 0.25:
                    continue  # the prompt blinks, or the text is not up yet
                start, kind = a / f - self.late + TEXT, "after crawl"
                if not self.text_before(a, back):
                    notes.append("did not see the crawl's text fade")
            else:
                q, t = self.wipe(max(0, a - round(1.15 * f)), min(a + 3, self.n), back, -1)
                if q > 0.25:
                    start, kind = (min(a + 3, self.n) - 1) / f - t + WIPE_OUT, "load"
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
    # One that could not be measured has no length, but still has to be looked at.
    inside = [l for l in loads if l.end > begin and l.start < end or begin <= l.start == l.end <= end]
    return [Load(max(l.start, begin), min(l.end, end), l.kind, l.notes) for l in inside]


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


def retime(video, a):
    """Everything for one run: (loads, summary lines, crop, numbers for the batch table)."""
    if not os.path.exists(video):
        sys.exit(f"there is no {video}")
    w, h, fps, length = probe(video)
    fps, crop, told = a.fps or fps, a.crop, []
    if not crop and not a.from_csv:
        found = find_picture(video, w, h, length)
        if not found:
            sys.exit("could not find the game's picture, give --crop")
        x, y, cw, ch = found
        crop = f"{cw}:{ch}:{x}:{y}"
        shape = min((4 / 3, 16 / 9), key=lambda r: abs(cw / ch - r))
        odd = abs(cw / ch - shape) > 0.06
        told.append(f"Picture found at --crop {crop}" + (", which is an odd shape: check it" if odd else ""))
    start, end = a.start, a.end
    if a.from_csv:
        loads = read_csv(a.from_csv)
    else:
        begin = max(0.0, start - 5) if start is not None else 0.0
        stop = end or (start + a.rta if start is not None and a.rta else length)
        finder = Finder(*profiles(video, fps, crop, begin, stop + 3 - begin), fps, a.game_fps)
        loads = [Load(l.start + begin, l.end + begin, l.kind, l.notes) for l in finder.loads()]
        if not a.game_fps:
            told.append(f"The game seems to run at {finder.game_fps} fps" if fps >= 50 else
                        "Took the game's frame rate as 60, which a 30 fps video can't show")
    if start is None:
        games = [l for l in loads if l.kind == "New Game"]
        if a.rta:  # a reset before the run also has a New Game
            games = [l for l in games if l.start - BEFORE_NEW_GAME + a.rta <= length + 1]
        if games:
            start = games[-1].start - BEFORE_NEW_GAME
            told.append(f"The run starts with New Game at {clock(start)}" + (f", the last of {len(games)}" if len(games) > 1 else ""))
        else:
            start = 0.0
            told.append("No New Game found, so everything from the video's start counts: check --start")
    end = end or (start + a.rta if a.rta else length)
    loads = within(loads, start, end)
    removed, rta, marked = sum(l.length for l in loads), a.rta or end - start, sum(bool(l.notes) for l in loads)
    told += [f"Real time {clock(rta)}, loads {removed:.3f} s, without loads {clock(rta - removed)}",
             f"{len(loads)} loads, {marked} to check by hand"]
    if a.splits:
        at = start
        splits = split_loads(a.splits)
        for name, real, truth in splits:
            mine = sum(l.length for l in within(loads, at, at + real))
            told.append(f"{name}: video {mine:.3f} s, autosplitter {truth:.3f} s, difference {mine - truth:+.3f} s")
            at += real
        told.append(f"Difference over the run: {removed - sum(t for *_, t in splits):+.3f} s")
    return loads, told, crop, [clock(rta), f"{removed:.3f}", clock(rta - removed), len(loads), marked]


def batch(path, out, a):
    """Retimes every line of a CSV with a video column, and rta, start, end, crop, game_fps and splits if known."""
    os.makedirs(out, exist_ok=True)
    with open(path, newline="") as f:
        jobs = list(csv.DictReader(f))
    base = os.path.dirname(os.path.abspath(path))
    names = [os.path.splitext(os.path.basename(j["video"]))[0] for j in jobs]
    if len(set(names)) < len(names):
        sys.exit("two videos have the same name, which their reports would share")

    def one(job, name):
        cmd = [sys.executable, os.path.abspath(__file__), os.path.join(base, job["video"]), "--row",
               "--csv", os.path.join(out, name + ".csv"), "--report", os.path.join(out, name + ".html")]
        for key in ("rta", "start", "end", "crop", "game_fps", "splits"):
            if value := (job.get(key) or "").strip():
                cmd += ["--" + key.replace("_", "-"), os.path.join(base, value) if key == "splits" else value]
        done = subprocess.run(cmd, capture_output=True, text=True)
        row = json.loads(done.stdout.splitlines()[-1]) if done.returncode == 0 else [""] * 5
        print(f"{name}: " + (f"{row[2]} without loads, {row[4]} to check" if done.returncode == 0 else "failed"), flush=True)
        return [name, *row, "" if done.returncode == 0 else (done.stderr.strip().splitlines() or ["failed"])[-1]]

    with ThreadPoolExecutor(a.jobs) as pool:
        rows = list(pool.map(one, jobs, names))
    with open(os.path.join(out, "summary.csv"), "w", newline="") as f:
        csv.writer(f).writerows([["run", "rta", "loads", "without loads", "count", "to check", "problem"], *rows])
    return any(r[-1] for r in rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("video", help="a video, or with --batch a CSV of them")
    ap.add_argument("--rta", type=seconds, help="the run's time on the board; the run then ends that long after its start")
    ap.add_argument("--start", type=seconds, help="when the run starts in the video (default: found by New Game)")
    ap.add_argument("--end", type=seconds, help="when the run ends in the video")
    ap.add_argument("--crop", help="the game's picture as WIDTH:HEIGHT:X:Y, with its own black bars (default: found)")
    ap.add_argument("--fps", type=float, help="the video's frame rate, if it is not found right")
    ap.add_argument("--game-fps", type=float, help="the frame rate the game ran at (default: found, or 60)")
    ap.add_argument("--csv", help="write the loads here")
    ap.add_argument("--from-csv", help="don't look for loads, use this list (after correcting it by hand)")
    ap.add_argument("--report", help="write a page with pictures of every load here")
    ap.add_argument("--splits", help="compare with the loads the autosplitter removed, from a LiveSplit .lss")
    ap.add_argument("--batch", metavar="DIR", help="retime every video in the CSV and write the reports here")
    ap.add_argument("--jobs", type=int, default=2, help="videos at once with --batch (default 2)")
    ap.add_argument("--row", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.batch:
        sys.exit(batch(a.video, a.batch, a))
    loads, summary, crop, row = retime(a.video, a)
    for l in loads:
        print(f"{clock(l.start)}  {l.length:7.3f}  {l.kind:12}  {'; '.join(l.notes)}")
    print("\n" + "\n".join(summary))
    if a.csv:
        write_csv(a.csv, loads)
    if a.report:
        write_report(a.report, a.video, crop, loads, summary)
    if a.row:
        print(json.dumps(row))


if __name__ == "__main__":
    main()
