// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The panel together with a machine: a window program without a window, as small as it can be, with the test-pattern
//! engine. It shows how `pc98play` uses the panel, and that a disk change through the panel loses nothing.

use std::collections::{BTreeMap, BTreeSet};

use pc98_contract::{
    control::{Command, DiskSize, DriveState, KeyAction, Medium, Setting},
    engine::{Disk, Drive, Engine, EngineError, ErrorKind, ImageKind},
    job::Job,
    keys, pattern,
    roms::RomSet,
};
use pc98_panel::{DiskFact, Fit, Image, Input, Inside, Key, Lang, Outcome, Panel, Trouble, screen};

mod common;

struct Window {
    engine: Box<dyn Engine>,
    panel: Panel,
    /// The files of the disks, by their numbers.
    files: BTreeMap<u32, Vec<u8>>,
    /// The files that cannot be written, as when a drive is full.
    broken: BTreeSet<u32>,
    copied: String,
    ended: bool,
    font: Vec<u8>,
}

impl Window {
    fn new() -> Self {
        let job = Job::from_json(include_bytes!("../../contract/examples/job-floppies.json")).unwrap();
        let mut roms = RomSet::blank();
        roms.font = common::made_up_font();
        let files: BTreeMap<_, _> = (1..=3).map(|number| (number, vec![0; 1024])).collect();
        let disks = vec![disk(Drive::Fdd1, &files[&1], false), disk(Drive::Fdd2, &files[&2], false)];
        let engine = pattern::build(&job.machine_job(48_000, disks), &roms).unwrap();

        let mut facts = common::facts(Lang::En);
        facts.disks.truncate(3);
        facts.disks.iter_mut().for_each(|disk| disk.protect = false);
        facts.last_read = None;
        facts.screen = None;
        facts.engine = engine.name();
        facts.mhz = engine.cpu_hz() / 1e6;
        facts.picture_hz = engine.picture_hz();
        let panel = Panel::new(facts);
        let font = roms.font;
        Self { engine, panel, files, broken: BTreeSet::new(), copied: String::new(), ended: false, font }
    }

    /// Lets some time go by. The machine stands still while the panel is open.
    fn wait(&mut self, seconds: f64) {
        if self.panel.is_open() {
            return;
        }
        self.engine.run((self.engine.cpu_hz() * seconds) as u64);
        let activity = self.engine.drive_activity();
        for drive in Drive::ALL {
            let of = activity.of(drive);
            let state = if of.written {
                DriveState::Writing
            } else if of.read {
                DriveState::Reading
            } else {
                DriveState::Idle
            };
            self.panel.drive(drive, state);
        }
    }

    /// A key for the program.
    fn key(&mut self, name: &str) {
        assert!(!self.panel.takes_keys());
        let key = keys::code(name).unwrap();
        self.engine.key(key);
        self.engine.key(key | keys::RELEASED);
        self.wait(0.05);
    }

    fn input(&mut self, input: Input) {
        if !self.panel.is_open() {
            self.panel.facts.screen = self.engine.text();
        }
        let mut command = self.panel.input(input);
        while let Some(now) = command {
            let outcome = self.carry_out(&now).map_or_else(Outcome::Refused, |()| Outcome::Done);
            command = self.panel.answer(outcome);
        }
    }

    fn type_in(&mut self, keys: &str) {
        for letter in keys.chars() {
            let key = match letter {
                '\n' => Key::Enter,
                '\u{1b}' => Key::Escape,
                digit @ '0'..='9' => Key::Digit(digit as u8 - b'0'),
                letter => Key::Letter(letter),
            };
            self.input(Input::Key(key, false));
        }
    }

    /// Moves the focus to the place with these words.
    fn go_to(&mut self, words: &str) {
        for _ in 0..60 {
            let page = self.panel.dump();
            let focus = page.split_once('>').and_then(|(_, rest)| rest.split_once('<')).map_or("", |(focus, _)| focus);
            if focus.contains(words) {
                return;
            }
            self.input(Input::Key(Key::Tab, false));
        }
        panic!("there is no {words}: {}", self.panel.dump());
    }

    fn tap_panel_key(&mut self) {
        self.input(Input::PanelKey { down: true });
        self.input(Input::PanelKey { down: false });
    }

    fn save(&mut self, drive: Drive) -> Result<(), Trouble> {
        let Some(number) = self.panel.facts.inside(drive).and_then(|inside| inside.number) else { return Ok(()) };
        if self.broken.contains(&number) {
            let disk = format!("Disk {number}");
            let words = "No space left on device".to_owned();
            self.panel.facts.failed = Some((disk.clone(), words.clone()));
            return Err(Trouble::new("save-failed").with("disk", disk).because(words));
        }
        self.panel.facts.failed = None;
        self.files.insert(number, self.engine.image_bytes(drive).unwrap());
        Ok(())
    }

    fn carry_out(&mut self, command: &Command) -> Result<(), Trouble> {
        let floppies = [Drive::Fdd1, Drive::Fdd2];
        match command {
            Command::Panel { .. } | Command::Set(_) => {}
            Command::Insert { drive, disk: Medium::Number(number) } => {
                self.save(*drive)?;
                self.engine.eject(*drive)?;
                let protect = self.panel.facts.disks.iter().any(|disk| disk.number == *number && disk.protect);
                self.engine.insert(disk(*drive, &self.files[number], protect))?;
            }
            Command::Eject { drive } => {
                self.save(*drive)?;
                self.engine.eject(*drive)?;
            }
            Command::NewDisk { size, label, drive } => {
                let number = self.files.keys().max().unwrap() + 1;
                self.files.insert(number, vec![0; if *size == DiskSize::Large { 2048 } else { 1024 }]);
                let new = DiskFact { number, label: label.clone(), protect: false, size: Some(*size) };
                self.panel.facts.disks.push(new);
                if let Some(drive) = drive {
                    self.carry_out(&Command::Insert { drive: *drive, disk: Medium::Number(number) })?;
                    let inside = Inside { number: Some(number), label: label.clone(), protect: false };
                    self.panel.facts.floppy_drives[*drive as usize] = Some(inside);
                }
            }
            Command::Save => floppies.into_iter().try_for_each(|drive| self.save(drive))?,
            Command::Copy => self.copied = screen::lines(&self.engine.text().unwrap()).join("\n"),
            Command::Key { key, action } => {
                self.engine.key(*key);
                if *action != KeyAction::Down {
                    self.engine.key(*key | keys::RELEASED);
                }
            }
            Command::Quit { lose_changes } => {
                if !lose_changes {
                    floppies.into_iter().try_for_each(|drive| self.save(drive))?;
                }
                self.ended = true;
            }
            other => return Err(EngineError::new(ErrorKind::NotSupported, format!("not here: {other:?}")).into()),
        }
        Ok(())
    }

    fn number_on(&self, disk: u32) -> u32 {
        u32::from_le_bytes(*self.files[&disk].last_chunk().unwrap())
    }

    fn screen(&self) -> String {
        screen::lines(&self.engine.text().unwrap()).join("\n")
    }
}

fn disk(drive: Drive, image: &[u8], protect: bool) -> Disk {
    Disk { drive, image: image.to_vec(), kind: ImageKind::Hdm, protect }
}

#[test]
fn a_disk_change_keeps_what_was_written() {
    let mut window = Window::new();
    window.wait(1.0);
    window.key("f2");
    window.key("f2");
    assert_eq!(window.number_on(1), 0, "nothing has saved it yet");
    window.tap_panel_key();
    window.type_in("3");
    assert_eq!(window.number_on(1), 2);
    assert!(!window.panel.is_open(), "the title goes on after one digit");
    assert!(window.screen().contains("fdd1    not ready"), "the program sees that the disk was changed");
    window.wait(1.0);
    window.key("f2");
    window.tap_panel_key();
    window.type_in("1");
    window.wait(1.0);
    assert_eq!((window.number_on(1), window.number_on(3)), (2, 1));
    assert!(window.screen().contains("number 2"), "{}", window.screen());
}

#[test]
fn a_disk_goes_into_the_drive_that_was_read_last() {
    let mut window = Window::new();
    window.wait(1.0);
    window.key("f3");
    window.tap_panel_key();
    assert!(window.panel.dump().contains("read last"));
    window.type_in("3");
    let inside = |drive| window.panel.facts.inside(drive).and_then(|inside| inside.number);
    assert_eq!((inside(Drive::Fdd1), inside(Drive::Fdd2)), (Some(1), Some(3)));
}

#[test]
fn the_machine_stands_still_while_the_panel_is_open() {
    let mut window = Window::new();
    window.wait(1.0);
    let number = window.engine.picture().number;
    window.tap_panel_key();
    window.wait(1.0);
    assert_eq!(window.engine.picture().number, number);
    window.type_in("\u{1b}");
    window.wait(1.0);
    assert!(window.engine.picture().number > number);
}

#[test]
fn a_disk_that_cannot_be_saved_stays_in_the_drive() {
    let mut window = Window::new();
    window.wait(1.0);
    window.key("f2");
    window.broken = (1..=3).collect();
    window.tap_panel_key();
    window.type_in("3");
    assert!(window.panel.is_open());
    assert!(window.panel.dump().contains("Disk 1 could not be saved"));
    assert!(window.panel.dump().contains("No space left on device"));
    assert_eq!(window.engine.image_bytes(Drive::Fdd1).unwrap().last_chunk(), Some(&[1, 0, 0, 0]));
    window.type_in("\n");
    assert!(window.panel.dump().contains("Try again"));
    // There is room again.
    window.broken.clear();
    window.type_in("3");
    assert_eq!(window.number_on(1), 1);
    assert!(!window.panel.is_open());
}

#[test]
fn a_disk_that_cannot_move_to_the_other_drive_stays_where_it_was() {
    let mut window = Window::new();
    window.wait(1.0);
    window.key("f2");
    // Disk 1 is to go into drive 2, but the disk that is there cannot be saved.
    window.broken = BTreeSet::from([2]);
    window.tap_panel_key();
    window.input(Input::Key(Key::Digit(1), true));
    assert!(window.panel.dump().contains("Disk 2 could not be saved"), "{}", window.panel.dump());
    let inside = |window: &Window, drive| window.panel.facts.inside(drive).and_then(|inside| inside.number);
    assert_eq!((inside(&window, Drive::Fdd1), inside(&window, Drive::Fdd2)), (Some(1), Some(2)));
    assert_eq!(window.engine.image_bytes(Drive::Fdd1).unwrap().last_chunk(), Some(&[1, 0, 0, 0]));
    assert!(window.engine.image_bytes(Drive::Fdd2).is_some());
    // The program goes on writing to it.
    window.type_in("\n\u{1b}");
    window.wait(1.0);
    window.key("f2");
    window.broken.clear();
    window.tap_panel_key();
    window.input(Input::Key(Key::Digit(1), true));
    assert!(!window.panel.is_open(), "{}", window.panel.dump());
    assert_eq!((inside(&window, Drive::Fdd1), inside(&window, Drive::Fdd2)), (None, Some(1)));
    assert_eq!(window.number_on(1), 2);
}

#[test]
fn closing_asks_when_a_disk_cannot_be_saved() {
    let mut window = Window::new();
    window.wait(1.0);
    window.key("f2");
    window.broken = (1..=3).collect();
    // The close button of the window.
    if let Err(trouble) = window.carry_out(&Command::Quit { lose_changes: false }) {
        window.panel.cannot_close(&trouble);
    }
    window.type_in("1\n");
    assert!(!window.ended && window.panel.is_open(), "tried again in vain");
    let mut lost = false;
    if window.panel.dump().contains("lose the changes") {
        window.type_in("3");
        assert!(!window.ended, "one digit is not enough to lose something");
        window.type_in("\n");
        lost = window.ended;
    }
    assert!(lost);
    assert_eq!(window.number_on(1), 0);
}

#[test]
fn a_new_disk_goes_into_the_drive() {
    let mut window = Window::new();
    window.wait(1.0);
    window.tap_panel_key();
    window.type_in("n");
    window.go_to("Make the disk");
    window.type_in("\n");
    assert_eq!(window.panel.facts.disks.len(), 4, "{}", window.panel.dump());
    assert!(window.panel.is_open(), "the panel stays, so that one can read what happened");
    let page = window.panel.dump();
    assert!(page.contains("Drive 2     Disk 4 Save disk "), "{page}");
    assert!(page.contains("The new save disk is ready."), "{page}");
    window.type_in("n");
    window.go_to("Make the disk");
    window.type_in("\n");
    let page = window.panel.dump();
    assert!(page.contains("Drive 2     Disk 5 Save disk 2 "), "every disk has a name of its own: {page}");
    assert_eq!(window.files.keys().max(), Some(&5));
}

#[test]
fn a_special_key_reaches_the_program() {
    let mut window = Window::new();
    window.wait(1.0);
    window.tap_panel_key();
    window.input(Input::Key(Key::Letter('k'), false));
    window.go_to("Special PC-98 keys...");
    window.type_in("\n");
    window.go_to("HELP = End");
    window.type_in("\n");
    assert!(!window.panel.is_open());
    window.wait(0.05);
    assert!(window.screen().contains("help up"), "{}", window.screen());
}

#[test]
fn the_text_of_the_screen_is_copied() {
    let mut window = Window::new();
    window.wait(1.0);
    window.tap_panel_key();
    window.type_in("t");
    assert!(window.copied.contains("axp98 test pattern"));
    assert!(window.copied.contains("テスト画面"));
    assert!(window.panel.dump().contains("clipboard"), "{}", window.panel.dump());
}

#[test]
fn a_refusal_of_the_engine_is_told_in_plain_words() {
    let mut window = Window::new();
    window.wait(1.0);
    window.files.insert(3, vec![0; 2]);
    window.tap_panel_key();
    window.type_in("3");
    let page = window.panel.dump();
    assert!(page.contains("the image is empty"), "{page}");
    assert!(page.contains("OK"), "{page}");
}

#[test]
fn the_language_changes_at_once() {
    let mut window = Window::new();
    window.tap_panel_key();
    window.type_in("p");
    window.go_to("日本語 (Japanese)");
    window.type_in("\n");
    assert!(window.panel.dump().contains("言語"), "{}", window.panel.dump());
    let language = pc98_contract::job::Language::Japanese;
    assert_eq!(window.panel.facts.settings.language, language);
    assert!(matches!(window.panel.input(Input::Key(Key::Enter, false)), Some(Command::Set(Setting::Language(_)))));
}

#[test]
fn the_panel_lies_over_the_picture_of_the_program() {
    let mut window = Window::new();
    window.wait(1.0);
    let below = Image::from(&window.engine.picture());
    assert!(window.panel.draw(&window.font).is_none(), "nothing lies over the program");
    window.tap_panel_key();
    let fit = Fit::new(below.width as i32, below.height as i32, 400);
    window.panel.resize(fit.width, fit.height);
    let mut both = below.clone();
    let panel = window.panel.draw(&window.font).unwrap();
    panel.lay_over(&mut both, 0, 0, 1);
    assert_ne!(both, below);
    let average =
        |image: &Image, x: usize, y: usize| image.at(x, y)[..3].iter().map(|part| u32::from(*part)).sum::<u32>();
    // Outside its box the panel only makes the program darker.
    for (x, y) in (0..640).flat_map(|x| (0..400).map(move |y| (x, y))).filter(|(x, y)| *x < 8 || *y < 8) {
        assert!(average(&both, x, y) <= average(&below, x, y), "{x}, {y}");
    }
}
