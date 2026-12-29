# LEGO Star Wars: The Video Game autosplitter

One autosplitter for every version runners use:

- the retail PC game (patch 2)
- the Japanese PC game (1.0), also in Podrace
- the GameCube game, in Dolphin and Podrace

It comes in two forms with the same settings and the same splits:

- `lsw1.asl` for desktop LiveSplit
- `lsw1_wasm.wasm` for LiveSplit One and its OBS plugin

It finds out by itself which version is running. There is nothing to choose.

## Install

Open the [releases page](https://github.com/ellierocks/autosplitters/releases), choose the newest `lsw1-v*`, and
download the file for your timer from **Assets**.

- **Desktop LiveSplit:** add a Scriptable Auto Splitter to the layout and choose `lsw1.asl`.
- **LiveSplit One and OBS:** load `lsw1_wasm.wasm` as a custom autosplitter. On Linux, OBS also needs
  [permission to read the game](#linux-let-obs-read-the-games-memory).

## Settings

The defaults are for Any%. This is what to change for the other categories on speedrun.com:

| Category | Change from the defaults |
| --- | --- |
| Any%, Glitchless, No OoB | nothing |
| All Minikits | untick **Darth Maul's outro**, tick **Darth Vader's outro** |
| All Levels, 100% NSR | untick **Darth Maul's outro**, tick **A New Hope's outro** |
| 100% with the shop | untick **Darth Maul's outro**, tick **The last purchase in the shop** |
| Free Play, full game | tick **When a level is entered from the Diner** |
| Minikit Rush and True Jedi Rush, full game | tick **When the podrace starts after its intro** and **Gunship Cavalry's outro** |
| Episode RTA | tick **When START is pressed on the intro text**, and the outro of the episode's last chapter: **Darth Maul**, **Count Dooku** or **Darth Vader** |
| Single levels | tick **When START is pressed on the intro text**, untick **Darth Maul's outro** |
| NoCut + NoShips | the same as for that category without it. If Dooku is last, tick **Count Dooku's outro** |
| NG+ | tick **Only when New Game is chosen**, and **On the Ruin wrong warps** if you use them |

If your run ends on another chapter, tick that one's outro instead. Split by hand when a run ends on something else:
Gonk%, Glass Tube% and Crash%. Start Gonk% by hand too.

| Setting | Default | What it does |
| --- | --- | --- |
| **Start the timer** | | |
| When New Game is chosen | on | Starts on the press. Loading a save doesn't start it |
| When START is pressed on the intro text | off | Starts on the press, or when the text runs out |
| When a level is entered from the Diner | off | Starts as the picture wipes to the level |
| When the podrace starts after its intro | off | In Replay Story, starts as the picture wipes from the intro to the track |
| **Split** | | Every chapter always splits, as its outro freezes and the picture starts to wipe to the status screen |
| On every room of the Any% route | off | Each room splits once per visit to its chapter. Other routes, or going back a room, can split at the wrong time. Laps 2 and 3 of the podrace count as rooms |
| On the Ruin wrong warps to the endings | off | The wrong warps from Ruin of the Jedi to the Episode I and II endings |
| **End the run on** | | For what your run ends on. An outro then splits as it starts, when you lose control, instead of when it ends |
| Darth Maul's outro | on | |
| Count Dooku's outro | off | |
| Darth Vader's outro | off | |
| A New Hope's outro | off | |
| Gunship Cavalry's outro | off | |
| The last purchase in the shop | off | Splits when every hint, character and extra that costs studs has been bought |
| **Reset the timer** | | |
| When returning to the title screen | on | |
| Only when New Game is chosen | off | For NG+, which goes through the title screen mid-run. New Game resets and starts the next run |

Desktop LiveSplit doesn't let a script reset a finished run, so reset by hand after a finished NG+ run there.

## How it splits

- **Chapters** split when the game asks for the chapter's status screen. That is when the outro has ended and frozen and
  the picture starts to wipe. Free Play has no outros, so there it is when you lose control. A chapter splits once per
  visit, so not again if its outro already split.
- **The outros under "End the run on"** split when the game starts that exact cutscene or, for Dooku, asks for the outro.
- **The shop** has 49 items that cost studs: 8 hints, 31 characters and 10 extras. The split comes when the last one is
  bought, whichever it is. The first five hints are free and don't count.
- **Nocuts Noships** needs no setting. It goes straight from a chapter to the next one, without the outro and the status
  screen, and the chapter splits as it does. The vehicle chapters it skips don't split, so leave them out of your
  splits. Older versions show the status screens and load the vehicle chapters for a moment, so a vehicle chapter
  that ends within 30 seconds never splits. Playing one takes minutes.
- **Podrace co-op** works. Its rollback replays the last few frames, so a value the game already had within the last
  second doesn't count as a change.

These rules come from the game's own code. [addresses.md](addresses.md) lists each address and why it is right.

## Load removal

Game Time stops while a PC game loads: patch 2, Japanese, and Japanese in Podrace. To use it, compare against Game Time.
Real Time isn't changed, and on GameCube both are the same.

The game tells when it loads: it either steps a level frame by frame, or it doesn't. Game Time runs when it does.

| | Game Time |
| --- | --- |
| Fade out of a level, and the wipe to the next one | runs |
| Between them, while the screen is black | stops |
| Picture frozen at a door, because the room behind it hasn't loaded yet | stops |
| Starting a room over | the same as going to another one |
| Intro text, until START can end it | stops |
| Intro text, from then until START is pressed or it runs out | runs |
| Intro text, after that until the level starts | stops |
| Closing the game and starting it again, until the first legal screen starts to fade in | stops, for 10 seconds at most |
| Legal screens and "A long time ago" | runs |
| Black screen between them and the title screen | stops |

So a slow computer or disk costs nothing, and waiting on the intro text or the legal screens still does.

LiveSplit One looks for new programs about once a second. After the game is started again, Game Time can go on up to
about a second late.

## What has been tested

Both forms pass the same [scenarios](scenarios.txt) on simulated memory of all three versions. On running games:

- **GameCube and Japanese PC in Podrace:** tested in game with LiveSplit One, and it works. The Rush start, the
  start on the intro text, chapters splitting after their outro, the shop and Nocuts Noships skipping the status
  screens are newer than that test.
- **PC patch 2:** the level and save slot addresses were checked in the running game. No full run yet.
- **Load removal:** `lsw1_wasm.wasm` stopped and went on where it should on the Japanese PC game: New Game, intro text, a
  room, a restarted room, a door that waits for a load, and closing the game. On patch 2 only the addresses were
  checked. No full run yet, and nothing in Podrace or desktop LiveSplit.
- **Desktop LiveSplit:** add a Scriptable Auto Splitter to the layout and choose `lsw1.asl`.
- **LiveSplit One and OBS:** load `lsw1_wasm.wasm` as a custom autosplitter. On Linux, OBS also needs
  [permission to read the game](#linux-let-obs-read-the-games-memory).

## Settings

The defaults are for Any%. This is what to change for the other categories on speedrun.com:

| Category | Change from the defaults |
| --- | --- |
| Any%, Glitchless, No OoB | nothing |
| All Minikits | untick **Darth Maul's outro**, tick **Darth Vader's outro** |
| All Levels, 100% NSR | untick **Darth Maul's outro**, tick **A New Hope's outro** |
| 100% with the shop | untick **Darth Maul's outro**, tick **The last purchase in the shop** |
| Free Play, full game | tick **When a level is entered from the Diner** |
| Minikit Rush and True Jedi Rush, full game | tick **When the podrace starts after its intro** and **Gunship Cavalry's outro** |
| Episode RTA | tick **When START is pressed on the intro text**, and the outro of the episode's last chapter: **Darth Maul**, **Count Dooku** or **Darth Vader** |
| Single levels | tick **When START is pressed on the intro text**, untick **Darth Maul's outro** |
| NoCut + NoShips | the same as for that category without it. If Dooku is last, tick **Count Dooku's outro** |
| NG+ | tick **Only when New Game is chosen**, and **On the Ruin wrong warps** if you use them |

If your run ends on another chapter, tick that one's outro instead. Split by hand when a run ends on something else:
Gonk%, Glass Tube% and Crash%. Start Gonk% by hand too.

| Setting | Default | What it does |
| --- | --- | --- |
| **Start the timer** | | |
| When New Game is chosen | on | Starts on the press. Loading a save doesn't start it |
| When START is pressed on the intro text | off | Starts on the press, or when the text runs out |
| When a level is entered from the Diner | off | Starts as the picture wipes to the level |
| When the podrace starts after its intro | off | In Replay Story, starts as the picture wipes from the intro to the track |
| **Split** | | Every chapter always splits, as its outro freezes and the picture starts to wipe to the status screen |
| On every room of the Any% route | off | Each room splits once per visit to its chapter. Other routes, or going back a room, can split at the wrong time. Laps 2 and 3 of the podrace count as rooms |
| On the Ruin wrong warps to the endings | off | The wrong warps from Ruin of the Jedi to the Episode I and II endings |
| **End the run on** | | For what your run ends on. An outro then splits as it starts, when you lose control, instead of when it ends |
| Darth Maul's outro | on | |
| Count Dooku's outro | off | |
| Darth Vader's outro | off | |
| A New Hope's outro | off | |
| Gunship Cavalry's outro | off | |
| The last purchase in the shop | off | Splits when every hint, character and extra that costs studs has been bought |
| **Reset the timer** | | |
| When returning to the title screen | on | |
| Only when New Game is chosen | off | For NG+, which goes through the title screen mid-run. New Game resets and starts the next run |

Desktop LiveSplit doesn't let a script reset a finished run, so reset by hand after a finished NG+ run there.

## How it splits

- **Chapters** split when the game asks for the chapter's status screen. That is when the outro has ended and frozen and
  the picture starts to wipe. Free Play has no outros, so there it is when you lose control. A chapter splits once per
  visit, so not again if its outro already split.
- **The outros under "End the run on"** split when the game starts that exact cutscene or, for Dooku, asks for the outro.
- **The shop** has 49 items that cost studs: 8 hints, 31 characters and 10 extras. The split comes when the last one is
  bought, whichever it is. The first five hints are free and don't count.
- **Nocuts Noships** needs no setting. It goes straight from a chapter to the next one, without the outro and the status
  screen, and the chapter splits as it does. The vehicle chapters it skips don't split, so leave them out of your
  splits. Older versions show the status screens and load the vehicle chapters for a moment, so a vehicle chapter
  that ends within 30 seconds never splits. Playing one takes minutes.
- **Podrace co-op** works. Its rollback replays the last few frames, so a value the game already had within the last
  second doesn't count as a change.

These rules come from the game's own code. [addresses.md](addresses.md) lists each address and why it is right.

## Load removal

Game Time stops while a PC game loads: patch 2, Japanese, and Japanese in Podrace. To use it, compare against Game Time.
Real Time isn't changed, and on GameCube both are the same.

The game tells when it loads: it either steps a level frame by frame, or it doesn't. Game Time runs when it does.

| | Game Time |
| --- | --- |
| Fade out of a level, and the wipe to the next one | runs |
| Between them, while the screen is black | stops |
| Picture frozen at a door, because the room behind it hasn't loaded yet | stops |
| Starting a room over | the same as going to another one |
| Intro text, until START can end it | stops |
| Intro text, from then until START is pressed or it runs out | runs |
| Intro text, after that until the level starts | stops |
| Closing the game and starting it again, until the first legal screen starts to fade in | stops, for 10 seconds at most |
| Legal screens and "A long time ago" | runs |
| Black screen between them and the title screen | stops |

So a slow computer or disk costs nothing, and waiting on the intro text or the legal screens still does.

LiveSplit One looks for new programs about once a second. After the game is started again, Game Time can go on up to
about a second late.

## What has been tested

Both forms pass the same [scenarios](scenarios.txt) on simulated memory of all three versions. On running games:

- **GameCube and Japanese PC in Podrace:** tested in game with LiveSplit One, and it works. The Rush start, the
  start on the intro text, chapters splitting after their outro, the shop and Nocuts Noships skipping the status
  screens are newer than that test.
- **PC patch 2:** the level and save slot addresses were checked in the running game. No full run yet.
- **Load removal:** `lsw1_wasm.wasm` stopped and went on where it should on the Japanese PC game: New Game, a room, a
  restarted room, and closing and starting the game. On patch 2 only the addresses were checked, for starting the game
  and New Game. No full run yet, and nothing in Podrace or desktop LiveSplit.
- **Desktop LiveSplit:** `lsw1.asl` compiles for it, but hasn't had a run yet.

## Build

```sh
rustup target add wasm32-unknown-unknown
cargo build --release -p lsw1_wasm
```

From the repo root, the output is `target/wasm32-unknown-unknown/release/lsw1_wasm.wasm`.

## Linux: let OBS read the game's memory

The splitter reads the memory of the game or emulator from another process. With the default `kernel.yama.ptrace_scope=1`, only a process's ancestors can do that, so the splitter will sit waiting to attach, with no error, while the settings still show.

The plugin is a shared library loaded into OBS, so the permission has to go on the OBS binary. Capabilities on the plugin `.so` do nothing.

Option 1: give OBS the capability (narrowest):

```
sudo setcap cap_sys_ptrace=ep /usr/bin/obs
```

Restart OBS afterwards. A package update to `obs-studio` removes the capability, so run the command again after updating. To undo it:

```
sudo setcap -r /usr/bin/obs
```

Option 2: relax ptrace for all your processes. This is system-wide and weaker security-wise:

```
sudo sysctl kernel.yama.ptrace_scope=0
```

This lasts until reboot. To keep it, put `kernel.yama.ptrace_scope = 0` in a file under `/etc/sysctl.d/`.

These steps assume a native OBS install. A Flatpak sandbox needs a different approach.
