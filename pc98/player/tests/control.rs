// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The whole program over its control socket, with the test-pattern engine and without a window.
//!
//! With `AXP98_TEST_WINDOW` set, the same tests run with real windows on the display of the moment. Only do that on a
//! private one.

mod common;

use std::{
    fs,
    io::{Read, Write},
    os::unix::fs::PermissionsExt,
    process::Command as Process,
    time::{Duration, Instant},
};

use common::{FLOPPY, Folder, Player, count, hard_disk, job, program, small_floppy};
use pc98_contract::{
    control::{Command, DiskSize, DriveState, Event, KeyAction, Medium, PictureOf, Setting, StopReason},
    engine::Drive,
    job::{AtEnd, BootDevice, HardDisk, Pace, Program, Saves, Shape},
    keys::{MouseButton, PadPart},
};

fn insert(drive: Drive, number: u32) -> Command {
    Command::Insert { drive, disk: Medium::Number(number) }
}

fn quit() -> Command {
    Command::Quit { lose_changes: false }
}

#[test]
fn from_the_first_line_to_the_last() {
    let folder = Folder::new("first");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    let mode = fs::symlink_metadata(folder.path("control")).unwrap().permissions().mode();
    assert_eq!(mode & 0o777, 0o600);
    let first = line.next().unwrap().event;
    assert!(matches!(&first, Event::Hello { engine } if engine.contains("test pattern")), "{first:?}");
    assert!(matches!(line.next().unwrap().event, Event::Window { .. }));
    line.run_until(0.5);
    let last = line.heard.last().unwrap();
    assert!((last.time - 0.5).abs() < 1e-3, "{}", last.time);
    assert!(line.events().contains(&&Event::Booted { device: BootDevice::Fdd1 }));
    // A moment that is over is reached at once.
    line.run_until(0.1);
    line.done(quit());
    assert_eq!(line.rest(), [Event::Stopped { reason: StopReason::Quit }]);
    assert_eq!(player.end().code(), Some(0));
    assert!(!folder.path("control").exists());
}

/// Two runs with the same orders give the same pictures, events and disks, however many threads work.
#[test]
fn equal_runs_are_equal() {
    let mut runs = Vec::new();
    for (name, cores) in [("equal-1", None), ("equal-2", Some(1))] {
        let folder = Folder::new(name);
        let mut job = job(&folder);
        job.cores = cores;
        let mut player = Player::start(&job, &folder);
        let mut line = player.connect();
        let mut pictures = Vec::new();
        for (step, key) in ["f1", "f2", "f7", "f6", "a", "f4", "f6"].iter().enumerate() {
            line.run_until(0.7 * (step + 1) as f64);
            line.tap(key);
            line.tap(key);
            line.done(Command::Mouse { dx: 3, dy: -2, buttons: vec![MouseButton::Left] });
            let file = folder.path(&format!("{step}.png"));
            match line.ask(Command::Screenshot { file, of: PictureOf::Machine }) {
                Event::Picture { sha256, width, height, .. } => pictures.push((sha256, width, height)),
                other => panic!("{other:?}"),
            }
        }
        line.run_until(8.0);
        let events: Vec<_> = line
            .heard
            .iter()
            .filter(|notice| !matches!(notice.event, Event::Window { .. } | Event::Picture { .. }))
            .map(|notice| {
                let text = format!("{:?}", notice.event).replace(&*folder.0.to_string_lossy(), "");
                (notice.time.to_bits(), notice.id, text)
            })
            .collect();
        line.done(quit());
        player.end();
        let disks = [1, 2, 3].map(|number| fs::read(folder.path(&format!("title/media/disk {number}.hdm"))).unwrap());
        runs.push((pictures, events, disks));
    }
    assert_eq!(runs[0].0, runs[1].0);
    assert_eq!(runs[0].1, runs[1].1);
    assert!(runs[0].2 == runs[1].2);
    let sizes: Vec<_> = runs[0].0.iter().map(|(_, width, height)| (*width, *height)).collect();
    assert!(sizes.contains(&(640, 400)) && sizes.contains(&(640, 480)), "{sizes:?}");
}

#[test]
fn a_disk_is_saved_one_second_after_the_last_write() {
    let folder = Folder::new("save");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    let file = folder.path("title/media/disk 1.hdm");
    line.run_until(1.0);
    line.tap("f2");
    line.run_until(1.9);
    assert_eq!(count(&file), 0);
    line.run_until(2.2);
    assert_eq!(count(&file), 1);
    let saved: Vec<_> = line.heard.iter().filter(|notice| matches!(notice.event, Event::Saved { .. })).collect();
    assert_eq!(saved.len(), 1);
    assert_eq!(saved[0].event, Event::Saved { file: file.clone() });
    assert!((2.0..2.1).contains(&saved[0].time), "{}", saved[0].time);
    let states: Vec<_> = line
        .events()
        .into_iter()
        .filter_map(|event| if let Event::Drive { drive: Drive::Fdd1, state } = event { Some(*state) } else { None })
        .collect();
    assert_eq!(states, [DriveState::Writing, DriveState::Idle]);
    // The last write is saved at the end too.
    line.tap("f2");
    line.run_until(2.3);
    line.done(quit());
    player.end();
    assert_eq!(count(&file), 2);
}

#[test]
fn changing_disks() {
    let folder = Folder::new("change");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    line.run_until(0.5);
    line.tap("f2");
    line.run_until(0.6);
    // The write is not saved yet. The change saves it before the disk is taken out.
    line.done(insert(Drive::Fdd1, 3));
    assert_eq!(count(&folder.path("title/media/disk 1.hdm")), 1);
    line.run_until(1.5);
    line.tap("f2");
    line.run_until(1.6);
    line.done(insert(Drive::Fdd1, 1));
    line.run_until(3.0);
    assert!(line.text_of("fdd1").ends_with("number 1"), "{}", line.text_of("fdd1"));
    assert_eq!(count(&folder.path("title/media/disk 3.hdm")), 1);

    assert_eq!(line.refused(insert(Drive::Fdd1, 2)), "This disk is in the other drive.");
    assert_eq!(line.refused(insert(Drive::Fdd1, 9)), "The title has no disk 9.");
    line.refused(Command::Insert { drive: Drive::Fdd1, disk: Medium::File(folder.path("nothing.hdm")) });
    line.refused(Command::Insert { drive: Drive::Cd, disk: Medium::File(folder.path("nothing.cue")) });
    // After a refusal everything is as before.
    assert!(line.text_of("fdd1").ends_with("number 1"));

    line.done(Command::Eject { drive: Drive::Fdd2 });
    line.done(Command::Eject { drive: Drive::Fdd2 });
    assert!(line.text_of("fdd2").ends_with("empty"));
    line.done(insert(Drive::Fdd2, 2));
    let changes: Vec<_> = line
        .events()
        .into_iter()
        .filter(|event| matches!(event, Event::Drive { state: DriveState::Inserted | DriveState::Ejected, .. }))
        .collect();
    assert_eq!(changes.len(), 6, "{changes:?}");
}

#[test]
fn a_disk_of_the_user_is_never_changed() {
    let folder = Folder::new("own");
    let own = folder.path("my own.hdm");
    fs::write(&own, vec![0; FLOPPY]).unwrap();
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    let file = || Command::Insert { drive: Drive::Fdd1, disk: Medium::File(own.clone()) };
    line.done(file());
    line.run_until(1.0);
    line.tap("f2");
    line.run_until(2.5);
    let copy = folder.path("title/media/my own.hdm");
    assert_eq!((count(&own), count(&copy)), (0, 1));
    // The same file again is the same copy, with what was written to it.
    line.done(insert(Drive::Fdd1, 1));
    line.done(file());
    line.run_until(4.0);
    assert!(line.text_of("fdd1").ends_with("number 1"), "{}", line.text_of("fdd1"));
    assert_eq!(fs::read_dir(folder.path("title/media")).unwrap().count(), 4);
}

#[test]
fn a_file_with_several_floppies() {
    let folder = Folder::new("several");
    let own = folder.path("set.d88");
    let both = [small_floppy(b'1'), small_floppy(b'2')].concat();
    fs::write(&own, &both).unwrap();
    let mut job = job(&folder);
    let put = Command::Insert { drive: Drive::Fdd1, disk: Medium::File(own.clone()) };
    let mut player = Player::start(&job, &folder);
    let mut line = player.connect();
    line.done(put.clone());
    line.run_until(1.0);
    line.tap("f2");
    line.run_until(2.5);
    // Each floppy has its own private copy, and the second one waits under the next number.
    line.done(insert(Drive::Fdd2, 5));
    line.tap("f4");
    line.run_until(4.0);
    line.done(quit());
    assert_eq!(player.end().code(), Some(0));
    assert_eq!(fs::read(&own).unwrap(), both);
    for number in 1..=2 {
        let copy = fs::read(folder.path(&format!("title/media/set ({number}).d88"))).unwrap();
        assert_eq!((copy.len(), copy[0]), (both.len() / 2, b'0' + number));
        assert_ne!(copy, both[..both.len() / 2]);
    }

    // To write one of them into the user's own file would destroy the other one.
    job.saves = Saves::Original;
    let mut player = Player::start(&job, &folder);
    let mut line = player.connect();
    assert!(line.refused(put).starts_with("This kind of image can only be used with a private copy."));
    line.done(quit());
    player.end();
    job.floppies[0].file = own.clone();
    assert_eq!(Player::start(&job, &folder).end().code(), Some(1));
    assert_eq!(fs::read(&own).unwrap(), both);
}

#[test]
fn the_users_own_files_when_he_wants_that() {
    let folder = Folder::new("original");
    let mut job = job(&folder);
    let own = folder.path("my own.hdm");
    fs::rename(&job.floppies[0].file, &own).unwrap();
    job.floppies[0].file = own.clone();
    let play = |job: &_| {
        let mut player = Player::start(job, &folder);
        let mut line = player.connect();
        line.run_until(1.0);
        line.tap("f2");
        line.run_until(1.1);
        let answer = line.ask(quit());
        if answer != Event::Done {
            line.done(Command::Quit { lose_changes: true });
        }
        player.end();
        answer
    };
    // A job for a private copy that names a file outside of the title's folder: a mistake must not reach the file.
    assert!(matches!(play(&job), Event::Refused { .. }));
    assert_eq!(count(&own), 0);
    job.saves = Saves::Original;
    assert_eq!(play(&job), Event::Done);
    assert_eq!(count(&own), 1);
}

#[test]
fn a_disk_that_cannot_be_saved_stays_in_the_drive() {
    let folder = Folder::new("fail");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    line.run_until(0.5);
    line.tap("f2");
    let media = folder.path("title/media");
    fs::set_permissions(&media, fs::Permissions::from_mode(0o555)).unwrap();
    line.run_until(3.0);
    let failed = line.events().into_iter().filter(|event| matches!(event, Event::SaveFailed { .. })).count();
    assert_eq!(failed, 1);
    for command in [insert(Drive::Fdd1, 3), Command::Eject { drive: Drive::Fdd1 }, Command::Save, quit()] {
        let reason = line.refused(command);
        assert!(reason.contains("Disk 1 (Part 1) could not be saved"), "{reason}");
        assert!(!reason.contains(&*folder.0.to_string_lossy()));
    }
    assert!(line.text_of("fdd1").ends_with("number 1"));
    // The other drive is not concerned.
    line.done(insert(Drive::Fdd2, 3));
    // It is tried again by itself.
    fs::set_permissions(&media, fs::Permissions::from_mode(0o755)).unwrap();
    line.run_until(20.0);
    assert_eq!(count(&folder.path("title/media/disk 1.hdm")), 1);
    line.done(quit());
    assert_eq!(player.end().code(), Some(0));
}

#[test]
fn changes_can_be_thrown_away() {
    let folder = Folder::new("lose");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    line.tap("f2");
    line.run_until(0.2);
    let media = folder.path("title/media");
    fs::set_permissions(&media, fs::Permissions::from_mode(0o555)).unwrap();
    line.refused(quit());
    line.done(Command::Quit { lose_changes: true });
    assert_eq!(line.rest().last(), Some(&Event::Stopped { reason: StopReason::Quit }));
    assert_eq!(player.end().code(), Some(0));
}

#[test]
fn new_disks() {
    let folder = Folder::new("new");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    let new = |size, label: &str, drive| Command::NewDisk { size, label: label.into(), drive };
    line.done(new(DiskSize::Large, "Saves", Some(Drive::Fdd2)));
    line.done(new(DiskSize::Large, "Saves", None));
    line.done(new(DiskSize::Small, "../../x", None));
    let media = folder.path("title/media");
    let empty = count(&media.join("Saves.hdm"));
    line.run_until(1.0);
    line.tap("f4");
    line.run_until(3.0);
    let mut names: Vec<_> =
        fs::read_dir(&media).unwrap().map(|entry| entry.unwrap().file_name().into_string().unwrap()).collect();
    names.sort();
    assert_eq!(names, ["-..-x.d88", "Saves (2).hdm", "Saves.hdm", "disk 1.hdm", "disk 2.hdm", "disk 3.hdm"]);
    assert_eq!(count(&media.join("Saves.hdm")), empty.wrapping_add(1));
    // They have the next numbers.
    line.done(insert(Drive::Fdd1, 5));
    line.done(insert(Drive::Fdd1, 6));
}

#[test]
fn a_quick_save_knows_which_disks_were_in_the_drives() {
    let folder = Folder::new("quick");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    let media = folder.path("title/media");
    assert_eq!(line.refused(Command::QuickLoad), "There is no quick save.");
    line.run_until(1.0);
    line.tap("f2");
    line.run_until(1.1);
    line.done(Command::QuickSave);
    line.tap("f2");
    line.run_until(1.2);
    line.done(insert(Drive::Fdd1, 3));
    line.run_until(2.0);
    line.tap("f2");
    line.run_until(2.1);
    assert_eq!((count(&media.join("disk 1.hdm")), count(&media.join("disk 3.hdm"))), (2, 0));
    line.done(Command::QuickLoad);
    // Disk 3 was saved before it left the drive, and disk 1 is there again as it was.
    assert_eq!(count(&media.join("disk 3.hdm")), 1);
    assert!((line.heard.last().unwrap().time - 1.1).abs() < 1e-3);
    line.run_until(1.2);
    assert!(line.text_of("fdd1").ends_with("number 1"), "{}", line.text_of("fdd1"));
    line.done(Command::Save);
    assert_eq!((count(&media.join("disk 1.hdm")), count(&media.join("disk 3.hdm"))), (1, 1));
}

#[test]
fn going_back_to_an_earlier_session() {
    let folder = Folder::new("back");
    let job = job(&folder);
    let history = folder.path("title/history");
    let monday = "0001 1993-04-05 20.15.00";
    fs::create_dir_all(history.join(monday).join("media")).unwrap();
    let mut bytes = vec![1; FLOPPY];
    bytes[FLOPPY - 4..].copy_from_slice(&7_u32.to_le_bytes());
    fs::write(history.join(monday).join("media/disk 1.hdm"), bytes).unwrap();
    let mut player = Player::start(&job, &folder);
    let mut line = player.connect();
    line.run_until(1.0);
    line.tap("f2");
    line.run_until(1.1);
    line.refused(Command::GoBack { session: "0009 tuesday".into() });
    line.done(Command::GoBack { session: monday.into() });
    assert_eq!(count(&folder.path("title/media/disk 1.hdm")), 7);
    // What was there before is kept in a session of its own.
    let counts =
        fs::read_dir(&history).unwrap().map(|session| count(&session.unwrap().path().join("media/disk 1.hdm")));
    assert!(counts.max_by_key(|count| *count == 1) == Some(1));
    line.run_until(2.0);
    assert!(line.text_of("fdd1").ends_with("number 7"), "{}", line.text_of("fdd1"));
}

#[test]
fn pictures() {
    let folder = Folder::new("pictures");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    line.run_until(1.0);
    let mut shot = |of, name: &str| match line.ask(Command::Screenshot { file: folder.path(name), of }) {
        Event::Picture { width, height, sha256, .. } => (width, height, sha256),
        other => panic!("{other:?}"),
    };
    let machine = shot(PictureOf::Machine, "machine.png");
    let graphics = shot(PictureOf::Graphics, "graphics.png");
    let window = shot(PictureOf::Window, "window.png");
    assert_eq!((machine.0, machine.1), (640, 400));
    assert_eq!((graphics.0, graphics.1), (640, 400));
    assert_ne!(machine.2, graphics.2);
    assert!(window.0 % 640 == 0 && window.1 % 400 == 0, "{window:?}");
    let png = fs::read(folder.path("machine.png")).unwrap();
    assert!(png.starts_with(b"\x89PNG"));
    assert_eq!(png[16..24], [0, 0, 2, 128, 0, 0, 1, 144]);
    // Nothing is replaced, and a folder that does not exist is not made.
    let again = Command::Screenshot { file: folder.path("machine.png"), of: PictureOf::Window };
    assert_eq!(line.refused(again), "There is already a file with this name.");
    assert_eq!(fs::read(folder.path("machine.png")).unwrap(), png);
    line.refused(Command::Screenshot { file: folder.path("no/x.png"), of: PictureOf::Machine });
}

#[test]
fn text_in_and_out() {
    let folder = Folder::new("text");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    line.run_until(0.5);
    line.done(Command::Paste { text: "Save 5: ディスク日本語ｱｲｳ \u{1F600}".into() });
    line.run_until(3.0);
    let text = line.text();
    assert!(text.iter().any(|line| line.trim() == "Save 5: ディスク日本語ｱｲｳ ?"), "{text:#?}");
    assert!(text[1].contains("テスト画面"), "{}", text[1]);
    line.done(Command::Copy);
    let long = "a".repeat(40_000);
    line.done(Command::Paste { text: long.clone() });
    line.refused(Command::Paste { text: long });
}

#[test]
fn keys_mouse_and_joysticks() {
    let folder = Folder::new("input");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    line.run_until(0.1);
    let key = |action| Command::Key { key: 0x35, action };
    line.done(key(KeyAction::Down));
    assert_eq!(line.text_of("Key"), "Key     35 xfer down");
    line.done(key(KeyAction::Up));
    assert_eq!(line.text_of("Key"), "Key     35 xfer up");
    line.done(key(KeyAction::Tap));
    assert_eq!(line.text_of("Key"), "Key     35 xfer down");
    line.run_until(0.149);
    assert_eq!(line.text_of("Key"), "Key     35 xfer down");
    line.run_until(0.151);
    assert_eq!(line.text_of("Key"), "Key     35 xfer up");
    let before = line.text_of("Mouse");
    line.done(Command::Mouse { dx: 0, dy: 0, buttons: vec![MouseButton::Left, MouseButton::Right] });
    assert_eq!(line.text_of("Mouse"), format!("{before} left right"));
    let pads = line.text_of("Pads");
    line.done(Command::Pad { port: 2, pressed: vec![PadPart::Up, PadPart::Trigger1] });
    assert_ne!(line.text_of("Pads"), pads);
    line.done(key(KeyAction::Down));

    // Whoever goes lets go of everything.
    drop(line);
    let mut line = player.connect();
    line.next();
    std::thread::sleep(Duration::from_millis(50));
    assert_eq!(line.text_of("Mouse"), before);
    assert_eq!(line.text_of("Pads"), pads);
    assert_eq!(line.text_of("Key"), "Key     35 xfer up");
}

#[test]
fn the_panel_stops_the_time() {
    let folder = Folder::new("panel");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    line.run_until(1.0);
    line.tap("f2");
    line.run_until(1.1);
    let size = |line: &mut common::Line, name: &str| {
        let shot = Command::Screenshot { file: folder.path(name), of: PictureOf::Window };
        match line.ask(shot) {
            Event::Picture { sha256, .. } => sha256,
            other => panic!("{other:?}"),
        }
    };
    let closed = size(&mut line, "closed.png");
    line.done(Command::Panel { open: true });
    // What was written is safe as soon as the panel is open.
    assert_eq!(count(&folder.path("title/media/disk 1.hdm")), 1);
    assert_ne!(size(&mut line, "open.png"), closed);
    line.refused(Command::RunUntil { seconds: 2.0 });
    assert!((line.heard.last().unwrap().time - 1.1).abs() < 1e-3);
    line.done(insert(Drive::Fdd1, 3));
    line.done(Command::Panel { open: false });
    line.run_until(2.0);
}

#[test]
fn settings_while_it_runs() {
    let folder = Folder::new("settings");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    line.run_until(0.1);
    for setting in [
        Setting::Scale(Some(1)),
        Setting::Shape(Shape::FourThree),
        Setting::Scale(None),
        Setting::Smooth(true),
        Setting::Volume(0),
        Setting::PanelKey("F12".into()),
        Setting::Keys(pc98_contract::job::KeyMode::Character),
        Setting::Pad(pc98_contract::job::PadMode::Keys),
        Setting::Language(pc98_contract::job::Language::Japanese),
        Setting::Disk(pc98_contract::job::DiskSpeed::Real),
    ] {
        line.done(Command::Set(setting));
    }
    assert_eq!(line.refused(Command::Set(Setting::PanelKey("No Such Key".into()))), "There is no key with this name.");
    line.refused(Command::AddDisk { drive: Drive::Fdd1 });
    line.done(Command::ReleaseMouse);
}

#[test]
fn the_report_names_nobody() {
    let folder = Folder::new("report");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    line.run_until(0.5);
    line.tap("f8");
    line.run_until(0.6);
    let file = folder.path("report.txt");
    line.done(Command::Report { file: file.clone() });
    line.refused(Command::Report { file: file.clone() });
    let report = fs::read_to_string(&file).unwrap();
    assert!(report.contains("test pattern") && report.contains("BIOS ") && report.contains("port "), "{report}");
    for private in ["Test Title", "test-title", "Part 1", &*folder.0.to_string_lossy(), "/home", "/tmp"] {
        assert!(!report.contains(private), "{private}: {report}");
    }
}

#[test]
fn every_way_to_end() {
    for (key, program, reason) in [
        ("stop", false, StopReason::PowerOff),
        ("f9", true, StopReason::ProgramEnded),
        ("f9", false, StopReason::Quit),
        ("help", false, StopReason::Quit),
    ] {
        let folder = Folder::new("end");
        let mut job = job(&folder);
        if program {
            job.machine.boot = BootDevice::Dos;
            job.program = Some(Program {
                on: Some(Drive::Fdd1),
                path: "GAME.EXE".into(),
                arguments: String::new(),
                at_end: AtEnd::Close,
            });
        }
        let mut player = Player::start(&job, &folder);
        let mut line = player.connect();
        line.run_until(0.5);
        line.tap("f2");
        line.tap(key);
        line.run_until(5.0);
        if reason == StopReason::Quit {
            line.done(quit());
        }
        assert_eq!(line.rest().last(), Some(&Event::Stopped { reason }), "{key}");
        assert_eq!(player.end().code(), Some(0), "{key}");
        assert_eq!(count(&folder.path("title/media/disk 1.hdm")), 1, "{key}");
    }
}

#[test]
fn a_signal_saves_and_ends() {
    for signal in ["TERM", "HUP", "INT"] {
        let folder = Folder::new("signal");
        let mut player = Player::start(&job(&folder), &folder);
        let mut line = player.connect();
        line.tap("f2");
        line.run_until(0.2);
        let id = player.child.id().to_string();
        assert!(Process::new("kill").args(["-s", signal, &id]).status().unwrap().success());
        assert_eq!(line.rest().last(), Some(&Event::Stopped { reason: StopReason::Signal }));
        assert_eq!(player.end().code(), Some(0));
        assert_eq!(count(&folder.path("title/media/disk 1.hdm")), 1);
    }
}

#[test]
fn a_start_that_fails() {
    let try_it = |change: &dyn Fn(&mut pc98_contract::job::Job, &Folder)| {
        let folder = Folder::new("start");
        let mut job = job(&folder);
        change(&mut job, &folder);
        let mut player = Player::start(&job, &folder);
        // It may be over before anybody can connect. The exit code says it in any case.
        if let Some(rest) = player.try_connect().map(|mut line| line.rest()).filter(|rest| !rest.is_empty()) {
            assert!(matches!(rest[0], Event::Hello { .. }), "{rest:?}");
            assert_eq!(rest.last(), Some(&Event::Stopped { reason: StopReason::Failed }));
        }
        assert!(!folder.path("control").exists());
        player.end().code()
    };
    assert_eq!(try_it(&|job, _| fs::remove_file(&job.floppies[0].file).unwrap()), Some(1));
    assert_eq!(try_it(&|job, _| fs::write(&job.floppies[1].file, b"").unwrap()), Some(1));
    assert_eq!(try_it(&|job, folder| job.roms.font = Some(folder.path("no font"))), Some(1));
    assert_eq!(
        try_it(&|job, folder| fs::remove_dir_all(folder.path("title")).map(|()| job.notes.clear()).unwrap()),
        Some(1)
    );
    // A folder as a hard disk is not possible yet.
    assert_eq!(try_it(&|job, folder| job.folder = Some(folder.path("title"))), Some(4));
}

#[test]
fn a_disk_that_is_missing_can_be_put_in_later() {
    let folder = Folder::new("later");
    let mut job = job(&folder);
    job.hard_disks.push(HardDisk { file: folder.path("title/media/d.hdi"), label: "D".into(), drive: Drive::Hdd1 });
    fs::write(folder.path("title/media/d.hdi"), hard_disk(70)).unwrap();
    let missing = job.floppies[2].file.clone();
    let bytes = fs::read(&missing).unwrap();
    fs::remove_file(&missing).unwrap();
    let mut player = Player::start(&job, &folder);
    let mut line = player.connect();
    line.refused(insert(Drive::Fdd2, 3));
    fs::write(&missing, bytes).unwrap();
    line.done(insert(Drive::Fdd2, 3));
    // An image above 64 MB is not saved while the title runs, only at a pause.
    line.run_until(1.0);
    line.tap("f5");
    line.run_until(15.0);
    assert!(!line.events().iter().any(|event| matches!(event, Event::Saved { .. })));
    line.done(Command::Panel { open: true });
    assert!(line.events().iter().any(|event| matches!(event, Event::Saved { .. })));
}

#[test]
fn wrong_command_lines_and_files() {
    let folder = Folder::new("usage");
    let run = |arguments: &[&str]| {
        let output = program().args(arguments).output().unwrap();
        (output.status.code().unwrap(), String::from_utf8(output.stdout).unwrap())
    };
    for arguments in [&[][..], &["--job"], &["--play", "x"], &["--job", "a", "b"], &["--job", "/nothing"]] {
        assert_eq!(run(arguments), (2, String::new()), "{arguments:?}");
    }
    assert_eq!(run(&["--version"]).0, 0);
    assert!(run(&["--help"]).1.contains("--job FILE"));
    let file = folder.path("file.json");
    let path = file.to_str().unwrap();
    for text in ["", "{", "[]", "{}", "\u{0}", r#"{"format": 2}"#, r#"{"format": 1, "title": "a", "text": "b"}"#] {
        fs::write(&file, text).unwrap();
        assert_eq!(run(&["--job", path]).0, 2, "{text}");
        assert_eq!(run(&["--ask", path]).0, 2, "{text}");
    }
    assert_eq!(run(&["--job", folder.0.to_str().unwrap()]).0, 2);
}

#[test]
fn a_place_that_is_taken_is_not_touched() {
    let folder = Folder::new("taken");
    let job = job(&folder);
    fs::write(folder.path("control"), "mine").unwrap();
    assert_eq!(Player::start(&job, &folder).end().code(), Some(1));
    assert_eq!(fs::read_to_string(folder.path("control")).unwrap(), "mine");
}

/// Two drives with one file would each save its own state over that of the other.
#[test]
fn one_file_for_two_disks() {
    let folder = Folder::new("twice");
    let good = job(&folder);
    let first = good.floppies[0].file.clone();
    let link = folder.path("title/media/link.hdm");
    std::os::unix::fs::symlink(&first, &link).unwrap();
    let start = |job: &pc98_contract::job::Job| {
        let file = folder.path("job.json");
        fs::write(&file, job.to_json().unwrap().pretty()).unwrap();
        let mut child = program().arg("--job").arg(&file).stderr(std::process::Stdio::piped()).spawn().unwrap();
        let until = Instant::now() + Duration::from_secs(3);
        while child.try_wait().unwrap().is_none() && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(10));
        }
        let ended = child.try_wait().unwrap();
        _ = child.kill();
        let output = child.wait_with_output().unwrap();
        _ = fs::remove_file(folder.path("control"));
        (ended.and_then(|status| status.code()), String::from_utf8(output.stderr).unwrap())
    };
    // Also a disk that is not in a drive yet, and another name for the same file.
    for (number, file) in [(1, &first), (2, &first), (1, &link)] {
        let mut job = good.clone();
        job.floppies[number].file = file.clone();
        let words = format!("pc98play: floppies[{number}].file: is the same file as floppies[0].file\n");
        assert_eq!(start(&job), (Some(2), words));
    }
    let mut job = good.clone();
    for drive in [Drive::Hdd1, Drive::Hdd2] {
        job.hard_disks.push(HardDisk { file: folder.path("title/media/d.hdi"), label: "D".into(), drive });
    }
    fs::write(folder.path("title/media/d.hdi"), hard_disk(5)).unwrap();
    assert_eq!(start(&job).0, Some(2));
    // Nothing is written to two write-protected ones.
    let mut job = good;
    job.floppies[1].file = first;
    (job.floppies[0].protect, job.floppies[1].protect) = (true, true);
    assert_eq!(start(&job).0, None);
}

/// Another program may have put its own file there while the title ran.
#[test]
fn only_our_own_socket_is_removed() {
    let folder = Folder::new("replaced");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    line.next();
    fs::remove_file(folder.path("control")).unwrap();
    fs::write(folder.path("control"), "mine").unwrap();
    line.done(quit());
    player.end();
    assert_eq!(fs::read_to_string(folder.path("control")).unwrap(), "mine");
}

#[test]
fn one_connection_at_a_time() {
    let folder = Folder::new("one");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    line.run_until(0.1);
    for _ in 0..20 {
        assert_eq!(player.connect().next(), None);
    }
    line.run_until(0.2);
    for number in 1..20 {
        // Gone, and at once here again. Dropping it is not enough here: a test beside this one may be starting a program,
        // and until that runs, it holds a copy of every open file.
        line.stream.shutdown(std::net::Shutdown::Both).unwrap();
        line = player.connect();
        assert!(matches!(line.next().unwrap().event, Event::Hello { .. }));
        line.run_until(0.2 + 0.01 * f64::from(number));
    }
}

#[test]
fn hostile_lines() {
    let folder = Folder::new("hostile");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    line.next();
    line.next();
    let deep = format!("{}{}", "[".repeat(200_000), "]".repeat(200_000));
    let many = format!("{{\"command\": \"paste\", \"text\": \"{}\"}}", "\\u0000".repeat(1000));
    let wrong = [
        b"\xFF\xFE\x00\x01".to_vec(),
        b"null".to_vec(),
        b"{\"command\": \"key\", \"key\": \"nothing\"}".to_vec(),
        b"{\"command\": \"run-until\", \"seconds\": 1e999}".to_vec(),
        b"{\"command\": \"go-back\", \"session\": \"../../x\"}".to_vec(),
        b"{\"command\": \"insert\", \"drive\": \"hdd1\", \"file\": \"/dev/zero\"}".to_vec(),
        deep.into_bytes(),
        // An empty line is not a command either.
        Vec::new(),
        b" \t ".to_vec(),
    ];
    for bytes in &wrong {
        line.stream.write_all(bytes).unwrap();
        line.stream.write_all(b"\n").unwrap();
        let notice = line.next().unwrap();
        assert!(notice.id.is_none() && matches!(notice.event, Event::Refused { .. }), "{notice:?}");
    }
    // Files that never end or are no files.
    fs::create_dir(folder.path("folder.hdm")).unwrap();
    std::os::unix::fs::symlink("/dev/zero", folder.path("zero.hdm")).unwrap();
    assert!(Process::new("mkfifo").arg(folder.path("pipe.hdm")).status().unwrap().success());
    for name in ["folder.hdm", "zero.hdm", "pipe.hdm"] {
        line.refused(Command::Insert { drive: Drive::Fdd1, disk: Medium::File(folder.path(name)) });
    }
    // Control characters in a text are left out or replaced, and nothing breaks.
    line.stream.write_all(many.as_bytes()).unwrap();
    line.stream.write_all(b"\n").unwrap();
    line.run_until(1.0);
    // A line that is too long ends the connection, and the title goes on.
    _ = line.stream.write_all(&vec![b' '; 2 << 20]);
    assert_eq!(line.rest(), []);
    let mut line = player.connect();
    line.run_until(1.5);
}

/// A program that asks and never reads must not stop the title for ever.
#[test]
fn a_program_that_does_not_read() {
    let folder = Folder::new("deaf");
    let mut job = job(&folder);
    job.control.as_mut().unwrap().pace = Pace::Real;
    let mut player = Player::start(&job, &folder);
    let deaf = player.connect();
    let mut stream = deaf.stream.try_clone().unwrap();
    stream.set_write_timeout(Some(Duration::from_secs(1))).unwrap();
    let began = Instant::now();
    while stream.write_all(b"{\"id\": 1, \"command\": \"text\"}\n").is_ok() && began.elapsed().as_secs() < 30 {}
    // The deaf one is given up, and then others get their turn.
    let mut line = loop {
        let mut line = player.connect();
        if line.next().is_some() {
            break line;
        }
        assert!(began.elapsed().as_secs() < 30);
        std::thread::sleep(Duration::from_millis(50));
    };
    line.done(quit());
    assert_eq!(player.end().code(), Some(0));
    let mut end = Vec::new();
    _ = stream.read_to_end(&mut end);
}

#[test]
fn the_speed_of_the_real_computer() {
    let folder = Folder::new("speed");
    let mut job = job(&folder);
    job.control.as_mut().unwrap().pace = Pace::Real;
    let mut player = Player::start(&job, &folder);
    let mut line = player.connect();
    line.next();
    line.run_until(0.5);
    let (began, from) = (Instant::now(), line.heard.last().unwrap().time);
    line.run_until(3.5);
    let (took, passed) = (began.elapsed().as_secs_f64(), line.heard.last().unwrap().time - from);
    assert!((took / passed - 1.0).abs() < 0.02, "{passed} seconds took {took}");

    // While a disk works, waiting is shorter: half a second of light passes in a moment.
    line.tap("f7");
    line.run_until(from + 5.0);
    line.tap("f1");
    let (began, from) = (Instant::now(), line.heard.last().unwrap().time);
    line.run_until(from + 0.5);
    let fast = began.elapsed().as_secs_f64();
    assert!(fast < 0.35, "{fast}");
    // The panel stops the time.
    line.done(Command::Panel { open: true });
    let time = line.heard.last().unwrap().time;
    std::thread::sleep(Duration::from_millis(300));
    line.done(Command::Save);
    assert_eq!(line.heard.last().unwrap().time, time);
    line.done(Command::Panel { open: false });
    // Nobody waits any more: a new connection gets its turn long before the time is over.
    line.send(Command::RunUntil { seconds: 100_000.0 });
    drop(line);
    let mut line = player.connect();
    line.next();
    line.done(quit());
    assert_eq!(player.end().code(), Some(0));
}

/// Every order gets its answer, also one that comes too late, and the last line is the end.
#[test]
fn orders_after_the_end() {
    let folder = Folder::new("late");
    let mut player = Player::start(&job(&folder), &folder);
    let mut line = player.connect();
    line.run_until(0.1);
    let first = line.send(quit());
    for _ in 0..50 {
        line.send(Command::Text);
    }
    let mut heard = Vec::new();
    while let Some(notice) = line.next() {
        heard.push(notice);
    }
    assert_eq!((heard[0].id, &heard[0].event), (Some(first), &Event::Done));
    assert_eq!(heard.last().unwrap().event, Event::Stopped { reason: StopReason::Quit });
    let ids: Vec<_> = heard.iter().filter_map(|notice| notice.id).collect();
    assert!(ids.iter().zip(first..).all(|(have, want)| *have == want), "{ids:?}");
}
