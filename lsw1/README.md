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
| All Minikits | untick **Darth Maul**, tick **Darth Vader** |
| All Levels, 100% | untick **Darth Maul**, tick **A New Hope** |
| Free Play, full game | tick **When a level is entered from the Diner** |
| Minikit Rush and True Jedi Rush, full game | tick **When the podrace starts after its intro** and **Gunship Cavalry** |
| Episode RTA | tick **When START is pressed on the intro text**, and **Darth Vader** for Episode III |
| Single levels in Story | tick **When START is pressed on the intro text** and **When a chapter's outro ends** |
| Single levels in Free Play | tick **When START is pressed on the intro text** |
| NoCut + NoShips | the same as for that category without it |
| NG+ | tick **Only when New Game is chosen**, and **On the Ruin wrong warps** if you use them |

If your run ends on another chapter, tick that one's final hit instead. Split by hand when a run ends on something other
than a chapter: a purchase in 100% with the shop, Gonk%, Glass Tube% and Crash%. Start Gonk% by hand too.

| Setting | Default | What it does |
| --- | --- | --- |
| **Start the timer** | | |
| When New Game is chosen | on | Starts on the press. Loading a save doesn't start it |
| When START is pressed on the intro text | off | Starts on the press, or when the text runs out |
| When a level is entered from the Diner | off | Starts as the picture wipes to the level |
| When the podrace starts after its intro | off | In Replay Story, starts as the picture wipes from the intro to the track |
| **Split** | | The end of every chapter always splits |
| When a chapter's outro ends, not when it starts | off | Splits as the outro's last picture freezes. The final hits then don't split |
| On every room of the Any% route | off | Each room splits once per visit to its chapter. Other routes, or going back a room, can split at the wrong time. Laps 2 and 3 of the podrace count as rooms |
| On the Ruin wrong warps to the endings | off | The wrong warps from Ruin of the Jedi to the Episode I and II endings |
| **Split on the final hit** | | For the chapter your run ends on. It splits as the end cutscene starts instead of after it |
| Darth Maul | on | |
| Darth Vader | off | |
| A New Hope | off | |
| Gunship Cavalry | off | |
| **Reset the timer** | | |
| When returning to the title screen | on | |
| Only when New Game is chosen | off | For NG+, which goes through the title screen mid-run. New Game resets and starts the next run |

Desktop LiveSplit doesn't let a script reset a finished run, so reset by hand after a finished NG+ run there.

## How it splits

- **Chapters** split when the game asks for the chapter's outro or its status screen, which is when the player loses
  control. Five Story chapters have no outro level, so they split at their status screen: Droid Factory, Battle over
  Coruscant, General Grievous, Kashyyyk and Ruin of the Jedi. A chapter splits once per visit, even if its final hit
  already split.
- **Final hits** split when the game starts the exact cutscene that the killing blow triggers. Free Play skips those
  cutscenes and goes straight to the status screen, so there the chapter's own split ends the run.
- **Nocuts Noships** works. The vehicle chapters it skips don't split, so leave them out of your splits.
- **Podrace co-op** works. Its rollback replays the last few frames, so a value the game already had within the last
  second doesn't count as a change.

These rules come from the game's own code. [addresses.md](addresses.md) lists each address and why it is right.

## What has been tested

Both forms pass the same [scenarios](scenarios.txt) on simulated memory of all three versions. On running games:

- **GameCube and Japanese PC in Podrace:** tested in game with LiveSplit One, and it works. The Rush start and the
  options for single levels are newer than that test.
- **PC patch 2:** the level and save slot addresses were checked in the running game. No full run yet.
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
