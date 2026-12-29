"""Draws loads the way the game shows them and checks that they are found: python3 -m unittest discover tools/retime"""
import io
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

import retime
from retime import H, W

RNG = np.random.default_rng(1)
STARS = np.where(RNG.random((H, W)) < 0.01, 35, 22).astype(np.float32)
BLACK = np.full((H, W), 16, np.float32)


def scene():
    return RNG.integers(60, 200, (H // 8, W // 8)).repeat(8, 0).repeat(8, 1).astype(np.float32)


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

    def wipe(self, picture, back, speed, side, out=False, first=0.0):
        """first: how much of a wipe in the first frame shows, since the load counts as one long frame."""
        steps = np.arange(first, 1.04, speed / self.fps)
        self.frames += [wiped(picture, back, 1 - s if out else s, side) for s in steps]

    def loads(self):
        noisy = np.stack(self.frames) + RNG.normal(0, 1, (len(self.frames), H, W))
        noisy = np.clip(noisy, 0, 255).astype(np.uint8)
        return retime.Finder(*retime.reduce(noisy), retime.movement(noisy)[0], self.fps).loads()


class Loads(unittest.TestCase):
    def near(self, load, start, end, within=0.035):
        self.assertAlmostEqual(load.start, start, delta=within)
        self.assertAlmostEqual(load.end, end, delta=within)

    def test_rooms(self):
        """Going to a room of the same chapter cuts to the star field, one game frame into the load."""
        for fps in (60, 30):
            for side in "tblr":
                with self.subTest(fps=fps, side=side):
                    v = Video(fps)
                    v.play(scene(), 1)
                    start = v.now - 1 / 60
                    v.show(STARS, 0.5)
                    end = v.now
                    v.wipe(scene(), STARS, 1.0, side, first=0.083)
                    v.show(scene(), 1)
                    (load,) = v.loads()
                    self.near(load, start, end)
                    self.assertEqual((load.kind, load.notes), ("room", []))

    def test_waiting_door(self):
        v, before = Video(), scene()
        v.play(before, 1)
        v.show(v.frames[-1], 0.8)
        v.show(STARS, 0.5)
        v.wipe(scene(), STARS, 1.0, "t", first=0.083)
        v.show(scene(), 1)
        (load,) = v.loads()
        self.assertRegex(load.notes[0], r"stands still for 0\.\d+ s")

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
                v.wipe(after, BLACK, 2.0, "t", first=0.16)
                v.show(after, 1)
                (load,) = v.loads()
                self.near(load, start, end, 0.05)
                self.assertEqual((load.kind, load.notes), ("load", []))

    def test_crawl(self):
        """A crawl counts from when START works until its text has faded, and what loads around it doesn't."""
        v, before, after = Video(), scene(), scene()
        prompt, text = STARS.copy(), STARS * 0
        prompt[13:18, 68:92] = 200
        text[80:100, 40:120] = 150
        v.show(before, 1)
        v.wipe(before, STARS, 2.0, "l", out=True)
        v.show(STARS, 0.5)
        possible = v.now
        v.show(prompt, 0.4)
        v.show(np.maximum(prompt, text), 1)
        fade = v.now
        v.frames += [STARS + (np.maximum(STARS, text) - STARS) * max(0, 1 - 1.2 * k / 60) for k in range(60)]
        gone = v.now
        self.assertAlmostEqual(gone, fade + 1)
        v.show(STARS, 0.4)
        end = v.now
        v.wipe(after, STARS, 1.0, "b", first=0.083)
        v.show(after, 1)
        first, second = v.loads()
        self.assertEqual((first.kind, second.kind), ("before crawl", "after crawl"))
        self.near(first, possible - 0.5, possible, 0.05)
        self.near(second, gone, end, 0.05)

    def test_new_game(self):
        """New Game shows two icons between star fields; it is one load."""
        v, title, diner = Video(), scene(), scene()
        icons = BLACK.copy()
        icons[45:75, 60:100] = 120
        v.show(title, 1)
        v.wipe(title, BLACK, 2.0, "b", out=True)
        start = v.now
        v.show(BLACK, 0.3)
        v.frames += [BLACK + (icons - BLACK) * k / 20 for k in range(20)]
        v.show(icons, 0.5)
        v.frames += [icons + (BLACK - icons) * k / 20 for k in range(20)]
        v.show(BLACK, 0.2)
        end = v.now
        v.wipe(diner, BLACK, 2.0, "t", first=0.16)
        v.show(diner, 1)
        (load,) = v.loads()
        self.assertEqual(load.kind, "New Game")
        self.near(load, start, end, 0.05)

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
            moves = retime.movement(np.stack(v.frames).astype(np.uint8))[0]
            self.assertEqual(retime.Finder.guess_fps(moves, 60), game)
        self.assertEqual(retime.Finder.guess_fps(moves, 30), 60)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_picture_in_a_layout(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "layout.mkv")
            graph = "life=s=640x480:r=10:mold=10:ratio=0.5:seed=1,boxblur=8,trim=duration=30[g];color=gray:s=1280x720:r=10:d=30[b];[b][g]overlay=600:100"
            subprocess.run(["ffmpeg", "-v", "error", "-filter_complex", graph, "-c:v", "mjpeg", path], check=True)
            got = retime.find_picture(path, 1280, 720, 30)
            for found, real in zip(got, (600, 100, 640, 480)):
                self.assertAlmostEqual(found, real, delta=8)


class Lists(unittest.TestCase):
    def test_edited_csv(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "loads.csv"
            retime.write_csv(path, [retime.Load(1, 2), retime.Load(3, 4.5, "room", ["look"])])
            self.assertEqual([l.length for l in retime.read_csv(path)], [1, 1.5])
            text = path.read_text().replace("yes,1.000", "no,1.000").replace("4.500", "0:05")
            path.write_text(text)
            self.assertEqual([l.length for l in retime.read_csv(path)], [2])

    def test_only_inside_the_run(self):
        got = retime.within([retime.Load(0, 2), retime.Load(3, 4), retime.Load(9, 12)], 1, 10)
        self.assertEqual([l.length for l in got], [1, 1, 1])
        marked = [retime.Load(t, t + n, "room", ["look"]) for t, n in ((0, 0.5), (0.5, 0), (5, 0), (11, 1))]
        self.assertEqual(retime.within(marked, 1, 10), [marked[2]])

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
