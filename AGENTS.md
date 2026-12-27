# autosplitters

LiveSplit One autosplitters compiled to WebAssembly. Layout and commands are in
[docs/development.md](docs/development.md#commands-what-ci-runs-from-the-repo-root).

- The default target is wasm, so host tests need `--target x86_64-unknown-linux-gnu`, and host clippy
  also needs `--tests`.
- `lsw1/dolphin.asl` and the Rust port must split the same way. A parity test compares them; change its
  expectations only on purpose.
- GameCube memory is big-endian: read it through `FromEndian`.
- sadx imports WASI `clock_time_get` directly because asr's `Instant` exists only on WASI, which this
  target isn't.
- Real splitting needs Dolphin, the game and OBS, so ask Ellie to test live.
