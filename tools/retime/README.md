# Retiming old PC runs

`retime.py` finds the loads in a video of a LEGO Star Wars 1 PC run and adds up what the load remover in
[`lsw1.asl`](../../lsw1/lsw1.asl) would have taken off. It needs ffmpeg and Python with numpy.

```sh
python3 retime.py run.mp4 --rta 1:08:18 --csv loads.csv --report loads.html
```

It prints the time without loads, how far off that may be, and a verdict: `Good`, or what a person should look at.
`--rta` is the time on the board. The rest is found:

- **The game's picture** in the video is the biggest area that keeps changing. `--crop` sets it by hand, with the
  game's own black bars.
- **The start** is the last New Game that leaves room for the run. Without a New Game, every start that fits is
  tried and what that changes goes into the margin. `--start` sets it.
- **The game's frame rate** is seen in a 60 fps video. A 30 fps video can't show it, so 60 is taken. Give
  `--game-fps 30` if the runner's game ran at 30: it costs 17 ms a room.

An hour takes about 3 minutes at 720p60 and 1 GB of memory.

## Many runs

```sh
python3 board.py runs.csv                         # every full-game PC run on speedrun.com
python3 retime.py runs.csv --batch results --jobs 3
python3 sheet.py runs.csv results/summary.csv loadless.csv   # a spreadsheet for the board
```

`board.py --category Any%` takes one category. A run with several videos or none is left out and listed.

Each video is downloaded without sound (with uv or yt-dlp), retimed and deleted again, and the next ones download
meanwhile. `--jobs` is how many are decoded at once, which is nearly all of the work. `results/summary.csv`
has a line per run. A run to look at also gets a page with pictures of every load. Start the same command again to go on
after a stop or to retry failures. YouTube may want a login: `--browser firefox` takes it from a browser, as in yt-dlp's
`--cookies-from-browser`.

`sheet.py` puts each result next to its run, by time without loads. It adds the time in whole seconds, the nearest, and
marks a run whose margin reaches that of one above it, as the video can't tell which of the two was faster.

The CSV can also be written by hand. It needs a `video` column with files or links, and takes `run` (a name), `rta`,
`category`, `start`, `end`, `crop`, `game_fps` and `splits`.

**Good** means that the margin is at most 2 s (`--limit`), and that an Any% run shows its 17 intro texts and about as
many loads as the others. For the rest, open the page, correct the run's list (`no` in `use` leaves a load out, and
lines can be changed or added) and add it up again:

```sh
python3 retime.py run.mp4 --rta 1:08:18 --from-csv results/run.csv
```

## How it finds them

The picture stands still while the game loads, and every load ends with a wipe over it. The times come from comparing
videos with the game's memory, so that the result is what the autosplitter ([`addresses.md`](../../lsw1/addresses.md))
would have removed:

| Load | Starts | Ends |
| --- | --- | --- |
| Room | One game frame before the last change of the old picture | First frame of the wipe |
| Chapter | The old picture has wiped out | First frame of the wipe |
| Before a crawl | The status screen asks for the next chapter | "Press START" shows |
| After a crawl | 1 s after START was pressed, when the text has faded | First frame of the wipe |
| New Game | The menu has wiped out | First frame of the wipe |
| Diner | 0.12 s before its two icons | First frame of the wipe |
| Title | "A long time ago..." starts to fade | First frame of the wipe |
| Closed game | The window is gone, at most 10 s before the end | The first legal screen starts to fade in |

A wipe within a level also stands still, for two frames, but starts at the edge of the screen. After a load it is
already further. Where a level opens in black on black, the wipe's speed tells when it really began.

The status screen between two chapters waits before it asks for the next one: 0.1 s after the menu to save is closed,
or 4.2 s after its icons have faded if the game saves by itself, which it does once a slot was picked. That is a fixed
time on every PC, so neither the autosplitter nor this tool takes it for a load, though the screen looks just like one.

Some things can't be seen, so they are estimated and widen the margin:

- **A very fast load** looks like a wipe within a level. Half of the longest load that it could be is counted (`short`).
  A 30 fps video shows less of it, so there it counts what such wipes took on average in 60 fps videos of the same
  runs: 24 ms if it starts at the edge of the screen, as most do within a level, and 43 ms if not.
- **An intro text that wasn't found**, because the level opens on the same stars or an alert covers it, counts as much
  as the others in the run (`not seen`).
- **A closed game** counts from 0.4 s after its window went, which is about when the game itself is gone. That is
  seen when the game was closed right after saving, or when the recording goes black after the game's last wipe. A
  recording that shows the desktop instead is for a person to look at, unless nothing moved for the 10 s that count
  at most.

Finds that are probably not loads are listed, but not counted.

## Checked

- **Against the game's memory:** recordings in which the game was made to go to each level and through status screens,
  with and without autosave. Rooms are off by 2 ms on average, other loads by up to 0.05 s, and the title by up to
  0.12 s. Small copies of six recordings are in [`recordings`](recordings), and the tests run on them.
- **60 against 30 fps:** six real runs, measured again as 30 fps videos, came out within 0.7 s of the originals, some
  higher and some lower.
- **29 real runs** from 2014 to 2026, from 22 minutes to two hours: 27 were Good, with a margin of 0.6 to 1.8 s
  (half of them under 1 s). The other two showed mistakes that are fixed since, and are Good now. One more video was
  gone.
- **The 48 Any% personal bests** of December 2026, in one batch: 39 were Good, and a video was gone. Four of the others
  had closed the game in a room and one played in a wide window, which is all seen now, except for one that showed the
  desktop. Three show too few intro texts, under a chat box or in recordings from 2015, and stay for a person.
- **Smaller videos:** 360p instead of 720p changed one of two runs by 0.7 s, so 720p it stays.
- **Not checked:** a run on a runner's PC with the autosplitter's own Game Time next to it. This compares one, split by
  split:

```sh
python3 retime.py new-run.mp4 --rta 58:12 --splits new-run.lss
```

## What it can't do

- **See the game under an overlay.** A stream alert or an input display can hide a load. Things that are always there,
  like a timer or a frame counter, are ignored.
- **See rooms that open in the dark** reliably. The number of loads shows it when many are missing.
- **Tell what a still picture means** when the game hangs. It counts as a load if a new room follows.
