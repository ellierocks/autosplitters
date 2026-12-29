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
from dataclasses import dataclass, field, replace

import numpy as np

H, W = 120, 160  # the game picture is reduced to this
RB, CB = 8, 4  # row profiles are taken in RB columns bands, column profiles in CB row bands
TRIM = 6  # lines ignored at each side, where a crop is rarely exact
SPEEDS = (1.0, 2.0)  # screens per second of a wipe: room to room, and everything else

# Profiles are stored on a log scale, fine in the dark and complete up to white.
LEVEL = (8 * (2 ** (np.arange(256) / 50) - 1)).astype(np.float32)

# What the game does, in seconds, measured against its memory (see README.md).
WIPE_OUT = 0.030  # the fade ends this long after the wipe has left the screen
CUT = 0.002
CRAWL_FADE = 1.0  # from the press of START to the load
CRAWL_TEXT = 0.160  # from the last text that can be seen to the load
MENU_TEXT = 0.1  # the same for the menu of a chapter
TITLE_TEXT = -0.895  # the same for "A long time ago...", which already loads while it fades
ICONS = 0.12  # from the start of a load of the Diner to its two icons
BEFORE_NEW_GAME = 0.555  # from the timer's start to the end of the wipe that New Game starts with
LEGAL = 0.045  # from when the first legal screen starts to fade in to when it can be seen
LONGEST_RESTART = 10.0
HIDDEN = 0.1, 0.03  # a wipe further than this when it first shows began with black on black, this long after the load


@dataclass
class Load:
    start: float
    end: float
    kind: str = "load"
    notes: list = field(default_factory=list)
    use: bool = True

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
    return tuple((50 * np.log2(1 + a / 8) + 0.5).astype(np.uint8) for a in (rows, cols))


def movement(v, last=None):
    """How much the pixels of each 8x8 block of frames[t, H, W] change on average since the frame before, in 16ths."""
    v = v.astype(np.int16)
    change = np.abs(np.diff(v, axis=0, prepend=v[:1] if last is None else last))
    return np.minimum(change.reshape(-1, H // 8, 8, W // 8, 8).mean((2, 4), dtype=np.float32) * 16, 255).astype(np.uint8)


def profiles(path, fps, crop, begin, length):
    vf = (f"crop={crop}," if crop else "") + f"fps={fps},scale={W}:{H}:flags=area,format=gray"
    cmd = ["ffmpeg", "-v", "error"] + (["-ss", str(begin)] if begin else [])
    cmd += (["-t", str(length)] if length else []) + ["-i", path, "-an", "-sn", "-vf", vf, "-f", "rawvideo", "-"]
    rows, cols, moves, last = [], [], [], None
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as p:
        while buf := p.stdout.read(H * W * 256):
            v = np.frombuffer(buf[: len(buf) // (H * W) * H * W], np.uint8).reshape(-1, H, W)
            r, c = reduce(v)
            moves.append(movement(v, last))
            last = v[-1:].astype(np.int16)
            rows.append(r)
            cols.append(c)
    if p.returncode or not rows:
        sys.exit("ffmpeg could not read the video")
    return np.concatenate(rows), np.concatenate(cols), np.concatenate(moves)


def find_picture(path, w, h, begin, end):
    """The game's picture in this part of the video, as (x, y, width, height).

    It is the biggest area that looks different at most moments. A layout stays the same, and a list of splits in it
    only moves now and then."""
    pw = 480
    ph = round(h * pw / w / 2) * 2

    def frame(t):
        cmd = ["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-an", "-frames:v", "1", "-vf",
               f"scale={pw}:{ph}:flags=area,format=gray", "-f", "rawvideo", "-"]
        out = subprocess.run(cmd, capture_output=True).stdout
        return np.frombuffer(out, np.uint8).reshape(ph, pw) if len(out) == pw * ph else None

    with ThreadPoolExecutor(4) as pool:
        shots = [s for s in pool.map(frame, np.linspace(begin, end, 162)[1:-1]) if s is not None]
    if len(shots) < 20:
        return None
    often = (np.abs(np.diff(np.stack(shots).astype(np.int16), axis=0)) > 12).mean(0)
    change = often > max(0.1, np.percentile(often, 80) / 2)  # the game may be gone for a part of a long stream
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


@dataclass
class Wipe:
    first: int  # the first frame that shows it
    zero: float  # when its edge entered the screen
    speed: float
    quality: float


class Finder:
    """Finds the loads in the profiles of a video.

    The picture stands still while the game loads. Going to another room, it keeps the old picture and wipes the new one
    in over it. Everything else loads behind a star field. So a load ends with a wipe over something that stands
    still, which is easy to find, and starts with the last change before it. Only a crawl starts without a wipe."""

    def __init__(self, rows, cols, moves, fps, game_fps=None):
        self.fps, self.n, self.rows, self.cols = fps, len(rows), rows, cols
        level, lit = self.scan()
        for a, b in runs(level > 225):  # a new window of the game is white until the game draws in it
            for x in (rows, cols, level, lit):
                x[a:b] = x[max(0, a - 1)]
            moves[a:b] = 0
        self.shown = self.overlay(level, lit)
        lit &= self.shown[0][TRIM:-TRIM]
        over = ~self.shown[0].repeat(W // RB, 1).reshape(H // 8, 8, W // 8, 8).all((1, 3))
        self.moves = np.where(over, 0, moves)
        self.move = self.moves.max((1, 2)) / 16
        self.still = self.move < 1.5
        self.dark = level < 38
        share = lit.reshape(self.n, -1).sum(1, dtype=np.int32) / lit[0].size
        self.empty = share < 0.004
        self.blank = self.dark & self.empty
        self.stars = self.dark & (share < 0.25)  # with a menu or text on them
        edge = lit.copy()
        edge[:, 22:-28, 2:6] = False
        self.bare = self.dark & ~edge.any((1, 2))  # blank apart from the middle, where a load of the Diner shows icons
        top = lit[:, 10 - TRIM : 21 - TRIM]  # where a crawl says to press START
        rest = top[:, :, [0, 1, 6, 7]].any((1, 2)) | lit[:, 24 - TRIM : 60 - TRIM].any((1, 2))
        self.prompt = self.dark & (top[:, :, 3:5].mean((1, 2)) > 0.1) & ~rest
        self.game_fps = game_fps or self.guess_fps(self.move, fps)
        self.late = max(0.0, 1 / fps - 1 / 60) / 2  # a change waits for the video's next frame

    @staticmethod
    def guess_fps(move, fps):
        """A game at 30 fps shows every picture twice in a video at 60, so only every other frame of it changes much.

        Compression changes the copy a little too. A slower video can't tell, so 60 then."""
        if fps < 50:
            return 60
        some = move[: len(move) // 8 * 8].reshape(-1, 8)  # short, as the two can drift apart
        pair = np.sort(np.stack([some[:, ::2].sum(1), some[:, 1::2].sum(1)]), 0)
        pair = pair[:, pair[1] > 6]  # something moves
        return 30 if pair.shape[1] and np.median(pair[0] / pair[1]) < 0.45 else 60

    def scan(self):
        """Each frame's usual brightness, and lit[t, line, band]: what differs from it. A blank frame has nothing lit."""
        r = self.rows[:, TRIM:-TRIM]
        middle = r[:, :, 1:-1].reshape(self.n, -1)
        level = LEVEL[np.partition(middle, middle.shape[1] // 2)[:, middle.shape[1] // 2]]
        low = np.searchsorted(LEVEL, level - 3).astype(np.uint8)[:, None, None]
        high = np.minimum(np.searchsorted(LEVEL, level + 3), 255).astype(np.uint8)[:, None, None]
        lit = (r < low) | (r >= high)
        lit[:, :, [0, -1]] = False
        return level, lit

    def overlay(self, level, lit):
        """Masks for rows and cols, false where something is drawn over the game all the time, like a frame counter.

        That is what stays lit in the darkest frame of most dark parts."""
        share = lit.mean((1, 2))
        spans = [s for s in runs((level < 38) & (share < 0.25)) if s[1] - s[0] > 1]
        darkest = [a + int(np.argmin(share[a:b])) for a, b in spans]
        rows, cols = np.zeros((H, RB), bool), np.zeros((W, CB), bool)
        if darkest:
            rows[TRIM:-TRIM] = lit[darkest].mean(0) > 0.5
            if rows.any():
                cols = (np.abs(LEVEL[self.cols[darkest]] - level[darkest, None, None]) > 3).mean(0) > 0.5
        near = lambda mask, k, axis: np.any([np.roll(mask, i, axis) for i in range(-k, k + 1)], axis=0)
        return ~near(near(rows, 1, 0), 1, 1), ~near(cols, 4, 0)  # a little more, as numbers get longer

    def change(self, part, a, b, back):
        """How far each line (part 0) or column (1) of frames a..b is from those of frame back: [t, line]."""
        p, shown = (self.rows, self.cols)[part], self.shown[part]
        d = np.abs(LEVEL[p[a:b]] - LEVEL[p[back]]) * shown
        return (d.sum(2) / np.maximum(shown.sum(1), 1))[:, TRIM:-TRIM]

    def fit(self, a, b, back, flip=False, speeds=SPEEDS):
        """The wipe in frames a..b over the picture of frame back: (quality, zero, side, speed, its first frame after a).

        A line at pos turns on at zero + pos / speed. flip looks at the frames from last to first."""
        best = (0.0, 0.0, "", 0.0, 0)
        lines = [self.change(part, a, b, back)[:: -1 if flip else 1] for part in (0, 1)]
        # Some levels open on a space hardly darker than the stars before it. But compression may also touch up the old
        # picture once a new one comes in, so look for a clearer change too.
        for faint in (1.0 if self.blank[back] else 2.5, 10.0):
            for d, sides in zip(lines, (("top", "bottom"), ("left", "right"))):
                for speed in speeds:
                    got = self.edge(d, speed, faint)
                    if got is None:
                        continue
                    cross, pos, first = got
                    for side, p in zip(sides, (pos, 1 - pos)):
                        zero = cross / self.fps - p / speed
                        votes = np.abs(zero[:, None] - zero[None]) < 0.025
                        ok = votes[votes.sum(1).argmax()]
                        quality = ok.sum() / d.shape[1] * min(1, np.ptp(p[ok]) / 0.3)
                        if quality > best[0]:
                            best = (float(quality), float(zero[ok].mean()), side, speed, first)
            if best[0] > 0.7:
                break
        return best

    def edge(self, d, speed, faint):
        """When each line of d[t, line] changes for good: (frames, positions, the first of them), or None."""
        ramp, lines = max(2, round(0.12 / speed * self.fps)), np.arange(d.shape[1])
        on = d > 0.6 * faint
        k = on.argmax(0)
        later = np.minimum(k + np.arange(ramp // 2, 2 * ramp)[:, None], len(d) - 1)
        plate = np.median(d[later, lines], 0)
        j = ((d >= plate / 2) & (np.arange(len(d))[:, None] >= k)).argmax(0)
        good = on.any(0) & (k + ramp < len(d)) & (plate >= faint) & (j > 0)
        if good.sum() < 12:
            return None
        lo, hi = d[j - 1, lines], d[j, lines]
        cross = j - 1 + (plate / 2 - lo) / np.maximum(hi - lo, 1e-3)
        pos = (lines + TRIM + 0.5) / (len(lines) + 2 * TRIM)
        return cross[good], pos[good], int(np.sort(j[good])[2])

    def wipes(self):
        """Every wipe over a picture that stands still."""
        f, found, window = self.fps, [], round(0.12 * self.fps)
        far = {"top": np.s_[:, 11:], "bottom": np.s_[:, :4], "left": np.s_[:, :, 14:], "right": np.s_[:, :, :6]}
        starts = np.flatnonzero((self.still | self.blank)[:-1] & ~self.still[1:]) + 1
        starts = starts[starts + round(0.3 * f) < self.n]
        calm = {}
        for side, part in far.items():  # when a wipe begins, the old picture still stands at the far side
            total = np.concatenate(([0], np.cumsum((self.moves[part] >= 32).any((1, 2)))))
            calm[side] = total[starts + window] - total[starts] <= 2
        for i, b in enumerate(starts):
            if not any(c[i] for c in calm.values()):
                continue
            if self.stars[b - 1] and not self.blank[b - 1]:  # a dark picture shows before it changes enough to count
                blank = np.flatnonzero(self.blank[max(0, b - round(0.15 * f)) : b])
                b = max(0, b - round(0.15 * f)) + int(blank[-1]) + 1 if len(blank) else b
            if found and found[-1].quality > 0.6 and b / f < found[-1].zero + 1 / found[-1].speed:
                continue  # this one is still going on
            crawl = self.after_crawl(b)
            quality, zero, side, speed, first = self.fit(b - 1, min(b + round(1.15 * f), self.n), b - 1,
                                                         speeds=SPEEDS[:1] if crawl else SPEEDS)
            # What changes at b may only be the last picture before a load. Then the wipe comes later.
            earliest = -0.45 if self.blank[b - 1] else -0.25  # black on black hides the beginning
            if quality <= 0.3 or not calm[side][i] or not earliest < zero < 1 / f + 0.02 or first > 0.12 * f:
                continue
            got = Wipe(int(b), (b - 1) / f + zero, speed, quality)
            if not found or got.zero > found[-1].zero + 0.9 / found[-1].speed:
                found.append(got)
            elif abs(got.zero - found[-1].zero) < 0.03:
                found[-1].quality = max(quality, found[-1].quality)  # the same one, from a later frame
            elif got.quality > found[-1].quality + 0.2:
                found[-1] = got
        return found

    def after_crawl(self, b):
        """Whether a crawl said to press START just before the blank screen that ends at frame b."""
        return bool(self.blank[b - 1] and self.prompt[max(0, b - round(2.5 * self.fps)) : b].any())

    def back(self, mask, b):
        """The first frame of those before b for which mask holds without a gap."""
        gap = np.flatnonzero(~mask[:b])
        return int(gap[-1]) + 1 if len(gap) else 0

    def light(self, a, b):
        """How much light there is in each of frames a..b apart from the star field."""
        r = LEVEL[self.rows[a:b, TRIM:-TRIM]]
        d = np.maximum(np.abs(r - np.median(r[:, :, 1:-1], axis=(1, 2))[:, None, None]) - 1, 0)
        return (d * self.shown[0][TRIM:-TRIM])[:, :, 1:-1].mean((1, 2))

    def went_blank(self, a, b):
        """When the load behind a blank screen in frames a..b began, and how the screen went blank."""
        f = self.fps
        lo, hi = max(0, a - round(1.15 * f)), min(a + 3, self.n)
        quality, zero, _, speed, _ = self.fit(lo, hi, hi - 1, flip=True)
        if quality > 0.3 and speed == 2:
            return (hi - 1) / f - zero + WIPE_OUT, "wipe"
        if self.faded(a):
            # A menu that only flashes up can be too small to count, but the stars move until the cut.
            moved = np.flatnonzero(~self.still[a : min(b, a + round(0.25 * f))])
            n = a + int(moved[-1]) if len(moved) else a
            if self.faded(n):
                return n / f - self.late, "fade"
            a = n
        return a / f - self.late - CUT - 1 / self.game_fps, "cut"

    def faded(self, n):
        """Whether what was on the stars before frame n faded away. A menu that opens for a moment gets brighter."""
        if n < 2:
            return False
        before, last, after = self.light(n - 2, n + 1)
        return last < 0.3 and (last < 1.3 * before or last < after + 0.02)

    def crawl(self, a, after):
        """The two moments between which the crawl whose text has faded by frame a, after frame after, can be skipped."""
        f = self.fps
        skipped = a / f - self.late + CRAWL_TEXT - CRAWL_FADE
        shown = after + np.flatnonzero(self.prompt[after:a])
        if not len(shown):
            return skipped, skipped  # START was pressed as soon as it worked
        gone = (shown[-1] + 1) / f - self.late
        group = np.flatnonzero(np.diff(shown) > f)  # it blinks
        first = shown[group[-1] + 1] if len(group) else shown[0]
        return first / f - self.late, gone if abs(gone - skipped) < 0.06 else skipped

    def closed(self, a):
        """The time without a game before the title, whose load is in frame a, or None if the game just started it."""
        f = self.fps
        lo = max(0, a - round(60 * f))
        # The legal screens fade in from black and last 4.2 s. An intro may follow, then "A long time ago..." for 3.3 s.
        texts = [lo + x for x, y in runs(self.dark[lo:a] & ~self.empty[lo:a]) if 3.7 * f < y - x < 5 * f]
        texts = [x for x in texts if self.blank[x - 1] and self.light(x, x + 1)[0] < 0.3 * self.light(x, x + round(f)).max()]
        if not texts:
            return None
        start = end = texts[-1]
        for x, y in reversed(runs(self.move[lo:end] < 0.3)):  # nothing moves without a game, not even stars
            if y - x < 0.5 * f:
                continue
            if start - (lo + y) > (0.6 if start == end else 0.25) * f:  # the new window may flicker first
                break
            start = lo + x
        start, end = start / f - self.late, end / f - self.late - LEGAL
        return Load(start, min(end, start + LONGEST_RESTART), "closed game",
                    ["check when the game's window went away and when the first legal screen came"])

    def loads(self):
        f, frame, found, last = self.fps, 1 / self.game_fps, [], 0
        for w in self.wipes():
            b, before = w.first, last
            end, last = b / f - self.late, b
            if b / f - w.zero < 0.025:
                end += 1 / f  # a load leaves the wipe further than this, but compression can show a little of it early
            elif self.blank[b - 1] and w.speed == 1 and b / f - w.zero > HIDDEN[0] + frame - 1 / 60:
                end = w.zero + HIDDEN[1]
            sure = w.quality > 0.5 or self.after_crawl(b)
            if not self.blank[b - 1]:
                n = self.back(self.still, b) - 1  # the last picture before the load
                still = (b - n) / f
                if w.speed == 2 or still < 2.5 * frame or still + b / f - w.zero < 3.8 * frame + 1 / f - 1 / 60:
                    continue  # the picture goes away, or changes within a level: both are still play
                new = [(n / f - self.late - CUT - frame, end, "room")]
            elif w.speed == 2:
                a = self.back(self.empty, b)
                icons = self.back(self.bare & ~self.blank, a)
                if icons < a and self.blank[icons - 1]:
                    start, how = self.went_blank(self.back(self.blank, icons), icons)
                    if how != "wipe":
                        start = icons / f - self.late - ICONS  # the screen was black for longer
                    new = [(start, end, "New Game" if how == "wipe" else "Diner")]
                else:
                    start, how = self.went_blank(a, b)
                    if how == "fade":
                        start += TITLE_TEXT
                        if closed := self.closed(a):
                            found.append(closed)
                    new = [(start, end, "title" if how == "fade" else "chapter")]
            else:
                a, ready = self.back(self.blank, b), None
                start, how = self.went_blank(a, b)
                if how == "fade":
                    ready, skipped = self.crawl(a, before)
                    k = round((ready + self.late) * f)
                    start, how = self.went_blank(self.back(self.blank, k), k)
                    start += MENU_TEXT if how == "fade" else 0
                elif how == "cut" and self.stars[a - 1] and end - start > CRAWL_FADE:
                    # START was pressed before the crawl had any text, so where it was in between can't be seen.
                    ready = skipped = start + (end - start - CRAWL_FADE) / 2
                if ready is None:
                    new = [(start, end, "room")]
                else:
                    new = [(start, ready, "before crawl"), (skipped + CRAWL_FADE, end, "after crawl")]
            found += [Load(*l, [] if sure else ["probably not a load, so it is not counted"], sure) for l in new]
        for kind in {l.kind for l in found if l.use}:
            same = [l for l in found if l.kind == kind and l.use]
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
            out.writerow(["yes" if l.use else "no", f"{l.start:.3f}", f"{l.end:.3f}", f"{l.length:.3f}", l.kind, "; ".join(l.notes)])


def read_csv(path):
    with open(path, newline="") as f:
        return [Load(seconds(r["start"]), seconds(r["end"]), r["kind"], [r["check"]] if r["check"] else [],
                     r["use"].strip().lower() != "no") for r in csv.DictReader(f)]


def within(loads, begin, end):
    """The parts of the loads that are inside the run."""
    return [replace(l, start=max(l.start, begin), end=min(l.end, end)) for l in loads if l.end > begin and l.start < end]


def total(loads):
    return sum(l.length for l in loads if l.use)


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
        length = f"<b>{l.length:.3f} s</b>" if l.use else f"<s>{l.length:.3f} s</s>"
        out.append(f"<tr{' class=check' if l.notes else ''}><td>{i + 1}<td>{clock(l.start)}<br>{length}"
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
        end = a.end or (a.start + a.rta if a.start is not None and a.rta else length)
        found = find_picture(video, w, h, a.start or 0.0, min(end, length))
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
        loads = [replace(l, start=l.start + begin, end=l.end + begin) for l in finder.loads()]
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
    if not any(l.use for l in loads):
        sys.exit("found no loads: is this a run on PC, and does --crop show only the game?")
    removed, rta, marked = total(loads), a.rta or end - start, sum(bool(l.notes) for l in loads)
    told += [f"Real time {clock(rta)}, loads {removed:.3f} s, without loads {clock(rta - removed)}",
             f"{sum(l.use for l in loads)} loads, {marked} to check by hand"]
    if a.splits:
        at = start
        splits = split_loads(a.splits)
        for name, real, truth in splits:
            mine = total(within(loads, at, at + real))
            told.append(f"{name}: video {mine:.3f} s, autosplitter {truth:.3f} s, difference {mine - truth:+.3f} s")
            at += real
        told.append(f"Difference over the run: {removed - sum(t for *_, t in splits):+.3f} s")
    return loads, told, crop, [clock(rta), f"{removed:.3f}", clock(rta - removed), sum(l.use for l in loads), marked]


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
