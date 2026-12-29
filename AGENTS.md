# autosplitters

LiveSplit One autosplitters compiled to WebAssembly. Layout and commands are in
[docs/development.md](docs/development.md#commands-what-ci-runs-from-the-repo-root).

- The default target is wasm, so host tests need `--target x86_64-unknown-linux-gnu`, and host clippy
  also needs `--tests`.
- `lsw1/lsw1.asl` and the Rust port must split the same way, for every version of the game. Both run
  `lsw1/scenarios.txt`: `cargo test` and `tools/asl-check/run.sh`. Change its expectations only on purpose.
- `lsw1.asl` must stay valid C# 5, which older LiveSplit versions compile it as.
- GameCube memory is big-endian: read it through `FromEndian`.
- sadx imports WASI `clock_time_get` directly because asr's `Instant` exists only on WASI, which this
  target isn't.
- Real splitting needs the game and OBS, so ask Ellie to test live.
