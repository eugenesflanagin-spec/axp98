// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The examples are read and written, and the files of `wrong.json` are refused with a useful message.
//! `pc98/tools/check_schemas.py` puts the same files to the schemas.

use std::{collections::BTreeSet, fs, path::PathBuf, process};

use pc98_contract::{
    control::{
        Command, Event, KeyAction, LONGEST_LINE, Medium, Notice, Order, Question, Setting, changed_settings,
        read_settings, reason,
    },
    engine::Drive,
    form::{FormError, Word},
    job::{AtEnd, BootDevice, DosVersion, Job, KeyMode, Model, Pace, PadMode, SoundBoard},
    json::{self, Value},
    keys::{self, MouseButton},
    roms::RomPiece,
    text::{Glyph, TextLayer},
};

fn example(name: &str) -> Vec<u8> {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("examples").join(name);
    fs::read(&path).unwrap_or_else(|error| panic!("{}: {error}", path.display()))
}

fn read(name: &str, text: &[u8]) -> Result<Value, FormError> {
    let raw = |file: &str| Ok(example(file));
    match name.split(['-', '.']).next() {
        Some("job") => Job::from_json(text)?.to_json(),
        Some("piece") => RomPiece::from_json(text, raw)?.to_json("piece.bin"),
        Some("question" | "message") => Question::from_json(text)?.to_json(),
        Some("settings") => changed_settings(&read_settings(text)?),
        _ => panic!("{name}?"),
    }
}

#[test]
fn examples_are_read_and_written() {
    for name in [
        "job-floppies.json",
        "job-hard-disk.json",
        "job-folder.json",
        "job-cd.json",
        "piece.json",
        "question.json",
        "message.json",
        "settings.json",
    ] {
        let written = read(name, &example(name)).unwrap_or_else(|error| panic!("{name}: {error}"));
        assert_eq!(read(name, written.pretty().as_bytes()).as_ref(), Ok(&written), "{name}");
        // Nothing of the example is lost: every value is found again in what was written.
        let original = json::parse(&example(name)).unwrap();
        contains(name, &written, &original);
    }
}

/// Fails when `part` has a value that `whole` does not have. `whole` may have more: the defaults.
fn contains(place: &str, whole: &Value, part: &Value) {
    match (whole, part) {
        (Value::Object(whole), Value::Object(part)) => {
            for (name, value) in part {
                let place = format!("{place}.{name}");
                let found = whole.iter().find(|(known, _)| known == name).unwrap_or_else(|| panic!("{place} is lost"));
                contains(&place, &found.1, value);
            }
        }
        (Value::List(whole), Value::List(part)) => {
            assert_eq!(whole.len(), part.len(), "{place}");
            whole.iter().zip(part).for_each(|(whole, part)| contains(place, whole, part));
        }
        _ => assert_eq!(whole, part, "{place}"),
    }
}

#[test]
fn the_jobs_say_what_they_should() {
    let job = Job::from_json(&example("job-floppies.json")).unwrap();
    assert_eq!((job.machine.model, job.machine.boot), (Model::Pc9801Ra, BootDevice::Fdd1));
    assert_eq!((job.sound.board, job.sound.volume), (SoundBoard::Both, 80));
    assert_eq!(job.floppies[1].drive, Some(Drive::Fdd2));
    assert_eq!(job.floppies[2].drive, None);
    assert_eq!(job.floppies[2].file.as_os_str().as_encoded_bytes().last_chunk(), Some(b"\x83\x86\x81[\x83U.hdm"));
    assert_eq!(job.input.pad_keys["a"], keys::code("space").unwrap());
    assert_eq!(job.control.unwrap().pace, Pace::Steps);

    let job = Job::from_json(&example("job-folder.json")).unwrap();
    assert_eq!((job.machine.dos, job.input.keys), (DosVersion::Dos310, KeyMode::Character));
    assert_eq!(job.folder_drive(), Some(Drive::Hdd1));
    let program = job.program.as_ref().unwrap();
    assert_eq!((program.on, program.at_end), (None, AtEnd::Wait));
    assert!(job.settings_file.is_some());
    let machine = job.machine_job(48_000, Vec::new());
    assert_eq!((machine.boot, machine.sample_rate, machine.dos), (BootDevice::Dos, 48_000, DosVersion::Dos310));

    let job = Job::from_json(&example("job-cd.json")).unwrap();
    assert_eq!(job.machine_job(48_000, Vec::new()).cd, Some("/path/of/discs/story.cue".into()));
}

#[test]
fn a_program_that_ends_closes_the_window_when_nothing_else_is_said() {
    let mut value = json::parse(&example("job-folder.json")).unwrap();
    change(&mut value, &["program".into(), "at_end".into()], &Value::Null);
    assert_eq!(Job::from_json(value.line().as_bytes()).unwrap().program.unwrap().at_end, AtEnd::Close);
}

#[test]
fn a_setting_that_was_changed_twice_is_noted_once() {
    let settings = [Setting::Volume(50), Setting::Pad(PadMode::Off), Setting::Volume(70)];
    let file = changed_settings(&settings).unwrap();
    let read = read_settings(file.pretty().as_bytes());
    assert_eq!(read, Ok(vec![Setting::Pad(PadMode::Off), Setting::Volume(70)]));
    assert_eq!(read_settings(changed_settings(&[]).unwrap().line().as_bytes()), Ok(vec![]));
}

fn lines(name: &str) -> Vec<String> {
    String::from_utf8(example(name)).unwrap().lines().map(str::to_owned).collect()
}

#[test]
fn every_command_and_event_has_an_example() {
    let schema = fs::read(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("control.schema.json")).unwrap();
    let schema = json::parse(&schema).unwrap();
    let field = |value: &Value, name: &str| match value {
        Value::Object(fields) => fields.iter().find(|(known, _)| known == name).map(|(_, value)| value.clone()),
        _ => None,
    };
    for (kind, file) in [("command", "commands.jsonl"), ("event", "events.jsonl")] {
        let mut shown = BTreeSet::new();
        for line in lines(file) {
            let value = json::parse(line.as_bytes()).unwrap();
            let written = if kind == "command" {
                Order::from_json(line.as_bytes()).and_then(|order| order.to_line())
            } else {
                Notice::from_json(line.as_bytes()).and_then(|notice| notice.to_line())
            };
            let written = written.unwrap_or_else(|error| panic!("{line}: {error}"));
            contains(&line, &json::parse(written.as_bytes()).unwrap(), &value);
            assert!(!written.contains('\n'));
            let Some(Value::Text(name)) = field(&value, kind) else { panic!("{line}") };
            shown.insert(name);
        }
        let Some(Value::List(forms)) = field(&field(&field(&schema, "$defs").unwrap(), kind).unwrap(), "oneOf") else {
            panic!("{kind} in the schema");
        };
        let named: BTreeSet<_> = forms
            .iter()
            .map(|form| {
                let name = field(&field(&field(form, "properties").unwrap(), kind).unwrap(), "const");
                let Some(Value::Text(name)) = name else { panic!("{kind} without a name") };
                name
            })
            .collect();
        assert_eq!(shown, named, "{kind}");
    }
}

#[test]
fn some_lines_in_detail() {
    let order = |line: &str| Order::from_json(line.as_bytes()).unwrap();
    let insert = order(r#"{"id": 5, "command": "insert", "drive": "fdd1", "disk": 3}"#);
    assert_eq!(insert, Order { id: Some(5), command: Command::Insert { drive: Drive::Fdd1, disk: Medium::Number(3) } });
    let text = lines("events.jsonl").into_iter().find(|line| line.contains("codes")).unwrap();
    let Event::Text { layer: Some(layer), .. } = Notice::from_json(text.as_bytes()).unwrap().event else { panic!() };
    assert_eq!((layer.columns, layer.cells.len(), layer.cursor), (80, 160, Some((0, 4))));
    assert_eq!(layer.cells[2].glyph(), Glyph::Left(0x3021));
    assert_eq!(layer.cells[3].glyph(), Glyph::Right(0x3021));
}

#[test]
fn wrong_files_are_refused() {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/wrong.json");
    let Value::Object(groups) = json::parse(&fs::read(path).unwrap()).unwrap() else { panic!() };
    let mut count = 0;
    for (group, cases) in groups {
        let Value::List(cases) = cases else { continue };
        for case in cases {
            count += 1;
            let Value::List(case) = case else { panic!() };
            let (result, wanted) = match &case[..] {
                [Value::Text(line), Value::Text(wanted)] => {
                    let result = if group == "commands" {
                        Order::from_json(line.as_bytes()).and_then(|order| order.to_line())
                    } else {
                        Notice::from_json(line.as_bytes()).and_then(|notice| notice.to_line())
                    };
                    (result, wanted)
                }
                [Value::List(place), value, Value::Text(wanted)] => {
                    let name = group.rsplit(": ").next().unwrap();
                    let mut whole = json::parse(&example(name)).unwrap();
                    change(&mut whole, place, value);
                    (read(name, whole.line().as_bytes()).map(|value| value.line()), wanted)
                }
                _ => panic!("{case:?}"),
            };
            let error = result.expect_err(&format!("{group}: {case:?} was taken")).to_string();
            assert!(error.contains(wanted.as_str()), "{group}: {case:?}\n  said: {error}");
        }
    }
    assert!(count > 80, "{count}");
}

/// Sets the value at a place, or removes it when the new value is null.
fn change(whole: &mut Value, place: &[Value], new: &Value) {
    match (whole, place) {
        (Value::Object(fields), [Value::Text(name)]) => {
            let at = fields.iter().position(|(known, _)| known == name);
            match (at, new) {
                (Some(at), Value::Null) => _ = fields.remove(at),
                (Some(at), _) => fields[at].1 = new.clone(),
                (None, _) => fields.push((name.clone(), new.clone())),
            }
        }
        (Value::Object(fields), [Value::Text(name), rest @ ..]) => {
            let field = fields.iter_mut().find(|(known, _)| known == name).unwrap_or_else(|| panic!("no {name}"));
            change(&mut field.1, rest, new);
        }
        (Value::List(items), [Value::Number(at)]) => items[*at as usize] = new.clone(),
        (Value::List(items), [Value::Number(at), rest @ ..]) => change(&mut items[*at as usize], rest, new),
        _ => panic!("no such place"),
    }
}

/// The 386 and 486 models have 32 address lines.
#[test]
fn every_address_can_be_told() {
    for address in [0, 0xFD80E, 0xFF_FFFF, 0x100_0000, 0x1234_5678, u32::MAX] {
        for event in [
            Event::Halted { address },
            Event::UnknownBios { interrupt: 0x18, function: 0x1E, address },
            Event::UnknownPort { port: 1, value: None, address },
        ] {
            let notice = Notice { time: 1.5, id: None, event };
            let line = notice.to_line().unwrap();
            assert!(line.contains(&format!("\"address\": \"0x{address:08X}\"")), "{line}");
            assert_eq!(Notice::from_json(line.as_bytes()), Ok(notice));
        }
    }
}

/// Who makes a wrong value in Rust hears it at once and not from the other side.
#[test]
fn writers_refuse_what_readers_refuse() {
    fn refused<T: std::fmt::Debug>(result: Result<T, FormError>, place: &str) {
        let error = result.expect_err(place);
        assert_eq!(error.place, place, "{error}");
        assert!(!error.reason.is_empty());
    }
    let key = |key| Command::Key { key, action: KeyAction::Tap };
    for (command, place) in [
        (key(0x57), "key"),
        (key(0xFF), "key"),
        (key(0x1C | keys::RELEASED), "key"),
        (Command::Mouse { dx: 0, dy: 0, buttons: vec![MouseButton::Left; 2] }, "buttons[1]"),
        (Command::Pad { port: 3, pressed: vec![] }, "port"),
        (Command::Insert { drive: Drive::Hdd1, disk: Medium::Number(1) }, "drive"),
        (Command::Insert { drive: Drive::Cd, disk: Medium::Number(1) }, "disk"),
        (Command::Insert { drive: Drive::Fdd1, disk: Medium::Number(0) }, "disk"),
        (Command::Insert { drive: Drive::Fdd1, disk: Medium::File("a.hdm".into()) }, "file"),
        (Command::GoBack { session: "../x".into() }, "session"),
        (Command::Set(Setting::Volume(101)), "value"),
        (Command::Set(Setting::PanelKey(String::new())), "value"),
        (Command::RunUntil { seconds: f64::NAN }, "seconds"),
        (Command::Paste { text: "a".repeat(LONGEST_LINE) }, ""),
    ] {
        refused(Order { id: Some(1), command }.to_line(), place);
    }
    let layer = |columns, cursor| Event::Text {
        lines: vec![],
        layer: Some(TextLayer { cursor, ..TextLayer::new(columns, 2) }),
    };
    for (event, place) in [
        (Event::Refused { reason: "two\nlines".into() }, "reason"),
        (Event::NotBootable { reason: String::new() }, "reason"),
        (Event::KeyOn { count: 0 }, "count"),
        (Event::Saved { file: "a.hdm".into() }, "file"),
        (Event::Hello { engine: " ".into() }, "engine"),
        (Event::Picture { file: "/a".into(), width: 1, height: 1, sha256: "AB".into() }, "sha256"),
        (layer(79, None), "codes[0]"),
        (layer(0, None), "codes"),
        (layer(80, Some((0, 80))), "cursor[1]"),
        (layer(80, Some((1 << 32, 0))), "cursor[0]"),
    ] {
        refused(Notice { time: 0.0, id: None, event }.to_line(), place);
    }
    for time in [f64::NAN, f64::INFINITY, -1.0] {
        refused(Notice { time, id: None, event: Event::Done }.to_line(), "time");
    }

    let question = Question { title: "A".into(), text: "B".into(), choices: vec![], default: 1 };
    assert!(question.to_json().is_ok());
    refused(Question { choices: vec!["one".into()], ..question.clone() }.to_json(), "choices");
    refused(Question { default: 2, ..question.clone() }.to_json(), "default");
    refused(Question { title: "two\nlines".into(), ..question }.to_json(), "title");

    let good = Job::from_json(&example("job-floppies.json")).unwrap();
    assert_eq!(good.check(), Ok(()));
    type Change = fn(&mut Job);
    let changes: [(Change, &str); 9] = [
        (|job| job.title.id = "../x".into(), "title.id"),
        (|job| job.title.name.clear(), "title.name"),
        (|job| job.title_folder = "titles".into(), "title_folder"),
        (|job| job.sound.volume = 200, "sound.volume"),
        (|job| job.machine.mhz = Some(f64::NAN), "machine.mhz"),
        (|job| _ = job.input.pad_keys.insert("a".into(), 0x57), "input.pad_keys.a"),
        (|job| _ = job.input.pad_keys.insert("knob".into(), 0x34), "input.pad_keys.knob"),
        (|job| job.input.pad = PadMode::Off, "input.pad_keys"),
        (|job| job.floppies[0].drive = Some(Drive::Hdd1), "floppies[0].drive"),
    ];
    for (change, place) in changes {
        let mut job = good.clone();
        change(&mut job);
        refused(job.check(), place);
        refused(job.to_json(), place);
    }

    let piece = RomPiece::from_json(&example("piece.json"), |file| Ok(example(file))).unwrap();
    refused(piece.to_json("../piece.bin"), "file");
    refused(RomPiece { address: 0x10_0000, ..piece.clone() }.to_json("piece.bin"), "address");
    refused(RomPiece { name: String::new(), ..piece }.to_json("piece.bin"), "name");
}

/// A command from outside can have anything in it. Its answer must still be one good line.
#[test]
fn a_reason_can_always_be_sent() {
    let name = "x\\n".repeat(200_000);
    let long = Order::from_json(format!("{{\"command\": \"save\", \"{name}\": 1}}").as_bytes()).unwrap_err();
    for (why, wanted) in [
        ("no space left on the disk".to_owned(), "no space left on the disk"),
        ("one\r\n\ttwo\n".into(), "one   two"),
        ("\n \u{85}".into(), "no reason is known"),
        ("あ".repeat(1000), &"あ".repeat(1000)),
        ("あ".repeat(1001), &("あ".repeat(1000) + "...")),
        (long.to_string(), &("x ".repeat(500) + "...")),
    ] {
        assert_eq!(reason(&why), wanted);
        let notice = Notice { time: 0.0, id: Some(1), event: Event::Refused { reason: reason(why) } };
        assert_eq!(Notice::from_json(notice.to_line().unwrap().as_bytes()), Ok(notice));
    }
}

#[test]
fn a_line_that_is_too_long_is_refused() {
    let line = |length: usize| format!("{{\"command\": \"save\"{}}}", " ".repeat(length - 19));
    assert_eq!(line(100).len(), 100);
    assert!(Order::from_json(line(LONGEST_LINE - 1).as_bytes()).is_ok(), "with its line end it fits");
    let error = Order::from_json(line(LONGEST_LINE).as_bytes()).unwrap_err();
    assert!(error.reason.contains("longer than"), "{error}");
}

/// `pc98-check --print piece` names the raw file that the description names, whatever it is called.
#[test]
fn the_program_prints_a_piece_that_can_be_read_again() {
    let folder = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(format!("piece-{}", process::id()));
    fs::create_dir_all(&folder).unwrap();
    let check = |arguments: &[&str]| {
        let program = env!("CARGO_BIN_EXE_pc98-check");
        let done = process::Command::new(program).args(arguments).current_dir(&folder).output().unwrap();
        (done.status.success(), String::from_utf8(done.stdout).unwrap(), String::from_utf8(done.stderr).unwrap())
    };
    fs::write(folder.join("lio.rom"), example("piece.bin")).unwrap();
    let text = String::from_utf8(example("piece.json")).unwrap().replace("\"piece.bin\"", "\"lio.rom\"");
    fs::write(folder.join("first.json"), text).unwrap();
    let (good, printed, _) = check(&["--print", "piece", "first.json"]);
    assert!(good && printed.contains("\"file\": \"lio.rom\""), "{printed}");
    fs::write(folder.join("again.json"), &printed).unwrap();
    assert_eq!(check(&["--print", "piece", "again.json"]), (true, printed, String::new()));
    fs::remove_file(folder.join("lio.rom")).unwrap();
    let (good, _, said) = check(&["piece", "again.json"]);
    assert!(!good && said.starts_with("again.json: lio.rom: ") && said.lines().count() == 1, "{said}");
    fs::remove_dir_all(folder).unwrap();
}

/// The words of the contract that `pc98run` 0.1 uses in its profiles.
#[test]
fn words_of_the_launcher() {
    for word in ["26k", "86", "86+26k", "none"] {
        assert!(SoundBoard::from_word(word).is_some(), "{word}");
    }
    assert!(Drive::ALL.iter().enumerate().all(|(at, drive)| *drive as usize == at));
    assert_eq!(BootDevice::Hdd2.drive(), Some(Drive::Hdd2));
    assert_eq!(BootDevice::Dos.drive(), None);
}
