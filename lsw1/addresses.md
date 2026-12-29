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
| Pointer to the podrace's state | `0x80409C94` | `0x79C50C` | `0x79A7C8` |
| Countdown in that state, float | `+0xB000` | `+0xAF80` | `+0xAF80` |
| Level table, entries of `0xA8` bytes | `0x801D68EC` | `0x76C0E8` | `0x76D0D8` |

GameCube memory is big-endian. The emulators hold it as a 32 MiB mapping with the disc magic `0xC2339F3D` at `0x1C`,
and the addresses are offsets into it minus `0x80000000`. The PC exes have no relocations and always load at
`0x400000`, so their addresses are absolute.

## Telling the PC versions apart

Level 123's path pointer, at `+8` in its table entry, leads to `Map\Map_E` only at the running version's table
address. This doesn't depend on the exe's hash, so patched and unpacked exes work. An ignored test checks it against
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
- **Doors** (`0x4510B0`): one function copies the door's name and requests the level it leads to.
- **Cutscene pointer:** the entry in the cutscene list is at `+8` in what it points to. PC clears and sets the pointer
  every frame (`0x41CDE0`), which the one second filter hides.
- **Podrace countdown** is set to 3.0 (`0x485120`) and counts down to 0, when the lights go green (`0x485180`,
  patch 2 `0x4854F0`). In patch 2 it read 3.0 as the track appeared.
- **Final hits:** the code that handles each boss's death queues these cutscenes. In Free Play it skips them and
  requests the status screen.

| Chapter | Cutscenes | Code |
| --- | --- | --- |
| Darth Maul | 37 | `0x448065` |
| Gunship Cavalry | 59 (57 is the one halfway) | `0x44D463` |
| Darth Vader | 89, or 90 for one pair of characters | `0x430462`, `0x430445` |
| A New Hope | 95 | |

Patch 2's exe is encrypted on disk. Its addresses were read from the memory of a running copy.
