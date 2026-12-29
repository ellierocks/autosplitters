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
    future::{next_tick, retry},
    settings::Gui,
    timer,
};
use rules::{Action, Engine, Settings, TICKS_PER_SECOND};

asr::async_main!(stable);
asr::panic_handler!();

async fn main() {
    let mut settings = Settings::register();
    loop {
        asr::set_tick_rate(1.0);
        let game = retry(memory::attach).await;
        asr::print_message(game.name());
        asr::set_tick_rate(TICKS_PER_SECOND.into());
        let mut engine = Engine::default();

        while game.process.is_open() {
            settings.update();
            if let Some(state) = game.poll() {
                match engine.step(&settings, timer::state(), state) {
                    Some(Action::Start) => timer::start(),
                    Some(Action::Reset) => timer::reset(),
                    Some(Action::Restart) => {
                        timer::reset();
                        timer::start();
                    }
                    Some(Action::Split) => timer::split(),
                    None => {}
                }
            } else if !game.is_there() {
                // Emulation stopped: look for the game again.
                break;
            }
            next_tick().await;
        }
    }
}
