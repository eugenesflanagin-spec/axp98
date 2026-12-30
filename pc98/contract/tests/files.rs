// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The examples are read and written, and the files of `wrong.json` are refused with a useful message.
//! `pc98/tools/check_schemas.py` puts the same files to the schemas.

use std::{collections::BTreeSet, fs, path::PathBuf};

use pc98_contract::{
    control::{Command, Event, Medium, Notice, Order, Question},
    engine::Drive,
    form::{FormError, Word},
    job::{BootDevice, DosVersion, Job, KeyMode, Model, Pace, SoundBoard},
    json::{self, Value},
    keys,
    roms::RomPiece,
    text::Glyph,
};

fn example(name: &str) -> Vec<u8> {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("examples").join(name);
    fs::read(&path).unwrap_or_else(|error| panic!("{}: {error}", path.display()))
}

fn read(name: &str, text: &[u8]) -> Result<Value, FormError> {
    let raw = |file: &str| Ok(example(file));
    match name.split(['-', '.']).next() {
        Some("job") => Job::from_json(text).map(|job| job.to_json()),
        Some("piece") => RomPiece::from_json(text, raw).map(|piece| piece.to_json("piece.bin")),
        Some("question" | "message") => Question::from_json(text).map(|question| question.to_json()),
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
    assert_eq!(job.program.as_ref().unwrap().on, None);
    let machine = job.machine_job(48_000, Vec::new());
    assert_eq!((machine.boot, machine.sample_rate, machine.dos), (BootDevice::Dos, 48_000, DosVersion::Dos310));

    let job = Job::from_json(&example("job-cd.json")).unwrap();
    assert_eq!(job.machine_job(48_000, Vec::new()).cd, Some("/path/of/discs/story.cue".into()));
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
                Order::from_json(line.as_bytes()).map(|order| order.to_line())
            } else {
                Notice::from_json(line.as_bytes()).map(|notice| notice.to_line())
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
                        Order::from_json(line.as_bytes()).map(|order| order.to_line())
                    } else {
                        Notice::from_json(line.as_bytes()).map(|notice| notice.to_line())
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
