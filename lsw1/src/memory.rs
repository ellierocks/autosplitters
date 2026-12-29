//! Finds the game and reads it. `../addresses.md` has the evidence for each address.

use asr::{Address, MemoryRangeFlags, Process};
use core::mem::MaybeUninit;

use crate::rules::{Loop, State};

/// Where a version keeps what the rules read.
pub(crate) struct Version {
    pub(crate) name: &'static str,
    /// The GameCube's memory is big-endian, the PC's little-endian.
    pub(crate) big_endian: bool,
    /// The loaded level, then the requested one.
    pub(crate) level: u32,
    pub(crate) save_slot: u32,
    pub(crate) door: u32,
    /// Whether a cutscene is playing, then a pointer to it.
    pub(crate) scene: u32,
    /// The list of all cutscenes. A cutscene's header, at +8 in it, is an entry of this.
    pub(crate) cutscenes: u32,
    /// The level table, which the versions are told apart by.
    pub(crate) levels: u32,
    /// The seconds left of the fade out of a chapter's intro text.
    pub(crate) intro_text: u32,
    /// What has been bought in the shop, one bit for each item: 64 for the hints, 64 for the
    /// characters and 16 for the extras.
    pub(crate) bought: u32,
    /// What tells when the game loads. The GameCube game is timed with its loads.
    pub(crate) loads: Option<Loads>,
}

/// Where a version keeps the state of its main loop. See [`Loop`].
pub(crate) struct Loads {
    pub(crate) restart: u32,
    pub(crate) fade: u32,
    pub(crate) starting: u32,
    pub(crate) steps: u32,
    pub(crate) world: u32,
    pub(crate) text_loaded: u32,
    pub(crate) next_room: u32,
    pub(crate) door_waits: u32,
}

pub(crate) const GAMECUBE: Version = Version {
    name: "LEGO Star Wars (GameCube)",
    big_endian: true,
    level: 0x804093AC,
    save_slot: 0x80408234,
    door: 0x801DC964,
    scene: 0x8040AFAC,
    cutscenes: 0x801DF4E0,
    levels: 0x801D68E0,
    intro_text: 0x8040A654,
    bought: 0x803E0458,
    loads: None,
};
pub(crate) const PATCH_2: Version = Version {
    name: "LEGO Star Wars (PC, patch 2)",
    big_endian: false,
    level: 0x771444,
    save_slot: 0x77C244,
    door: 0x79B0E0,
    scene: 0x32DCA68,
    cutscenes: 0x7687A0,
    levels: 0x76C0E8,
    intro_text: 0x79ABF8,
    bought: 0x32D8A60,
    loads: Some(Loads {
        restart: 0x76A028,
        fade: 0x7722E0,
        starting: 0x32D85C0,
        steps: 0x32D8AB4,
        world: 0x77220C,
        text_loaded: 0x7721F0,
        next_room: 0x32D2350,
        door_waits: 0x32D21E8,
    }),
};
pub(crate) const JAPANESE: Version = Version {
    name: "LEGO Star Wars (PC, Japanese)",
    big_endian: false,
    level: 0x772434,
    save_slot: 0x77BE74,
    door: 0x7993A0,
    scene: 0x32A02E8,
    cutscenes: 0x7697A0,
    levels: 0x76D0D8,
    intro_text: 0x798EB8,
    bought: 0x329C2E0,
    loads: Some(Loads {
        restart: 0x76B028,
        fade: 0x7732D0,
        starting: 0x329BE40,
        steps: 0x329C334,
        world: 0x7731FC,
        text_loaded: 0x7731E0,
        next_room: 0x3295BD0,
        door_waits: 0x3295A68,
    }),
};

const CUTSCENE_COUNT: u32 = 96;
const CUTSCENE_SIZE: u32 = 0x40;
const LEVEL_SIZE: u32 = 0xA8;
/// Everything the shop sells. Its first five hints are free, and never count as bought.
pub(crate) const HINTS: u64 = 0x1FE0;
pub(crate) const CHARACTERS: u64 = 0x7FFF_FFFF;
pub(crate) const EXTRAS: u16 = 0x3FF;
/// The Diner's path in the level table, which no other build has at the same address.
const DINER_PATH: &[u8; 10] = b"Map\\Map_E\0";

const PC_NAMES: &[&str] = &["LegoStarwars.exe", "LegoStarwars"];
const GAMECUBE_NAMES: &[&str] = &[
    "dolphin-emu",
    "dolphin-emu-nogui",
    "Dolphin.exe",
    "DolphinQt2.exe",
    "DolphinWx.exe",
    "DolphinNoGUI.exe",
    "podrace-emu",
    "podrace-dolphin",
    "podrace-emu.exe",
    "podrace-dolphin.exe",
];

const MEM1_START: u32 = 0x8000_0000;
/// The memory a GameCube has. Dolphin's mapping of it is larger.
const MEM1_END: u32 = 0x8180_0000;
const MEM1_MAPPING: u64 = 0x200_0000;

impl Version {
    /// Reads the game with `read`, which takes the game's own addresses.
    pub(crate) fn state(&self, read: impl Fn(u32, &mut [u8]) -> Option<()>) -> Option<State> {
        let word = |address: u32| {
            let mut bytes = [0; 4];
            read(address, &mut bytes)?;
            Some(self.word(bytes))
        };
        let pair = |address: u32| {
            let mut bytes = [[0; 4]; 2];
            read(address, bytes.as_flattened_mut())?;
            Some(bytes.map(|bytes| self.word(bytes)))
        };
        let fade = match &self.loads {
            Some(loads) => f32::from_bits(word(loads.fade)?),
            None => 0.0,
        };
        // Before the request: a door's name changes just before the game requests a level.
        let mut door = [0; 16];
        read(self.door, &mut door)?;
        // Only the name counts, not what an earlier, longer one left after it.
        if let Some(end) = door.iter().position(|&byte| byte == 0) {
            door[end..].fill(0);
        }
        let [level, request] = pair(self.level)?;
        // In the order the game goes through them, so that a load has no gap.
        let game_loop = match &self.loads {
            Some(loads) => Some(Loop {
                faded_out: fade >= 1.0,
                restart: word(loads.restart)? as i32 != -1,
                starting: word(loads.starting)? != 0,
                stepped: word(loads.steps)? != 0,
                boot_screens: word(loads.world)? == 0,
                text_loaded: word(loads.text_loaded)? != 0,
                frozen: word(loads.door_waits)? != 0 && word(loads.next_room)? as i32 != -1,
            }),
            None => None,
        };
        let [scene_playing, scene] = pair(self.scene)?;
        // A pointer that isn't set yet, or is left over, is no cutscene.
        let cutscene = || {
            let header = word(scene.checked_add(8)?)?.checked_sub(self.cutscenes)?;
            let index = header / CUTSCENE_SIZE;
            (header % CUTSCENE_SIZE == 0 && index < CUTSCENE_COUNT).then_some(index as i32)
        };
        Some(State {
            level: level as i32,
            request: request as i32,
            // After the request, as New Game sets it just after that.
            save_slot: word(self.save_slot)? as i32,
            door,
            scene_playing: scene_playing != 0,
            scene,
            cutscene: cutscene().unwrap_or(-1),
            intro_text: f32::from_bits(word(self.intro_text)?),
            shop_empty: self.shop_empty(read)?,
            game_loop,
        })
    }

    fn shop_empty(&self, read: impl Fn(u32, &mut [u8]) -> Option<()>) -> Option<bool> {
        let mut bought = [0; 18];
        read(self.bought, &mut bought)?;
        let has = |at: usize, items: u64| {
            // As one number, whichever end it starts from.
            let bytes = bought[at..].iter().take(8);
            let bits = if self.big_endian {
                bytes.fold(0, |bits, &byte| bits << 8 | u64::from(byte))
            } else {
                bytes
                    .rev()
                    .fold(0, |bits, &byte| bits << 8 | u64::from(byte))
            };
            bits & items == items
        };
        Some(has(0, HINTS) && has(8, CHARACTERS) && has(16, EXTRAS.into()))
    }

    fn word(&self, bytes: [u8; 4]) -> u32 {
        if self.big_endian {
            u32::from_be_bytes(bytes)
        } else {
            u32::from_le_bytes(bytes)
        }
    }

    /// Whether this version is the one running.
    pub(crate) fn matches(&self, read: impl Fn(u32, &mut [u8]) -> Option<()>) -> bool {
        let diner = self.levels + crate::rules::DINER as u32 * LEVEL_SIZE;
        let mut pointer = [0; 4];
        let mut path = [0; DINER_PATH.len()];
        read(diner + 8, &mut pointer).is_some()
            && read(self.word(pointer), &mut path).is_some()
            && path == *DINER_PATH
    }
}

pub(crate) struct Game {
    pub(crate) process: Process,
    version: &'static Version,
    /// Where Dolphin has the GameCube's memory. The PC game always loads at the same address.
    mem1: Option<Address>,
}

impl Game {
    pub(crate) fn name(&self) -> &'static str {
        self.version.name
    }

    /// Whether starting this game again is a load. An emulator may close for other reasons.
    pub(crate) fn is_pc(&self) -> bool {
        self.version.loads.is_some()
    }

    pub(crate) fn poll(&self) -> Option<State> {
        self.version
            .state(|address, bytes| read(&self.process, self.mem1, address, bytes))
    }

    /// Whether the game is still where it was found.
    pub(crate) fn is_there(&self) -> bool {
        self.version
            .matches(|address, bytes| read(&self.process, self.mem1, address, bytes))
    }
}

fn read(process: &Process, mem1: Option<Address>, address: u32, bytes: &mut [u8]) -> Option<()> {
    let address = match mem1 {
        Some(mem1) if (MEM1_START..MEM1_END).contains(&address) => {
            mem1 + u64::from(address - MEM1_START)
        }
        Some(_) => return None,
        None => Address::new(address.into()),
    };
    process.read_into_buf(address, bytes).ok()
}

pub(crate) fn attach() -> Option<Game> {
    find(PC_NAMES, |process| {
        [&PATCH_2, &JAPANESE]
            .into_iter()
            .find(|version| version.matches(|address, bytes| read(process, None, address, bytes)))
            .map(|version| (version, None))
    })
    .or_else(|| {
        find(GAMECUBE_NAMES, |process| {
            find_mem1(process).map(|mem1| (&GAMECUBE, Some(mem1)))
        })
    })
}

/// The first process with one of these names that `identify` knows. Another one with the same
/// name, such as a second Dolphin with no game, doesn't hide it.
fn find(
    names: &[&str],
    identify: impl Fn(&Process) -> Option<(&'static Version, Option<Address>)>,
) -> Option<Game> {
    names.iter().find_map(|name| {
        let mut ids = [MaybeUninit::uninit(); 32];
        let (ids, _) = Process::list_by_name_into(name, &mut ids)?;
        ids.iter().find_map(|&id| {
            let process = Process::attach_by_pid(id)?;
            let (version, mem1) = identify(&process)?;
            Some(Game {
                process,
                version,
                mem1,
            })
        })
    })
}

/// Dolphin has the GameCube's memory as a 32 MiB read and write mapping. Another game's doesn't
/// count, nor does another region's version of this one, which has everything somewhere else.
fn find_mem1(process: &Process) -> Option<Address> {
    process.memory_ranges().find_map(|range| {
        let writable = MemoryRangeFlags::READ | MemoryRangeFlags::WRITE;
        let address = range.address().ok()?;
        (range.size().ok()? == MEM1_MAPPING
            && range.flags().ok()?.contains(writable)
            && GAMECUBE.matches(|at, bytes| read(process, Some(address), at, bytes)))
        .then_some(address)
    })
}

#[cfg(test)]
#[path = "memory_tests.rs"]
mod tests;
