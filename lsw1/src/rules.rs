//! When to start, split and reset. These rules are the same for every version of the game, and
//! the same as in `../lsw1.asl`; `../scenarios.txt` runs through both.
//!
//! They come from the game's code. A chapter splits when the game requests its status screen, which
//! is when its outro freezes and the picture starts to wipe.

use asr::{
    settings::{gui::Title, Gui},
    timer::TimerState,
};

/// The rules are checked this many times a second.
pub(crate) const TICKS_PER_SECOND: u32 = 120;

#[derive(Gui)]
pub(crate) struct Settings {
    /// Start the timer
    _start: Title,
    /// When New Game is chosen
    ///
    /// For full runs: Any%, All Minikits, 100% and NG+. Loading a save doesn't start it.
    #[default = true]
    pub(crate) newgame: bool,
    /// When START is pressed on the intro text
    ///
    /// For single levels and Episode RTA.
    #[default = false]
    pub(crate) introtext: bool,
    /// When a level is entered from the Diner
    ///
    /// For full Free Play runs. Starts as the picture wipes to the level.
    #[default = false]
    pub(crate) freeplay: bool,
    /// When the podrace starts after its intro
    ///
    /// For Minikit Rush and True Jedi Rush, in Replay Story. Starts as the picture wipes to the
    /// track.
    #[default = false]
    pub(crate) rushstart: bool,

    /// Split (every chapter always does, as it goes to its status screen)
    _split: Title,
    /// On every room of the Any% route
    ///
    /// Each room splits once per visit to its chapter. Laps 2 and 3 of the podrace count as rooms.
    #[default = false]
    pub(crate) room: bool,
    /// On the Ruin wrong warps to the endings (NG+)
    ///
    /// The wrong warps from Ruin of the Jedi to the Episode I and II endings.
    #[default = false]
    pub(crate) ruinwarp: bool,

    /// End the run on
    _end: Title,
    /// Darth Maul's outro (Any%)
    ///
    /// Tick what your run ends on. An outro then splits as it starts, when you lose control, and
    /// not again at the status screen.
    #[default = true]
    pub(crate) maul: bool,
    /// Count Dooku's outro (NoCut + NoShips)
    #[default = false]
    pub(crate) dooku: bool,
    /// Darth Vader's outro (All Minikits)
    #[default = false]
    pub(crate) vader: bool,
    /// A New Hope's outro (All Levels, 100% NSR)
    #[default = false]
    pub(crate) anh: bool,
    /// Gunship Cavalry's outro (Minikit Rush, True Jedi Rush)
    #[default = false]
    pub(crate) rushend: bool,
    /// The last purchase in the shop (100%)
    ///
    /// Splits when every hint, character and extra that costs studs has been bought.
    #[default = false]
    pub(crate) shop: bool,

    /// Reset the timer
    _reset: Title,
    /// When returning to the title screen
    #[default = true]
    pub(crate) resetonmenu: bool,
    /// Only when New Game is chosen (NG+)
    ///
    /// For NG+, which goes through the title screen during the run. The title screen then doesn't
    /// reset; choosing New Game does, and starts the next run.
    #[default = false]
    pub(crate) ngplus: bool,
}

/// What the rules need to know about the game, the same for every version.
#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct State {
    /// The loaded level, as an index in the level table.
    pub(crate) level: i32,
    /// The level to load next, -1 for none. Held from the start of the fade out until the picture
    /// wipes to the new level.
    pub(crate) request: i32,
    /// The save slot in use, -1 for none. New Game clears it as it requests the Diner. Loading a
    /// save requests the Diner too, but keeps its slot.
    pub(crate) save_slot: i32,
    /// The door the player last came through, padded with zeros.
    pub(crate) door: [u8; 16],
    pub(crate) scene_playing: bool,
    /// Which cutscene is playing or, on GameCube, started last.
    pub(crate) scene: u32,
    /// Its index in the game's list of cutscenes, -1 for none.
    pub(crate) cutscene: i32,
    /// The seconds left of the fade out of a chapter's intro text. Stays at 1 until START is
    /// pressed.
    pub(crate) intro_text: f32,
    /// Whether everything in the Diner's shop has been bought.
    pub(crate) shop_empty: bool,
    /// The PC game's main loop. None on GameCube.
    pub(crate) game_loop: Option<Loop>,
}

/// Where the PC game is in its main loop. It loads a level, prepares it, then steps it a frame at a
/// time until there is a request or a restart and the picture has faded out.
#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct Loop {
    pub(crate) faded_out: bool,
    /// The level is to start over.
    pub(crate) restart: bool,
    /// The level has loaded and is being prepared.
    pub(crate) starting: bool,
    /// The level has had its first step.
    pub(crate) stepped: bool,
    /// The legal screens and the texts after them are up, or the game has only just started.
    pub(crate) boot_screens: bool,
    /// The level behind a chapter's intro text has loaded, so START can end the text.
    pub(crate) text_loaded: bool,
    /// The player went through a door before the room behind it had loaded, which stops the game,
    /// and the fade out with it.
    pub(crate) frozen: bool,
}

impl State {
    /// Whether the game loads, which stops Game Time: whenever it isn't playing a level. Two waits
    /// inside that count, because they aren't loads: the intro text from when START can end it until it has faded out, and the
    /// screens when the game starts.
    pub(crate) fn loading(&self) -> bool {
        let Some(game) = self.game_loop else {
            return false;
        };
        let leaving = (self.request != -1 || game.restart) && game.faded_out;
        let text_shown = self.intro_text > 0.0 && game.text_loaded;
        let booting = self.level == TITLE && !game.stepped && game.boot_screens;
        (game.frozen || leaving || game.starting || !game.stepped) && !text_shown && !booting
    }
}

/// The Diner and the title screen in the level table.
pub(crate) const DINER: i32 = 123;
const TITLE: i32 = 124;
/// How many seconds a chapter's intro text takes to fade out.
const INTRO_TEXT_FADE: f32 = 1.0;
/// The podrace's intro, and the first part of its track.
const PODRACE_INTRO: core::ops::RangeInclusive<i32> = PODRACE..=26;
const PODRACE_TRACK: i32 = 27;

/// Story chapters as level-table index ranges (the table at 0x801D68E0, 0xA8 bytes per
/// level): each runs from its `_Intro` to its `_Status` level. Room splits re-arm
/// whenever the loaded level moves to another chapter (or out of them, to the hub,
/// an ending or the title).
const CHAPTERS: &[(i32, i32)] = &[
    (NEGOTIATIONS, 6),
    (INVASION, 13),
    (ESCAPE, 22),
    (PODRACE, 32),
    (THEED, 43),
    (MAUL, 50),
    (KAMINO, 61),
    (FACTORY, 71),
    (72, 75), // Jedi Battle
    (GUNSHIP, 78),
    (DOOKU, 83),
    (DOGFIGHT, 87),
    (CHANCELLOR, 97),
    (98, 99), // Grievous
    (KASHYYYK, 104),
    (RUIN, 110),
    (VADER, 115),
    (119, 122), // Bonus
];
const NEGOTIATIONS: i32 = 0;
const INVASION: i32 = 7;
const ESCAPE: i32 = 14;
const PODRACE: i32 = 23;
const THEED: i32 = 33;
const MAUL: i32 = 44;
const KAMINO: i32 = 52;
const FACTORY: i32 = 62;
const GUNSHIP: i32 = 76;
const DOOKU: i32 = 79;
const DOGFIGHT: i32 = 86;
const CHANCELLOR: i32 = 88;
const KASHYYYK: i32 = 100;
const RUIN: i32 = 105;
const VADER: i32 = 111;

/// Story's outro levels, which lead only to their chapter's status screen: FailedNeg_Outro,
/// Gungan_Outro2, Rescue_Outro, PodRace_Outro1/2, Retake_Outro, Kamino_Outro1/2, Jedi_Outro,
/// Dooku_Outro and Cruiser_Outro1/2.
const OUTROS: &[i32] = &[5, 12, 21, 30, 31, 42, 59, 60, 74, DOOKU_OUTRO, 95, 96];
const DOOKU_OUTRO: i32 = 82;

/// The vehicle chapters. Unless Nocuts Noships skips status screens, it loads a level of one and
/// ends it at once, so its end only counts after this many seconds in the chapter. Really playing
/// one takes minutes.
const VEHICLES: &[i32] = &[PODRACE, GUNSHIP, DOGFIGHT];
const VEHICLE_MIN_SECONDS: u32 = 30;

/// The chapter (its first level index) a level belongs to.
fn chapter_of(level: i32) -> Option<i32> {
    CHAPTERS
        .iter()
        .find(|&&(first, last)| (first..=last).contains(&level))
        .map(|&(first, _)| first)
}

/// Whether this is a chapter's status screen. The game requests it when the outro ends or, for a
/// chapter without one and in Free Play, when the chapter's last level does.
fn is_status(level: i32) -> bool {
    CHAPTERS.iter().any(|&(_, status)| status == level)
}

#[derive(Clone, Copy, Debug)]
enum Trigger {
    /// The door string changes to this door, in the room's chapter.
    Enter(&'static [u8]),
    /// The door string changes away from this door, in the room's chapter.
    Leave(&'static [u8]),
    /// This level (a level-table index) loads. For rooms reached by more than one
    /// door or wrong warp, or whose door never shows up.
    Level(i32),
}

struct Room {
    chapter: i32,
    trigger: Trigger,
}

const fn enter(chapter: i32, door: &'static [u8]) -> Room {
    Room {
        chapter,
        trigger: Trigger::Enter(door),
    }
}
const fn leave(chapter: i32, door: &'static [u8]) -> Room {
    Room {
        chapter,
        trigger: Trigger::Leave(door),
    }
}
const fn level(chapter: i32, index: i32) -> Room {
    Room {
        chapter,
        trigger: Trigger::Level(index),
    }
}

/// Room splits, laid out for the Any% route only, each taken once per chapter visit.
/// Other routes and categories, or going back a room, can split at the wrong time.
/// Door names repeat between levels (`door_3`, `door_8`, ...), so door rooms only count
/// in their own chapter.
const ROOMS: &[Room] = &[
    enter(NEGOTIATIONS, b"door_to_hangar"),
    enter(INVASION, b"door_into_ruins1"),
    enter(INVASION, b"door_into_ruins2"),
    leave(INVASION, b"door_into_ruins2"), // wrong warp
    enter(INVASION, b"door_swamp"),       // normal
    enter(ESCAPE, b"RescueA_RescueB"),
    enter(ESCAPE, b"RescueB_RescueC"),
    enter(ESCAPE, b"RescueC_RescueE"),
    enter(THEED, b"retakeA_retakeB"),
    enter(THEED, b"retakeB_retakeD"),
    enter(THEED, b"retakeD_retakeE"),
    enter(THEED, b"retakeE_retakeF"),
    enter(THEED, b"Palace_Hangar"),
    enter(KAMINO, b"door1in"),
    enter(KAMINO, b"door10out"),
    leave(KAMINO, b"door10out"),
    enter(KAMINO, b"door2corr"),
    enter(KAMINO, b"door_bossout"),
    enter(FACTORY, b"door_4"),
    enter(FACTORY, b"door_3in"),
    enter(FACTORY, b"door_5in"),
    enter(FACTORY, b"door_6in"),
    enter(FACTORY, b"door_8out"),
    enter(GUNSHIP, b"GunshipA_mid"),
    enter(GUNSHIP, b"GunshipA_B"),
    enter(DOOKU, b"door_main_in"),
    enter(CHANCELLOR, b"door_grev"),
    // Rooms 3 to 7 (Cruiser_B to Cruiser_F), normal or wrong warp.
    level(CHANCELLOR, 89),
    level(CHANCELLOR, 90),
    level(CHANCELLOR, 91),
    level(CHANCELLOR, 92),
    level(CHANCELLOR, 93),
    enter(KASHYYYK, b"door_to_beach"),
    enter(KASHYYYK, b"door_to_swamp"),
    enter(KASHYYYK, b"door_to_forest"),
    enter(RUIN, b"door_to_inside"),
    level(RUIN, 109), // Temple_C, normal or wrong warp
    enter(RUIN, b"door_to_control"),
    // Vader_B and Vader_C: the first door reads empty and the second has none.
    level(VADER, 113),
    level(VADER, 114),
    enter(VADER, b"door_fight"),
    enter(MAUL, b"door_2"),
    enter(MAUL, b"door_3"),
    // Maul_E, through door_17 or the wrong warp. Backing out of a failed wrong warp
    // only clears door_3 and stays in Maul_D, so it doesn't split.
    level(MAUL, 48),
    enter(MAUL, b"door_8"),
];

// One `Engine::taken` bit per room.
const _: () = assert!(ROOMS.len() <= 64);

/// The podrace lap door: its first two crossings (laps 1 to 2 and 2 to 3) are room
/// splits; the third rolls straight into the outro.
const PODRACE_LAP: &[u8] = b"door_B";
const PODRACE_LAP_SPLITS: u8 = 2;

/// The outros that are cutscenes in their chapter's last level, in the game's list of cutscenes.
/// Darth Vader's is another one if the players are a certain pair of characters.
const MAUL_END: &[i32] = &[37]; // ep1_darthmaul_outro
const VADER_END: &[i32] = &[89, 90]; // ep3_darthvader_outro1, ep3_darthvader_outro2
const ANH_END: &[i32] = &[95]; // ep4_episode_outro
const GUNSHIP_END: &[i32] = &[59]; // ep2_gunshipcavalry_outro

/// The wrong warps to the Episode I and II endings leave Ruin through this door, and the door they
/// go to has no name.
const RUIN_WARP_DOOR: &[u8] = b"door_to_archive";

/// The last few values something had. Podrace's co-op rollback puts back the game's memory
/// from a few frames earlier and plays them again, so reading it from outside can show a
/// change, its undoing and the change again within a fraction of a second.
struct Recent<T>([Option<(T, u32)>; 4]);

impl<T> Default for Recent<T> {
    fn default() -> Self {
        Self([const { None }; 4])
    }
}

impl<T: Copy + PartialEq> Recent<T> {
    /// Notes this sample's value, and says whether it was already the value within the last
    /// second: then it is no change, or only a rollback's.
    fn had(&mut self, value: T) -> bool {
        for slot in &mut self.0 {
            *slot = slot
                .map(|(value, age)| (value, age + 1))
                .filter(|&(_, age)| age <= TICKS_PER_SECOND);
        }
        if let Some((_, age)) = self.0.iter_mut().flatten().find(|(v, _)| *v == value) {
            *age = 0;
            return true;
        }
        let oldest = self
            .0
            .iter_mut()
            .max_by_key(|slot| slot.map_or(u32::MAX, |(_, age)| age));
        if let Some(slot) = oldest {
            *slot = Some((value, 0));
        }
        false
    }

    /// Which of these was the value within the last second.
    fn any_of(&self, values: &[T]) -> Option<T> {
        self.0
            .iter()
            .flatten()
            .map(|&(value, _)| value)
            .find(|value| values.contains(value))
    }
}

/// Recent values of everything a split waits for a change of.
#[derive(Default)]
struct History {
    level: Recent<i32>,
    request: Recent<i32>,
    door: Recent<[u8; 16]>,
    scene: Recent<(bool, u32)>,
    shop_empty: Recent<bool>,
}

impl History {
    /// The last state as the rules should see it, without changes that a rollback replayed. On PC
    /// this also hides that the game clears the current cutscene for a moment every frame.
    fn before(&mut self, old: State, current: &State) -> State {
        let mut old = old;
        if self.level.had(current.level) {
            old.level = current.level;
        }
        if self.request.had(current.request) {
            old.request = current.request;
        }
        if self.door.had(current.door) {
            old.door = current.door;
        }
        if self.scene.had((current.scene_playing, current.scene)) {
            old.scene_playing = current.scene_playing;
            old.scene = current.scene;
        }
        if self.shop_empty.had(current.shop_empty) {
            old.shop_empty = current.shop_empty;
        }
        old
    }
}

#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Action {
    Start,
    Reset,
    /// Reset, then start the next run at once.
    Restart,
    Split,
}

pub(crate) struct Engine {
    last: Option<State>,
    history: History,
    /// Room splits taken in this visit to the chapter, one bit per `ROOMS` entry.
    taken: u64,
    /// Podrace lap door crossings in this visit.
    laps: u8,
    /// The chapter whose end has split in this visit. Its outro and its status screen come after
    /// each other, and only the first that splits counts.
    ended: Option<i32>,
    /// The level the game is leaving, until the picture wipes to the new one.
    leaving: Option<i32>,
    /// How many ticks the loaded level has been in its chapter. The highest number if the game was
    /// already there when it was found.
    in_chapter: u32,
}

impl Default for Engine {
    fn default() -> Self {
        Self {
            last: None,
            history: History::default(),
            taken: 0,
            laps: 0,
            ended: None,
            leaving: None,
            in_chapter: u32::MAX,
        }
    }
}

impl Engine {
    /// Takes the next sample of the game, and says what the timer should do.
    pub(crate) fn step(&mut self, s: &Settings, phase: TimerState, cur: State) -> Option<Action> {
        let last = self.last.replace(cur);
        let old = self.history.before(last.unwrap_or(cur), &cur);
        let last = last?;
        let (old, cur) = (&old, &cur);

        let skipped = self.skipped_outro(old, cur);
        let chapter = chapter_of(cur.level);
        self.in_chapter = if chapter_of(last.level) == chapter {
            self.in_chapter.saturating_add(1)
        } else {
            0
        };
        if chapter_of(old.level) != chapter {
            self.taken = 0;
            self.laps = 0;
            if self.ended != chapter {
                self.ended = None;
            }
        }

        let new_game = cur.level == TITLE
            && old.request != DINER
            && cur.request == DINER
            && cur.save_slot == -1;
        // The picture wipes to a level.
        let from = self.wiped_from(old, cur);
        let entered = from == Some(DINER) && chapter.is_some();
        // Later laps come from the other parts of the track.
        let race_started =
            from.is_some_and(|from| PODRACE_INTRO.contains(&from)) && cur.level == PODRACE_TRACK;
        // START is pressed on a chapter's intro text.
        let text_left = old.intro_text == INTRO_TEXT_FADE && cur.intro_text < INTRO_TEXT_FADE;
        let start = (s.newgame && new_game)
            || (s.introtext && text_left)
            || (s.freeplay && entered)
            || (s.rushstart && race_started);
        let reset = if s.ngplus {
            new_game
        } else {
            s.resetonmenu && cur.request == TITLE
        };

        match phase {
            TimerState::NotRunning => start.then_some(Action::Start),
            // A finished NG+ run also resets on the next New Game.
            TimerState::Ended if !s.ngplus => None,
            TimerState::Running | TimerState::Paused | TimerState::Ended if reset => {
                Some(if start {
                    Action::Restart
                } else {
                    Action::Reset
                })
            }
            TimerState::Running => (skipped || self.split(s, old, cur)).then_some(Action::Split),
            _ => None,
        }
    }

    /// Which level the picture wipes from, on the tick it does. The game waits for that before it
    /// takes the request away.
    fn wiped_from(&mut self, old: &State, cur: &State) -> Option<i32> {
        if old.level != cur.level {
            self.leaving = Some(old.level);
        }
        if cur.request == -1 {
            self.leaving.take()
        } else {
            None
        }
    }

    /// Nocuts Noships can skip status screens. It then goes from a chapter's last level to the next
    /// chapter or the Diner when the game requests the outro, which never loads, so this is where
    /// the chapter ends. If a request for its status screen is seen after this, that doesn't count
    /// again.
    fn skipped_outro(&mut self, old: &State, cur: &State) -> bool {
        if old.level == cur.level
            || [old.level, cur.level]
                .iter()
                .any(|level| OUTROS.contains(level))
        {
            return false;
        }
        let Some(outro) = self.history.request.any_of(OUTROS) else {
            return false;
        };
        let first = self.ended != chapter_of(outro);
        self.ended = chapter_of(outro);
        first
    }

    fn split(&mut self, s: &Settings, old: &State, cur: &State) -> bool {
        let requested = cur.request != old.request;
        let ending = is_status(cur.request) || (s.dooku && cur.request == DOOKU_OUTRO);
        if requested && ending && self.end(cur, chapter_of(cur.request)) {
            return true;
        }
        if s.shop && cur.level == DINER && cur.shop_empty && !old.shop_empty {
            return true;
        }
        if s.room && self.room(old, cur) {
            return true;
        }
        let outro = [
            (s.maul, MAUL_END),
            (s.vader, VADER_END),
            (s.anh, ANH_END),
            (s.rushend, GUNSHIP_END),
        ]
        .iter()
        .any(|(on, scenes)| *on && scenes.contains(&cur.cutscene));
        if outro && scene_started(old, cur) && self.end(cur, chapter_of(cur.level)) {
            return true;
        }
        // The game also forgets the door when it loads the status screen, after the chapter ended.
        s.ruinwarp
            && self.ended != Some(RUIN)
            && door_is(&old.door, RUIN_WARP_DOOR)
            && door_is(&cur.door, b"")
            && ![DINER, TITLE].contains(&cur.request)
    }

    /// Ends this chapter, and says whether that splits: not if it already ended in this visit, nor
    /// if it is a vehicle chapter that Nocuts Noships skips.
    fn end(&mut self, cur: &State, chapter: Option<i32>) -> bool {
        let first = chapter.is_some() && self.ended != chapter;
        self.ended = chapter;
        let played = chapter_of(cur.level) == chapter
            && self.in_chapter >= VEHICLE_MIN_SECONDS * TICKS_PER_SECOND;
        first && (played || !chapter.is_some_and(|chapter| VEHICLES.contains(&chapter)))
    }

    fn room(&mut self, old: &State, cur: &State) -> bool {
        if chapter_of(cur.level) == Some(PODRACE)
            && old.door != cur.door
            && door_is(&cur.door, PODRACE_LAP)
        {
            self.laps = self.laps.saturating_add(1);
            if self.laps <= PODRACE_LAP_SPLITS {
                return true;
            }
        }
        for (i, room) in ROOMS.iter().enumerate() {
            if self.taken & (1 << i) == 0 && room_reached(room, old, cur) {
                self.taken |= 1 << i;
                return true;
            }
        }
        false
    }
}

/// A cutscene started since the last tick. Nocuts Noships ends one on its first frame, so it may
/// never be seen playing; the pointer to it still changes.
fn scene_started(old: &State, cur: &State) -> bool {
    (cur.scene != old.scene && cur.scene != 0) || (!old.scene_playing && cur.scene_playing)
}

fn door_is(door: &[u8; 16], name: &[u8]) -> bool {
    let len = door.iter().position(|&byte| byte == 0).unwrap_or(16);
    &door[..len] == name
}

fn room_reached(room: &Room, old: &State, cur: &State) -> bool {
    // The door changes before the next room's level loads; the request covers a door that leads
    // into the chapter.
    let here = [cur.level, cur.request]
        .map(chapter_of)
        .contains(&Some(room.chapter));
    let moved = old.door != cur.door;
    match room.trigger {
        Trigger::Enter(door) => here && moved && door_is(&cur.door, door),
        Trigger::Leave(door) => here && moved && door_is(&old.door, door),
        Trigger::Level(level) => cur.level == level && old.level != level,
    }
}

#[cfg(test)]
#[path = "rules_tests.rs"]
mod tests;
