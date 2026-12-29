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

An hour of 720p60 takes about 2.5 minutes and 1 GB of memory on a fast PC. A 360p copy gives nearly the same
result.

## How it finds them

The rules come from the game's code and memory ([`addresses.md`](../../lsw1/addresses.md)), so that the result is the
same as the autosplitter's:

| Load | Starts | Ends |
| --- | --- | --- |
| Room of the same chapter | One game frame before the cut to the star field | First frame with any of the new picture |
| Any other level | The old picture has wiped out | First frame with any of the new picture |
| Before a crawl | The old picture has wiped out | "Press START" shows |
| After a crawl | The crawl's text has faded, 0.16 s after the last of it is seen | First frame with any of the new picture |
| New Game | The menu has wiped out | First frame of the Diner; the two icons are part of the load |

The game doesn't draw while it loads, so the star field stands still and any change ends the load.

## Checked against the game

Six recordings, of the Japanese PC version (one at 30 fps, three at 60) and patch 2 in English (two at 60), with the
loads read from the game's memory at the same time. The game was made to go to each level, not played:

- Each recording has 9 to 29 loads that can be compared. Their total was within 0.05 s of the game's.
- The length of a load is off by 5 ms or less on average, and by 41 ms at worst. The worst are New Game and the loads
  around crawls.
- Copies of three of them at 30 fps, 360p and 350 kbit/s were within 0.13 s, with the same average and 46 ms at worst.
- If an average of 5 ms held for a run with 150 loads, that would be 0.75 s, so only real runs can show whether whole
  runs are close enough. The settings were adjusted to these recordings, so real runs may do worse.

**Not checked yet:** a real run, a slow PC, Podrace, and videos from YouTube or Twitch
themselves. Don't retime for the leaderboard before new runs with Game Time agree:

```sh
python3 retime.py new-run.mp4 --rta ... --splits new-run.lss
```

compares each split with what the autosplitter removed. The splits file already has this, so a runner needs to record
nothing extra.

## What it can't do

- **Restarting the game.** The autosplitter removes up to 10 s of a closed game. Add that by hand.
- **Doors that wait** for a load freeze the picture, which is part of the load. It is only marked, because a character
  that stands still looks the same: set `start` to when the picture froze.
- **Rooms that open in the dark** hide the end of the load. It is marked if it looks much longer than usual.
- **Loads of 0.05 s,** when a fast PC restarts a room, are often missed.
