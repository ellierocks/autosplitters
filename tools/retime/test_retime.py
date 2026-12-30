"""Draws loads the way the game shows them and checks that they are found: python3 -m unittest discover tools/retime"""
import argparse
import contextlib
import csv
import io
import shutil
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

import retime
import sheet
from retime import H, W

RNG = np.random.default_rng(1)
STARS = np.where(RNG.random((H, W)) < 0.01, 35, 22).astype(np.float32)
BLACK = np.full((H, W), 16, np.float32)


def scene():
    return RNG.integers(60, 200, (H // 8, W // 8)).repeat(8, 0).repeat(8, 1).astype(np.float32)


def words(top, bottom, back=STARS, left=40):
    """A few lines of text."""
    picture = back.copy()
    picture[top:bottom:4, left:-left] = 170
    return picture


def wiped(picture, back, shown, side):
    """The picture wiped in from a side over back, as far as shown (0 to 1, plus a soft edge)."""
    line = (np.arange(H)[:, None] + 0.5) / H if side in "tb" else (np.arange(W)[None] + 0.5) / W
    line = 1 - line if side in "br" else line
    return back + np.clip((shown - line) / 0.08 + 0.5, 0, 1) * (picture - back)


class Video:
    def __init__(self, fps=60):
        self.fps, self.frames = fps, []

    @property
    def now(self):
        return len(self.frames) / self.fps

    def show(self, picture, time):
        self.frames += [picture] * round(time * self.fps)

    def play(self, picture, time):
        """A picture something moves in."""
        for k in range(round(time * self.fps)):
            frame = picture.copy()
            frame[60:90, 20 + k % 100 : 40 + k % 100] = 250
            self.frames.append(frame)

    def fade(self, picture, other, time):
        steps = round(time * self.fps)
        self.frames += [picture + (other - picture) * (k + 1) / steps for k in range(steps)]

    def wipe(self, picture, back, speed, side="t", out=False, first=0.0):
        """first: how much of the wipe the first frame shows. A load counts as one long frame, so it isn't 0 then."""
        steps = np.arange(first, 1.04, speed / self.fps)
        self.frames += [wiped(picture, back, 1 - s if out else s, side) for s in steps]

    def room(self, new, still, side="t", first=0.04):
        """The next picture wipes in over the last one, which stands still and a little blurred by then."""
        old = (self.frames[-1] + np.roll(self.frames[-1], 1, 1)) / 2
        self.show(old, still)
        end = self.now
        self.wipe(new, old, 1.0, side, first=first)
        self.play(new, 1)
        return end

    def loads(self):
        noisy = np.stack(self.frames) + RNG.normal(0, 0.25, (len(self.frames), H, W))
        noisy = np.clip(noisy + 0.5, 0, 255).astype(np.uint8)
        return retime.Finder(*retime.reduce(noisy), retime.movement(noisy), self.fps).loads()


class Loads(unittest.TestCase):
    def near(self, load, kind, start, end, within=0.035):
        self.assertEqual((load.kind, load.notes, load.use), (kind, [], True))
        self.assertAlmostEqual(load.start, start, delta=within)
        self.assertAlmostEqual(load.end, end, delta=within)

    def test_rooms(self):
        for fps in (60, 30):
            for side in "tblr":
                with self.subTest(fps=fps, side=side):
                    v = Video(fps)
                    v.play(scene(), 1)
                    start = v.now - 1 / 60
                    end = v.room(scene(), 0.1, side)
                    (load,) = v.loads()
                    self.near(load, "room", start, end, 0.02)

    def test_frame_counter(self):
        """A number in a corner that changes now and then, also while a load stands still, is not the game moving."""
        v = Video()
        v.show(STARS, 17)
        v.wipe(scene(), STARS, 2.0, first=0.16)
        v.play(scene(), 1)
        start, stands = v.now - 1 / 60, len(v.frames)
        end = v.room(scene(), 0.1)
        for k in range(len(v.frames)):
            v.frames[k] = v.frames[k].copy()
            v.frames[k][8:14, 148:156] = 230 if (k - stands + 1) // 4 % 2 else 120  # it changes as the picture stands
        load = v.loads()[-1]
        self.near(load, "room", start, end, 0.02)

    def test_star_field(self):
        v = Video()
        v.play(scene(), 1)
        start = v.now - 1 / 60
        v.show(STARS, 0.5)
        end = v.now
        v.wipe(scene(), STARS, 1.0, first=0.04)
        (load,) = v.loads()
        self.near(load, "room", start, end, 0.02)

    def test_wipe_within_a_level(self):
        """It only waits for two frames and starts at the edge, as nothing has to load."""
        v = Video()
        v.play(scene(), 1)
        v.room(scene(), 0.05, first=0)
        self.assertEqual(v.loads(), [])

    def test_very_short(self):
        """It could be a load on a fast PC or none, so half of it counts."""
        v = Video()
        v.play(scene(), 1)
        v.room(scene(), 0.034, first=0)
        (load,) = v.loads()
        self.assertEqual((load.kind, round(load.length, 3)), ("short", 0.025))

    def test_very_short_at_30_fps(self):
        """One still frame says less there. A wipe that starts at the edge is more likely one within a level."""
        for first, length in ((0.015, 0.024), (0.06, 0.043)):
            with self.subTest(first=first):
                v = Video(30)
                v.play(scene(), 1)
                v.room(scene(), 0.034, first=first)
                (load,) = v.loads()
                self.assertEqual((load.kind, round(load.length, 3)), ("short", length))

    def test_running_timer(self):
        """A timer over the game changes in every frame, which must not hide that the game stands still."""
        v = Video()
        v.play(scene(), 2)
        end = v.room(scene(), 0.1)
        for k, frame in enumerate(v.frames):
            v.frames[k] = frame.copy()
            v.frames[k][1:7, 18:22] = 250 if k % 2 else 10
        (load,) = v.loads()
        self.near(load, "room", end - 0.1 - 1 / 60, end, 0.02)

    def test_ship_flies_in(self):
        """Something that comes into a still picture is no load."""
        v, before = Video(), scene()
        v.play(scene(), 1)
        after = np.hstack([scene()[:, :64], before[:, 64:]])
        v.show(before, 0.3)
        v.wipe(after, before, 1.0, "l", first=0.04)
        v.show(after, 1)
        self.assertFalse(any(l.use for l in v.loads()))

    def test_chapters(self):
        """Leaving a chapter wipes the picture out first, which counts as play."""
        for side in "tblr":
            with self.subTest(side=side):
                v, before, after = Video(), scene(), scene()
                v.show(before, 1)
                v.wipe(before, BLACK, 2.0, side, out=True)
                start = v.now
                v.show(BLACK, 1)
                end = v.now
                v.wipe(after, BLACK, 2.0, first=0.16)
                v.show(after, 1)
                (load,) = v.loads()
                self.near(load, "chapter", start, end, 0.05)

    def test_level_left_for_the_diner(self):
        """Without a status screen it goes black as a room comes in, and the Diner only loads once that is over."""
        for side in "lt":
            with self.subTest(side=side):
                v, after = Video(), scene()
                v.play(scene(), 1)
                frozen = v.now - 1 / 60
                old = v.frames[-1]
                v.show(old, 0.1)
                wipes = v.now
                v.wipe(BLACK, old, 1.0, side, first=0.04)
                start = v.now
                v.show(BLACK, 0.75)
                end = v.now
                v.wipe(after, BLACK, 2.0, first=0.16)
                v.play(after, 1)
                room, diner = v.loads()
                self.near(room, "room", frozen, wipes, 0.02)
                self.near(diner, "chapter", start, end, 0.07)

    def test_crawl(self):
        """A crawl counts from when START works until its text has faded, and what loads around it doesn't."""
        v, after = Video(), scene()
        prompt = STARS.copy()
        prompt[13:18, 68:92] = 200
        text = np.maximum(prompt, words(80, 100))
        v.show(words(30, 90), 1)
        start = v.now - 1 / 60
        v.show(STARS, 0.5)
        possible = v.now
        v.show(prompt, 0.4)
        v.show(text, 1)
        v.fade(words(80, 100), STARS, 0.84)
        gone = v.now + 0.16
        v.show(STARS, 0.56)
        end = v.now
        v.wipe(after, STARS, 1.0, "b", first=0.04)
        v.show(after, 1)
        first, second = v.loads()
        self.near(first, "before crawl", start, possible)
        self.near(second, "after crawl", gone, end)

    def test_chat_box(self):
        """Words over the game that stay for a while and then change hide nothing."""
        v, prompt, times, parts = Video(), STARS.copy(), [], [0]
        prompt[13:18, 68:92] = 200
        for _ in range(2):
            v.play(scene(), 1)
            v.show(words(30, 90), 1)
            start = v.now - 1 / 60
            v.show(STARS, 0.5)
            possible = v.now
            v.show(prompt, 0.4)
            v.show(np.maximum(prompt, words(80, 100)), 1)
            v.fade(words(80, 100), STARS, 0.84)
            gone = v.now + 0.16
            v.show(STARS, 0.56)
            times.append((start, possible, gone, v.now))
            v.wipe(scene(), STARS, 1.0, "b", first=0.04)
            v.play(scene(), 1)
            parts.append(len(v.frames))
        for (a, b), (top, left) in zip(zip(parts, parts[1:]), ((96, 24), (86, 30))):
            for k in range(a, b):
                v.frames[k] = v.frames[k].copy()
                v.frames[k][top : top + 14 : 3, left : left + 30] = 210
        loads = v.loads()
        self.assertEqual(len(loads), 4)
        for (start, possible, gone, end), first, second in zip(times, loads[::2], loads[1::2]):
            self.near(first, "before crawl", start, possible)
            self.near(second, "after crawl", gone, end)

    def test_chat_line_comes(self):
        """One more line that comes while the screen is blank does not make that a room's still picture."""
        v, prompt = Video(), STARS.copy()
        prompt[13:18, 68:92] = 200
        v.play(scene(), 1)
        v.show(words(30, 90), 1)
        start = v.now - 1 / 60
        v.show(STARS, 0.5)
        possible = v.now
        v.show(prompt, 0.4)
        v.show(np.maximum(prompt, words(80, 100)), 1)
        v.fade(words(80, 100), STARS, 0.84)
        gone = v.now + 0.16
        v.show(STARS, 0.56)
        end, came = v.now, len(v.frames) - 15
        v.wipe(scene(), STARS, 1.0, "b", first=0.04)
        v.play(scene(), 1)
        for k in range(came, len(v.frames)):
            v.frames[k] = v.frames[k].copy()
            v.frames[k][96:110:3, 24:54] = 210
        loads = v.loads()
        self.assertEqual(len(loads), 2)
        self.near(loads[0], "before crawl", start, possible)
        self.near(loads[1], "after crawl", gone, end)

    def test_long_load_after_a_crawl(self):
        """It is only in doubt if START was not seen to go away when the text began to fade."""
        for shown in (True, False):
            with self.subTest(shown=shown):
                v, prompt = Video(), STARS.copy()
                prompt[13:18, 68:92] = 200
                v.show(words(30, 90), 1)
                v.show(STARS, 0.5)
                v.show(np.maximum(prompt, words(80, 100)) if shown else words(80, 100), 1)
                v.fade(words(80, 100), STARS, 0.84)
                v.show(STARS, 1.66)
                v.wipe(scene(), STARS, 1.0, "b", first=0.04)
                v.show(scene(), 1)
                load = v.loads()[-1]
                self.assertEqual((load.kind, round(load.length, 1)), ("after crawl", 1.5))
                self.assertEqual(load.notes, [] if shown else [retime.UNSEEN])

    def test_crawl_after_a_menu(self):
        """What a menu shows where START comes later must not count, and the text may come a little before START."""
        v, after = Video(), scene()
        menu = words(50, 70)
        menu[11:19, [10, -10]] = menu[13:18, 68:92] = 200
        prompt = STARS.copy()
        prompt[13:18, 68:92] = 200
        v.show(menu, 0.6)
        v.show(words(30, 90), 1.5)
        start = v.now + 0.125  # it asks for the next chapter a little later
        v.show(STARS, 2)
        v.show(words(100, 110), 0.2)
        possible = v.now
        v.show(np.maximum(prompt, words(80, 100)), 0.5)
        v.fade(words(80, 100), STARS, 0.84)
        gone = v.now + 0.16
        v.show(STARS, 0.56)
        end = v.now
        v.wipe(after, STARS, 1.0, "b", first=0.04)
        v.show(after, 1)
        first, second = v.loads()
        self.near(first, "before crawl", start, possible)
        self.near(second, "after crawl", gone, end)

    def test_autosave(self):
        """The status screen saves for 4.2 s once its icons have faded, which is as long on every PC and so no load."""
        for fps in (60, 30):
            for text in (True, False):  # an episode's ending has none
                with self.subTest(fps=fps, text=text):
                    v, after, menu, prompt = Video(fps), scene(), STARS.copy(), STARS.copy()
                    menu[10:21, 12:26] = menu[10:21, -26:-12] = 150
                    prompt[13:18, 68:92] = 200
                    v.show(menu, 2)
                    v.fade(menu, STARS, 1)
                    start = v.now + 4.22
                    v.show(STARS, 4.52)
                    end = v.now
                    if text:
                        v.show(np.maximum(prompt, words(80, 100)), 1)
                        v.fade(words(80, 100), STARS, 0.84)
                        v.show(STARS, 0.56)
                    v.wipe(after, STARS, 1.0, "b", first=0.04)
                    v.show(after, 1)
                    self.near(v.loads()[0], "before crawl" if text else "room", start, end, 0.05)

    def test_crawl_without_text(self):
        """START was pressed before there was any text. The crawl still fades for a second."""
        v, after = Video(), scene()
        v.show(words(30, 90), 1)
        start = v.now - 1 / 60
        v.show(STARS, 1.6)
        end = v.now
        v.wipe(after, STARS, 1.0, "b", first=0.04)
        v.show(after, 1)
        first, second = v.loads()
        self.assertEqual((first.kind, second.kind), ("before crawl", "after crawl"))
        self.assertAlmostEqual(first.length + second.length, end - start - 1, delta=0.035)

    def diner(self, v, dark):
        """The Diner loads behind a black screen that shows two icons."""
        icons = BLACK.copy()
        icons[45:75, 60:100] = 120
        v.show(BLACK, dark)
        shown = v.now
        v.fade(BLACK, icons, 0.3)
        v.show(icons, 0.5)
        v.fade(icons, BLACK, 0.3)
        v.show(BLACK, 0.2)
        end = v.now
        v.wipe(scene(), BLACK, 2.0, first=0.16)
        return shown, end

    def test_new_game(self):
        v, title = Video(), scene()
        v.show(title, 1)
        v.wipe(title, BLACK, 2.0, "b", out=True)
        start = v.now
        _, end = self.diner(v, 0.1)
        (load,) = v.loads()
        self.near(load, "New Game", start, end, 0.05)

    def test_diner_after_the_credits(self):
        """The wipe that starts it can't be seen, black on black, but the icons always come as late in the load."""
        v, credits = Video(), words(30, 90, BLACK)
        v.show(credits, 1)
        v.fade(credits, BLACK, 0.5)
        shown, end = self.diner(v, 0.7)
        (load,) = v.loads()
        self.near(load, "Diner", shown - 0.12, end, 0.05)

    def test_closed_game(self):
        """The game is gone until its first legal screen, and loads the title while its last text fades."""
        legal, text, saved = words(20, 100, BLACK), words(40, 60, BLACK, 10), STARS.copy()
        saved[21:26, 65:95] = saved[69:74, 65:95] = 170
        for desktop, notice in ((BLACK, False), (scene(), False), (BLACK, True)):  # what shows without the game
            with self.subTest(black=desktop is BLACK, notice=notice):
                noted = lambda picture: picture if not notice else np.where(corner, 150, picture).astype(np.float32)
                corner = np.zeros((H, W), bool)
                corner[98:114, 120:156] = True  # where a launcher says it is there, soon after the game starts
                v = Video()
                v.play(scene(), 1)
                v.show(STARS, 0.5)
                v.show(saved, 2)
                closed = v.now + retime.CLOSING
                v.show(desktop, 3.5)
                v.show(BLACK, 0.5)
                opened = v.now
                v.fade(BLACK, legal, 0.5)
                v.show(legal, 1.5)
                v.show(noted(legal), 1.7)
                v.fade(noted(legal), noted(BLACK), 0.5)
                v.fade(noted(BLACK), noted(text), 0.5)
                v.show(noted(text), 2)
                fades = v.now
                v.fade(noted(text), BLACK, 0.9)
                v.show(BLACK, 0.2)
                end = v.now
                v.wipe(scene(), BLACK, 2.0, first=0.16)
                game, title = v.loads()
                self.assertEqual((game.kind, game.use, game.notes), ("closed game", True, []))
                self.assertAlmostEqual(game.start, closed, delta=0.05)
                self.assertAlmostEqual(game.end, opened, delta=0.07)
                self.near(title, "title", fades, end, 0.05)

    def test_game_closed_in_a_room(self):
        """A recording goes black when the game is gone, darker than the stars, whatever the desktop shows after that."""
        legal, text, gone = words(20, 100, BLACK), words(40, 60, BLACK, 10), np.zeros((H, W), np.float32)
        for black, notes in ((2, []), (0, ["it can't be seen when the game closed"])):
            with self.subTest(black=black):
                v, room = Video(), scene()
                v.show(STARS, 1.5)
                v.wipe(room, STARS, 2.0, first=0.16)
                v.play(room, 1)
                closed = v.now + retime.CLOSING
                v.show(gone, black)
                desktop = v.now + retime.CLOSING
                v.play(scene(), 2)
                v.show(gone, 1)
                opened = v.now
                v.fade(gone, legal, 0.5)
                v.show(legal, 3.2)
                v.fade(legal, BLACK, 0.5)
                v.fade(BLACK, text, 0.5)
                v.show(text, 2)
                v.fade(text, BLACK, 0.9)
                v.show(BLACK, 0.2)
                v.wipe(scene(), BLACK, 2.0, first=0.16)
                (game,) = [l for l in v.loads() if l.kind == "closed game"]
                self.assertEqual((game.use, game.notes), (True, notes))
                self.assertAlmostEqual(game.start, closed if black else desktop + 2, delta=0.05)
                self.assertAlmostEqual(game.end, opened, delta=0.07)

    def test_desktop_for_long(self):
        """Little moves on a desktop. After ten seconds of that it no longer matters when the game went, also if the
        game's new window stays black for a while: that black is not where the game closed."""
        legal, text = words(20, 100, BLACK), words(40, 60, BLACK, 10)
        for window in (0.5, 2.5):
            with self.subTest(window=window):
                v, room = Video(), scene()
                v.show(STARS, 1.5)
                v.wipe(room, STARS, 2.0, first=0.16)
                v.play(room, 1)
                desktop = scene()
                for k in range(12 * v.fps):
                    v.frames.append(desktop.copy())
                    v.frames[-1][50:54, 30 + k % 90 : 34 + k % 90] = 255  # a pointer
                if window > 1:
                    v.show(v.frames[-1], 1.5)  # the pointer rests, and moves once more as the window opens
                    v.play(desktop, 0.1)
                v.show(np.zeros((H, W), np.float32), window)  # the game's new window
                opened = v.now
                v.fade(BLACK, legal, 0.5)
                v.show(legal, 3.2)
                v.fade(legal, BLACK, 0.5)
                v.fade(BLACK, text, 0.5)
                v.show(text, 2)
                v.fade(text, BLACK, 0.9)
                v.show(BLACK, 0.2)
                v.wipe(scene(), BLACK, 2.0, first=0.16)
                (game,) = [l for l in v.loads() if l.kind == "closed game"]
                self.assertEqual((game.use, game.notes), (True, []))
                self.assertAlmostEqual(game.length, retime.LONGEST_RESTART, delta=0.01)
                self.assertAlmostEqual(game.end, opened, delta=0.07)

    def test_film_after_the_legal_screen(self):
        """NVIDIA's film goes black twice, as far apart as the legal screen stands, and the text follows it the same
        way. But the legal screen stood still in between, and the game was back from there."""
        v, legal, text = Video(), words(20, 100, BLACK), words(40, 60, BLACK, 10)
        v.play(scene(), 1)
        v.show(STARS, 0.5)
        v.show(BLACK, 4)
        opened = v.now
        v.fade(BLACK, legal, 0.5)
        v.show(legal, 3.2)
        v.fade(legal, BLACK, 0.5)
        v.play(scene(), 1)
        v.show(BLACK, 0.3)
        v.play(scene(), 1.85)
        v.show(BLACK, 1.3)
        v.fade(BLACK, text, 0.5)
        v.show(text, 2.3)
        v.fade(text, BLACK, 0.9)
        v.show(BLACK, 0.2)
        v.wipe(scene(), BLACK, 2.0, first=0.16)
        (game,) = [l for l in v.loads() if l.kind == "closed game"]
        self.assertAlmostEqual(game.end, opened, delta=0.07)

    def test_first_screens_not_recorded(self):
        """A recording may stay black until NVIDIA's film. A game that was gone for longer than counts is still known
        to be, but not one that was gone for less."""
        text, gone = words(40, 60, BLACK, 10), np.zeros((H, W), np.float32)
        for black in (14, 3):
            with self.subTest(black=black):
                v, room = Video(), scene()
                v.show(STARS, 1.5)
                v.wipe(room, STARS, 2.0, first=0.16)
                v.play(room, 1)
                v.show(gone, black + 4.2)  # and then its legal screens, which the recording misses
                v.play(scene(), 5)
                v.fade(BLACK, text, 0.5)
                v.show(text, 2)
                v.fade(text, BLACK, 0.9)
                v.show(BLACK, 0.2)
                v.wipe(scene(), BLACK, 2.0, first=0.16)
                *game, title = [l for l in v.loads() if l.kind in ("closed game", "title")]
                if black > 10:
                    self.assertEqual((game[0].use, game[0].notes, title.notes), (True, [], []))
                    self.assertAlmostEqual(game[0].length, retime.LONGEST_RESTART, delta=0.01)
                else:
                    self.assertEqual((game, title.notes), ([], [retime.RESTARTED]))

    def test_play_in_the_dark(self):
        """Out of bounds the picture can go dark and come back like the game's title does. But no game was closed
        before it and none is loaded after it."""
        v, room, text = Video(), scene(), words(40, 60, BLACK, 10)
        v.play(room, 1)
        v.show(BLACK, 8)
        v.fade(BLACK, text, 0.5)
        v.show(text, 2)
        v.fade(text, BLACK, 0.9)
        v.show(BLACK, 0.2)
        v.wipe(room, BLACK, 2.0, first=0.16)
        v.play(room, 1)
        start = v.now - 1 / 60
        end = v.room(scene(), 0.1)
        dark, load = v.loads()
        self.assertEqual((dark.kind, dark.use, dark.notes), ("title", False, [retime.NOT_TITLE]))
        self.near(load, "room", start, end, 0.02)

    def test_nothing_to_find(self):
        v = Video()
        v.show(scene(), 1)
        v.show(BLACK, 1)  # a cut to black in a cutscene ends without a wipe
        v.show(scene(), 1)
        self.assertEqual(v.loads(), [])


class Automatic(unittest.TestCase):
    def test_game_frame_rate(self):
        for game in (60, 30):
            v = Video()
            v.play(scene(), 2)
            if game == 30:
                v.frames[1::2] = v.frames[::2]
            moves = retime.movement(np.stack(v.frames).astype(np.uint8)).max((1, 2)) / 16
            self.assertEqual(retime.Finder.guess_fps(moves, 60), game)
        self.assertEqual(retime.Finder.guess_fps(moves, 30), 60)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_picture_in_a_layout(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "layout.mkv")
            game = "nullsrc=s=320x240:r=6:d=30,geq=lum='128+100*sin(X/20+T*3)*cos(Y/15+T*2)':cb=128:cr=128,scale=640:480[g]"
            graph = game + ";color=gray:s=1280x720:r=6:d=30[b];[b][g]overlay=600:100"
            subprocess.run(["ffmpeg", "-v", "error", "-filter_complex", graph, "-c:v", "mjpeg", path], check=True)
            got = retime.find_picture(path, 1280, 720, 0, 30)
            for found, real in zip(got, (600, 100, 640, 480)):
                self.assertAlmostEqual(found, real, delta=8)


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class Recordings(unittest.TestCase):
    """Small copies of recordings of the game, each with the loads its memory showed at the same time.

    A line is a start, an end and a level. "dark" is a room that opens in the dark, which hides where the load ends,
    and "short" a restart without a star field. Neither can be measured, but they must not spoil the loads around them."""

    def test_loads(self):
        recordings = sorted((Path(__file__).parent / "recordings").glob("*.mp4"))
        self.assertEqual(len(recordings), 6)
        for path in recordings:
            with self.subTest(path.stem):
                fps = retime.probe(str(path))[2]
                finder = retime.Finder(*retime.profiles(str(path), fps, None, 0, 0), fps)
                self.assertEqual(finder.game_fps, 30 if "30fps" in path.stem else 60)
                found, total = finder.loads(), 0.0
                lines = [line.split() for line in path.with_suffix(".txt").read_text().splitlines()]
                hidden = [(float(a), float(b)) for a, b, _, *note in lines if note]
                for a, b, level, *note in lines:
                    if note:
                        continue
                    a, b = float(a), float(b)
                    near = [l for l in found if abs(l.start - a) < 0.05 and abs(l.end - b) < 0.05]
                    self.assertEqual(len(near), 1, f"level {level} at {a}")
                    found.remove(near[0])
                    total += near[0].length - (b - a)
                self.assertLess(abs(total), 0.12)
                start = float(lines[0][0])  # New Game, where the run starts
                stray = [l for l in found if l.start > start and l.length > 0.04 and not any(l.start < b + 1.1 and l.end > a for a, b in hidden)]
                self.assertEqual(stray, [])


class Lists(unittest.TestCase):
    def test_missing_texts(self):
        """The first chapter after a menu has little left to load, the others as much as usual in this run."""
        Load, loads = retime.Load, []
        for t in (100, 200, 300):
            loads += [Load(t, t + 4, "before crawl"), Load(t + 6, t + 6.1, "after crawl")]
        loads = [Load(0, 2, "New Game"), *loads, Load(500, 502, "Diner"), Load(510, 510.2, "before crawl"), Load(900, 900.1, "room")]
        self.assertEqual(retime.unseen(loads, 4), [])
        first, second = sorted(retime.unseen(loads, 6), key=lambda l: l.start)
        self.assertEqual((first.kind, round(first.length, 3)), ("not seen", 0.2))
        self.assertEqual((second.kind, round(second.length, 3)), ("not seen", 4.1))
        self.assertTrue(510 < second.start < 900)
        self.assertEqual(retime.unseen(loads, 9), [])  # too many: this isn't the category

    def test_start(self):
        """A run starts with New Game, as its first level comes in, or after that level's intro."""
        Load = retime.Load
        level = lambda t: [Load(t, t + 0.3, "before crawl"), Load(t + 1.3, t + 1.4, "after crawl")]
        story = [Load(100, 102, "New Game"), *[l for t in range(300, 3700, 200) for l in level(t)]]
        again = [Load(4000, 4002, "New Game"), *level(4100)]  # the next attempt, which the video also leaves room for
        later = [replace(l, start=l.start + 5000, end=l.end + 5000) for l in story]
        at = lambda *a: retime.begins(*a)[0]
        self.assertAlmostEqual(at(story + again, "Any%", 3600, 9000), 100 - retime.BEFORE_NEW_GAME)
        self.assertAlmostEqual(at(again + later, "Any%", 3600, 9000), 5100 - retime.BEFORE_NEW_GAME)  # a reset comes first
        self.assertAlmostEqual(at(story + later, "Any%", 3600, 9000), 5100 - retime.BEFORE_NEW_GAME)
        self.assertAlmostEqual(at(story + later, "Any%", 3600, 9000, 70), 100 - retime.BEFORE_NEW_GAME)  # the link says which
        self.assertIsNone(at(story[1:], "Any%", 3600, 9000))
        free = [l for t in range(40, 1500, 100) for l in level(t)]  # 15 levels: one that was left again, then the run's 14
        self.assertAlmostEqual(at(free, "Free Play", 1400, 1600), 141.4)
        self.assertAlmostEqual(at(free[:-2], "Free Play", 1300, 2000), 41.4)
        rush = [*level(10), Load(20, 20.1, "room"), Load(30, 30.1, "room"), Load(80, 80.1, "room"), *level(200)]
        start, spread, _ = retime.begins(rush, "Minikit Rush", 3000, 3040)
        self.assertEqual((start, round(spread, 2)), (30.1, 0.05))

    def test_title_without_the_diner(self):
        Load = retime.Load
        title, diner, room = Load(10, 11, "title"), Load(20, 22, "Diner"), Load(30, 30.1, "room")
        self.assertEqual(retime.stranded([title, Load(15, 15.02, "short"), diner, room]), [])
        self.assertEqual(retime.stranded([room, title]), [])  # the video ends there
        self.assertEqual(retime.stranded([title, room, diner]), [title])
        self.assertEqual(retime.stranded([replace(title, use=False), room]), [])

    def test_link(self):
        for link, at in (("https://youtu.be/a?t=223", 223), ("https://www.youtube.com/watch?v=a&t=542s", 542), ("https://y.be/a?t=2m", 120),
                         ("https://www.twitch.tv/videos/1?t=1h2m3s", 3723), ("https://y.be/a?start=90&x=1", 90), ("https://youtu.be/a", None)):
            self.assertEqual(retime.linked(link), at)

    def test_margin(self):
        loads = [retime.Load(0, 1, "closed game"), retime.Load(2, 2.1, "room"), retime.Load(3, 9, "title", [], False)]
        self.assertAlmostEqual(retime.margin(loads, 60), 0.5, places=2)
        self.assertAlmostEqual(retime.margin([retime.Load(0, 1, "after crawl", [retime.UNSEEN])], 60), 0.5)
        rooms = [retime.Load(t, t + 0.1, "room") for t in range(100)]
        self.assertAlmostEqual(retime.margin(rooms, 60), 0.4)
        self.assertAlmostEqual(retime.margin(rooms, 60, 110), 1.08, places=2)  # ten were not found

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_batch(self):
        """Failures don't stop the others, and a second go only does what is left."""
        with tempfile.TemporaryDirectory() as d:
            folder = Path(__file__).parent / "recordings"
            good = sorted(folder.glob("*.mp4"))[0]
            jobs = Path(d) / "runs.csv"
            jobs.write_text(f"run,video,rta\na,{good},20\nb,{d}/none.mp4,20\n")
            a = argparse.Namespace(jobs=2, limit=2, browser=None, keep=f"{d}/kept")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(retime.batch(jobs, f"{d}/out", a))
            summary = Path(d) / "out/summary.csv"
            rows = {r["run"]: r for r in csv.DictReader(io.StringIO(summary.read_text()))}
            self.assertTrue(rows["b"]["verdict"].startswith("failed"))
            self.assertTrue(rows["a"]["without loads"] and rows["a"]["margin"])
            self.assertFalse(list((Path(d) / "out").glob(".video-*")))
            summary.write_text(summary.read_text().replace(rows["a"]["loads"], "123"))
            with contextlib.redirect_stdout(io.StringIO()):
                retime.batch(jobs, f"{d}/out", a)
            self.assertIn("a,0:00:20.000,123,", summary.read_text())
            jobs.write_text(f"run,video,rta\na,{d}/gone.mp4,20\n")  # what was kept of it is enough
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertFalse(retime.batch(jobs, f"{d}/again", a))
            again = next(csv.DictReader(io.StringIO((Path(d) / "again/summary.csv").read_text())))
            self.assertEqual(again["without loads"], rows["a"]["without loads"])

    def test_edited_csv(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "loads.csv"
            retime.write_csv(path, [retime.Load(1, 2), retime.Load(3, 4.5, "room", ["look"])])
            self.assertEqual(retime.total(retime.read_csv(path)), 2.5)
            text = path.read_text().replace("yes,1.000", "no,1.000").replace("4.500", "0:05")
            path.write_text(text)
            self.assertEqual(retime.total(retime.read_csv(path)), 2)

    def test_only_inside_the_run(self):
        got = retime.within([retime.Load(0, 2), retime.Load(3, 4), retime.Load(9, 12)], 1, 10)
        self.assertEqual([l.length for l in got], [1, 1, 1])

    def test_splits(self):
        time = lambda ident, real, game: f'<Time id="{ident}"><RealTime>{real}</RealTime><GameTime>{game}</GameTime></Time>'
        seg = lambda name, *t: f"<Segment><Name>{name}</Name><SegmentHistory>{''.join(t)}</SegmentHistory></Segment>"
        run = "<RealTime>00:02:00</RealTime><GameTime>00:01:50</GameTime>"
        lss = (f'<Run><AttemptHistory><Attempt id="1">{run}</Attempt><Attempt id="2">{run}</Attempt><Attempt id="3"/>'
               f"</AttemptHistory><Segments>{seg('A', time(1, '00:00:09', '00:00:09'), time(2, '00:01:00.5000000', '00:00:58'))}"
               f"{seg('B', time(2, '00:00:59.5', '00:00:52'))}</Segments></Run>")
        self.assertEqual(retime.split_loads(io.StringIO(lss)), [("A", 60.5, 2.5), ("B", 59.5, 7.5)])


if __name__ == "__main__":
    unittest.main()


class Sheets(unittest.TestCase):
    def test_sheet(self):
        """By time without loads in each category, with whole seconds, and a mark where the margins overlap.

        A run that didn't come out good has no place: it keeps its real time."""
        runs = [dict(run=n, runner=n.upper(), date="2020-01-01", category=c, rta=t, video="v")
                for n, c, t in (("a", "Any%", "3600"), ("b", "Any%", "3601.4"), ("c", "Any%", "3700"), ("d", "Any%", "3800"),
                                ("e", "100%", "9000"), ("f", "Any%", "3650"))]
        results = [dict(run=n, rta="", loads=l, margin=m, count="150", crop="", verdict=v, **{"without loads": t})
                   for n, l, t, m, v in (("a", "30.00", "0:59:30.000", "0.8", "good"), ("b", "32.50", "0:59:28.900", "0.9", "good"),
                                         ("c", "20.00", "1:01:40.500", "0.6", "9 intro texts instead of 17"), ("d", "", "", "", "failed: gone"),
                                         ("f", "20.00", "1:00:30.000", "0.9", "good after a look: the desktop shows"))]
        lines = sheet.sheet(runs, results)
        self.assertEqual([(l["category"], l["runner"], l.get("place"), l["was"]) for l in lines],
                         [("100%", "E", None, 1), ("Any%", "B", 1, 2), ("Any%", "A", 2, 1), ("Any%", "F", 3, 3), ("Any%", "C", None, 4),
                          ("Any%", "D", None, 5)])
        self.assertEqual([l.get("rounded") for l in lines], [None, "0:59:29", "0:59:30", "1:00:30", None, None])
        self.assertEqual([l.get("order", "") for l in lines], ["", "", sheet.CLOSE, "", "", ""])
        self.assertEqual([l["verdict"] for l in lines][3:], ["good after a look: the desktop shows", "9 intro texts instead of 17", "failed: gone"])
        self.assertEqual((lines[4]["without loads"], lines[5].get("without loads")), ("1:01:40.500", ""))
        self.assertEqual(lines[1]["board time"], "1:00:01")
        self.assertEqual(lines[1]["run"], "https://www.speedrun.com/lsw/runs/b")
