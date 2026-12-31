// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The proof that no save is lost or half written: a story of five starts of a title is played on the model of a file
//! system, and it is stopped before every single step. For each stop, everything that the disk may hold is looked at.

use std::{
    collections::{BTreeMap, HashSet},
    path::Path,
};

use crate::{
    Kind, Limits, Options, SaveError, Store,
    model::{Model, Plan},
};

const A: &str = "/t/media/Disk 01 - A.hdm";
const B: &str = "/t/media/Disk 02 - B.d88";
/// Files that are none of our business: the list of disks, and an unfinished copy of the launcher.
const OTHERS: [&str; 2] = ["/t/manifest.json", "/t/media/Disk 03 - C.hdm.part"];

#[derive(Debug, Clone, Copy)]
enum Act {
    Start,
    Save(&'static str, u32),
    /// To the oldest session that there is.
    GoBack,
    End,
}
use Act::*;

const STORY: [Act; 19] = [
    Start,
    Save(A, 1),
    Save(B, 1),
    Save(A, 2),
    End,
    Start,
    Save(A, 3),
    Save(A, 3),
    End,
    Start,
    Save(B, 2),
    Save(A, 4),
    End,
    Start,
    GoBack,
    Save(A, 5),
    End,
    Start,
    Save(B, 6),
];

fn content(file: &str, version: u32) -> Vec<u8> {
    let name = if file == A { 'A' } else { 'B' };
    (0..6).flat_map(|n| format!("{name}{version}.{n} ").into_bytes()).collect()
}

fn text(bytes: &[u8]) -> String {
    String::from_utf8_lossy(bytes).into_owned()
}

fn options() -> Options {
    Options { limits: Limits { sessions: 3, bytes: u64::MAX }, ..Options::default() }
}

fn new_title(fat: bool) -> Model {
    let model = Model::new(&["/t", "/t/media"]);
    model.put(A, &content(A, 0));
    model.put(B, &content(B, 0));
    OTHERS.iter().for_each(|path| model.put(path, path.as_bytes()));
    model.plan(Plan { fat, ..Plan::default() });
    model
}

/// All files on the disk. The folder of a session has only its number here, because its date depends on the steps.
type Disk = BTreeMap<String, String>;

fn look(model: &Model) -> Disk {
    let short = |path: String| match path.strip_prefix("/t/history/") {
        Some(rest) if rest.as_bytes()[0].is_ascii_digit() => {
            format!("/t/history/{}/{}", &rest[..4], rest.split_once('/').unwrap().1)
        }
        _ => path,
    };
    let text = |path: &String| text(&model.get(path).unwrap());
    model
        .paths()
        .into_iter()
        .filter(|path| !path.ends_with("lock") && !path.ends_with("session.json"))
        .map(|path| (short(path.clone()), text(&path)))
        .collect()
}

fn copies(disk: &Disk) -> impl Iterator<Item = (&String, &String)> {
    disk.iter().filter(|(path, _)| path.starts_with("/t/history/0"))
}

/// What went wrong in a story.
#[derive(Default)]
struct Trouble {
    errors: Vec<SaveError>,
    /// A save was good, but the store said that it could not keep the former state.
    not_kept: usize,
}

/// Plays the story and returns the disk after every act that ended well. With `trouble`, an act that fails is tried
/// again after the fault is over, as a user does who has made room.
fn play(model: &Model, mut trouble: Option<&mut Trouble>) -> Vec<Disk> {
    let (mut done, mut store, mut not_kept) = (vec![look(model)], None, 0);
    for act in STORY {
        let mut run = |store: &mut Option<Store>| -> crate::Result<()> {
            match act {
                Start => {
                    let new = store.insert(Store::open_on(Box::new(model.clone()), Path::new("/t"), options())?);
                    new.load(Path::new(A))?;
                    new.load(Path::new(B))?;
                }
                Save(file, version) => {
                    let saved = store.as_mut().unwrap().save(Path::new(file), &content(file, version))?;
                    assert!(!saved.changed_outside);
                    not_kept += usize::from(saved.not_kept.is_some());
                }
                GoBack => {
                    let store = store.as_mut().unwrap();
                    let oldest = store.sessions()?[0].name.clone();
                    store.go_back(&oldest)?;
                }
                End => *store = None,
            }
            Ok(())
        };
        let result = run(&mut store);
        if model.was_stopped() {
            // Whatever the program knew then, it could not tell anyone any more.
            return done;
        }
        if let Err(error) = result {
            let Some(trouble) = &mut trouble else { return done };
            trouble.errors.push(error);
            // Whatever went wrong, the disks are whole, each with the old or the new state.
            let (now, last) = (look(model), done.last().unwrap());
            let is_unfinished = store.as_ref().is_some_and(|store| store.unfinished().is_some());
            for file in [A, B] {
                let is_good = now[file] == last[file]
                    || match act {
                        Save(name, version) => name == file && now[file] == text(&content(file, version)),
                        // After an error nothing has changed, and if even that failed, the user is told.
                        GoBack => is_unfinished && now[file] == text(&content(file, 0)),
                        Start | End => false,
                    };
                assert!(is_good, "{act:?} {file} {:#?}", model.steps());
            }
            model.mend();
            run(&mut store).unwrap_or_else(|error| panic!("{act:?} again: {error} {:#?}", model.steps()));
            // Now it was called good, so it is on the disk itself.
            if let Save(file, _) = act {
                assert_eq!(model.certain(file), model.get(file), "{act:?} again {:#?}", model.steps());
            }
        }
        done.push(look(model));
    }
    if let Some(trouble) = trouble {
        trouble.not_kept = not_kept;
    }
    done
}

/// Looks at one disk after a stop. `last` is the disk after the last act that ended, `next` the disk that the
/// interrupted act would have left.
fn check(model: &Model, last: &Disk, next: &Disk, what: &str) {
    let now = look(model);
    let told = || format!("{what}\nlast {last:#?}\nnext {next:#?}\nnow {now:#?}");
    for file in [A, B] {
        let bytes = now.get(file).unwrap_or_else(|| panic!("{file} is gone: {}", told()));
        assert!(*bytes == last[file] || *bytes == next[file], "{file} is wrong: {}", told());
    }
    for (path, bytes) in copies(last) {
        // What was in the history stays there, if it was not to be tidied away.
        assert!(!next.contains_key(path) || now.get(path) == Some(bytes), "{path} is lost: {}", told());
    }
    for path in OTHERS {
        assert_eq!(now[path], path, "{path}");
    }
}

/// Starts the title again after a stop, looks at everything, and plays on.
fn recover(model: &Model, last: &Disk, next: &Disk, what: &str) {
    check(model, last, next, what);
    let mut store = Store::open_on(Box::new(model.clone()), Path::new("/t"), options()).expect(what);
    store.tidy().unwrap_or_else(|error| panic!("{what}: tidying failed: {error}"));
    check(model, last, next, what);
    let now = look(model);
    let is_left = |path: &String| path.contains(".axp98-") && !(model.is_fat() && path.contains(".axp98-twin-"));
    assert!(!now.keys().any(|path| is_left(path) || path.contains(".removing-")), "{what} {now:#?}");
    for (path, bytes) in copies(&now) {
        let good = [last.get(path), next.get(path)];
        assert!(good.contains(&Some(bytes)), "{path} is not what it was: {what}\n{last:#?}\n{next:#?}\n{now:#?}");
    }
    let is_mixed = [last, next].iter().all(|disk| [A, B].iter().any(|&file| disk[file] != now[file]));
    assert!(!is_mixed || store.unfinished().is_some(), "disks of two days, and nobody is told: {what} {now:#?}");

    for file in [A, B] {
        assert_eq!(text(&store.load(Path::new(file)).unwrap()), now[file]);
        store.save(Path::new(file), &content(file, 99)).expect(what);
        assert_eq!(model.get(file).unwrap(), content(file, 99), "{what}");
        let sessions = store.sessions().unwrap();
        let copy = sessions.last().unwrap().copies.iter().find(|copy| copy.of == Path::new(file)).expect(what);
        assert_eq!(text(&model.get(copy.at.to_str().unwrap()).unwrap()), now[file], "{what}");
    }
}

/// After the next start the older launcher runs an emulator that writes into the disks themselves. That must not
/// reach the history.
fn written_in_place(model: &Model, what: &str) {
    drop(Store::open_on(Box::new(model.clone()), Path::new("/t"), options()).expect(what));
    let before = look(model);
    [A, B].iter().for_each(|file| model.put(file, b"in place"));
    assert!(copies(&before).eq(copies(&look(model))), "{what}");
}

fn number_of_steps(fat: bool) -> (Vec<Disk>, usize) {
    let model = new_title(fat);
    let whole = play(&model, None);
    assert_eq!(whole.len(), STORY.len() + 1);
    (whole, model.steps().len())
}

#[test]
fn the_story_itself() {
    for fat in [false, true] {
        let (whole, steps) = number_of_steps(fat);
        let end = whole.last().unwrap();
        // The fourth start went back to the oldest of three sessions, number 1: A and B as they were in the beginning.
        let gone_back = STORY.iter().position(|act| matches!(act, GoBack)).unwrap() + 1;
        assert_eq!(whole[gone_back][A], text(&content(A, 0)));
        assert_eq!(whole[gone_back][B], text(&content(B, 0)));
        assert_eq!(end[A], text(&content(A, 5)));
        assert_eq!(end[B], text(&content(B, 6)));
        let kept: Vec<_> = copies(end).map(|(path, _)| path.as_str()).collect();
        assert_eq!(kept.len(), 4, "{kept:#?}");
        assert!(steps > 100, "{steps}");
    }
}

/// The program is ended at every step (crash, `kill -9`, out of memory).
#[test]
fn stopped_at_every_step() {
    for fat in [false, true] {
        let (whole, steps) = number_of_steps(fat);
        for stop in 0..steps {
            let model = new_title(fat);
            model.plan(Plan { stop_at: Some(stop), fat, ..Plan::default() });
            let done = play(&model, None);
            assert!(model.was_stopped());
            let what = format!("stopped at {stop}: {:#?}", model.steps().last());
            recover(&model.after_kill(), &whole[done.len() - 1], &whole[done.len()], &what);
            written_in_place(&model.after_kill(), &what);
        }
    }
}

/// The power fails at every step, with everything that the disk can hold then. For each different disk, the power
/// fails once more at every step of the next start.
#[test]
fn power_failure_at_every_step() {
    let (mut disks, mut second) = (0, 0);
    for fat in [false, true] {
        let (whole, steps) = number_of_steps(fat);
        let mut seen = HashSet::new();
        for stop in 0..steps {
            let model = new_title(fat);
            model.plan(Plan { stop_at: Some(stop), fat, ..Plan::default() });
            let done = play(&model, None);
            let (last, next) = (&whole[done.len() - 1], &whole[done.len()]);
            let what = format!("power failed at {stop} after {:#?}", model.steps().last());
            for disk in model.after_power_failure() {
                if !seen.insert((done.len(), disk.contents())) {
                    continue;
                }
                disks += 1;
                let again = disk.after_kill();
                recover(&disk, last, next, &what);
                for stop in 0.. {
                    let model = again.after_kill();
                    model.plan(Plan { stop_at: Some(stop), fat, ..Plan::default() });
                    let opened = Store::open_on(Box::new(model.clone()), Path::new("/t"), options());
                    if !model.was_stopped() {
                        break;
                    }
                    drop(opened);
                    for disk in model.after_power_failure() {
                        if !seen.insert((done.len(), disk.contents())) {
                            continue;
                        }
                        second += 1;
                        recover(&disk, last, next, &format!("{what}, and again at {stop}"));
                    }
                }
            }
        }
    }
    println!("{disks} disks after a power failure, {second} after a second one");
    assert!(disks > 500 && second > 500, "{disks} {second}");
}

/// Every step fails once, or from then on until the user has done something about it. The act is reported as failed
/// or is really done, and it works after the fault is over. The power may fail right after the error.
#[test]
fn every_step_fails() {
    const FAULTS: [(i32, Kind); 5] = [
        (28, Kind::DiskFull),
        (122, Kind::DiskFull),
        (5, Kind::DeviceError),
        (13, Kind::NoPermission),
        (30, Kind::ReadOnly),
    ];
    let gone_back = STORY.iter().position(|act| matches!(act, GoBack)).unwrap() + 1;
    for fat in [false, true] {
        let (whole, steps) = number_of_steps(fat);
        for (number, kind) in FAULTS {
            for (step, fails_on) in (0..steps).flat_map(|step| [(step, false), (step, true)]) {
                let model = new_title(fat);
                model.plan(Plan { fail_at: Some((step, number)), fails_on, fat, ..Plan::default() });
                let mut trouble = Trouble::default();
                let done = play(&model, Some(&mut trouble));
                assert!(trouble.errors.iter().all(|error| error.kind == kind), "{:?} at {step}", trouble.errors);
                assert_eq!(done.len(), whole.len());
                // A state that could not be kept cannot come back. Everything else is as it is without the fault.
                let compared = if trouble.not_kept == 0 { whole.len() } else { gone_back };
                for (place, (disk, good)) in done.iter().zip(&whole).take(compared).enumerate() {
                    for file in [A, B] {
                        assert_eq!(disk[file], good[file], "{number} at {step}, act {place}");
                    }
                }
            }
        }
    }
}

#[test]
fn power_failure_after_an_error() {
    let (whole, steps) = number_of_steps(false);
    for step in 0..steps {
        let model = new_title(false);
        model.plan(Plan { fail_at: Some((step, 5)), fails_on: true, ..Plan::default() });
        let done = play(&model, None);
        if done.len() == whole.len() {
            continue;
        }
        for disk in model.after_power_failure() {
            check(&disk, &whole[done.len() - 1], &whole[done.len()], &format!("input/output error at {step}"));
        }
    }
}
