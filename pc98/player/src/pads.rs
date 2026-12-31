// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Controllers: the joystick port of the PC-98, or keys.

use std::collections::BTreeMap;

use pc98_contract::{engine::PadState, job::PadMode, keys};
use pc98_present::sdl3::gamepad::{Gamepad, GamepadAxis, GamepadButton};

use crate::panel;

/// A stick counts as pressed from here on, and until it comes back behind the second value.
const PRESSED: i16 = 16_000;
const FREE: i16 = 11_000;

/// Buttons by the names that SDL gives them, which the job uses.
fn name(button: GamepadButton) -> Option<&'static str> {
    use GamepadButton as B;
    Some(match button {
        B::South => "a",
        B::East => "b",
        B::West => "x",
        B::North => "y",
        B::Back => "back",
        B::Guide => "guide",
        B::Start => "start",
        B::LeftStick => "leftstick",
        B::RightStick => "rightstick",
        B::LeftShoulder => "leftshoulder",
        B::RightShoulder => "rightshoulder",
        B::DpadUp => "dpup",
        B::DpadDown => "dpdown",
        B::DpadLeft => "dpleft",
        B::DpadRight => "dpright",
        B::Unknown => return None,
    })
}

/// The keys of a controller when the job names none.
const USUAL_KEYS: [(&str, &str); 10] = [
    ("dpup", "up"),
    ("dpdown", "down"),
    ("dpleft", "left"),
    ("dpright", "right"),
    ("a", "space"),
    ("b", "esc"),
    ("x", "return"),
    ("y", "shift"),
    ("start", "return"),
    ("back", "esc"),
];

/// What a controller did.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Act {
    /// The joystick at this port has a new state.
    Joystick(u8, PadState),
    /// A key goes down or up.
    Key(u8, bool),
    /// The button that opens and closes the panel.
    Guide,
    /// Something for the panel.
    Panel(panel::Pad),
}

/// One controller without the device behind it.
#[derive(Debug, Clone, Default)]
struct Controls {
    /// Names of the buttons that are down.
    down: Vec<&'static str>,
    /// Up, down, left, right by the stick.
    stick: [bool; 4],
}

const WAYS: [&str; 4] = ["dpup", "dpdown", "dpleft", "dpright"];

impl Controls {
    fn is_down(&self, name: &str) -> bool {
        self.down.contains(&name) || WAYS.iter().position(|way| *way == name).is_some_and(|way| self.stick[way])
    }

    fn joystick(&self) -> PadState {
        PadState {
            up: self.is_down("dpup"),
            down: self.is_down("dpdown"),
            left: self.is_down("dpleft"),
            right: self.is_down("dpright"),
            trigger1: self.is_down("a") || self.is_down("x"),
            trigger2: self.is_down("b") || self.is_down("y"),
        }
    }

    /// Moves the stick. Returns the directions that have changed.
    fn tilt(&mut self, axis: GamepadAxis, value: i16) -> Vec<(&'static str, bool)> {
        let (back, forth) = match axis {
            GamepadAxis::LeftX => (2, 3),
            GamepadAxis::LeftY => (0, 1),
            _ => return Vec::new(),
        };
        let mut changed = Vec::new();
        for (way, value) in [(back, value.saturating_neg()), (forth, value)] {
            let before = self.is_down(WAYS[way]);
            self.stick[way] = value > if self.stick[way] { FREE } else { PRESSED };
            if self.is_down(WAYS[way]) != before {
                changed.push((WAYS[way], !before));
            }
        }
        changed
    }
}

/// All controllers. The first one is the joystick at port 1, the second one that at port 2.
#[derive(Default)]
pub struct Pads {
    list: Vec<(Option<Gamepad>, u32, Controls)>,
    keys: BTreeMap<String, u8>,
}

impl Pads {
    /// With the keys of the job for [`PadMode::Keys`].
    pub fn new(keys_of_job: &BTreeMap<String, u8>) -> Self {
        let keys = if keys_of_job.is_empty() {
            USUAL_KEYS.iter().filter_map(|(button, key)| Some(((*button).to_owned(), keys::code(key)?))).collect()
        } else {
            keys_of_job.clone()
        };
        Self { list: Vec::new(), keys }
    }

    /// A controller was connected.
    pub fn add(&mut self, pad: Gamepad) {
        let id = pad.instance_id();
        self.list.push((Some(pad), id, Controls::default()));
    }

    /// Names for the panel.
    pub fn names(&self) -> Vec<String> {
        self.list.iter().flat_map(|(pad, ..)| pad).map(Gamepad::name).collect()
    }

    /// A controller is gone. What it held down is let go.
    pub fn remove(&mut self, id: u32, mode: PadMode) -> Vec<Act> {
        let Some(at) = self.list.iter().position(|(_, known, _)| *known == id) else { return Vec::new() };
        let mut acts = self.let_go(at, mode);
        self.list.remove(at);
        // The others may have another port now.
        if mode == PadMode::Joystick && at < 2 {
            acts = (0..2).map(|port| Act::Joystick(port as u8 + 1, self.state(port))).collect();
        }
        acts
    }

    fn state(&self, at: usize) -> PadState {
        self.list.get(at).map(|(.., controls)| controls.joystick()).unwrap_or_default()
    }

    fn let_go(&mut self, at: usize, mode: PadMode) -> Vec<Act> {
        let down: Vec<_> = WAYS
            .into_iter()
            .chain(USUAL_KEYS.iter().map(|(button, _)| *button))
            .chain(["guide", "leftstick", "rightstick", "leftshoulder", "rightshoulder"])
            .filter(|name| self.list[at].2.is_down(name))
            .collect();
        self.list[at].2 = Controls::default();
        match mode {
            PadMode::Joystick if at < 2 && !down.is_empty() => vec![Act::Joystick(at as u8 + 1, PadState::default())],
            PadMode::Keys => {
                let mut keys: Vec<_> = down.iter().filter_map(|name| self.keys.get(*name)).collect();
                keys.sort_unstable();
                keys.dedup();
                keys.into_iter().map(|key| Act::Key(*key, false)).collect()
            }
            _ => Vec::new(),
        }
    }

    /// Lets everything go, for example when the panel opens. The user has to press it again.
    pub fn let_all_go(&mut self, mode: PadMode) -> Vec<Act> {
        (0..self.list.len()).flat_map(|at| self.let_go(at, mode)).collect()
    }

    fn changed(&self, at: usize, name: &str, down: bool, mode: PadMode, for_panel: bool) -> Vec<Act> {
        if name == "guide" {
            return if down { vec![Act::Guide] } else { Vec::new() };
        }
        if for_panel {
            let act = match name {
                "dpup" => panel::Pad::Up,
                "dpdown" => panel::Pad::Down,
                "dpleft" => panel::Pad::Left,
                "dpright" => panel::Pad::Right,
                "a" => panel::Pad::Go,
                "b" => panel::Pad::Back,
                "x" => panel::Pad::Other,
                "leftshoulder" | "rightshoulder" => panel::Pad::Drive,
                _ => return Vec::new(),
            };
            return if down { vec![Act::Panel(act)] } else { Vec::new() };
        }
        match mode {
            PadMode::Joystick if at < 2 => vec![Act::Joystick(at as u8 + 1, self.state(at))],
            PadMode::Keys => {
                let Some(key) = self.keys.get(name) else { return Vec::new() };
                // Another button may still hold the same key.
                let held = self.keys.iter().any(|(other, code)| {
                    code == key && other != name && self.list.iter().any(|(.., controls)| controls.is_down(other))
                });
                if held { Vec::new() } else { vec![Act::Key(*key, down)] }
            }
            _ => Vec::new(),
        }
    }

    /// A button goes down or up.
    pub fn button(&mut self, id: u32, button: GamepadButton, down: bool, mode: PadMode, for_panel: bool) -> Vec<Act> {
        let Some(at) = self.list.iter().position(|(_, known, _)| *known == id) else { return Vec::new() };
        let Some(name) = name(button) else { return Vec::new() };
        let controls = &mut self.list[at].2;
        let before = controls.is_down(name);
        controls.down.retain(|known| *known != name);
        if down {
            controls.down.push(name);
        }
        if controls.is_down(name) == before {
            return Vec::new();
        }
        self.changed(at, name, down, mode, for_panel)
    }

    /// A stick moves.
    pub fn axis(&mut self, id: u32, axis: GamepadAxis, value: i16, mode: PadMode, for_panel: bool) -> Vec<Act> {
        let Some(at) = self.list.iter().position(|(_, known, _)| *known == id) else { return Vec::new() };
        let changed = self.list[at].2.tilt(axis, value);
        changed.into_iter().flat_map(|(name, down)| self.changed(at, name, down, mode, for_panel)).collect()
    }
}

#[cfg(test)]
mod tests {
    use pc98_contract::job::PAD_BUTTONS;

    use super::*;

    fn pads(count: u32) -> Pads {
        let mut pads = Pads::new(&BTreeMap::new());
        pads.list = (1..=count).map(|id| (None, id, Controls::default())).collect();
        pads
    }

    fn key(name: &str) -> u8 {
        keys::code(name).unwrap()
    }

    #[test]
    fn the_names_are_those_of_the_contract() {
        use GamepadButton as B;
        for button in [B::South, B::Guide, B::LeftStick, B::RightShoulder, B::DpadRight] {
            assert!(PAD_BUTTONS.contains(&name(button).unwrap()));
        }
        assert!(USUAL_KEYS.iter().all(|(button, key)| PAD_BUTTONS.contains(button) && keys::code(key).is_some()));
    }

    #[test]
    fn stick_and_cross_are_one() {
        let mut pads = pads(2);
        let left = PadState { left: true, ..PadState::default() };
        let act = |pads: &mut Pads, value| pads.axis(2, GamepadAxis::LeftX, value, PadMode::Joystick, false);
        assert_eq!(act(&mut pads, -20_000), [Act::Joystick(2, left)]);
        assert_eq!(act(&mut pads, -12_000), []);
        assert_eq!(pads.button(2, GamepadButton::DpadLeft, true, PadMode::Joystick, false), []);
        assert_eq!(act(&mut pads, 0), []);
        assert_eq!(
            pads.button(2, GamepadButton::DpadLeft, false, PadMode::Joystick, false),
            [Act::Joystick(2, PadState::default())]
        );
        assert_eq!(act(&mut pads, i16::MIN), [Act::Joystick(2, left)]);
    }

    #[test]
    fn keys_of_a_controller() {
        let mut pads = pads(1);
        let mut press = |button, down| pads.button(1, button, down, PadMode::Keys, false);
        assert_eq!(press(GamepadButton::South, true), [Act::Key(key("space"), true)]);
        // Two buttons for one key.
        assert_eq!(press(GamepadButton::West, true), [Act::Key(key("return"), true)]);
        assert_eq!(press(GamepadButton::Start, true), []);
        assert_eq!(press(GamepadButton::West, false), []);
        assert_eq!(press(GamepadButton::Start, false), [Act::Key(key("return"), false)]);
        assert_eq!(pads.let_all_go(PadMode::Keys), [Act::Key(key("space"), false)]);
    }

    #[test]
    fn a_controller_that_is_pulled_out_lets_go() {
        let mut pads = pads(2);
        pads.button(1, GamepadButton::South, true, PadMode::Joystick, false);
        pads.button(2, GamepadButton::East, true, PadMode::Joystick, false);
        let second = PadState { trigger2: true, ..PadState::default() };
        assert_eq!(
            pads.remove(1, PadMode::Joystick),
            [Act::Joystick(1, second), Act::Joystick(2, PadState::default())]
        );
    }

    #[test]
    fn the_panel_gets_its_buttons() {
        let mut pads = pads(1);
        let mut press = |button| pads.button(1, button, true, PadMode::Off, true);
        assert_eq!(press(GamepadButton::Guide), [Act::Guide]);
        assert_eq!(press(GamepadButton::DpadDown), [Act::Panel(panel::Pad::Down)]);
        assert_eq!(press(GamepadButton::North), []);
    }
}
