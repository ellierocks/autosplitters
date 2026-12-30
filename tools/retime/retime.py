#!/usr/bin/env python3
"""Finds the loads in a video of LEGO Star Wars: The Video Game (PC) and adds up what a load
remover would have taken off, following the same rules as lsw1.asl. See README.md."""
import argparse
import base64
import csv
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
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
AUTOSAVE = 1.12, 186  # from when a status screen's icons have faded to its request for the next level: seconds, frames
MENU_GONE = 0.1, 2.5  # the same from the last picture of its menu to save, without autosave
MENU_LEAST = 0.15  # the same from the icons again, if the menu was closed at once
ICONS = 0.12  # from the start of a load of the Diner to its two icons
BEFORE_NEW_GAME = 0.555  # from the timer's start to the end of the wipe that New Game starts with
LEGAL = 0.045  # from when the first legal screen starts to fade in to when it can be seen
LONGEST_RESTART = 10.0
CLOSING = 0.4  # from when the game's window is gone to when the game itself is, which is what the autosplitter sees
RESTARTED = "the game starts here, but it can't be seen how long it was closed"
NOT_TITLE = "like the game's title, but no saved game is loaded after it, so it is not counted"
DARK = 0.16  # from when the stars of a status screen have nearly faded to black to the load of the Diner
UNSEEN = "START was not seen to go away, so an overlay may hide some of the text, whose time then counts as a load"
# What a wipe after one still frame of a 30 fps video took on average in 60 fps videos of the same runs: one that
# starts at the edge of the screen, as most do within a level, and one that is further in, as after a load.
SHORT = 0.024, 0.043
SLOW = 0.015  # what three still frames of a 30 fps video show too much
STARTING = 6.90  # from the first legal screen to the title's load
FILM = 4.4, 6.2  # how much longer that is with NVIDIA's film
TITLE = 1.1  # what a title usually takes to load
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


def write_kept(path, seen, about):
    """Keeps what a video decodes to, so that it can be measured again without it.

    A frame differs little from the one before, so the changes pack well."""
    step = lambda x: np.diff(x, axis=0, prepend=np.zeros_like(x[:1]))
    part = f"{path}.{os.getpid()}.part"
    with open(part, "wb") as f:
        np.savez_compressed(f, rows=step(seen[0]), cols=step(seen[1]), moves=seen[2], about=json.dumps(about))
    os.replace(part, path)


def read_kept(path):
    with np.load(path) as z:
        return json.loads(str(z["about"])), (*(np.cumsum(z[k], axis=0, dtype=np.uint8) for k in ("rows", "cols")), z["moves"])


def find_picture(path, w, h, begin, end):
    """The game's picture in this part of the video, as (x, y, width, height).

    It is the biggest area that looks different at most moments. A layout stays the same, and a list of splits in it
    only moves now and then."""
    pw = 480
    # The nearest picture that is complete by itself is enough, and any other takes all those before it. But a video
    # only has one every few seconds.
    near = ["-skip_frame", "nokey", "-noaccurate_seek"] if end - begin > 1600 else []
    ph = round(h * pw / w / 2) * 2

    def frame(t):
        cmd = ["ffmpeg", "-v", "error", "-threads", "1", *near, "-ss", f"{t:.2f}", "-i", path, "-an", "-frames:v", "1",
               "-vf", f"scale={pw}:{ph}:flags=area,format=gray", "-f", "rawvideo", "-"]
        out = subprocess.run(cmd, capture_output=True).stdout
        return np.frombuffer(out, np.uint8).reshape(ph, pw) if len(out) == pw * ph else None

    with ThreadPoolExecutor(6) as pool:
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
        self.level = level
        self.shown = self.overlay(level, lit)
        busy = (moves >= 24).mean(0) > 0.85  # a running timer: nothing in the game moves in one place all the time
        busy[:, 1:] |= busy[:, :-1].copy()
        busy[:, :-1] |= busy[:, 1:].copy()
        busy = busy.repeat(8, 0).repeat(8, 1)
        self.shown[0][busy.reshape(H, RB, -1).any(2)] = False
        self.shown[1][busy.reshape(CB, -1, W).any(1).T] = False
        lit &= self.shown[0][TRIM:-TRIM]
        self.masks, self.local = self.passing(level, lit)
        lit &= ~self.masks[self.local]
        self.dark = level < 38
        share = lit.reshape(self.n, -1).sum(1, dtype=np.int32) / lit[0].size
        self.empty = share < 0.004
        self.blank = self.dark & self.empty
        over = ~self.shown[0].repeat(W // RB, 1).reshape(H // 8, 8, W // 8, 8).all((1, 3))
        self.moves = np.where(over | self.ticking(np.where(over, 0, moves)), 0, moves)
        self.move = self.moves.max((1, 2)) / 16
        self.still = self.move < self.wobble(self.move, fps)
        self.calm = (self.moves >= 24).mean((1, 2)) < 0.04  # no more than a pointer moves, or a figure that stands
        self.stars = self.dark & (share < 0.25)  # with a menu or text on them
        # Without a game a recording shows black, or the logo of what starts the game. That is darker than the stars
        # behind a status screen, which only the game's own loads are too.
        stars = np.percentile(level[self.blank], 90) if self.blank.sum() > fps else 0
        self.off = self.dark & (share < 0.08) & (level < (stars / 2 - 1 if stars > 6 else 0))
        edge = lit.copy()
        edge[:, 22:-28, 2:6] = False
        # Blank apart from the middle, where a load of the Diner shows icons.
        self.bare = self.dark & (edge.reshape(self.n, -1).sum(1, dtype=np.int32) / lit[0].size < 0.004)
        top = lit[:, 10 - TRIM : 21 - TRIM]  # where a crawl says to press START
        rest = top[:, :, [0, 1, 6, 7]].any((1, 2)) | lit[:, 24 - TRIM : 60 - TRIM].any((1, 2))
        away = [i - TRIM for i in range(TRIM, H - TRIM) if not (18 < i < 29 or 66 < i < 77)]
        self.saved = self.dark & lit[:, 70 - TRIM : 73 - TRIM, 3:5].all((1, 2)) & (lit[:, away].sum((1, 2)) < 8)
        self.prompt = self.dark & (top[:, :, 3:5].mean((1, 2)) > 0.1) & ~rest
        corners = np.abs(LEVEL[rows[:, 10:21, [0, 1, 6, 7]]] - level[:, None, None]) > 8  # twice what stars differ
        corners = corners.sum(1) > 3
        always = corners[self.blank].mean(0) > 0.5 if self.blank.any() else False  # something drawn over the game
        self.icons = self.dark & (corners & np.logical_not(always)).any(1)  # a menu has them there, which may hide them from lit
        self.game_fps = game_fps or self.guess_fps(self.move, fps)
        self.late = max(0.0, 1 / fps - 1 / 60) / 2  # a change waits for the video's next frame

    def ticking(self, moves):
        """Where a number is drawn over the game that changes now and then, like a frame counter in a corner.

        That is a place that changes on a blank screen, at many times of the video, while nothing else does for a
        moment. What the game brings to a blank screen moves on, or is wider."""
        big, k = moves >= 32, 3
        some = big.sum((1, 2))
        quiet = np.convolve(some > 2, np.ones(2 * k + 1), "same") < 0.5  # nothing wider just before or after
        when = np.flatnonzero(self.blank & quiet & (some > 0))
        alone = np.zeros(big.shape[1:], bool)
        for y, x in np.argwhere(big[when].sum(0) >= 8):
            alone[y, x] = len(set(when[big[when, y, x]] // round(2 * self.fps))) >= 8  # not one thing that passes
        out = alone.copy()
        out[1:] |= alone[:-1]
        out[:-1] |= alone[1:]
        out[:, 1:] |= alone[:, :-1]
        out[:, :-1] |= alone[:, 1:]
        return out

    @staticmethod
    def wobble(move, fps):
        """The most that a still picture changes. Compression makes it change more when a lot moves around it."""
        k = round(0.25 * fps)
        around = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(move, k, "edge"), 2 * k + 1), axis=1)
        return np.clip(0.2 * around, 1.5, 3)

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

    def passing(self, level, lit):
        """What is drawn over the game for a while, like a chat box: masks, and which of them holds in each frame.

        That is what stays lit at the sides all through a dark stretch that has nothing else for a moment. Nothing of
        the game does: whatever it shows on its stars comes and goes."""
        def wider(mask):  # a little more, as its edges flicker
            out = mask.copy()
            out[1:] |= mask[:-1]
            out[:-1] |= mask[1:]
            return out

        share = lit.mean((1, 2))
        masks, local = [np.zeros(lit.shape[1:], bool)], np.zeros(self.n, np.int32)
        sides = np.ones(lit.shape[1:], bool)
        sides[:, 3:5] = False  # the game's own words stand in the middle, and "Game saved" stays until the game is closed
        for a, b in runs((level < 38) & (share < 0.25)):
            if b - a < 0.5 * self.fps:
                continue
            # Where the game shows nothing, if it ever does. On black, faint words are only just lit, and not in every frame.
            least = share[a:b] <= max(share[a:b].min() + 0.004, np.percentile(share[a:b], 5))
            there = (lit[a:b][least].mean(0) > 0.5) & (lit[a:b].mean(0) > 0.5) & sides
            if least.sum() < 0.15 * self.fps or not there.any() or there.mean() > 0.12:
                there[:] = False
            else:
                there = wider(there)
                if (lit[a:b] & ~there).mean((1, 2)).min() < 0.004:
                    local[a:b] = len(masks)
                    masks.append(there)
                else:
                    there[:] = False
            # One more line of a chat comes at once and stays, and the screen is empty again with it at some time.
            # What the game shows comes bit by bit, or goes again before the screen does.
            rest = lit[a:b] & ~there
            since = np.where(rest.all(0), 0, b - a - np.argmin(rest[::-1], axis=0))  # from when each cell is lit to the end
            for k in np.unique(since[(since > 0) & (since <= b - a - 5)]):
                more = there | wider((since >= k - 1) & (since <= k + 1) & sides)
                empty = (rest[k + 2 :] & ~more).mean((1, 2)) < 0.004
                if more.mean() <= 0.12 and np.convolve(empty, np.ones(3), "valid").max() == 3:
                    local[a + k - 1 : b] = len(masks)
                    masks.append(more)
                    there = more
        return np.array(masks), local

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
        before = self.still | self.blank
        if f < 50:  # a slow video may miss the one picture that stands still
            before = np.ones(self.n, bool)
        starts = np.flatnonzero(before[:-1] & ~self.still[1:]) + 1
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
            if found and found[-1].quality > 0.6 and found[-1].zero + 0.1 < b / f < found[-1].zero + 1 / found[-1].speed:
                continue  # this one is still going on
            crawl, stood = self.after_crawl(b), self.still[b - 1] or self.blank[b - 1]
            quality, zero, side, speed, first = self.fit(b - 1, min(b + round(1.15 * f), self.n), b - 1,
                                                         speeds=SPEEDS[:1] if crawl or not stood else SPEEDS)
            # What changes at b may only be the last picture before a load. Then the wipe comes later.
            earliest = -0.45 if self.blank[b - 1] else -0.25  # black on black hides the beginning
            least = 0.3 if stood else 0.8
            if quality <= least or not calm[side][i] or not earliest < zero < 1 / f + 0.02 or first > 0.12 * f:
                continue
            got = Wipe(int(b), (b - 1) / f + zero, speed, quality)
            if not found or got.zero > found[-1].zero + 0.9 / found[-1].speed:
                found.append(got)
            elif abs(got.zero - found[-1].zero) < 0.03:
                found[-1].quality = max(quality, found[-1].quality)  # the same one, from a later frame
                k = found[-1].first
                if k / f < zero + (b - 1) / f + 0.005 and self.still[k + 1 : b].any():
                    found[-1].first = int(b)  # that was the last picture before the load
            elif got.quality > found[-1].quality + 0.2:
                found[-1] = got
        return found

    def after_crawl(self, b):
        """Whether a crawl said to press START just before the blank screen that ends at frame b."""
        return bool(self.blank[b - 1] and self.prompt[max(0, b - round(2.5 * self.fps)) : b].sum() > 0.07 * self.fps)

    def back(self, mask, b):
        """The first frame of those before b for which mask holds without a gap."""
        gap = np.flatnonzero(~mask[:b])
        return int(gap[-1]) + 1 if len(gap) else 0

    def light(self, a, b):
        """How much light there is in each of frames a..b apart from the star field."""
        r = LEVEL[self.rows[a:b, TRIM:-TRIM]]
        d = np.maximum(np.abs(r - np.median(r[:, :, 1:-1], axis=(1, 2))[:, None, None]) - 1, 0)
        return (d * self.shown[0][TRIM:-TRIM] * ~self.masks[self.local[a:b]])[:, :, 1:-1].mean((1, 2))

    def went_blank(self, a, b, door=False):
        """When the load behind a blank screen in frames a..b began, and how the screen went blank.

        door: it may also have gone as a room does, which is how a level is left for the Diner without a status screen."""
        f = self.fps
        lo, hi = max(0, a - round(1.15 * f)), min(a + 3, self.n)
        quality, zero, _, speed, _ = self.fit(lo, hi, hi - 1, flip=True)
        if quality > 0.3 and speed == 2:
            return (hi - 1) / f - zero + WIPE_OUT, "wipe"
        if door and quality > 0.7:
            return (hi - 1) / f - zero + 2 * WIPE_OUT, "wipe"
        if self.faded(a):
            # A menu that only flashes up can be too small to count, but the stars move until the cut.
            moved = np.flatnonzero(~self.still[a : min(b, a + round(0.25 * f))])
            n = a + int(moved[-1]) if len(moved) else a
            if self.faded(n):
                return n / f - self.late, "fade"
            a = n
        return a / f - self.late - CUT - 1 / self.game_fps, "cut"

    def went_dark(self, a, b):
        """When the stars in frames a..b have faded to black, or None if they were not there or stayed.

        A status screen does that for the Diner, which then loads behind the black."""
        k = max(2, round(0.2 * self.fps))
        if b - a < 4 * k:
            return None
        stars, black = np.median(self.level[a : a + k]), np.median(self.level[b - k : b])
        lit = np.flatnonzero(self.level[a:b] > black + (stars - black) / 4)
        if stars - black < 1.5 or not len(lit) or b - a - lit[-1] < 2 * k:
            return None
        return (a + int(lit[-1]) + 1) / self.fps - self.late

    def faded(self, n):
        """Whether what was on the stars before frame n faded away. A menu that opens for a moment gets brighter."""
        if n < 2:
            return False
        before, last, after = self.light(n - 2, n + 1)
        rest = min(before, last, after)  # what a mask leaves of something drawn over the game
        return last - rest < 0.3 and (last - rest < 1.3 * (before - rest) or last < after + 0.02)

    def icons_gone(self, n):
        """When the icons of a status screen had faded, around the frame n that the screen went blank, or None.

        They fade evenly for 1 s. The last ones are too dark to see, so this is where a line through the others ends."""
        f, lo = self.fps, max(0, n - round(1.1 * self.fps))
        cells = np.s_[:, 10:21, [0, 1, 6, 7]]
        shown = self.shown[0][None][cells]
        rows = LEVEL[self.rows[lo : n + round(0.35 * f)]]
        rows -= np.median(rows[:, TRIM:-TRIM, 1:-1], axis=(1, 2))[:, None, None]  # the colour of the stars changes slowly
        light = (rows[cells] * shown).sum((1, 2)) / max(shown.sum(), 1)
        light = light - np.median(light[n - lo + round(0.1 * f) :])
        full = np.median(np.sort(light[: round(0.5 * f)])[-round(0.2 * f) :]) if n > lo else 0
        bright = np.flatnonzero(light[: n - lo + 1] > 0.45 * full)
        if full < 1 or not len(bright):
            return None
        part = np.arange(bright[-1] + 1, len(light))
        dark = np.flatnonzero(light[part] < 0.08 * full)
        part = part[: dark[0]] if len(dark) else part
        if not 0.2 * f < len(part) < 0.6 * f:  # about 0.37 s
            return None
        slope, light0 = np.polyfit(part, light[part], 1)
        return float(lo - light0 / slope) / f - self.late

    def requested(self, start, until, other=None):
        """When a status screen that is gone by `start` asks for the next level, which shows something at `until`.

        Without a status screen that is just `other`, or `start`.
        It waits a little after the menu to save, and long if the game saves by itself, which it shows no sign of.
        The autosplitter doesn't take that for a load either: it is as long on every PC."""
        frame = 1 / self.game_fps
        n = round((start + self.late + CUT + frame) * self.fps)
        if self.icons[self.back(self.stars, n) : n].sum() < 0.2 * self.fps:
            return start if other is None else other
        gone = self.icons_gone(n)
        auto = AUTOSAVE[0] + AUTOSAVE[1] * frame
        if until - (start if gone is None else gone) > auto - 0.1:
            start = (start if gone is None else gone) + auto
        else:
            start = max(start + MENU_GONE[0] + MENU_GONE[1] * frame, 0 if gone is None else gone + MENU_LEAST)
        return min(start, until - 2 * frame)

    def crawl(self, a, after):
        """The two moments between which the crawl whose text has faded by frame a, after frame after, can be skipped.

        And whether START went away just when the text began to fade, which shows that both were seen right."""
        f = self.fps
        skipped = a / f - self.late + CRAWL_TEXT - CRAWL_FADE
        menu = np.flatnonzero(self.icons[after:a])  # a word of it may look the same
        after += int(menu[-1]) + 1 if len(menu) else 0
        shown = after + np.flatnonzero(self.prompt[after:a])
        if not len(shown):
            return skipped, skipped, False  # START was pressed as soon as it worked
        gone = (shown[-1] + 1) / f - self.late
        group = np.flatnonzero(np.diff(shown) > f)  # it blinks
        first = shown[group[-1] + 1] if len(group) else shown[0]
        seen = abs(gone - skipped) < 0.06
        return first / f - self.late, gone if seen else skipped, seen

    def legal(self, a, title, loose=False):
        """The first frame that shows the legal screen before the title that starts to load at that time, or None.

        It takes 4.1 to 4.35 s, with nothing before and after it, or the desktop around a small window."""
        f, lo = self.fps, max(0, a - round(20 * self.fps))
        p = LEVEL[self.rows[lo:a]] * self.shown[0]
        apart = lambda x, y: np.abs(p[x] - p[y]).mean((1, 2))
        k = lambda t: round(t * f)
        t = np.arange(k(0.1), len(p) - k(4.6))
        if not len(t):
            return None
        good = np.zeros(len(t), bool)
        # It stands still, though a launcher's notice may come up over its lower right corner. NVIDIA's film goes
        # black now and then, which is the same picture at two moments, so most of it has to be the same in between
        # as well: all but what a small thing on top of it can change.
        rest = np.ones(p.shape[1:], bool)
        rest[round(0.8 * p.shape[1]) :, 5:] = False
        same, most = np.abs(p[t + k(0.8)] - p[t + k(3)])[:, rest].mean(1) < 0.3, round(0.9 * p[0].size)
        for between in (1.5, 2.2):
            d = np.abs(p[t + k(0.8)] - p[t + k(between)]).reshape(len(t), -1)
            same &= np.partition(d, most - 1, 1)[:, :most].mean(1) < 0.3
        if loose:  # enough to tell a title whose text flickered from a level, with what follows the title
            same |= apart(t + k(0.8), t + k(3)) < 0.3
        for n in range(k(4.1), k(4.45) + 1):
            good |= same & (apart(t + k(3), t + n + k(0.05)) > 1)
        good &= apart(t - k(0.05), t + k(1.5)) > 1
        for x, _ in reversed(runs(good)):
            first = int(t[x])
            later = title - (lo + first) / f - STARTING
            if not -0.3 < later < FILM[1]:  # the film can be skipped
                continue  # a window or the desktop
            early = np.arange(max(1, first - k(0.1)), first + k(0.5))
            shows = np.flatnonzero(apart(early, np.full(len(early), early[0] - 1)) > 0.05)
            return lo + int(early[shows[0]]) if len(shows) else lo + first
        return None

    def closed(self, a, title):
        """The time without a game before the title that starts to load at that time and is gone by frame a.

        None if the game just showed something else."""
        f, legal, seen = self.fps, self.legal(a, title), True
        if legal is None:  # a recording may only show the game again when its first screens are over
            legal = max(0, round((title - STARTING) * f))
            if self.still[max(0, legal - round(2 * f)) : legal + 1].mean() < 0.9:
                # NVIDIA's film may run there. Then the first screen came earlier, but no earlier than this, which is
                # enough to know if the game was gone for longer than counts.
                legal, seen = max(0, round((title - STARTING - FILM[1]) * f)), False
        end = legal / f - self.late - LEGAL
        lo = max(0, legal - round((LONGEST_RESTART + 15) * f))
        saved, note = np.flatnonzero(self.saved[lo:legal]), []
        if len(saved) and not any(lo + saved[-1] < w.first < legal for w in self.found):
            start = lo + int(saved[-1]) + 1  # the usual way: it was closed right after saving
        else:
            start, quiet = legal, (self.move < 0.6) | self.off  # nothing moves without a game, not even stars
            for x, y in reversed(runs(quiet[lo:legal])):
                if y - x < 0.1 * f:
                    continue
                if start - (lo + y) > (0.6 if start == legal else 0.35) * f:  # the new window may flicker first
                    break
                start = lo + x
            # A recording that goes black after the game's last wipe shows when the game went, whatever the desktop
            # shows later. But if the picture stood still before that, the game may have gone earlier and left it.
            last = max([w.first + 1 for w in self.found if w.first < legal] + [lo])
            black = [last + x for x, y in runs(self.off[last:legal] & (self.move[last:legal] < 0.6)) if x and y - x >= f]
            # And if something stood still right before the black, that was the desktop, and the black a new window.
            if black and not self.still[black[0] - round(0.2 * f) : black[0]].all() and start > black[0] - 0.35 * f:
                start = min(start, black[0])
            elif (legal - start) / f < LONGEST_RESTART:
                # On a desktop little moves but a pointer, and windows come and go at once. If that is all for as long
                # as counts at most, the game went before that, as nobody stands around in a run for that long.
                k, span = legal - round((LONGEST_RESTART + CLOSING + 0.1) * f), round(2 * f)
                if k > last and np.convolve(~self.calm[k:legal], np.ones(span), "valid").max() <= 0.4 * span:
                    start = k
                else:
                    note = ["it can't be seen when the game closed"]
        start = max(start / f - self.late + CLOSING, end - LONGEST_RESTART)
        if not seen and (note or start > end - LONGEST_RESTART):
            return None
        return Load(start, end, "closed game", note) if start < end else None

    def loads(self):
        f, frame, found, last = self.fps, 1 / self.game_fps, [], 0
        textless, self.found = [], self.wipes()
        for w in self.found:
            b, before, doubt, lost = w.first, last, False, []
            end, last = b / f - self.late, b
            if b / f - w.zero < 0.025:
                end += 1 / f  # a load leaves the wipe further than this, but compression can show a little of it early
            elif self.blank[b - 1] and w.speed == 1 and b / f - w.zero > HIDDEN[0] + frame - 1 / 60:
                end = w.zero + HIDDEN[1]
            sure = w.quality > 0.5 or self.after_crawl(b)
            if not self.blank[b - 1]:
                n = self.back(self.still, b) - 1  # the last picture before the load
                still = (b - n) / f
                if w.speed == 1 and still < 2.5 * frame:  # half of the longest load that looks like this
                    length = 1.5 * frame if f > 50 else SHORT[int(b / f - w.zero > 1 / 60)]
                    found.append(Load(end - length, end, "short"))
                    continue
                if w.speed == 2 or still < 2.5 * frame or still + b / f - w.zero < 3.8 * frame + 1 / f - 1 / 60:
                    continue  # the picture goes away, or changes within a level: both are still play
                start = n / f - self.late - CUT - frame
                if f < 50 and round(still * f) == 3:
                    start += SLOW  # the third frame is only partly the load
                new = [(start, end, "room")]
            elif w.speed == 2:
                a = self.back(self.empty, b)
                icons = self.back(self.dark & ~self.blank, a)
                # They show for 1.5 s. Something drawn over the game may move next to them.
                if 0.8 * f < a - icons < 2.3 * f and self.blank[icons - 1] and self.bare[icons:a].mean() > 0.5:
                    start, how = self.went_blank(self.back(self.blank, icons), icons)
                    if how != "wipe":
                        start = icons / f - self.late - ICONS  # the screen was black for longer
                    new = [(start, end, "New Game" if how == "wipe" else "Diner")]
                else:
                    start, how = self.went_blank(a, b, door=True)
                    dark = None if how == "wipe" else self.went_dark(a, b)
                    if dark is not None:  # the same load as with icons, which come 0.25 s after the black and 0.12 s into it
                        start, how = dark + DARK, "Diner"
                    if how == "cut" and self.legal(a, end - TITLE, loose=True):  # the text flickered
                        start, how = end - TITLE - TITLE_TEXT, "fade"
                    if how == "fade":
                        start += TITLE_TEXT
                        if end - start > 3 * TITLE:  # the recording missed its beginning
                            start = end - TITLE
                        if closed := self.closed(a, start):
                            found.append(closed)
                        else:
                            lost = [RESTARTED]
                    new = [(start, end, {"fade": "title", "Diner": "Diner"}.get(how, "chapter"))]
            else:
                a, ready, seen = self.back(self.blank, b), None, False
                start, how = self.went_blank(a, b)
                if how == "fade" and self.icons[max(0, a - round(0.4 * f)) : a].any():
                    start, how = start - CUT - frame, "cut"  # that was a status screen, not the text
                flash = np.flatnonzero(self.prompt[max(0, a - 4) : a + round(0.25 * f)]) if how == "cut" else []
                low = a + 3 + np.flatnonzero((self.moves[a + 3 : b - 2, 11:].max((1, 2)) / 16 > 1))
                faded = low[-1] / f + CRAWL_TEXT - CRAWL_FADE if len(low) > 2 else 0  # what the bottom shows of the text
                if how == "fade":
                    ready, skipped, seen = self.crawl(a, before)
                    sure = sure or seen
                    k = round((ready + self.late) * f)
                    dark = np.flatnonzero(self.blank[max(0, k - round(f)) : k])
                    if len(dark):  # the text may show a little before START does
                        k = max(0, k - round(f)) + int(dark[-1]) + 1
                elif len(flash) and end - start > CRAWL_FADE - 0.1:  # START was pressed before the text came
                    k, seen = max(0, a - 4) + int(flash[-1]) + 1, True
                    skipped = min(max(k / f - self.late, faded), end - CRAWL_FADE)
                    k = self.back(self.prompt, k)
                    ready = min(k / f - self.late, skipped)
                if ready is not None:
                    start, how = self.went_blank(self.back(self.blank, k), k)
                    if how != "wipe":
                        menu = start + MENU_TEXT if how == "fade" else start
                        start = self.requested(start - (CUT + frame if how == "fade" else 0), ready, menu)
                elif how == "cut":
                    start = self.requested(start, end)
                    if self.stars[a - 1] and end - start > CRAWL_FADE - 0.1:
                        # Not even START can be seen, so where it was pressed in between is a guess.
                        ready = skipped = max(start, min(faded, end - CRAWL_FADE) if faded else start + (end - start - CRAWL_FADE) / 2)
                        textless.append(start)
                # The game stands still while it loads. If the screen doesn't, something moves in the dark there.
                moves = lambda t: end - t > 0.2 and self.still[round((t + self.late) * f) : b - 1].mean() < 0.5
                if ready is None:
                    new = [(start, end, "room")]
                    sure = sure and not moves(start)
                else:
                    new = [(min(start, ready), ready, "before crawl"), (min(skipped + CRAWL_FADE, end), end, "after crawl")]
                    doubt = not seen
                    sure = sure and not moves(new[1][0])
            why = "" if sure else "probably not a load, so it is not counted"
            found += [Load(*l, ([why] if why else []) + lost, not why) for l in new if l[1] > l[0]]
            if doubt and new[-1][1] > new[-1][0] and found[-1].use and found[-1].length > 0.5:
                found[-1].notes.append(UNSEEN)
        # A game that starts again goes on from its menu into the Diner. What looks like its title without that, and
        # without its first screens or the game seen to close, is play in the dark, as out of bounds.
        for i, l in reversed(list(enumerate(found))):
            gone = found[i - 1] if i and found[i - 1].kind == "closed game" else None
            after = next((m for m in found[i + 1 :] if m.use and m.kind != "short"), None)
            if l.kind == "title" and after and not (after.kind in ("New Game", "Diner") and after.start - l.end < 120):
                if not gone or gone.notes:
                    l.use, l.notes = False, [NOT_TITLE]
                    if gone:
                        found.remove(gone)
        diners = [l.start for l in found if l.kind == "Diner"]
        for one, two in list(zip(found[:-1], found[1:])):
            if one.start in textless and any(0 < t - two.end < 70 for t in diners):  # an episode's ending has no text
                one.kind, one.end = "room", two.end
                found.remove(two)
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


def margin(loads, fps, usual=0):
    """How far off the sum of the loads may be, in seconds. The numbers come from the comparisons in README.md.

    Loads of the same kind may all be off to the same side, while one kind knows nothing of another. usual: how many
    loads the run should have. The ones missing are most likely rooms."""
    each = {"room": 0.004 if fps > 50 else 0.006, "before crawl": 0.02, "after crawl": 0.008, "title": 0.1, "closed game": 0.5}
    kinds, used = {}, [l for l in loads if l.use]
    for l in used:
        off = l.length / (1 if fps > 50 else 2) if l.kind == "short" else max(0.25, l.length / 5) if l.kind == "not seen" else each.get(l.kind, 0.03)
        if UNSEEN in l.notes:
            off = l.length / 2
        kinds[l.kind] = kinds.get(l.kind, 0) + off
    kinds["missing"] = 0.1 * max(0, usual - len(used))
    return sum(off * off for off in kinds.values()) ** 0.5


def unseen(loads, count):
    """Loads for the intro texts that were not found, out of the count that the run has to show.

    An episode's first chapter may open on stars much like those of its text, and an alert may cover any."""
    texts = [l.start for l in loads if l.use and l.kind == "before crawl"]
    missing, out = count - len(texts), []
    if not 0 < missing <= 3:
        return out
    menus = [l.end for l in loads if l.use and l.kind in ("New Game", "Diner")]
    first = [t for t in menus if not any(t < x < t + 60 for x in texts)]
    after = [min((t - m for m in menus if m < t), default=99) for t in texts]
    each = [sum(l.length for l in loads if x <= l.start < x + 30 and l.kind.endswith("crawl")) for x in texts]
    for i in range(missing):
        early = i < len(first)  # the first chapter of an episode has little left to load
        same = [e for e, a in zip(each, after) if (a < 60) == early] or [0.25]
        gaps = sorted(zip([loads[0].start, *texts], [*texts, loads[-1].end]), key=lambda g: g[0] - g[1])
        at = first[i] + 10 if early else sum(gaps[i - len(first)]) / 2
        out.append(Load(at, at + float(np.median(same)), "not seen", ["an intro text was not found, so this is what they usually take"]))
    return out


def stranded(loads):
    """The titles that no load of the Diner follows. From its menu the game can only go on into the Diner, so that
    load was missed."""
    out = []
    for i, l in enumerate(loads):
        after = next((m.kind for m in loads[i + 1 :] if m.use and m.kind not in ("short", "not seen")), "Diner")
        if l.use and l.kind == "title" and after not in ("New Game", "Diner", "closed game", "title"):
            out.append(l)
    return out


def begins(loads, category, rta, length, near=None):
    """When the run starts in a video of that length: (the time or None, how far off the loads may be for it, what to tell).

    A reset before the run starts the same way, and so may what follows the run. near: about when, if that is known."""
    texts, _, _, first = EXPECTED.get(category, ANY)
    starts, spread = [l.start - BEFORE_NEW_GAME if first == "New Game" else l.end for l in loads if l.kind == first], 0.0
    if rta:
        starts = [t for t in starts if t + rta <= length + 1]
        shows = [sum(l.kind == "before crawl" and t < l.start < t + rta for l in loads) for t in starts]
        if first == "New Game":
            starts = [t for t, n in zip(starts, shows) if n >= texts - 3] or starts
        elif first == "room":  # the last one of the intro, which the video can't tell from those before it
            intro = max([l.end for l in loads if l.kind == "after crawl" and l.end + rta <= length + 1], default=length)
            starts = [t for t in starts if t > intro]
            sums = [total(within(loads, t, t + rta)) for t in starts] or [0]
            spread = (max(sums) - min(sums)) / 2
        else:  # every level of the run starts like that, so take where the right number of them follow
            starts = [t for t, n in zip(starts, shows) if abs(n - texts) == min(abs(n - texts) for n in shows)]
    if not starts:
        return None, 0.0, []
    linked = [t for t in starts if near is not None and abs(t - near) < 120]
    start = min(linked, key=lambda t: abs(t - near)) if linked else starts[-1]
    how = ", where the link starts" if linked else f", the last of {len(starts)}" if len(starts) > 1 else ""
    return start, spread, [f"The run starts {'with New Game' if first == 'New Game' else 'in its first level'} at {clock(start)}{how}"]


# A longer one is more likely a mistake.
LONGEST = {"room": 6, "before crawl": 5, "after crawl": 5, "New Game": 4, "Diner": 4, "closed game": 10.1}

# What a whole run has to show, by category: intro texts, how many more it may show (None if that depends on the
# route), and about how many loads, short ones too. An episode's ending can look like one more text, of 0.2 s.
# Last, the load it starts at the beginning of, or at the end of if that is no New Game.
EXPECTED = {
    "Any%": (17, 1, 145, "New Game"),
    "Glitchless": (17, 1, 140, "New Game"),
    "No OoB": (17, 1, 145, "New Game"),
    "All Levels": (18, 1, 180, "New Game"),  # A New Hope too
    "All Minikits": (24, None, 215, "New Game"),  # the story, and then levels again in Free Play
    "100%": (24, None, 255, "New Game"),
    "Free Play": (13, 1, 90, "after crawl"),  # 14 levels, and it starts as the picture wipes to the first
    "Minikit Rush": (16, 1, 135, "room"),  # 17 levels, and it starts after the intro of the first
}
ANY = (0, None, 0, "New Game")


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
    kept = read_kept(a.keep) if a.keep and os.path.exists(a.keep) else None
    if kept and (a.crop or kept[0]["crop"]) == kept[0]["crop"] and (a.fps or kept[0]["fps"]) == kept[0]["fps"]:
        w, h, fps, length, crop = (kept[0][k] for k in ("width", "height", "fps", "length", "crop"))
    elif not os.path.exists(video):
        sys.exit(f"there is no {video}")
    else:
        kept, (w, h, fps, length) = None, probe(video)
    fps, crop, told, look = a.fps or fps, a.crop or (crop if kept else None), [], []
    if not crop and not a.from_csv:
        end = a.end or (a.start + a.rta if a.start is not None and a.rta else length)
        found = find_picture(video, w, h, a.start or 0.0, min(end, length))
        if not found:
            sys.exit("could not find the game's picture, give --crop")
        x, y, cw, ch = found
        crop = f"{cw}:{ch}:{x}:{y}"
        told.append(f"Picture found at --crop {crop}")
        if not 1.2 < cw / ch < 2.4:  # runners play in windows of many shapes, from 5:4 to 21:9
            look.append(f"the picture found has an odd shape: {crop}")
    start, end, spread = a.start, a.end, 0.0
    if a.from_csv:
        loads = read_csv(a.from_csv)
    else:
        begin = max(0.0, start - 5) if start is not None else 0.0
        stop = end or (start + a.rta if start is not None and a.rta else length)
        if kept:
            seen = kept[1]
        elif a.keep:  # all of it, whatever part is asked for now
            seen = profiles(video, fps, crop, 0, 0)
            write_kept(a.keep, seen, {"width": w, "height": h, "fps": fps, "length": length, "crop": crop})
        else:
            seen = profiles(video, fps, crop, begin, stop + 3 - begin)
        if a.keep:
            seen = tuple(x[round(begin * fps) : round((stop + 3) * fps)] for x in seen)
        if a.row:
            print(DECODED, flush=True)
        finder = Finder(*seen, fps, a.game_fps)
        loads = [replace(l, start=l.start + begin, end=l.end + begin) for l in finder.loads()]
        if not a.game_fps:
            told.append(f"The game seems to run at {finder.game_fps} fps" if fps >= 50 else
                        "Took the game's frame rate as 60, which a 30 fps video can't show")
    texts, more, usual, _ = EXPECTED.get(a.category, ANY)
    if start is None:
        start, spread, said = begins(loads, a.category, a.rta, length, a.near)
        told += said
        if start is None:
            start = 0.0
            if a.rta and length > a.rta:  # any start that leaves room for the run
                sums = [total(within(loads, t, t + a.rta)) for t in np.linspace(0, length - a.rta, 200)]
                start = float(np.linspace(0, length - a.rta, 200)[np.argmin(np.abs(np.array(sums) - (min(sums) + max(sums)) / 2))])
                spread = (max(sums) - min(sums)) / 2
                told.append("The run's start was not found, so every start was tried that leaves room for the run")
            else:
                look.append("the run's start was not found, and the video is shorter than the run")
    end = end or (start + a.rta if a.rta else length)
    loads = within(loads, start, end)
    if not any(l.use for l in loads):
        sys.exit("found no loads: is this a run on PC, and does --crop show only the game?")
    if not a.from_csv:
        loads = sorted(loads + unseen(loads, texts if more is not None else 0), key=lambda l: l.start)
    removed, rta = total(loads), a.rta or end - start
    off = margin(loads, fps, usual) + spread
    if end > length + 1:
        look.append(f"the video ends {end - length:.0f} s before the run")
    if off > a.limit:
        look.append(f"the margin is over {a.limit:g} s")
    look += [f"{n}, at {clock(l.start)}" for l in loads for n in l.notes if l.kind == "closed game" or n == RESTARTED]
    look += [f"{l.kind} of {l.length:.1f} s at {clock(l.start)}" for l in loads if l.use and l.length > LONGEST.get(l.kind, 3)]
    look += [f"the game starts at {clock(l.start)}, but the load of the Diner after it was not found" for l in stranded(loads)]
    crawls, count = sum(l.use and l.kind in ("before crawl", "not seen") for l in loads), sum(l.use for l in loads)
    if crawls < texts or more is not None and crawls > texts + more:
        look.append(f"{crawls} intro texts instead of {texts}" + (" or more" if more is None else ""))
    if count < 0.8 * usual:
        look.append(f"{count} loads instead of about {usual}")
    told += [f"Real time {clock(rta)}, {count} loads of {removed:.2f} s in total",
             f"Without loads {clock(rta - removed)}, give or take {off:.1f} s",
             "Look at it: " + "; ".join(look) if look else "Good"]
    if a.splits:
        at = start
        splits = split_loads(a.splits)
        for name, real, truth in splits:
            mine = total(within(loads, at, at + real))
            told.append(f"{name}: video {mine:.3f} s, autosplitter {truth:.3f} s, difference {mine - truth:+.3f} s")
            at += real
        told.append(f"Difference over the run: {removed - sum(t for *_, t in splits):+.3f} s")
    return loads, told, crop, [clock(rta), f"{removed:.2f}", clock(rta - removed), f"{off:.1f}", count, crop or "", "; ".join(look) or "good"]


def download(url, folder, browser):
    """Fetches the picture of a video, without sound: the path of the file."""
    if shutil.which("uvx"):  # with what it takes to read a browser's login, which an installed yt-dlp may lack
        cmd = ["uvx", "-q", "--from", "yt-dlp[default,secretstorage]", "yt-dlp"]
    elif shutil.which("yt-dlp"):
        cmd = ["yt-dlp"]
    else:
        raise OSError("links need yt-dlp or uv")
    # At least 480p, as less hides too much, and the most frames per second.
    cmd += ["--ignore-config", "--no-playlist", "--no-warnings", "--no-progress", "--use-extractors", "default,-generic",
            "-f", "bv*[height<=720]/b[height<=720]/bv*/b", "-S", "fps,res,vcodec:h264", "-o", os.path.join(folder, "video.%(ext)s")]
    cmd += ["--cookies-from-browser", browser] if browser else []
    done = subprocess.run([*cmd, "--", url], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    files = [f for f in os.listdir(folder) if f.startswith("video.") and not f.endswith((".part", ".ytdl"))]
    if done.returncode or len(files) != 1:
        raise OSError((done.stderr.strip().splitlines() or ["the video could not be downloaded"])[-1])
    return os.path.join(folder, files[0])


def linked(url):
    """The time in seconds that a link to a video starts at, as in ?t=1h2m3s, or None."""
    at = re.search(r"[?&#](?:t|start)=(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?(?:[&#]|$)", url)
    return sum(int(n) * k for n, k in zip(at.groups(), (3600, 60, 1)) if n) if at and any(at.groups()) else None


DECODED = "decoded"  # what a run of a batch says when it has read its video
COLUMNS = ["run", "rta", "loads", "without loads", "margin", "count", "crop", "verdict"]


def batch(path, out, a):
    """Retimes every line of a CSV with a video column: a file, or a link that is downloaded and then deleted again.

    Runs that are in the summary already are skipped, so a stopped batch goes on where it was."""
    os.makedirs(out, exist_ok=True)
    with open(path, newline="") as f:
        jobs = list(csv.DictReader(f))
    base, lock, summary = os.path.dirname(os.path.abspath(path)), threading.Lock(), os.path.join(out, "summary.csv")
    name = lambda j: j.get("run") or os.path.splitext(os.path.basename(j["video"]))[0]
    names = [name(j) for j in jobs]
    if len(set(names)) < len(names):
        sys.exit("two runs have the same name, which their reports would share: add a run column")
    if any(not re.fullmatch(r"[\w. -]+", n) for n in names):
        sys.exit("a run's name may only have letters, digits, spaces, dots and dashes")
    kept = lambda j: os.path.join(a.keep, name(j) + ".npz")
    if a.keep:
        os.makedirs(a.keep, exist_ok=True)
    rows = {}
    if os.path.exists(summary):
        with open(summary, newline="") as f:
            rows = {r["run"]: r for r in csv.DictReader(f) if r["verdict"] and not r["verdict"].startswith("failed")}

    space = threading.Semaphore(a.jobs + 4)  # videos on the disk
    decoding = threading.Semaphore(a.jobs)  # nearly all of the work, and all that takes every thread

    def fetch(job):
        """The video of a run and a folder to delete after, or why there is none."""
        space.acquire()
        if a.keep and os.path.exists(kept(job)):
            return job["video"], None
        if not job["video"].startswith(("https://", "http://")):
            return os.path.join(base, job["video"]), None
        folder = tempfile.TemporaryDirectory(dir=out, prefix=".video-")
        try:
            return download(job["video"], folder.name, a.browser), folder
        except OSError as e:
            return e, folder

    def measure(job, video):
        n = name(job)
        cmd = [sys.executable, os.path.abspath(__file__), video, "--row", "--limit", str(a.limit),
               "--csv", os.path.join(out, n + ".csv"), "--report", os.path.join(out, n + ".html")]
        cmd += ["--keep", kept(job)] if a.keep else []
        if (at := linked(job["video"])) is not None:
            job = {"near": str(at), **job}
        for key in ("rta", "start", "near", "end", "crop", "game_fps", "category", "splits"):
            if value := (job.get(key) or "").strip():
                cmd += ["--" + key.replace("_", "-"), os.path.join(base, value) if key == "splits" else value]
        decoding.acquire()
        busy, line = True, ""
        with tempfile.TemporaryFile("w+") as errors, \
                subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errors, text=True) as p:
            try:
                for line in p.stdout:
                    if busy and line.strip() == DECODED:  # the next video can start, as the rest is quick
                        decoding.release()
                        busy = False
            finally:
                if busy:
                    decoding.release()
            errors.seek(0)
            if p.wait():
                raise OSError((errors.read().strip().splitlines() or ["no reason given"])[-1])
        try:
            return json.loads(line)
        except ValueError:
            raise OSError("it gave no result") from None

    def one(job, fetched):
        n, (video, folder) = name(job), fetched.result()
        try:
            if isinstance(video, OSError):
                raise video
            row = measure(job, video)
        except OSError as e:
            row = [""] * 6 + [f"failed: {e}"]
        finally:
            if folder:
                folder.cleanup()
            space.release()
        with lock:
            rows[n] = dict(zip(COLUMNS, [n, *map(str, row)]))
            with open(summary, "w", newline="") as f:
                w = csv.DictWriter(f, COLUMNS)
                w.writeheader()
                w.writerows(rows[x] for x in names if x in rows)
            print(f"{n}: " + (f"{row[2]} without loads, give or take {row[3]} s, " if row[2] else "") + row[-1], flush=True)

    with ThreadPoolExecutor(3) as fetchers, ThreadPoolExecutor(a.jobs + 2) as pool:  # the next ones download meanwhile
        todo = [(j, fetchers.submit(fetch, j)) for j in jobs if name(j) not in rows]
        list(pool.map(lambda t: one(*t), todo))
    verdicts = [r["verdict"] for r in rows.values()]
    print(f"{verdicts.count('good')} of {len(jobs)} runs are good, the others are for a person to look at")
    return any(v.startswith("failed") for v in verdicts)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("video", help="a video, or with --batch a CSV of them")
    ap.add_argument("--rta", type=seconds, help="the run's time on the board; the run then ends that long after its start")
    ap.add_argument("--start", type=seconds, help="when the run starts in the video (default: found by New Game)")
    ap.add_argument("--near", type=seconds, help="about when the run starts, if the video shows several (with --batch: the time in a link)")
    ap.add_argument("--end", type=seconds, help="when the run ends in the video")
    ap.add_argument("--crop", help="the game's picture as WIDTH:HEIGHT:X:Y, with its own black bars (default: found)")
    ap.add_argument("--fps", type=float, help="the video's frame rate, if it is not found right")
    ap.add_argument("--game-fps", type=float, help="the frame rate the game ran at (default: found, or 60)")
    ap.add_argument("--category", help="the category on the board, to check that a run has everything")
    ap.add_argument("--limit", type=float, default=2, help="the margin in seconds above which a person has to look (default 2)")
    ap.add_argument("--csv", help="write the loads here")
    ap.add_argument("--from-csv", help="don't look for loads, use this list (after correcting it by hand)")
    ap.add_argument("--report", help="write a page with pictures of every load here")
    ap.add_argument("--splits", help="compare with the loads the autosplitter removed, from a LiveSplit .lss")
    ap.add_argument("--batch", metavar="DIR", help="retime every run in the CSV and write the results here")
    ap.add_argument("--browser", help="with --batch, a browser to take the login for videos from, as in yt-dlp's --cookies-from-browser")
    ap.add_argument("--jobs", type=int, default=2, help="videos at once with --batch (default 2)")
    ap.add_argument("--keep", metavar="FILE", help="keep what the video decodes to here, or use what is there instead of the "
                    "video: a file, or with --batch a folder. About 150 MB per hour")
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
    if a.report and os.path.exists(a.video) and not (a.row and row[-1] == "good"):  # the pictures take a while
        write_report(a.report, a.video, crop, loads, summary)
    if a.row:
        print(json.dumps(row))


if __name__ == "__main__":
    main()
