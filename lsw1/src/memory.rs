//! Finds the game and reads it. `../addresses.md` has the evidence for each address.

use asr::{Address, MemoryRangeFlags, Process};
use core::mem::MaybeUninit;

use crate::rules::State;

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
    /// Points to the podrace's state while its track is loaded.
    pub(crate) podrace: u32,
    /// The seconds left before the race starts, in the podrace's state.
    pub(crate) countdown: u32,
    /// The level table. Only the PC versions are told apart by it.
    pub(crate) levels: u32,
}

pub(crate) const GAMECUBE: Version = Version {
    name: "LEGO Star Wars (GameCube)",
    big_endian: true,
    level: 0x804093AC,
    save_slot: 0x80408234,
    door: 0x801DC964,
    scene: 0x8040AFAC,
    cutscenes: 0x801DF4E0,
    podrace: 0x80409C94,
    countdown: 0xB000,
    levels: 0x801D68EC,
};
pub(crate) const PATCH_2: Version = Version {
    name: "LEGO Star Wars (PC, patch 2)",
    big_endian: false,
    level: 0x771444,
    save_slot: 0x77C244,
    door: 0x79B0E0,
    scene: 0x32DCA68,
    cutscenes: 0x7687A0,
    podrace: 0x79C50C,
    countdown: 0xAF80,
    levels: 0x76C0E8,
};
pub(crate) const JAPANESE: Version = Version {
    name: "LEGO Star Wars (PC, Japanese)",
    big_endian: false,
    level: 0x772434,
    save_slot: 0x77BE74,
    door: 0x7993A0,
    scene: 0x32A02E8,
    cutscenes: 0x7697A0,
    podrace: 0x79A7C8,
    countdown: 0xAF80,
    levels: 0x76D0D8,
};

const CUTSCENE_COUNT: u32 = 96;
const CUTSCENE_SIZE: u32 = 0x40;
const LEVEL_SIZE: u32 = 0xA8;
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
/// At 0x1C in a GameCube game's memory.
const GAMECUBE_MAGIC: [u8; 4] = [0xC2, 0x33, 0x9F, 0x3D];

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
        let [level, request] = pair(self.level)?;
        let [scene_playing, scene] = pair(self.scene)?;
        // A pointer that isn't set yet, or is left over, is no cutscene and no countdown.
        let cutscene = || {
            let header = word(scene.checked_add(8)?)?.checked_sub(self.cutscenes)?;
            let index = header / CUTSCENE_SIZE;
            (header % CUTSCENE_SIZE == 0 && index < CUTSCENE_COUNT).then_some(index as i32)
        };
        let countdown = || word(word(self.podrace)?.checked_add(self.countdown)?);
        let mut door = [0; 16];
        read(self.door, &mut door)?;
        // Only the name counts, not what an earlier, longer one left after it.
        if let Some(end) = door.iter().position(|&byte| byte == 0) {
            door[end..].fill(0);
        }
        Some(State {
            level: level as i32,
            request: request as i32,
            // After the request, as New Game sets it just after that.
            save_slot: word(self.save_slot)? as i32,
            door,
            scene_playing: scene_playing != 0,
            scene,
            cutscene: cutscene().unwrap_or(-1),
            countdown: countdown().map_or(0.0, f32::from_bits),
        })
    }

    fn word(&self, bytes: [u8; 4]) -> u32 {
        if self.big_endian {
            u32::from_be_bytes(bytes)
        } else {
            u32::from_le_bytes(bytes)
        }
    }

    /// Whether this PC version is the one running.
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

    pub(crate) fn poll(&self) -> Option<State> {
        self.version
            .state(|address, bytes| read(&self.process, self.mem1, address, bytes))
    }

    /// Whether the game is still where it was found.
    pub(crate) fn is_there(&self) -> bool {
        match self.mem1 {
            Some(mem1) => is_mem1(&self.process, mem1),
            None => self.process.is_open(),
        }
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

/// Dolphin has the GameCube's memory as a 32 MiB read and write mapping.
fn find_mem1(process: &Process) -> Option<Address> {
    process.memory_ranges().find_map(|range| {
        let writable = MemoryRangeFlags::READ | MemoryRangeFlags::WRITE;
        let address = range.address().ok()?;
        (range.size().ok()? == MEM1_MAPPING
            && range.flags().ok()?.contains(writable)
            && is_mem1(process, address))
        .then_some(address)
    })
}

fn is_mem1(process: &Process, address: Address) -> bool {
    process
        .read::<[u8; 4]>(address + 0x1C)
        .is_ok_and(|magic| magic == GAMECUBE_MAGIC)
}

#[cfg(test)]
#[path = "memory_tests.rs"]
mod tests;
