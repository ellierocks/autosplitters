# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.11](https://github.com/ellierocks/autosplitters/compare/lsw1-v0.2.10...lsw1-v0.2.11) - 2026-12-30

### Added

- *(retime)* retime many runs at once from their videos ([#51](https://github.com/ellierocks/autosplitters/pull/51))

### Fixed

- *(lsw1)* split once when Nocuts Noships skips an outro ([#60](https://github.com/ellierocks/autosplitters/pull/60))

### Other

- *(lsw1)* name the PC version that makes skipping status screens optional ([#61](https://github.com/ellierocks/autosplitters/pull/61))
- *(lsw1)* say why saving is no load, and what was checked on patch 2 ([#53](https://github.com/ellierocks/autosplitters/pull/53))

## [0.2.10](https://github.com/ellierocks/autosplitters/compare/lsw1-v0.2.9...lsw1-v0.2.10) - 2026-12-29

### Fixed

- *(lsw1)* stop Game Time at doors that wait for a load, and limit it for a closed game ([#48](https://github.com/ellierocks/autosplitters/pull/48))

## [0.2.9](https://github.com/ellierocks/autosplitters/compare/lsw1-v0.2.8...lsw1-v0.2.9) - 2026-12-29

### Added

- *(lsw1)* stop Game Time while the PC game loads ([#46](https://github.com/ellierocks/autosplitters/pull/46))

## [0.2.8](https://github.com/ellierocks/autosplitters/compare/lsw1-v0.2.7...lsw1-v0.2.8) - 2026-12-29

### Fixed

- *(lsw1)* don't split at the vehicle levels older Nocuts versions skip ([#44](https://github.com/ellierocks/autosplitters/pull/44))

## [0.2.7](https://github.com/ellierocks/autosplitters/compare/lsw1-v0.2.6...lsw1-v0.2.7) - 2026-12-29

### Fixed

- *(lsw1)* split chapters after their outro, and end 100% runs on the last purchase ([#42](https://github.com/ellierocks/autosplitters/pull/42))

## [0.2.6](https://github.com/ellierocks/autosplitters/compare/lsw1-v0.2.5...lsw1-v0.2.6) - 2026-12-29

### Added

- *(lsw1)* time single levels and Episode RTA by their rules ([#41](https://github.com/ellierocks/autosplitters/pull/41))

### Fixed

- *(lsw1)* start Rush runs after the podrace intro, and check the game first ([#39](https://github.com/ellierocks/autosplitters/pull/39))

### Other

- *(lsw1)* record the in-game tests in Podrace ([#38](https://github.com/ellierocks/autosplitters/pull/38))

## [0.2.5](https://github.com/ellierocks/autosplitters/compare/lsw1-v0.2.4...lsw1-v0.2.5) - 2026-12-29

### Added

- *(lsw1)* one autosplitter for GameCube, PC patch 2 and Japanese PC ([#35](https://github.com/ellierocks/autosplitters/pull/35))

### Fixed

- *(lsw1)* shorten the final hit setting's label ([#37](https://github.com/ellierocks/autosplitters/pull/37))

## [0.2.4](https://github.com/ellierocks/autosplitters/compare/lsw1-v0.2.3...lsw1-v0.2.4) - 2026-12-29

### Fixed

- *(lsw1)* split once through co-op rollbacks, and not for skipped levels ([#30](https://github.com/ellierocks/autosplitters/pull/30))

### Other

- point GitHub links at the personal account

## [0.2.3](https://github.com/ellierocks767/autosplitters/compare/lsw1-v0.2.2...lsw1-v0.2.3) - 2026-12-08

### Fixed

- *(lsw1)* start on the frame A is pressed on New Game, with Nocuts ([#28](https://github.com/ellierocks767/autosplitters/pull/28))
- *(lsw1)* split on level ends and end scenes, and support Nocuts Noships ([#27](https://github.com/ellierocks767/autosplitters/pull/27))
- *(lsw1)* support Podrace in desktop LiveSplit ([#26](https://github.com/ellierocks767/autosplitters/pull/26))
- *(lsw1)* attach to Podrace emulators ([#24](https://github.com/ellierocks767/autosplitters/pull/24))

### Other

- *(lsw1)* identify GameCube autosplitter release assets
- *(lsw1)* pin Podrace splits across chapter visits

## [0.2.2](https://github.com/ellierocks767/autosplitters/compare/lsw1-v0.2.1...lsw1-v0.2.2) - 2026-11-25

### Added

- *(lsw1)* per-chapter room splits and NG+ reset and Ruin wrong-warp options ([#9](https://github.com/ellierocks767/autosplitters/pull/9))

### Other

- move to github and mirror codeberg

## [0.2.1](https://github.com/ellierocks/autosplitters/compare/lsw1-v0.2.0...lsw1-v0.2.1) - 2026-10-29

### Fixed

- *(lsw1)* ignore the status rise as a podrace lap door clears
- *(lsw1)* ignore status rises at the podrace lap doors

### Other

- present lsw1's ASL as a supported autosplitter

## [0.2.0](https://github.com/ellierocks/autosplitters/compare/lsw1-v0.1.1...lsw1-v0.2.0) - 2026-10-29

### Other

- [**breaking**] turn the repo into a monorepo of autosplitters

## [0.1.1](https://github.com/ellierocks/autosplitters/compare/v0.1.0...v0.1.1) - 2026-10-26

### Fixed

- *(ci)* set a git identity for release-plz and drop the ignored permissions block

### Other

- allow running release-plz manually
- drop the permissions block that Forgejo ignores
