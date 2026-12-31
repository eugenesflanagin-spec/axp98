// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Tests over all pages: nothing covers something else, and every action can be reached with the keyboard alone, the
//! mouse alone and a controller alone.

use std::collections::{BTreeSet, HashSet};

use pc98_contract::{control::Command, engine::Drive};

use crate::{
    Dialog, Facts, Fit, Input, Key, Lang, Outcome, Pad, Panel, Trouble,
    draw::{Area, Shape},
    letters::width,
    page::Page,
};

#[path = "../tests/common/mod.rs"]
mod common;

use common::{WAYS, facts, full, open};

const SIZES: [(i32, i32); 5] = [(640, 400), (700, 433), (800, 600), (1279, 799), (2000, 1100)];

#[test]
fn the_panel_fits_into_every_window() {
    for (window, size, drawn) in [
        ((640, 400), (640, 400), (640, 400)),
        ((1280, 800), (640, 400), (1280, 800)),
        ((1920, 1080), (960, 540), (1920, 1080)),
        ((1919, 1201), (960, 601), (1920, 1202)),
        ((3840, 2160), (768, 432), (3840, 2160)),
        ((320, 200), (640, 400), (320, 200)),
        ((0, 0), (640, 400), (1, 1)),
    ] {
        let fit = Fit::new(window.0, window.1, 400);
        assert_eq!((fit.width, fit.height), size, "{window:?}");
        assert_eq!(fit.drawn(), drawn, "{window:?}");
    }
    assert_eq!(Fit::new(1280, 800, 400).point(1279.9, 3.0), (639, 1));
    assert_eq!(Fit::new(320, 200, 400).point(10.5, 100.0), (21, 200));
}

// ---- the layout

/// Checks that nothing is cut off and nothing covers something else.
fn check_layout<A: Clone>(what: &str, page: &Page<A>) {
    let (top, foot) = (page.frame.y + 24, page.frame.bottom() - 22);
    let inside = |area: Area| {
        area.x > page.frame.x && area.right() < page.frame.right() && area.y >= top && area.bottom() <= foot
    };
    let mut texts = Vec::new();
    for shape in &page.shapes {
        if let Shape::Text { x, y, text, .. } = shape {
            let area = Area::new(*x, *y, width(text) as i32 * 8, 16);
            let bar = area.y < top || area.y >= foot;
            assert!(area.x > page.frame.x && area.right() < page.frame.right(), "{what}: {text} goes over the side");
            assert!(bar || inside(area), "{what}: {text} goes over the bar");
            texts.push((area, text));
        }
    }
    for (at, (area, text)) in texts.iter().enumerate() {
        for (other, words) in &texts[at + 1..] {
            assert!(!area.meets(*other), "{what}: {text} covers {words}");
        }
        for spot in &page.spots {
            let whole = spot.area.contains(*area);
            assert!(whole || !spot.area.meets(*area), "{what}: {text} is half inside {:?}", spot.id);
        }
    }
    for (at, spot) in page.spots.iter().enumerate() {
        assert!(inside(spot.area), "{what}: {:?} goes over the edge", spot.id);
        for other in &page.spots[at + 1..] {
            assert!(!spot.area.meets(other.area), "{what}: {:?} covers {:?}", spot.id, other.id);
            assert_ne!(spot.id, other.id, "{what}: two places with one name");
            assert!(spot.key.is_none() || spot.key != other.key, "{what}: two places with one key");
        }
    }
}

#[test]
fn nothing_covers_something_else() {
    for lang in Lang::ALL {
        for size in SIZES {
            for (kind, facts) in [("normal", facts(lang)), ("full", full(lang)), ("empty", empty(lang))] {
                for (name, way) in WAYS {
                    if kind == "empty" && way.starts_with("E!") {
                        continue;
                    }
                    let panel = open(facts.clone(), size, way);
                    check_layout(&format!("{name}, {kind}, {lang:?}, {size:?}"), &panel.page());
                }
            }
        }
    }
}

/// A title without anything that can be left out.
fn empty(lang: Lang) -> Facts {
    let mut facts = facts(lang);
    facts.disks.clear();
    facts.floppy_drives = [None, None];
    facts.sessions.clear();
    facts.key_places.clear();
    facts.report_file = None;
    facts.clipboard = None;
    facts.screen = None;
    facts.engine.clear();
    facts
}

#[test]
fn long_lists_can_be_scrolled_to_every_line() {
    for size in SIZES {
        let mut facts = full(Lang::En);
        let disk = facts.disks[0].clone();
        facts.disks = (1..=100).map(|number| crate::DiskFact { number, ..disk.clone() }).collect();
        for (way, name, all) in [("", "disk", 100), ("E", "session", 40)] {
            let mut panel = open(facts.clone(), size, way);
            panel.input(Input::Key(Key::Home, false));
            for line in 0..all {
                let page = panel.page();
                assert_eq!(panel.views.last().unwrap().focus, Some((name, line)));
                assert!(page.find((name, line)).is_some(), "{name} {line} is not on the page");
                check_layout(&format!("{name} {line} {size:?}"), &page);
                panel.input(Input::Key(Key::Down, false));
            }
            assert_ne!(panel.views.last().unwrap().focus.unwrap().0, name, "below the list there are buttons");
            panel.input(Input::Key(Key::End, false));
            assert_eq!(panel.views.last().unwrap().focus, Some((name, all - 1)));
            panel.input(Input::Key(Key::PageUp, false));
            assert!(panel.views.last().unwrap().focus.unwrap().1 < all - 1);
        }
    }
}

// ---- three ways to every action

const KEYS: [Key; 11] = [
    Key::Up,
    Key::Down,
    Key::Left,
    Key::Right,
    Key::Home,
    Key::End,
    Key::PageUp,
    Key::PageDown,
    Key::Enter,
    Key::Escape,
    Key::Tab,
];

fn keyboard() -> Vec<Input> {
    let others = (0..=9).map(Key::Digit).chain(('a'..='z').map(Key::Letter));
    KEYS.into_iter().chain(others).flat_map(|key| [Input::Key(key, false), Input::Key(key, true)]).collect()
}

/// Only arrows, Enter with and without Shift, and Escape: the way for someone who knows no letter keys.
fn arrows() -> Vec<Input> {
    let plain = [Key::Up, Key::Down, Key::Left, Key::Right, Key::Enter, Key::Escape].map(|key| Input::Key(key, false));
    plain.into_iter().chain([Input::Key(Key::Enter, true)]).collect()
}

fn controller() -> Vec<Input> {
    let buttons = [Pad::Up, Pad::Down, Pad::Left, Pad::Right, Pad::Go, Pad::Back, Pad::Other, Pad::Drive];
    buttons.map(Input::Pad).into()
}

/// A click with each button on every place of the page. That a click finds its place is a part of it.
fn mouse(panel: &Panel) -> Vec<Input> {
    let page = panel.page();
    let mut inputs = vec![Input::Wheel(1), Input::Wheel(-1)];
    for spot in &page.spots {
        for (x, y) in [(spot.area.x, spot.area.y), (spot.area.right() - 1, spot.area.bottom() - 1)] {
            assert_eq!(page.under(x, y).map(|under| under.id), Some(spot.id));
            inputs.extend([false, true].map(|other| Input::Press { x, y, other }));
        }
    }
    inputs
}

/// Everything that can be reached from a panel with one kind of input: each command with those that follow it.
fn reach(start: &Panel, inputs: impl Fn(&Panel) -> Vec<Input>) -> BTreeSet<String> {
    // The focus of the pages below is left out: every one of them is a state of its own anyway.
    let state = |panel: &Panel| {
        let names: Vec<_> = panel.views.iter().map(|view| &view.name).collect();
        format!("{names:?} {:?} {:?} {}", panel.target_drive(), panel.typed, panel.dump())
    };
    let mut seen = HashSet::from([state(start)]);
    let mut waiting = vec![start.clone()];
    let mut commands = BTreeSet::new();
    while let Some(panel) = waiting.pop() {
        for input in inputs(&panel) {
            let mut next = panel.clone();
            if let Some(command) = next.input(input) {
                let mut line = format!("{command:?}");
                while let Some(command) = next.answer(Outcome::Done) {
                    line += &format!(", {command:?}");
                }
                commands.insert(line);
            } else if seen.insert(state(&next)) {
                assert!(seen.len() < 5000, "there is no end");
                waiting.push(next);
            }
        }
    }
    commands
}

fn check_reach(facts: &Facts) {
    let panel = open(facts.clone(), (640, 400), "");
    let mouse = reach(&panel, mouse);
    for (way, commands) in [
        ("keyboard", reach(&panel, |_| keyboard())),
        ("arrows", reach(&panel, |_| arrows())),
        ("controller", reach(&panel, |_| controller())),
    ] {
        let missing: Vec<_> = mouse.symmetric_difference(&commands).collect();
        assert!(missing.is_empty(), "the mouse and the {way} differ: {missing:#?}");
    }
    for wanted in wanted(facts) {
        assert!(mouse.iter().any(|line| line.contains(&wanted)), "no way to {wanted}");
    }
}

#[test]
fn three_ways_to_every_action() {
    check_reach(&facts(Lang::En));
}

#[test]
fn three_ways_to_every_action_with_long_lists() {
    let mut many = full(Lang::Ja);
    many.disks.truncate(8);
    many.sessions.truncate(10);
    many.clipboard = Some("text".into());
    check_reach(&many);
}

#[test]
fn three_ways_to_every_action_with_an_empty_title() {
    check_reach(&empty(Lang::En));
}

/// What a person must be able to do, in words of the commands.
fn wanted(facts: &Facts) -> Vec<String> {
    let mut all: Vec<String> = [
        "NewDisk { size: Large, label: \"",
        "NewDisk { size: Small, label: \"",
        "drive: None }",
        "drive: Some(Fdd1) }",
        "drive: Some(Fdd2) }",
        "AddDisk { drive: Fdd1 }",
        "AddDisk { drive: Fdd2 }",
        "Set(Disk(Real))",
        "Set(Smooth(true))",
        "Set(Volume(0))",
        "Set(Volume(100))",
        "Set(Scale(None))",
        "Set(Scale(Some(6)))",
        "Set(Shape(FourThree))",
        "Set(Fullscreen(true))",
        "Set(Language(Auto))",
        "Set(Language(English))",
        "Set(Language(Japanese))",
        "Set(Keys(Character))",
        "Set(PanelKey(\"F12\"))",
        "Set(Pad(Keys))",
        "Set(Pad(Off))",
        "action: Tap",
        "action: Down",
        "Save",
        "QuickSave",
        "Copy",
        "Quit { lose_changes: false }",
        "Panel { open: false }",
    ]
    .map(String::from)
    .into();
    for disk in &facts.disks {
        all.extend(["Fdd1", "Fdd2"].map(|drive| format!("Insert {{ drive: {drive}, disk: Number({}) }}", disk.number)));
    }
    for (drive, inside) in ["Fdd1", "Fdd2"].iter().zip(&facts.floppy_drives) {
        all.extend(inside.as_ref().map(|_| format!("Eject {{ drive: {drive} }}")));
    }
    if facts.model.has_cd_drive() {
        all.push("AddDisk { drive: Cd }".into());
        all.extend(facts.cd.as_ref().map(|_| "Eject { drive: Cd }".into()));
    }
    all.extend(facts.sessions.iter().map(|session| format!("GoBack {{ session: {:?} }}", session.name)));
    all.extend(facts.quick_save.then(|| "QuickLoad".into()));
    all.extend(facts.clipboard.as_ref().map(|_| "Paste { text: ".into()));
    all.extend(facts.report_file.as_ref().map(|_| "Report { file: ".into()));
    all.extend(facts.failed.as_ref().map(|_| "Save".into()));
    all
}

#[test]
fn a_question_can_be_answered_in_three_ways() {
    let number = |dialog: &mut Dialog, input| dialog.input(input);
    for (name, dialog) in common::dialogs(Lang::En) {
        let mut states = vec![dialog.clone()];
        let mut seen = HashSet::from([dialog.dump()]);
        let mut answers = [(); 3].map(|()| BTreeSet::new());
        while let Some(dialog) = states.pop() {
            let page = dialog.page();
            check_layout(name, &page);
            let clicks = page.spots.iter().map(|spot| Input::Press { x: spot.area.x, y: spot.area.y, other: false });
            for (way, inputs) in [keyboard(), clicks.collect(), controller()].into_iter().enumerate() {
                for input in inputs {
                    let mut next = dialog.clone();
                    if let Some(answer) = number(&mut next, input) {
                        answers[way].insert(format!("{answer:?}"));
                    } else if seen.insert(next.dump()) {
                        states.push(next);
                    }
                }
            }
        }
        // A click closes a window through its frame, so "Closed" is missing there.
        answers[1].insert("Closed".into());
        assert_eq!(answers[0], answers[1], "{name}");
        assert_eq!(answers[0], answers[2], "{name}");
        assert_eq!(answers[0].len(), 1 + dialog.page().list.unwrap().all, "{name}");
    }
}

// ---- anything at any time

/// A small generator, so that a failure can be repeated.
struct Dice(u64);

impl Dice {
    fn roll(&mut self, sides: usize) -> usize {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        (self.0 % sides as u64) as usize
    }
}

#[test]
fn any_input_at_any_time() {
    let keyboard = keyboard();
    let controller = controller();
    for seed in 1..=40 {
        let mut dice = Dice(0x9E37_79B9_7F4A_7C15_u64.wrapping_mul(seed));
        let lang = Lang::ALL[dice.roll(2)];
        let mut panel = Panel::new([facts, full, empty][dice.roll(3)](lang));
        let mut waiting = None;
        for turn in 0..3000 {
            let was_open = panel.is_open();
            let mut told = false;
            let command = match dice.roll(24) {
                0 => {
                    let (width, height) = SIZES[dice.roll(SIZES.len())];
                    panel.resize(width, height);
                    None
                }
                1 => panel.input(Input::PanelKey { down: true }),
                2 => panel.input(Input::PanelKey { down: false }),
                3 => panel.input(Input::Toggle),
                4 if dice.roll(10) == 0 => {
                    told = true;
                    panel.tell(&Trouble::new("bad-image").with("file", "x").because("no"));
                    None
                }
                5 if dice.roll(10) == 0 => {
                    told = true;
                    panel.cannot_close(&Trouble::new("save-failed"));
                    None
                }
                6 => {
                    panel.facts.disks.truncate(dice.roll(13));
                    panel.facts.sessions.truncate(dice.roll(41));
                    panel.tick(turn.into());
                    None
                }
                7..12 => {
                    let (x, y) = (dice.roll(700) as i32 - 20, dice.roll(500) as i32 - 20);
                    let other = dice.roll(2) == 0;
                    panel.input(if dice.roll(3) == 0 { Input::Point { x, y } } else { Input::Press { x, y, other } })
                }
                12 => panel.input(Input::Wheel(dice.roll(9) as i32 - 4)),
                13..17 => panel.input(controller[dice.roll(controller.len())].clone()),
                _ => panel.input(keyboard[dice.roll(keyboard.len())].clone()),
            };
            let what = format!("seed {seed}, turn {turn}");
            assert!(command.is_none() || waiting.is_none(), "{what}: two commands at the same time");
            assert!(told || was_open == panel.is_open(), "{what}: only a command opens or closes the panel");
            waiting = waiting.or(command);
            if waiting.is_some() && dice.roll(3) != 0 {
                let outcome = match dice.roll(5) {
                    0 => Outcome::Cancelled,
                    1 => Outcome::Refused(Trouble::new("save-failed").with("disk", "x")),
                    _ => Outcome::Done,
                };
                waiting = panel.answer(outcome);
            }
            assert_eq!(panel.is_waiting(), waiting.is_some(), "{what}");
            if panel.is_open() {
                assert!(panel.views.len() < 6, "{what}: pages pile up");
                let page = panel.page();
                let focus = panel.views.last().unwrap().focus.expect("there is always a focus");
                // "Try again" is away while it does so, and comes back in focus when it was in vain.
                let away = panel.is_waiting() && focus.0 == "try-again";
                assert!(away || page.find(focus).is_some(), "{what}: {focus:?} is not on the page");
                if turn % 16 == 0 {
                    check_layout(&what, &page);
                }
            }
        }
    }
}

// ---- single things

fn commands(panel: &mut Panel, input: Input) -> Vec<Command> {
    let mut all: Vec<_> = panel.input(input).into_iter().collect();
    while let Some(command) = panel.answer(Outcome::Done) {
        all.push(command);
    }
    all
}

fn key(key: Key) -> Input {
    Input::Key(key, false)
}

#[test]
fn a_tap_of_the_panel_key_opens_and_closes() {
    let mut panel = Panel::new(facts(Lang::En));
    assert!(commands(&mut panel, Input::PanelKey { down: true }).is_empty());
    assert!(panel.takes_keys() && !panel.is_open());
    assert_eq!(commands(&mut panel, Input::PanelKey { down: false }), [Command::Panel { open: true }]);
    assert!(panel.is_open());
    panel.input(Input::PanelKey { down: true });
    assert_eq!(commands(&mut panel, Input::PanelKey { down: false }), [Command::Panel { open: false }]);
    assert!(!panel.is_open() && !panel.takes_keys());
    // A release that belongs to a press in another window does nothing.
    assert!(commands(&mut panel, Input::PanelKey { down: false }).is_empty());
}

#[test]
fn a_digit_with_the_panel_key_changes_the_disk_at_once() {
    let insert = |drive, number| Command::Insert { drive, disk: pc98_contract::control::Medium::Number(number) };
    let mut panel = Panel::new(facts(Lang::En));
    panel.input(Input::PanelKey { down: true });
    assert_eq!(commands(&mut panel, key(Key::Digit(3))), [insert(Drive::Fdd1, 3)]);
    assert_eq!(commands(&mut panel, Input::Key(Key::Digit(4), true)), [insert(Drive::Fdd2, 4)]);
    assert!(commands(&mut panel, Input::PanelKey { down: false }).is_empty(), "the panel stays closed");
    // Without the key, digits belong to the program.
    assert!(commands(&mut panel, key(Key::Digit(5))).is_empty());

    // Disk 1 of twelve: the number can go on until the key is released.
    let mut panel = Panel::new(full(Lang::En));
    panel.input(Input::PanelKey { down: true });
    assert!(commands(&mut panel, key(Key::Digit(1))).is_empty());
    assert_eq!(commands(&mut panel, Input::PanelKey { down: false }), [insert(Drive::Fdd1, 1)]);
    panel.input(Input::PanelKey { down: true });
    assert!(commands(&mut panel, key(Key::Digit(1))).is_empty());
    assert_eq!(commands(&mut panel, key(Key::Digit(2)))[..], [insert(Drive::Fdd1, 12)]);
}

#[test]
fn letting_go_of_the_panel_key_ends_a_number_in_the_open_panel_too() {
    let insert = |drive| Command::Insert { drive, disk: pc98_contract::control::Medium::Number(1) };
    for (shift, drive) in [(false, Drive::Fdd1), (true, Drive::Fdd2)] {
        let mut panel = open(full(Lang::En), (640, 400), "");
        panel.input(Input::PanelKey { down: true });
        assert!(commands(&mut panel, Input::Key(Key::Digit(1), shift)).is_empty());
        let all = commands(&mut panel, Input::PanelKey { down: false });
        assert_eq!(all, [insert(drive), Command::Panel { open: false }]);
    }
    // Something else in between has ended the number already.
    let mut panel = open(full(Lang::En), (640, 400), "");
    panel.input(Input::PanelKey { down: true });
    panel.input(key(Key::Digit(1)));
    panel.input(key(Key::Down));
    assert!(commands(&mut panel, Input::PanelKey { down: false }).is_empty());
    // So has a question that has come up: under it no disk is changed.
    let mut panel = open(full(Lang::En), (640, 400), "");
    panel.input(Input::PanelKey { down: true });
    panel.input(key(Key::Digit(1)));
    panel.cannot_close(&Trouble::new("save-failed"));
    assert!(commands(&mut panel, Input::PanelKey { down: false }).is_empty());
}

#[test]
fn a_number_that_is_too_large_is_no_disk() {
    let mut facts = facts(Lang::En);
    let disk = facts.disks[0].clone();
    facts.disks.push(crate::DiskFact { number: u32::MAX, ..disk });
    let mut panel = open(facts, (640, 400), "");
    for digit in [4, 2, 9, 4, 9, 6, 7, 2, 9] {
        assert_eq!(panel.input(key(Key::Digit(digit))), None);
    }
    let mut last = panel.clone();
    assert!(matches!(last.input(key(Key::Digit(5))), Some(Command::Insert { .. })), "4294967295 is that disk");
    assert_eq!(panel.input(key(Key::Digit(9))), None);
    assert_eq!(panel.typed, None, "the next digit begins a new number");
}

#[test]
fn a_button_of_the_controller_takes_the_other_drive() {
    let insert = |drive| Command::Insert { drive, disk: pc98_contract::control::Medium::Number(3) };
    let panel = open(facts(Lang::En), (640, 400), "");
    assert_eq!(commands(&mut panel.clone(), Input::Pad(Pad::Go))[0], insert(Drive::Fdd1));
    assert_eq!(commands(&mut panel.clone(), Input::Pad(Pad::Other))[0], insert(Drive::Fdd2));
}

#[test]
fn nothing_is_taken_while_a_command_waits_for_its_answer() {
    for way in ["", "N", "E", "*close"] {
        let mut panel = open(facts(Lang::En), (640, 400), way);
        let inputs: Vec<_> = keyboard()
            .into_iter()
            .chain(controller())
            .chain(mouse(&panel))
            .chain([Input::Toggle, Input::Point { x: 320, y: 300 }])
            .chain([true, false].map(|down| Input::PanelKey { down }))
            .collect();
        // "Take out" on the first page, otherwise what the arrows and Enter find first.
        let mut first = None;
        for input in [Key::Enter, Key::End, Key::Enter].map(key) {
            first = first.or_else(|| panel.input(input));
        }
        if first.is_none() {
            first = panel.input(Input::Toggle);
        }
        assert!(first.is_some() && panel.is_waiting(), "{way}");
        let state = |panel: &Panel| (panel.dump(), panel.typed, panel.target_drive(), panel.is_open());
        let before = state(&panel);
        for input in inputs {
            assert_eq!(panel.input(input.clone()), None, "{way}: {input:?}");
            assert_eq!(state(&panel), before, "{way}: {input:?}");
        }
        assert_eq!(panel.answer(Outcome::Cancelled), None, "{way}: nothing has queued up");
    }
}

/// The names of the example title are as long as those of many titles. At the smallest size they have to be whole.
#[test]
fn nothing_of_an_ordinary_title_is_cut() {
    for lang in Lang::ALL {
        for (name, way) in WAYS {
            let page = open(facts(lang), (640, 400), way).dump();
            assert!(!page.contains('…'), "{name}, {lang:?}: {page}");
        }
    }
}

#[test]
fn a_disk_moves_from_the_other_drive() {
    let mut panel = open(facts(Lang::En), (640, 400), "");
    let all = commands(&mut panel, key(Key::Digit(2)));
    let insert = Command::Insert { drive: Drive::Fdd1, disk: pc98_contract::control::Medium::Number(2) };
    assert_eq!(all, [Command::Eject { drive: Drive::Fdd2 }, insert, Command::Panel { open: false }]);
    assert_eq!(panel.facts.inside(Drive::Fdd2), None);
}

#[test]
fn a_disk_that_cannot_move_goes_back_to_its_drive() {
    let insert = |drive, number| Command::Insert { drive, disk: pc98_contract::control::Medium::Number(number) };
    let full = || Trouble::new("save-failed").with("disk", "Scenario 1").because("No space left on device");
    // From the open panel, and with the panel key alone.
    for opened in [true, false] {
        let mut panel = Panel::new(facts(Lang::En));
        let before = panel.facts.clone();
        commands(&mut panel, if opened { Input::Toggle } else { Input::PanelKey { down: true } });
        let first = panel.input(Input::Key(Key::Digit(1), true));
        assert_eq!(first, Some(Command::Eject { drive: Drive::Fdd1 }));
        assert_eq!(panel.answer(Outcome::Done), Some(insert(Drive::Fdd2, 1)));
        // The disk in drive 2 cannot be saved. So disk 1 goes back, and nothing has changed.
        assert_eq!(panel.answer(Outcome::Refused(full())), Some(insert(Drive::Fdd1, 1)));
        assert_eq!(panel.answer(Outcome::Done), None);
        assert_eq!(panel.facts, before);
        assert!(panel.is_open(), "the user has to read what happened");
        assert!(panel.dump().contains("Scenario 1 could not be saved"), "{}", panel.dump());
        assert!(panel.dump().contains("No space left on device"), "{}", panel.dump());
    }
    // It cannot go back either. Then the panel says that the drive is empty.
    let mut panel = open(facts(Lang::En), (640, 400), "");
    panel.input(Input::Key(Key::Digit(1), true));
    panel.answer(Outcome::Done);
    assert_eq!(panel.answer(Outcome::Refused(full())), Some(insert(Drive::Fdd1, 1)));
    assert_eq!(panel.answer(Outcome::Refused(Trouble::new("file").because("Input/output error"))), None);
    let page = panel.dump();
    assert!(page.contains("Input/output error") && page.contains("Drive 1 is empty."), "{page}");
    assert_eq!(panel.facts.inside(Drive::Fdd1), None);
    // A disk that is in no drive has nowhere to go back to.
    let mut panel = open(facts(Lang::En), (640, 400), "");
    assert_eq!(panel.input(key(Key::Digit(3))), Some(insert(Drive::Fdd1, 3)));
    assert_eq!(panel.answer(Outcome::Refused(full())), None);
}

#[test]
fn a_refused_command_stops_those_behind_it() {
    let mut panel = open(facts(Lang::En), (640, 400), "");
    assert!(matches!(panel.input(key(Key::Digit(2))), Some(Command::Eject { .. })));
    let trouble = Trouble::new("save-failed").with("disk", "Disk 2").because("No space left on device");
    assert_eq!(panel.answer(Outcome::Refused(trouble)), None);
    assert!(panel.is_open());
    assert!(panel.dump().contains("No space left on device"), "{}", panel.dump());
    assert!(panel.facts.inside(Drive::Fdd2).is_some(), "the disk is still in the drive");
    assert!(commands(&mut panel, key(Key::Enter)).is_empty());
    assert!(panel.dump().contains("Example Adventure"), "OK goes back to the page before");
}

#[test]
fn closing_with_a_disk_that_cannot_be_saved() {
    let trouble = || Trouble::new("save-failed").with("disk", "Disk 1").because("No space left on device");
    let quit = |lose_changes| Some(Command::Quit { lose_changes });
    let mut panel = Panel::new(facts(Lang::En));
    panel.cannot_close(&trouble());
    for _ in 0..5 {
        assert_eq!(panel.input(key(Key::Enter)), quit(false), "the first answer is the safe one");
        assert_eq!(panel.answer(Outcome::Refused(trouble())), None);
    }
    let mut other = panel.clone();
    assert_eq!(other.input(key(Key::Digit(3))), None);
    assert_eq!(other.input(key(Key::Enter)), quit(true));
    assert_eq!(commands(&mut panel, key(Key::Escape)), [Command::Panel { open: false }], "one Escape is enough");
}

#[test]
fn one_key_never_throws_changes_away() {
    let lost = Some(Command::Quit { lose_changes: true });
    for lang in Lang::ALL {
        for (name, way) in WAYS {
            // The key for the panel can be down already: with it, a digit means a disk.
            for held in [false, true] {
                let mut panel = open(facts(lang), (640, 400), way);
                if held {
                    panel.input(Input::PanelKey { down: true });
                }
                for input in keyboard().into_iter().chain(controller()).chain([Input::Toggle, Input::Wheel(1)]) {
                    assert_ne!(panel.clone().input(input.clone()), lost, "{name}, {lang:?}, {held}: {input:?}");
                }
            }
        }
    }
    // A digit goes to its answer, so that one sees what Enter would do.
    let mut panel = open(facts(Lang::En), (640, 400), "*close");
    for (digit, words) in [(3, "Close and lose the changes"), (1, "Try again, then close"), (2, "Go on with the title")]
    {
        assert_eq!(panel.input(key(Key::Digit(digit))), None);
        let page = panel.dump();
        let focus = page.split_once('>').unwrap().1.split_once('<').unwrap().0;
        assert!(focus.contains(words), "{page}");
    }
    for nothing in [0, 4, 9] {
        let before = panel.dump();
        assert_eq!(panel.input(key(Key::Digit(nothing))), None);
        assert_eq!(panel.dump(), before);
    }
    // While the key for the panel is held, a digit means a disk, and there is none to change in a question.
    for way in ["*close", "E!"] {
        let mut panel = open(facts(Lang::En), (640, 400), way);
        panel.input(Input::PanelKey { down: true });
        let before = panel.dump();
        for digit in 0..=9 {
            assert_eq!(panel.input(key(Key::Digit(digit))), None);
            assert_eq!(panel.dump(), before, "{way}, {digit}");
        }
        assert_eq!(panel.input(Input::PanelKey { down: false }), None);
        assert_eq!(panel.dump(), before);
    }
}

#[test]
fn the_question_before_closing_can_be_answered_in_three_ways() {
    let mut panel = Panel::new(facts(Lang::En));
    panel.cannot_close(&Trouble::new("save-failed").with("disk", "Disk 1"));
    let wanted = ["Quit { lose_changes: false }", "Panel { open: false }", "Quit { lose_changes: true }"];
    let wanted = BTreeSet::from(wanted.map(String::from));
    assert_eq!(reach(&panel, mouse), wanted);
    assert_eq!(reach(&panel, |_| keyboard()), wanted);
    assert_eq!(reach(&panel, |_| arrows()), wanted);
    assert_eq!(reach(&panel, |_| controller()), wanted);
}

#[test]
fn going_back_asks_first() {
    let mut panel = open(facts(Lang::En), (640, 400), "E!");
    let mut no = panel.clone();
    assert!(commands(&mut no, key(Key::Digit(2))).is_empty());
    assert!(no.is_open());
    let all = commands(&mut panel, key(Key::Enter));
    assert_eq!(all, [Command::GoBack { session: "2026-12-03 20.15.00".into() }, Command::Panel { open: false }]);
}

#[test]
fn the_screen_of_the_program_puts_the_focus_on_a_disk() {
    let mut panel = open(facts(Lang::En), (640, 400), "");
    assert_eq!(panel.views[0].focus, Some(("disk", 2)));
    let all = commands(&mut panel, key(Key::Enter));
    assert_eq!(all.len(), 2, "tap, Enter: the disk is in the drive and the title goes on: {all:?}");
    let mut without = facts(Lang::En);
    without.screen = None;
    assert_eq!(open(without, (640, 400), "").views[0].focus, Some(("disk", 2)), "the first disk in no drive");
}

#[test]
fn text_for_the_program_has_no_control_characters() {
    let mut facts = facts(Lang::En);
    facts.clipboard = Some("DIR\r\n\u{1b}[2J漢字\tB\rC".into());
    let mut panel = open(facts.clone(), (640, 400), "M");
    assert_eq!(commands(&mut panel, key(Key::Enter))[0], Command::Paste { text: "DIR\n[2J漢字 B\nC".into() });
    facts.clipboard = None;
    let mut panel = open(facts, (640, 400), "M");
    assert!(commands(&mut panel, key(Key::Enter)).is_empty());
    assert!(panel.dump().contains("OK"), "a message says that there is nothing to paste");
}
