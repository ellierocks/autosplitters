# Retiming old PC runs

`retime.py` finds the loads in a video of a LEGO Star Wars 1 PC run and adds up what the load remover in
[`lsw1.asl`](../../lsw1/lsw1.asl) would have taken off. It needs ffmpeg and Python with numpy.

```sh
python3 retime.py run.mp4 --crop 960:720:160:0 --start 0:12.4 --end 1:08:31.2 --rta 1:08:18 \
    --csv loads.csv --report loads.html
```

- `--crop` is the game's picture in the video, with its own black bars but without the layout around it. If something
  covers part of the game, crop to the part it doesn't cover as long as that is most of the picture.
- `--start` and `--end` are when the timer starts and ends. A load counts only inside them.
- `--game-fps` is for a game that ran at 30. Each room takes one frame of the game before the screen goes blank, so
  getting this wrong costs 17 ms a room.

Then go through `loads.html`, which shows the frames around every load, and correct `loads.csv`: put `no` in `use` to
leave a load out, change `start` and `end`, or add a line. `--from-csv loads.csv` in place of the search adds it up
again. **A person has to do this for every run.** A marked load always needs a look.

An hour of 720p60 takes about 2.5 minutes and 1 GB of memory on a fast PC.

## How it finds them

The rules come from the game's code and memory ([`addresses.md`](../../lsw1/addresses.md)), so that the result is the
same as the autosplitter's:

| Load | Starts | Ends |
| --- | --- | --- |
| Room of the same chapter | One game frame before the cut to the star field | First frame with any of the new picture |
| Any other level | The old picture has wiped out | First frame with any of the new picture |
| Before a crawl | The old picture has wiped out | "Press START" shows |
| After a crawl | The crawl's text has faded, 1 s after START | First frame with any of the new picture |
| New Game | The menu has wiped out | First frame of the Diner; the two icons are part of the load |

The game doesn't draw while it loads, so the star field stands still and any change ends the load.

## Checked against the game

Four recordings of the Japanese PC version (three at 60 fps, one at 30), with the loads read from the game's memory at
the same time. The game was made to go to each level, not played:

- Each recording has 13 to 29 loads that can be compared. Its total was within 0.1 s of the game's, at 60 fps, at
  30 fps and re-encoded as small as 360p at 350 kbit/s.
- The length of a load is off by 4 ms or less on average, and by 51 ms at worst. The worst are New Game and the loads
  after crawls.
- If the average of 4 ms at 30 fps held for a run with 150 loads, that would be 0.6 s, so only real runs can show
  whether whole runs are close enough.
- One of the four was recorded after the constants were set. Its 16 normal room loads were all within 2 ms, but it
  showed two mistakes, in a crawl and a dark room. The crawl was fixed and the room can't be seen, so it is marked. That
  means no recording is untouched any more.

**Not checked yet:** a real run, a slow PC, patch 2, Podrace, English text, and videos from YouTube or Twitch
themselves. Don't retime for the leaderboard before new runs with Game Time agree:

```sh
python3 retime.py new-run.mp4 --crop ... --start ... --end ... --splits new-run.lss
```

compares each split with what the autosplitter removed. The splits file already has this, so a runner needs to record
nothing extra.

## What it can't do

- **Restarting the game.** The autosplitter removes up to 10 s of a closed game. Add that by hand.
- **Doors that wait** for a load freeze the picture, which is part of the load. It is only marked, because a character
  that stands still looks the same: set `start` to when the picture froze.
- **Rooms that open in the dark** hide the end of the load. It is marked if it looks much longer than usual.
- **Loads of 0.05 s,** when a fast PC restarts a room, are often missed.
