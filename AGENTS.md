# autosplitters

- `lsw1/lsw1.asl` and the Rust port must split the same way. Both run `lsw1/scenarios.txt`, so change its
  expectations only on purpose.
- `lsw1.asl` must stay valid C# 5, for older LiveSplit versions.
- Host tests need `--target x86_64-unknown-linux-gnu`; the default target is wasm.
- Real splitting needs the game, so ask Ellie to test live.
