# Addresses

What the splitter reads in each version, and the evidence for it. The rules in [`src/rules.rs`](src/rules.rs) and
[`lsw1.asl`](lsw1.asl) are the same for all three.

| Value | GameCube | PC patch 2 | Japanese PC 1.0 |
| --- | --- | --- | --- |
| Loaded level, int32 | `0x804093AC` | `0x771444` | `0x772434` |
| Requested level, int32, -1 for none | `0x804093B0` | `0x771448` | `0x772438` |
| Save slot, int32, -1 for none | `0x80408234` | `0x77C244` | `0x77BE74` |
| Door name, string | `0x801DC964` | `0x79B0E0` | `0x7993A0` |
| Cutscene playing, int32 | `0x8040AFAC` | `0x32DCA68` | `0x32A02E8` |
| Pointer to that cutscene | `0x8040AFB0` | `0x32DCA6C` | `0x32A02EC` |
| Cutscene list, 96 entries of `0x40` bytes | `0x801DF4E0` | `0x7687A0` | `0x7697A0` |
| Level table, entries of `0xA8` bytes | `0x801D68E0` | `0x76C0E8` | `0x76D0D8` |
| Fade of the intro text, float | `0x8040A654` | `0x79ABF8` | `0x798EB8` |

GameCube memory is big-endian. The emulators hold it as a 32 MiB mapping, and the addresses are offsets into it plus
`0x80000000`. The PC exes have no relocations and always load at
`0x400000`, so their addresses are absolute.

## Telling the versions apart

Level 123's path pointer, at `+8` in its table entry, leads to `Map\Map_E` only at the running version's table
address. This doesn't depend on the exe's hash, so patched and unpacked exes work. Other GameCube
games, and the PAL version of this one, don't have it there, so the splitter leaves them alone. An ignored test checks it against
the real files:

```fish
env LSW1_JP_EXE=/path/to/jp.exe LSW1_PATCH2_EXE=/path/to/patch2.exe \
    cargo test -p lsw1_wasm --target x86_64-unknown-linux-gnu --locked real_pc_versions -- --ignored
```

## What the versions share

The level table has 127 entries, identical in the two PC exes, and the GameCube game uses the same numbers. The
cutscene list has the same order and music in all three.

## Evidence

GameCube names and addresses come from the [decomp](https://github.com/ellierocks/lsw1-decomp). Code addresses below
are for the Japanese exe unless they say otherwise.

- **New Game** (`0x45CD67`, patch 2 `0x45CE47`) requests level 123, then sets the save slot to -1. Loading a save
  requests 123 too, but keeps its slot. The older PC script watched a menu byte that rises for both, so it could
  start on loading a save.
- **Requests** hold from the start of the fade out until the picture wipes to the new level. In patch 2, New Game's
  request cleared about 2 seconds after level 123 loaded.
- **Doors** (`0x4510B0`, GameCube `0x800C9648`): one function copies the door's name, then requests the level it leads
  to. The splitter reads them in that order too.
- **The door's name is cleared** by quitting (GameCube `0x800CC2FC`), and after loading a level that has no door with
  that name (`0x800C8CE4`). The second is what the Ruin wrong warps to the endings do, but so does the status screen.
- **Cutscene pointer:** the entry in the cutscene list is at `+8` in what it points to. PC clears and sets the pointer
  every frame (`0x41CDE0`), which the one second filter hides.
- **The podrace's levels** are 23 to 26 for its intro, then 27, 28 and 29 for its track, which repeat every lap. A
  Rush run starts when 27 is entered from the intro.
- **The intro text** (GameCube `0x800CA4AC`, Japanese `0x45378B`, patch 2 `0x45380B`) sets its fade to 1 second and
  counts it down from the frame START is pressed, or after 25 seconds.
- **An outro's end** is the request for the status screen, which each outro level's file names as its next level
  (`other_level`). `maul_f.txt`, `gunship_b.txt` and `vader_c.txt` do the same.
- **Final hits:** the code that handles each boss's death queues these cutscenes. In Free Play it skips them and
  requests the status screen.

| Chapter | Cutscenes | Code |
| --- | --- | --- |
| Darth Maul | 37 | `0x448065` |
| Gunship Cavalry | 59 (57 is the one halfway) | `0x44D463` |
| Darth Vader | 89, or 90 for one pair of characters | `0x430462`, `0x430445` |
| A New Hope | 95 | |

Patch 2's exe is encrypted on disk. Its addresses were read from the memory of a running copy.
