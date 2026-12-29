"""Draws loads the way the game shows them and checks that they are found: python3 -m unittest discover tools/retime"""
import argparse
import contextlib
import csv
import io
import shutil
import subprocess
import tempfile
import unittest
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
        v, legal, text = Video(), words(20, 100, BLACK), words(40, 60, BLACK, 10)
        saved = STARS.copy()
        saved[21:26, 65:95] = saved[69:74, 65:95] = 170
        v.play(scene(), 1)
        v.show(saved, 1)
        closed = v.now + retime.CLOSING
        v.show(BLACK, 4)
        opened = v.now
        v.fade(BLACK, legal, 0.5)
        v.show(legal, 3.2)
        v.fade(legal, BLACK, 0.5)
        v.fade(BLACK, text, 0.5)
        v.show(text, 2)
        fades = v.now
        v.fade(text, BLACK, 0.9)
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
            a = argparse.Namespace(jobs=2, limit=2, browser=None)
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
        """By time without loads in each category, with whole seconds, and a mark where the margins overlap."""
        runs = [dict(run=n, runner=n.upper(), date="2020-01-01", category=c, rta=t, video="v")
                for n, c, t in (("a", "Any%", "3600"), ("b", "Any%", "3601.4"), ("c", "Any%", "3700"), ("d", "Any%", "3800"), ("e", "100%", "9000"))]
        results = [dict(run=n, rta="", loads=l, margin=m, count="150", crop="", verdict=v, **{"without loads": t})
                   for n, l, t, m, v in (("a", "30.00", "0:59:30.000", "0.8", "good"), ("b", "32.50", "0:59:28.900", "0.9", "good"),
                                         ("c", "20.00", "1:01:40.500", "0.6", "9 intro texts instead of 17"), ("d", "", "", "", "failed: gone"))]
        lines = sheet.sheet(runs, results)
        self.assertEqual([(l["category"], l["runner"], l.get("place"), l["was"]) for l in lines],
                         [("100%", "E", None, 1), ("Any%", "B", 1, 2), ("Any%", "A", 2, 1), ("Any%", "C", 3, 3), ("Any%", "D", None, 4)])
        self.assertEqual([l.get("rounded") for l in lines], [None, "0:59:29", "0:59:30", "1:01:41", None])
        self.assertEqual([l.get("order", "") for l in lines], ["", "", sheet.CLOSE, "", ""])
        self.assertEqual([l["verdict"] for l in lines], ["not retimed", "good", "good", "9 intro texts instead of 17", "failed: gone"])
        self.assertEqual(lines[1]["board time"], "1:00:01")
        self.assertEqual(lines[1]["run"], "https://www.speedrun.com/lsw/runs/b")
