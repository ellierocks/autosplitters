use super::*;
use crate::memory::{Version, CHARACTERS, EXTRAS, GAMECUBE, HINTS, JAPANESE, PATCH_2};
use std::{
    collections::HashMap,
    format,
    string::{String, ToString},
    vec::Vec,
};

const ASL: &str = include_str!("../lsw1.asl");
const RULES: &str = include_str!("rules.rs");

fn defaults() -> Settings {
    Settings {
        _start: Title,
        newgame: true,
        freeplay: false,
        rushstart: false,
        introtext: false,
        _split: Title,
        room: false,
        ruinwarp: false,
        _end: Title,
        maul: true,
        dooku: false,
        vader: false,
        anh: false,
        rushend: false,
        shop: false,
        _reset: Title,
        resetonmenu: true,
        ngplus: false,
    }
}

fn set(s: &mut Settings, id: &str, on: bool) {
    *match id {
        "newgame" => &mut s.newgame,
        "freeplay" => &mut s.freeplay,
        "rushstart" => &mut s.rushstart,
        "introtext" => &mut s.introtext,
        "room" => &mut s.room,
        "ruinwarp" => &mut s.ruinwarp,
        "maul" => &mut s.maul,
        "dooku" => &mut s.dooku,
        "vader" => &mut s.vader,
        "anh" => &mut s.anh,
        "rushend" => &mut s.rushend,
        "shop" => &mut s.shop,
        "resetonmenu" => &mut s.resetonmenu,
        "ngplus" => &mut s.ngplus,
        _ => panic!("{id}"),
    } = on;
}

/// A game's memory, as far as the splitter reads it.
struct Memory {
    version: &'static Version,
    bytes: HashMap<u32, u8>,
}

impl Memory {
    fn new(version: &'static Version) -> Self {
        let mut memory = Self {
            version,
            bytes: HashMap::new(),
        };
        for (key, value) in [
            ("level", "124"),
            ("request", "-1"),
            ("slot", "-1"),
            ("door", ""),
            ("scene", "none"),
            ("playing", "0"),
            ("text", "0"),
            ("unbought", "49"),
            ("restart", "-1"),
            ("fade", "0"),
            ("starting", "0"),
            ("steps", "1000"),
            ("world", "1"),
            ("textloaded", "1"),
            ("nextroom", "-1"),
            ("doorwaits", "0"),
        ] {
            memory.set(key, value);
        }
        memory
    }

    fn word(&mut self, address: u32, value: u32) {
        let bytes = if self.version.big_endian {
            value.to_be_bytes()
        } else {
            value.to_le_bytes()
        };
        self.write(address, &bytes);
    }

    fn write(&mut self, address: u32, bytes: &[u8]) {
        self.bytes.extend((address..).zip(bytes.iter().copied()));
    }

    fn set(&mut self, key: &str, value: &str) {
        let v = self.version;
        let heap = if v.big_endian {
            0x8100_0000
        } else {
            0x0100_0000
        };
        let int = || value.parse::<i32>().unwrap() as u32;
        match key {
            "level" => self.word(v.level, int()),
            "request" => self.word(v.level + 4, int()),
            "slot" => self.word(v.save_slot, int()),
            "door" => {
                // The game only writes the name and its end.
                self.bytes.entry(v.door + 15).or_insert(b'?');
                for i in 0..16 {
                    self.bytes.entry(v.door + i).or_insert(b'?');
                }
                self.write(v.door, value.as_bytes());
                self.write(v.door + value.len() as u32, &[0]);
            }
            "playing" => self.word(v.scene, int()),
            "scene" if value == "none" => self.word(v.scene + 4, 0),
            "scene" => {
                let scene = heap + int() * 0x18;
                self.word(v.scene + 4, scene);
                self.word(scene + 8, v.cutscenes + int() * 0x40);
            }
            "text" => self.word(v.intro_text, value.parse::<f32>().unwrap().to_bits()),
            "unbought" => self.sell_all_but(int()),
            "restart" | "fade" | "starting" | "steps" | "world" | "textloaded" | "nextroom"
            | "doorwaits" => {
                let Some(loads) = &v.loads else { return };
                match key {
                    "restart" => self.word(loads.restart, int()),
                    "fade" => self.word(loads.fade, value.parse::<f32>().unwrap().to_bits()),
                    "starting" => self.word(loads.starting, int()),
                    "steps" => self.word(loads.steps, int()),
                    "world" => self.word(loads.world, int()),
                    "nextroom" => self.word(loads.next_room, int()),
                    "doorwaits" => self.word(loads.door_waits, int()),
                    _ => self.word(loads.text_loaded, int()),
                }
            }
            _ => panic!("{key}"),
        }
    }

    /// Everything in the shop is bought except the last few, in its order: hints, characters, extras.
    fn sell_all_but(&mut self, left: u32) {
        let mut items: Vec<(u32, u32)> = (5..13).map(|bit| (0, bit)).collect();
        items.extend((0..31).map(|bit| (8, bit)));
        items.extend((0..10).map(|bit| (16, bit)));
        let mut bought = [0u64; 3];
        for &(at, bit) in &items[..items.len() - left as usize] {
            bought[at as usize / 8] |= 1 << bit;
        }
        self.buy(bought);
    }

    fn buy(&mut self, bought: [u64; 3]) {
        let [hints, characters, extras] = bought;
        let at = self.version.bought;
        let extras = extras as u16;
        if self.version.big_endian {
            self.write(at, &hints.to_be_bytes());
            self.write(at + 8, &characters.to_be_bytes());
            self.write(at + 16, &extras.to_be_bytes());
        } else {
            self.write(at, &hints.to_le_bytes());
            self.write(at + 8, &characters.to_le_bytes());
            self.write(at + 16, &extras.to_le_bytes());
        }
    }

    fn state(&self) -> State {
        self.version
            .state(|address, bytes| {
                for (address, byte) in (address..).zip(bytes) {
                    *byte = *self.bytes.get(&address)?;
                }
                Some(())
            })
            .unwrap()
    }
}

#[test]
fn scenarios() {
    let mut ran = 0;
    for version in [&GAMECUBE, &PATCH_2, &JAPANESE] {
        for scenario in include_str!("../scenarios.txt").split("\n== ").skip(1) {
            let mut lines = scenario.lines();
            let name = lines.next().unwrap();
            let (mut settings, mut engine) = (defaults(), Engine::default());
            let (mut memory, mut phase) = (Memory::new(version), TimerState::NotRunning);
            engine.step(&settings, phase, memory.state());
            for line in lines.filter(|line| !line.is_empty()) {
                if let Some(id) = line.strip_prefix('+') {
                    set(&mut settings, id, true);
                } else if let Some(id) = line.strip_prefix('-') {
                    set(&mut settings, id, false);
                } else if line == "run" {
                    phase = TimerState::Running;
                } else if line == "loading" || line == "playing" {
                    // GameCube is timed with its loads.
                    let loading = line == "loading" && version.loads.is_some();
                    let state = memory.state();
                    assert_eq!(state.loading(), loading, "{}: {name}", version.name);
                } else if line == "reopen" {
                    engine = Engine::default();
                } else if line == "stop" {
                    phase = TimerState::NotRunning;
                } else {
                    let (change, expected) = line.split_once(" => ").unwrap_or((line, ""));
                    let mut words = change.split(' ');
                    let seconds: f32 = words.next().unwrap().parse().unwrap();
                    for word in words {
                        let (key, value) = word.split_once('=').unwrap();
                        memory.set(key, value);
                    }
                    let mut actions = Vec::new();
                    for tick in 0..(seconds * TICKS_PER_SECOND as f32).ceil() as u32 {
                        let action = engine.step(&settings, phase, memory.state());
                        match action {
                            Some(Action::Start | Action::Restart) => phase = TimerState::Running,
                            Some(Action::Reset) => phase = TimerState::NotRunning,
                            _ => {}
                        }
                        actions.extend(action.map(|action| (tick, action)));
                    }
                    let expected: Vec<_> = match expected {
                        "" => None,
                        "start" => Some(Action::Start),
                        "split" => Some(Action::Split),
                        "reset" => Some(Action::Reset),
                        "restart" => Some(Action::Restart),
                        _ => panic!("{line}"),
                    }
                    .into_iter()
                    .map(|action| (0, action))
                    .collect();
                    assert_eq!(actions, expected, "{}: {name}: {line}", version.name);
                }
            }
            ran += 1;
        }
    }
    assert!(ran >= 3 * 30);
}

/// Each item in the shop counts, and nothing else does.
#[test]
fn the_shop_is_empty_without_any_item_missing() {
    let all = [HINTS, CHARACTERS, EXTRAS.into()];
    assert_eq!(all.map(u64::count_ones), [8, 31, 10]);
    for version in [&GAMECUBE, &PATCH_2, &JAPANESE] {
        let mut memory = Memory::new(version);
        memory.buy(all);
        assert!(memory.state().shop_empty);
        for kind in 0..3 {
            for bit in (0..64).filter(|bit| all[kind] >> bit & 1 == 1) {
                let mut bought = all;
                bought[kind] ^= 1 << bit;
                memory.buy(bought);
                assert!(!memory.state().shop_empty, "{} {kind} {bit}", version.name);
            }
        }
    }
}

/// Desktop LiveSplit can't do this one: it doesn't ask a script about a finished run.
#[test]
fn a_finished_run_only_restarts_in_ng_plus() {
    for (ngplus, expected) in [(false, None), (true, Some(Action::Restart))] {
        let mut settings = defaults();
        settings.ngplus = ngplus;
        let (mut engine, mut memory) = (Engine::default(), Memory::new(&GAMECUBE));
        engine.step(&settings, TimerState::Ended, memory.state());
        memory.set("request", "123");
        assert_eq!(
            engine.step(&settings, TimerState::Ended, memory.state()),
            expected
        );
    }
}

/// Settings with the same ID, label, tooltip and default, in the same order and groups.
#[test]
fn settings_match_the_asl() {
    let quoted = |line: &str| -> Vec<String> {
        line.split('"')
            .skip(1)
            .step_by(2)
            .map(ToString::to_string)
            .collect()
    };
    let mut asl: Vec<(String, String, String, bool)> = Vec::new();
    for line in ASL.lines().map(str::trim) {
        if line.starts_with("settings.Add(") {
            let strings = quoted(line);
            let id = if strings.len() == 2 { "" } else { &strings[0] };
            asl.push((
                id.to_string(),
                strings[1].clone(),
                String::new(),
                line.contains("\", true, \""),
            ));
        } else if line.starts_with("settings.SetToolTip(") {
            let strings = quoted(line);
            let last = asl.last_mut().unwrap();
            assert_eq!(last.0, strings[0]);
            last.2 = strings[1].clone();
        }
    }

    let body = RULES
        .split("struct Settings {")
        .nth(1)
        .unwrap()
        .split("\n}")
        .next()
        .unwrap();
    let mut rust = Vec::new();
    let (mut paragraphs, mut default) = (Vec::<String>::from([String::new()]), true);
    for line in body.lines().map(str::trim) {
        if let Some(text) = line.strip_prefix("///") {
            let text = text.trim();
            if text.is_empty() {
                paragraphs.push(String::new());
            } else {
                let last = paragraphs.last_mut().unwrap();
                if !last.is_empty() {
                    last.push(' ');
                }
                last.push_str(text);
            }
        } else if line.starts_with("#[default") {
            default = line.contains("true");
        } else if let Some((name, kind)) = line.split_once(": ") {
            let id = if kind == "Title," {
                ""
            } else {
                name.trim_start_matches("pub(crate) ")
            };
            let tooltip = paragraphs.get(1).cloned().unwrap_or_default();
            rust.push((id.to_string(), paragraphs[0].clone(), tooltip, default));
            paragraphs = Vec::from([String::new()]);
            default = true;
        }
    }
    assert_eq!(rust, asl);
    assert_eq!(rust.len(), 18);
}

#[test]
fn chapters_and_rooms_match_the_asl() {
    let list = |start: &str| -> Vec<&str> {
        ASL.lines()
            .skip_while(|line| !line.contains(start))
            .skip(1)
            .take_while(|line| line.trim() != "};")
            .collect()
    };
    let chapters: Vec<String> = CHAPTERS
        .iter()
        .map(|(first, last)| format!("new[] {{ {first}, {last} }},"))
        .collect();
    let asl: Vec<_> = list("var chapters =")
        .iter()
        .map(|line| line.split(" //").next().unwrap().trim())
        .collect();
    assert_eq!(chapters, asl);

    let text = |door: &[u8]| String::from_utf8(door.to_vec()).unwrap();
    let rooms: Vec<String> = ROOMS
        .iter()
        .map(|room| {
            let trigger = match room.trigger {
                Trigger::Enter(door) => format!("in {}", text(door)),
                Trigger::Leave(door) => format!("out {}", text(door)),
                Trigger::Level(level) => format!("level {level}"),
            };
            format!("\"{} {trigger}\",", room.chapter)
        })
        .collect();
    let asl: Vec<_> = list("vars.Rooms =")
        .iter()
        .map(|line| line.trim())
        .collect();
    assert_eq!(rooms, asl);

    let outros: Vec<String> = OUTROS.iter().map(ToString::to_string).collect();
    assert!(ASL.contains(&format!("new HashSet<int> {{ {} }}", outros.join(", "))));
}

#[test]
fn addresses_match_the_asl() {
    for (name, v) in [
        ("GameCube", &GAMECUBE),
        ("Patch2", &PATCH_2),
        ("Japanese", &JAPANESE),
    ] {
        let table = ASL
            .split(&format!("vars.{name} = new Dictionary<string, uint> {{"))
            .nth(1)
            .unwrap()
            .split("};")
            .next()
            .unwrap();
        let loads = v.loads.iter().flat_map(|loads| {
            [
                ("restart", loads.restart),
                ("fade", loads.fade),
                ("starting", loads.starting),
                ("steps", loads.steps),
                ("world", loads.world),
                ("textloaded", loads.text_loaded),
                ("nextroom", loads.next_room),
                ("doorwaits", loads.door_waits),
            ]
        });
        for (key, address) in [
            ("level", v.level),
            ("saveslot", v.save_slot),
            ("door", v.door),
            ("scene", v.scene),
            ("cutscenes", v.cutscenes),
            ("levels", v.levels),
            ("introtext", v.intro_text),
            ("bought", v.bought),
        ]
        .into_iter()
        .chain(loads)
        {
            let entry = format!("{{ \"{key}\", 0x{address:X} }}");
            assert!(table.contains(&entry), "{name} {entry}");
        }
    }
}
