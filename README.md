# autosplitters

My autosplitters for LiveSplit One's auto-splitting runtime (WebAssembly), for use in the OBS LiveSplit One plugin on Linux.

| Splitter | Game | Desktop ASL | Build output |
|---|---|---|---|
| [`lsw1`](lsw1/README.md) | LEGO Star Wars: The Video Game (GameCube in Dolphin or Podrace, PC patch 2, Japanese PC) | [`lsw1/lsw1.asl`](lsw1/lsw1.asl) | `target/wasm32-unknown-unknown/release/lsw1_wasm.wasm` |
| [`sadx`](sadx/README.md) | Sonic Adventure DX (PC, Steam) | [Sora-yx's ASL](https://github.com/Sora-yx/autosplitters) (external) | `target/wasm32-unknown-unknown/release/sadx_livesplit_one.wasm` |

lsw1's ASL and WASM are both supported and kept in sync; sadx's WASM is a port of the external ASL.

[`tools/retime`](tools/retime/README.md) finds the loads in videos of lsw1 PC runs, to retime runs from before load removal.

`cargo build --release` at the root builds every splitter for `wasm32-unknown-unknown`.

[Releases](https://github.com/ellierocks/autosplitters/releases) (`lsw1-vX.Y.Z`, `sadx-vX.Y.Z`) carry the built `.wasm`. lsw1's also carry `lsw1.asl`.
