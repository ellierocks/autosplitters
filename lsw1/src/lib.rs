//! LEGO Star Wars: The Video Game autosplitter for every version runners use: the retail PC
//! game (patch 2), the Japanese PC game, and the GameCube game in Dolphin. Podrace runs the last
//! two. Kept in step with `lsw1.asl`, the same splitter for desktop LiveSplit.
//!
//! The versions share their level numbers, door names and cutscene list, so `rules` is the same
//! for all of them and only `memory` knows which one is running.
#![no_std]

#[cfg(test)]
extern crate std;

mod memory;
mod rules;

use asr::{
    future::next_tick,
    settings::Gui,
    timer::{self, TimerState},
};
use rules::{Action, Engine, Settings, TICKS_PER_SECOND};

/// How many seconds closing the PC game can stop Game Time for. Without a limit it would be a break
/// that isn't timed.
const MAX_RESTART: u32 = 10;
/// How often a closed PC game is looked for, each second.
const RESTART_RATE: u32 = 10;

asr::async_main!(stable);
asr::panic_handler!();

async fn main() {
    let mut settings = Settings::register();
    // Looking for the game is slow while Dolphin runs another one, but once a PC game has closed, its
    // next start has to be found before its first screen.
    let mut restart_ticks = 0u32;
    loop {
        let game = loop {
            asr::set_tick_rate(if restart_ticks > 0 {
                RESTART_RATE.into()
            } else {
                1.0
            });
            if let Some(game) = memory::attach() {
                break game;
            }
            next_tick().await;
            if restart_ticks == 1 {
                time_game(false, true);
            }
            restart_ticks = restart_ticks.saturating_sub(1);
        };
        restart_ticks = 0;
        asr::print_message(game.name());
        asr::set_tick_rate(TICKS_PER_SECOND.into());
        let mut engine = Engine::default();
        let mut timed = false;

        while game.process.is_open() {
            settings.update();
            if let Some(state) = game.poll() {
                let action = engine.step(&settings, timer::state(), state);
                match action {
                    Some(Action::Start) => timer::start(),
                    Some(Action::Reset) => timer::reset(),
                    Some(Action::Restart) => {
                        timer::reset();
                        timer::start();
                    }
                    Some(Action::Split) => timer::split(),
                    None => {}
                }
                let new_run = matches!(action, Some(Action::Start | Action::Restart));
                timed = time_game(state.loading(), timed && !new_run);
            } else if !game.is_there() {
                // Emulation stopped: look for the game again.
                break;
            }
            next_tick().await;
        }
        if game.is_pc() {
            // Closing the game and starting it again is a load, until its first screen.
            time_game(true, timed);
            restart_ticks = MAX_RESTART * RESTART_RATE;
        }
    }
}

/// Stops Game Time during loads. `timed` is whether it already runs in this attempt, and so is the
/// result.
fn time_game(loading: bool, timed: bool) -> bool {
    if timer::state() == TimerState::NotRunning {
        return false;
    }
    if !timed {
        // Game Time only exists once it has been stopped and has gone on.
        timer::pause_game_time();
        timer::resume_game_time();
    }
    if loading {
        timer::pause_game_time();
    } else {
        timer::resume_game_time();
    }
    true
}
