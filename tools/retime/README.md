# Retiming old PC runs

`retime.py` finds the loads in a video of a LEGO Star Wars 1 PC run and adds up what the load remover in
[`lsw1.asl`](../../lsw1/lsw1.asl) would have taken off. It needs ffmpeg and Python with numpy.

```sh
python3 retime.py run.mp4 --rta 1:08:18 --csv loads.csv --report loads.html
```

`--rta` is the time on the board. The rest is found, and printed so that it can be checked:

- **The game's picture** in the video is the biggest area that keeps changing. `--crop` sets it by hand, with the
  game's own black bars.
- **The start** is the last New Game that leaves room for the run. Without a New Game, as in New Game+ or a level, give
  `--start`.
- **The game's frame rate** is seen in a 60 fps video. A 30 fps video can't show it, so 60 is taken. Give `--game-fps 30`
  if the runner's game ran at 30: it costs 17 ms a room.

For many runs, make a CSV with a `video` column and, where known, `rta`, `start`, `end`, `crop`, `game_fps` and
`splits`. This writes a list and a page for each, and `reports/summary.csv`:

```sh
python3 retime.py runs.csv --batch reports --jobs 2
```

Then go through `loads.html`, which shows the frames around every load, and correct `loads.csv`: put `no` in `use` to
leave a load out, change `start` and `end`, or add a line. `--from-csv loads.csv` in place of the search adds it up
again. **A person has to do this for every run.** A marked load always needs a look.

An hour takes 3 minutes at 720p60 and up to 8 at 1080p60, and 1 GB of memory. Give `--start` for a run in a long stream.

A find that is probably not a load has `no` in `use` and isn't counted.

## How it finds them

The picture stands still while the game loads, and every load ends with a wipe over it. The times come from comparing
videos with the game's memory, so that the result is what the autosplitter ([`addresses.md`](../../lsw1/addresses.md))
would have removed:

| Load | Starts | Ends |
| --- | --- | --- |
| Room | One game frame before the last change of the old picture | First frame of the wipe |
| Chapter | The old picture has wiped out | First frame of the wipe |
| Before a crawl | The menu before it is gone | "Press START" shows |
| After a crawl | 1 s after START was pressed, when the text has faded | First frame of the wipe |
| New Game | The menu has wiped out | First frame of the wipe |
| Diner | 0.12 s before its two icons | First frame of the wipe |
| Title | "A long time ago..." starts to fade | First frame of the wipe |
| Closed game | The window is gone, at most 10 s before the end | The first legal screen starts to fade in |

A wipe within a level also stands still, for two frames, but starts at the edge of the screen. After a load it is
already further. Where a level opens in black on black, the wipe's speed tells when it really began.

## Checked

- **Against the game's memory:** six recordings, in which the game was made to go to each level. Rooms are off by 2 ms
  on average, other loads by up to 0.03 s, and the title by up to 0.12 s. Small copies of four recordings are in
  [`recordings`](recordings), and the tests run on them.
- **On two real runs** of Any%, which have no memory to compare with. Both show all 17 crawls, and nearly the same rooms.
  Every doubtful find was looked at.

**Not checked yet:** a real run with Game Time, a slow PC, and Podrace. Don't retime for the leaderboard before new runs
with Game Time agree:

```sh
python3 retime.py new-run.mp4 --rta ... --splits new-run.lss
```

compares each split with what the autosplitter removed. The splits file already has this, so a runner needs to record
nothing extra.

## What it can't do

- **See when a closed game really closed.** The time is when its window went away. It is always marked: check it.
- **See loads of 0.05 s or less.** They look like a wipe within a level. A fast PC has about ten of them in Any%, so it may
  be missing up to 0.5 s.
- **See rooms that open in the dark** reliably. Such a load is missed, or marked if it looks much longer than usual.
- **See the game under an overlay.** Something that lights up during a load, like a stream alert or an input display, can hide
  it.
