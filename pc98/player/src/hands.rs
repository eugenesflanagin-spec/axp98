// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! What is held down: keys, mouse buttons and joysticks, by the person in front of the window and by a program at the
//! control socket. The machine sees both together. When one of them goes away, only his part is let go.

use pc98_contract::{
    engine::{Engine, PadState},
    keys::RELEASED,
};

/// Who holds something down.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Who {
    /// The person at the window, also through the panel.
    User,
    /// The program at the control socket.
    Control,
}

/// Something that happens to a key at a certain moment.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Later {
    at: u64,
    who: Who,
    key: u8,
    down: bool,
}

/// Everything that is held down.
#[derive(Debug, Clone, Default)]
pub struct Hands {
    keys: [Vec<u8>; 2],
    buttons: [u8; 2],
    pads: [[PadState; 2]; 2],
    later: Vec<Later>,
}

fn both(one: PadState, two: PadState) -> PadState {
    PadState {
        up: one.up || two.up,
        down: one.down || two.down,
        left: one.left || two.left,
        right: one.right || two.right,
        trigger1: one.trigger1 || two.trigger1,
        trigger2: one.trigger2 || two.trigger2,
    }
}

impl Hands {
    fn is_down(&self, key: u8) -> bool {
        self.keys.iter().any(|keys| keys.contains(&key))
    }

    fn move_key(&mut self, engine: &mut dyn Engine, who: Who, key: u8, down: bool) {
        let before = self.is_down(key);
        let keys = &mut self.keys[who as usize];
        keys.retain(|held| *held != key);
        if down {
            keys.push(key);
        }
        if self.is_down(key) != before {
            engine.key(if down { key } else { key | RELEASED });
        }
    }

    /// A key goes down or up now. What was planned for it by the same side is forgotten.
    pub fn key(&mut self, engine: &mut dyn Engine, who: Who, key: u8, down: bool) {
        self.later.retain(|later| (later.who, later.key) != (who, key));
        self.move_key(engine, who, key, down);
    }

    /// A key goes down, and up after `length` cycles. Several taps of one key follow each other.
    pub fn tap(&mut self, engine: &mut dyn Engine, who: Who, key: u8, now: u64, length: u64) {
        let same = |later: &&Later| (later.who, later.key) == (who, key);
        if let Some(last) = self.later.iter().filter(same).map(|later| later.at).max() {
            self.later.push(Later { at: last + length, who, key, down: true });
            self.later.push(Later { at: last + 2 * length, who, key, down: false });
        } else {
            self.move_key(engine, who, key, true);
            self.later.push(Later { at: now + length, who, key, down: false });
        }
    }

    /// True when the person at the window and the program hold nothing down.
    pub fn is_free(&self) -> bool {
        self.keys.iter().all(Vec::is_empty)
            && self.buttons == [0; 2]
            && self.pads.iter().flatten().all(|pad| *pad == PadState::default())
    }

    /// The time has jumped. Keys that were to go up later go up now.
    pub fn forget_plans(&mut self, engine: &mut dyn Engine) {
        for later in std::mem::take(&mut self.later) {
            if !later.down {
                self.move_key(engine, later.who, later.key, false);
            }
        }
    }

    /// The moment of the next planned change.
    pub fn next(&self) -> Option<u64> {
        self.later.iter().map(|later| later.at).min()
    }

    /// Does what was planned until now.
    pub fn catch_up(&mut self, engine: &mut dyn Engine, now: u64) {
        while let Some(at) = self.next().filter(|at| *at <= now) {
            let place = self.later.iter().position(|later| later.at == at).expect("it was found a moment ago");
            let later = self.later.remove(place);
            self.move_key(engine, later.who, later.key, later.down);
        }
    }

    /// The mouse moves, and exactly these buttons are down.
    pub fn mouse(&mut self, engine: &mut dyn Engine, who: Who, dx: i16, dy: i16, buttons: u8) {
        self.buttons[who as usize] = buttons;
        engine.mouse(dx, dy, self.buttons[0] | self.buttons[1]);
    }

    /// Exactly these parts of a joystick are pressed. The port is 1 or 2.
    pub fn pad(&mut self, engine: &mut dyn Engine, who: Who, port: u8, state: PadState) {
        let at = usize::from(port.clamp(1, 2) - 1);
        self.pads[who as usize][at] = state;
        engine.pad(port, both(self.pads[0][at], self.pads[1][at]));
    }

    /// One side lets go of everything except these keys, which are locked like CAPS.
    pub fn let_go(&mut self, engine: &mut dyn Engine, who: Who, keep: &[u8]) {
        self.later.retain(|later| later.who != who);
        for key in self.keys[who as usize].clone().into_iter().filter(|key| !keep.contains(key)) {
            self.move_key(engine, who, key, false);
        }
        if self.buttons[who as usize] != 0 {
            self.mouse(engine, who, 0, 0, 0);
        }
        for port in 1..=2 {
            if self.pads[who as usize][port - 1] != PadState::default() {
                self.pad(engine, who, port as u8, PadState::default());
            }
        }
    }

    /// Tells an engine that was set back to another state what is held down now. `then` was held down in that state.
    pub fn tell_again(&self, engine: &mut dyn Engine, then: &Self) {
        for key in then.keys.iter().flatten().filter(|key| !self.is_down(**key)) {
            engine.key(key | RELEASED);
        }
        for key in self.keys.iter().flatten().filter(|key| !then.is_down(**key)) {
            engine.key(*key);
        }
        engine.mouse(0, 0, self.buttons[0] | self.buttons[1]);
        for at in 0..2 {
            engine.pad(at as u8 + 1, both(self.pads[0][at], self.pads[1][at]));
        }
    }
}

#[cfg(test)]
mod tests {
    use pc98_contract::{
        job::{BootDevice, Job, Model, Title},
        pattern,
        roms::RomSet,
    };

    use super::*;

    /// The test pattern shows the last key that it heard on its text screen.
    fn engine() -> Box<dyn Engine> {
        let title = Title { id: "a".into(), name: "A".into(), app_id: "pc98run".into() };
        let job = Job::new(title, "/t".into(), Model::Pc9801Ra, BootDevice::Dos);
        pattern::build(&job.machine_job(48_000, Vec::new()), &RomSet::blank()).unwrap()
    }

    fn text(engine: &dyn Engine) -> String {
        let layer = engine.text().unwrap();
        layer.cells.iter().map(|cell| cell.word as u8 as char).collect()
    }

    #[test]
    fn a_key_is_up_only_when_both_have_let_go() {
        let (mut hands, mut engine) = (Hands::default(), engine());
        hands.key(&mut *engine, Who::User, 0x1D, true);
        hands.key(&mut *engine, Who::Control, 0x1D, true);
        let held = text(&*engine);
        hands.let_go(&mut *engine, Who::Control, &[]);
        assert_eq!(text(&*engine), held);
        assert!(hands.is_down(0x1D));
        hands.let_go(&mut *engine, Who::User, &[]);
        assert_ne!(text(&*engine), held);
        assert!(!hands.is_down(0x1D));
    }

    #[test]
    fn taps_follow_each_other() {
        let (mut hands, mut engine) = (Hands::default(), engine());
        hands.tap(&mut *engine, Who::Control, 0x1D, 100, 50);
        hands.tap(&mut *engine, Who::Control, 0x1D, 100, 50);
        let mut seen = Vec::new();
        while let Some(at) = hands.next() {
            hands.catch_up(&mut *engine, at);
            seen.push((at, hands.is_down(0x1D)));
        }
        assert_eq!(seen, [(150, false), (200, true), (250, false)]);
    }

    #[test]
    fn letting_go_forgets_the_taps() {
        let (mut hands, mut engine) = (Hands::default(), engine());
        hands.tap(&mut *engine, Who::Control, 0x1D, 0, 50);
        hands.let_go(&mut *engine, Who::Control, &[]);
        assert_eq!((hands.next(), hands.is_down(0x1D)), (None, false));
    }
}
