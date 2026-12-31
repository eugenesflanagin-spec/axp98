// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Made-up titles and the way to every page, shared by the tests and by the example `pages`.
#![allow(dead_code)] // no user needs all of it

use pc98_contract::{
    control::{Command, DiskSize, DriveState, Question},
    engine::Drive,
    job::{BootDevice, Job, Language, Model, Title},
    keys,
    text::{Cell, FONT_SIZE, TextLayer},
};
use pc98_panel::{
    Dialog, DiskFact, Facts, Fit, Image, Input, Inside, Key, Lang, Outcome, Panel, Session, Table, Trouble,
};

/// An invented title with five disks, of which the first two are in the drives.
pub fn facts(lang: Lang) -> Facts {
    let title = Title { id: "example-0123456789ab".into(), name: String::new(), app_id: "pc98run".into() };
    let mut facts = Facts::from_job(&Job::new(title, "/path/of/title".into(), Model::Pc9801Ra, BootDevice::Fdd1));
    let (name, labels) = match lang {
        Lang::En => ("Example Adventure", ["Master Disk", "Scenario 1", "Scenario 2", "Opening", "Save disk"]),
        Lang::Ja => {
            ("例題アドベンチャー", ["マスターディスク", "シナリオ1", "シナリオ2", "オープニング", "セーブディスク"])
        }
    };
    facts.title = name.into();
    facts.disks = (1..)
        .zip(labels)
        .map(|(number, label)| DiskFact {
            number,
            label: label.into(),
            protect: number == 1,
            size: Some(DiskSize::Large),
        })
        .collect();
    let inside =
        |disk: &DiskFact| Some(Inside { number: Some(disk.number), label: disk.label.clone(), protect: disk.protect });
    facts.floppy_drives = [inside(&facts.disks[0]), inside(&facts.disks[1])];
    facts.mhz = 20.0;
    facts.engine = "test pattern 0.1.0".into();
    facts.last_read = Some(Drive::Fdd1);
    facts.settings.language = if lang == Lang::En { Language::English } else { Language::Japanese };
    facts.key_places = [("stop", "Pause"), ("copy", "PrintScreen"), ("help", "End"), ("grph", "Left Alt")]
        .map(|(key, place)| (keys::code(key).unwrap(), place.to_owned()))
        .into();
    facts.report_file = Some("/path/of/title/report 2026-12-30.txt".into());
    facts.clipboard = Some("DIR\r\n".into());
    facts.sessions = (1..=3)
        .rev()
        .map(|day| Session { name: format!("2026-12-0{day} 20.15.00"), label: format!("2026-12-0{day} 20:15") })
        .collect();
    facts.screen = Some(asks_for_disk_3());
    facts
}

/// A title with a lot of everything, and with names that are too long.
pub fn full(lang: Lang) -> Facts {
    let mut facts = facts(lang);
    facts.title = "とても長い名前のタイトル、第三巻 〜 and an even longer second name of it, for the PC-98 〜".into();
    facts.model = Model::Pc9821Ap;
    facts.mhz = 66.0;
    facts.disks = (1..=12)
        .map(|number| DiskFact {
            number,
            label: format!("Disk {number} 長い名前のディスク with a long label that never ends and goes on ({number})"),
            protect: number % 2 == 0,
            size: None,
        })
        .collect();
    facts.floppy_drives[0] = Some(Inside { number: None, label: "名前 ".repeat(30), protect: true });
    facts.floppy_drives[1] = None;
    facts.cd = Some(Inside { number: None, label: "CD 😀 Ünïcödé".into(), protect: true });
    facts.last_read = Some(Drive::Fdd1);
    facts.failed = Some(("名前".repeat(40), "No space left on device (os error 28)".into()));
    facts.sessions =
        (1..=40).map(|at| Session { name: at.to_string(), label: format!("{at} {}", "長い".repeat(50)) }).collect();
    facts.quick_save = true;
    facts.held = vec![keys::code("kana").unwrap()];
    facts.key_places = keys::KEYS.iter().map(|(name, code)| (*code, format!("Some long key name {name}"))).collect();
    facts.controllers = vec!["Some Controller with a very long name".into(); 4];
    facts.settings.scale = Some(16);
    facts.settings.volume = 85;
    facts.settings.panel_key = "Keypad MemMultiply and more words than any key has".into();
    facts.screen = None;
    facts
}

fn asks_for_disk_3() -> TextLayer {
    let mut layer = TextLayer::new(80, 25);
    layer.write(12, 20, b"Insert disk 3 into drive 1.", 0xE1);
    layer.cells[0] = Cell { word: Cell::full(0x3021, false), attribute: 0xE1 };
    layer
}

/// The keys that lead to a page from the first one: letters are the keys on the buttons, `v` and `^` go down and up, `$`
/// goes to the end, `!` is Enter, `*` tells the panel something.
pub const WAYS: [(&str, &str); 13] = [
    ("1-disks", ""),
    ("2-new-disk", "N"),
    ("3-speed", "S"),
    ("4-sound", "O"),
    ("5-picture", "P"),
    ("6-keys", "K"),
    ("7-special-keys", "Mv!"),
    ("8-saves", "E"),
    ("9-more", "M"),
    ("10-about", "M$^^!"),
    ("11-go-back", "E!"),
    ("12-stop", "*stop"),
    ("13-close-unsaved", "*close"),
];

/// A panel with a page open.
pub fn open(facts: Facts, size: (i32, i32), way: &str) -> Panel {
    let mut panel = Panel::new(facts);
    panel.resize(size.0, size.1);
    panel.did(&Command::Panel { open: true });
    match way {
        "*stop" => panel.tell(&Trouble::new("save-failed").with("disk", "Disk 1").because("No space left on device")),
        "*close" => {
            panel.cannot_close(&Trouble::new("save-failed").with("disk", "Disk 1").because("No space left on device"));
        }
        keys => {
            for key in keys.chars() {
                let key = match key {
                    'v' => Key::Down,
                    '^' => Key::Up,
                    '$' => Key::End,
                    '!' => Key::Enter,
                    letter => Key::Letter(letter.to_ascii_lowercase()),
                };
                assert_eq!(panel.input(Input::Key(key, false)), None, "{way}: this way leads to a command");
            }
        }
    }
    panel
}

/// Questions and messages in a window of their own.
pub fn dialogs(lang: Lang) -> Vec<(&'static str, Dialog)> {
    let table = Table::built_in();
    let title = facts(lang).title;
    let ask = |code: &str, values: &[(&str, &str)], choices: &[String]| {
        Dialog::new(table.message(code).unwrap().question(lang, &title, values, choices), lang)
    };
    let programs: Vec<_> = (1..=30).map(|at| format!("GAME{at}.EXE")).collect();
    let long = Question {
        title: title.clone(),
        text: "Text ".repeat(200),
        choices: vec!["長い答え ".repeat(20), "A long answer that needs more than one line. ".repeat(3)],
        default: 2,
    };
    vec![
        ("20-ask", ask("disk-not-found", &[("this", "B"), ("missing", "A")], &[])),
        ("21-ask-program", ask("which-program", &[], &programs[..3])),
        ("22-ask-many", ask("which-program", &[], &programs)),
        ("23-message", ask("packed-file", &[], &[])),
        ("24-ask-long", Dialog::new(long, lang)),
    ]
}

/// Every page with its name and the smallest height of its picture, drawn for a window of this size.
pub fn pictures(lang: Lang, window: (i32, i32), font: &[u8]) -> Vec<(String, Image, i32)> {
    let fit = Fit::new(window.0, window.1, 400);
    let size = (fit.width, fit.height);
    let mut all = Vec::new();
    let mut add = |name: &str, image: Image, least: i32| all.push((name.to_owned(), image, least));
    for (name, way) in WAYS {
        add(name, open(facts(lang), size, way).draw(font).unwrap(), 400);
    }
    for (name, way) in WAYS {
        add(&format!("full-{name}"), open(full(lang), size, way).draw(font).unwrap(), 400);
    }
    for (name, mut dialog) in dialogs(lang) {
        dialog.resize(fit.width, fit.height);
        add(name, dialog.draw(font), 400);
    }
    let mut panel = Panel::new(facts(lang));
    panel.resize(size.0, size.1);
    panel.tick(1.0);
    panel.drive(Drive::Fdd1, DriveState::Reading);
    panel.drive(Drive::Fdd2, DriveState::Writing);
    panel.drive(Drive::Hdd1, DriveState::Idle);
    panel.note_code("start-hint", &[("key", "Right Ctrl")]);
    panel.note_code("needs-pc-9821", &[]);
    assert!(panel.input(Input::PanelKey { down: true }).is_none());
    let mut command = panel.input(Input::Key(Key::Digit(3), false));
    while command.is_some() {
        command = panel.answer(Outcome::Done);
    }
    add("30-overlay", panel.draw(font).unwrap(), 400);
    // The longest notes, and every drive at work: neither covers the other.
    let mut panel = Panel::new(facts(lang));
    panel.resize(size.0, size.1);
    panel.tick(1.0);
    for (drive, state) in Drive::ALL.into_iter().zip([DriveState::Reading, DriveState::Writing].into_iter().cycle()) {
        panel.drive(drive, state);
    }
    for code in ["sound-lost", "patch-not-checked", "drawn-by-processor"] {
        panel.note_code(code, &[]);
    }
    add("31-overlay-full", panel.draw(font).unwrap(), 400);
    all
}

/// A font in which every letter looks different, and like no letter at all. So the approved pictures do not depend on
/// the font of `pc98/assets`, and no font has to lie here.
pub fn made_up_font() -> Vec<u8> {
    let mut font = vec![0; FONT_SIZE];
    // A frame on the left and above shows the place of a letter, the points inside its number.
    let mut letter = |at: usize, code: usize, wide: bool| {
        for row in 0..15 {
            let points = match row {
                0 => 0xFE,
                3..=6 => 0x80 | (code >> (4 * (row - 3)) & 15) << 2,
                _ => 0x80,
            };
            font[at + row] = points as u8;
            if wide {
                font[at + 16 + row] = if row == 0 { 0xFE } else { 0 };
            }
        }
    };
    for code in (0x21..=0x7E).chain(0xA1..=0xDF) {
        letter(0x800 + code * 16, code, false);
    }
    for row in 0..92 {
        for column in 1..=94 {
            letter(0x1800 + row * 0xC00 + column * 32, row << 8 | column, true);
        }
    }
    font
}
