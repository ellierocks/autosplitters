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
| What the shop has sold, 18 bytes | `0x803E0458` | `0x32D8A60` | `0x329C2E0` |
| Restart the level, int32, -1 for no | | `0x76A028` | `0x76B028` |
| Fade out, float, 1 for black | | `0x7722E0` | `0x7732D0` |
| Level being prepared, int32 | | `0x32D85C0` | `0x329BE40` |
| Steps the level has had, int32 | | `0x32D8AB4` | `0x329C334` |
| Pointer to the level, 0 during the legal screens | | `0x77220C` | `0x7731FC` |
| Level behind the intro text has loaded, int32 | | `0x7721F0` | `0x7731E0` |
| Room loading behind the current one, int32, -1 for none | | `0x32D2350` | `0x3295BD0` |
| A door waits for that room, int32 | | `0x32D21E8` | `0x3295A68` |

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
- **Nocuts Noships** can skip status screens (always in Podrace's 3.7 to 3.9, an option since 4.0 and PC 1.4). It then
  changes the level switch itself: when the requested level is an outro, a status screen or a vehicle chapter, it applies
  the rewards and loads the next chapter or the Diner instead. The request for the outro is held until then, so a chapter
  ends when the level changes to something else within a second of it. Otherwise (also GameCube 2.2, PC 1.9.x) the outro
  loads and requests its status screen at once. A vehicle chapter loads 31 in place of 23 and 77 in place of 76, or starts
  86, and requests the status screen (32, 78 or 87) at once. The fastest real times are over two minutes, so the end of a
  vehicle chapter only counts after 30 seconds in it.
- **The shop** (`BuyShopItem`, GameCube `0x80147E3C`) sets a bit for each item bought, in the save data: 64 bits for the
  hints, 64 for the characters, then 16 for the extras. Its 13 hints cost 0 for the first five (`0x801E18C8`, Japanese
  `0x775890`), and only buying sets a bit. Its characters are entries 25 to 55 of the table at `0x801D53C8` (Japanese
  `0x7693A8`, patch 2 `0x7683A8`), and it has 10 extras. The tables are the same in all three. The shop opens by
  reading these bits (GameCube `0x801474EC`, Japanese `0x48A518` and `0x48A83F`, patch 2 `0x48A888` and `0x48ABA0`).
- **Loads:** the main loop (`0x457F90`) loads a level, prepares it (flag set at `0x458459`, cleared at `0x45852B`), sets
  the step count to 0 (`0x458537`), then steps the level once a frame (`0x458984`). It leaves that for the next load
  only when there is a request or a restart and the fade out is at 1 (`0x4586F0` to `0x458743`, patch 2 `0x4587C0`).
  The count rises just before the first frame of the wipe is shown.
- **Doors that wait:** the game loads the next room behind the current one (`0x451C43`). Going through a door before
  that is done (`0x4512F4`) skips the whole step of the level (`0x458840` to `0x458852`), and so the fade out, which is
  the last thing in it (`0x45793D`). When a level ends otherwise, the picture freezes too (`0x455D65`, patch 2
  `0x455DE5`), but the fade out goes on, so only what is left of the load after it is removed.
- **Losing focus** skips drawing (`0x458895`, `0x4588D8`), but not the steps, so it doesn't make a load longer.
- **The intro text's load** (`0x4536E0`): the level loads behind the text. The flag is cleared as that
  starts (`0x4536CF`) and set when it is done (`0x453635`, `0x453657`). START only counts from then on (`0x45385F`).
- **The legal screens** (`0x48E8E0`) set the level pointer to 0 before the first one fades in (`0x48E96F`, patch 2
  `0x48ECD3`) and put it back after the last text (`0x48F08B`, patch 2 `0x48F3ED`).
- **Saving and loading a file** are not loads. "Saving game..." and "Loading game..." and their results each show for
  90 frames, counted down by 1/60 a frame (GameCube `0x80408C3C` and its neighbours, Japanese `0x4FDD99` to
  `0x4FDEC3`): 1.5 seconds at 60 fps, which the board's rules cap the game at, and 3 at 30. A save is 532 bytes.
  The level that loads after a file is a load like any other.
- **Autosave** is no load either. It is on once a slot was picked, and the status screen then waits for it before it
  requests the next level (Japanese `0x493C86`): 90 frames, 1000 ms (`0x4FE865`), 90 frames, and 0.1 seconds more. That
  is 4.2 seconds at 60 fps on every PC. Without a slot, the menu to save opens instead.
- **Not used for loads:** `0x2C022E8` in patch 2, which older load removers read, is how the picture is cleared before
  drawing (written in `0x408960`). It is also set when nothing loads, and not for all of a load.
- **Outro cutscenes:** the code that handles each boss's death queues these. In Free Play it skips them and
  requests the status screen.

| Chapter | Cutscenes | Code |
| --- | --- | --- |
| Darth Maul | 37 | `0x448065` |
| Gunship Cavalry | 59 (57 is the one halfway) | `0x44D463` |
| Darth Vader | 89, or 90 for one pair of characters | `0x430462`, `0x430445` |
| A New Hope | 95 | |

Patch 2's exe is encrypted on disk. Its addresses were read from the memory of a running copy.
