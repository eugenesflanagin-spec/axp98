// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! What the store and the writer do, one rule at a time, on the model of a file system.

use std::{
    path::{Path, PathBuf},
    time::{Duration, Instant, UNIX_EPOCH},
};

use pc98_contract::job::Saves;

use crate::{
    Kind, Limits, Moment, News, Options, Outcome, Result, Session, Store, Timing, Why, Writer, history,
    model::{Model, Plan},
};

const A: &str = "/t/media/a.hdm";
const B: &str = "/t/media/b.hdm";
const OWN: &str = "/games/own.hdm";

fn title() -> Model {
    let model = Model::new(&["/t", "/t/media", "/t/drive_c", "/u", "/u/media", "/games", "/stick"]);
    for path in [A, B, OWN] {
        model.put(path, b"old");
    }
    model
}

fn open_with(model: &Model, options: Options) -> Result<Store> {
    Store::open_on(Box::new(model.clone()), Path::new("/t"), options)
}

fn open(model: &Model) -> Store {
    open_with(model, Options::default()).unwrap()
}

fn originals() -> Options {
    Options { saves: Saves::Original, ..Options::default() }
}

fn save(store: &mut Store, path: &str, bytes: &str) -> crate::Saved {
    store.save(Path::new(path), bytes.as_bytes()).unwrap()
}

fn kind<T>(result: Result<T>) -> Kind {
    result.err().expect("this should have failed").kind
}

/// `media/a.hdm=old` for each copy of a session.
fn told(model: &Model, session: &Session) -> Vec<String> {
    let text = |path: &Path| String::from_utf8(model.get(path.to_str().unwrap()).unwrap()).unwrap();
    session.copies.iter().map(|copy| format!("{}={}", copy.of.display(), text(&copy.at))).collect()
}

fn all(model: &Model, store: &Store) -> Vec<(Option<Why>, Vec<String>)> {
    store.sessions().unwrap().iter().map(|session| (session.why, told(model, session))).collect()
}

// ------------------------------------------------------------------------------------------------------ saving

#[test]
fn a_session_keeps_the_state_before_it_once() {
    let model = title();
    let mut store = open(&model);
    let first = save(&mut store, A, "one");
    assert!(first.written && first.kept.is_some() && first.not_kept.is_none() && !first.changed_outside);
    assert_eq!(save(&mut store, A, "two").kept, None);
    assert_eq!(all(&model, &store), [(Some(Why::Start), vec![format!("{A}=old")])]);
    drop(store);
    let mut store = open(&model);
    save(&mut store, B, "three");
    save(&mut store, A, "four");
    let wanted = [
        (Some(Why::Start), vec![format!("{A}=old")]),
        (Some(Why::Start), vec![format!("{A}=two"), format!("{B}=old")]),
    ];
    assert_eq!(all(&model, &store), wanted);
}

#[test]
fn nothing_is_written_when_nothing_is_new() {
    let model = title();
    let mut store = open(&model);
    store.load(Path::new(A)).unwrap();
    assert_eq!(save(&mut store, A, "old"), crate::Saved::default());
    assert!(!model.paths().iter().any(|path| path.contains("history")));
}

/// The launcher made the folders and the copies, and an emulator wrote to a disk. None of them waited for the disk.
/// After our save, all of it that we rely on is there.
#[test]
fn what_others_left_in_memory() {
    use crate::files::Files;
    let model = Model::new(&["/data"]);
    for folder in ["/data/titles", "/data/titles/t", "/data/titles/t/media"] {
        model.make_folder(Path::new(folder)).unwrap();
    }
    let file = "/data/titles/t/media/a.hdm";
    model.put_loosely(file, b"played with version 1");
    let mut store = Store::open_on(Box::new(model.clone()), Path::new("/data/titles/t"), Options::default()).unwrap();
    store.save(Path::new(file), b"new").unwrap();
    let copy = store.sessions().unwrap()[0].copies[0].at.clone();
    assert_eq!(model.certain(file).unwrap(), b"new");
    assert_eq!(model.certain(copy.to_str().unwrap()).expect("the former state"), b"played with version 1");
}

/// Every state that the store calls kept is on the disk itself, also when an error came before, for example at the
/// moment when a new folder was to reach the disk.
#[test]
fn what_is_called_kept_is_certain() {
    let mut promises = 0;
    for step in 0..40 {
        let model = title();
        let mut store = open(&model);
        model.plan(Plan { fail_at: Some((step, 5)), ..Plan::default() });
        let first = store.save(Path::new(A), b"one");
        model.mend();
        for (file, result) in [(A, first), (A, store.save(Path::new(A), b"two")), (B, store.save(Path::new(B), b"two"))]
        {
            let Ok(crate::Saved { kept: Some(session), .. }) = result else { continue };
            let copy = file.replace("/t/", &format!("/t/history/{session}/"));
            assert!(model.certain(&copy).is_some(), "{copy} after an error at {step}");
            promises += 1;
        }
    }
    assert!(promises >= 60, "{promises}");
}

#[test]
fn another_program_changes_a_disk() {
    let model = title();
    let mut store = open(&model);
    store.load(Path::new(A)).unwrap();
    save(&mut store, A, "one");
    model.put(A, b"other");
    let saved = save(&mut store, A, "two");
    assert!(saved.changed_outside && saved.kept.is_some());
    save(&mut store, A, "three");
    // Before the first save of a session too.
    model.put(B, b"other b");
    let saved = save(&mut store, B, "b");
    assert!(!saved.changed_outside, "this store never read it, so it cannot know");
    let wanted = [
        (Some(Why::Start), vec![format!("{A}=old")]),
        (Some(Why::Outside), vec![format!("{A}=other"), format!("{B}=other b")]),
    ];
    assert_eq!(all(&model, &store), wanted);
}

/// If the version of another program cannot be kept, it is not replaced either.
#[test]
fn the_version_of_another_program_is_never_lost() {
    for (fails_on, fat) in [(false, false), (true, false), (false, true), (true, true)] {
        let mut failures = 0;
        for step in 0.. {
            let model = title();
            let mut store = open(&model);
            store.load(Path::new(A)).unwrap();
            save(&mut store, A, "one");
            model.put(A, b"other");
            model.plan(Plan { fail_at: Some((step, 28)), fails_on, fat, ..Plan::default() });
            let result = store.save(Path::new(A), b"two");
            let paths = model.paths();
            let is_there = |path: &String| path.ends_with("a.hdm") && model.get(path).unwrap() == b"other";
            assert!(paths.iter().any(is_there), "step {step}: {result:?} {paths:#?}");
            failures += usize::from(result.is_err());
            if model.steps().len() <= step {
                break;
            }
        }
        assert!(failures > 3, "{failures}");
    }
}

#[test]
fn saves_go_to_no_other_place() {
    let model = title();
    let mut store = open(&model);
    for path in [
        OWN,
        "/t/manifest.json",
        "/t/history/x.hdm",
        "/t/media",
        "/t/media/../../games/own.hdm",
        "/t/media/../lock",
        "media/a.hdm",
        "/",
        "/u/media/a.hdm",
    ] {
        assert_eq!(kind(store.save(Path::new(path), b"new")), Kind::WrongPlace, "{path}");
        assert_eq!(kind(store.load(Path::new(path))), Kind::WrongPlace, "{path}");
        assert_eq!(kind(store.check(Path::new(path))), Kind::WrongPlace, "{path}");
    }
    assert_eq!(model.get(OWN).unwrap(), b"old");
    assert_eq!(kind(store.save(Path::new(A), b"")), Kind::EmptyImage);
    save(&mut store, "/t/drive_c/new.txt", "text");
    drop(store);
    let without_root = Store::open_on(Box::new(model.clone()), Path::new("t"), Options::default());
    assert_eq!(kind(without_root), Kind::WrongPlace);
}

#[test]
fn a_protected_file_is_not_replaced() {
    let model = title();
    let mut store = open(&model);
    model.protect(A, true);
    assert_eq!(kind(store.save(Path::new(A), b"new")), Kind::WriteProtected);
    assert_eq!(kind(store.check(Path::new(A))), Kind::WriteProtected);
    assert_eq!(model.get(A).unwrap(), b"old");
    model.protect(A, false);
    model.protect("/t/media", true);
    assert_eq!(kind(store.check(Path::new(A))), Kind::NoPermission);
    assert_eq!(kind(store.save(Path::new(A), b"new")), Kind::NoPermission);
    model.protect("/t/media", false);
    store.check(Path::new(A)).unwrap();
    assert_eq!(model.paths().iter().filter(|path| path.contains(".axp98-")).count(), 0);
}

/// The save counts more than the history, but the user is told.
#[test]
fn a_former_state_that_cannot_be_kept() {
    let model = title();
    let mut store = open(&model);
    model.put("/t/history", b"a file is in the way");
    let saved = save(&mut store, A, "new");
    assert!(saved.written && saved.kept.is_none() && saved.not_kept.is_some());
    assert_eq!(model.get(A).unwrap(), b"new");
}

// ------------------------------------------------------------------------------------------------------ two programs

#[test]
fn a_title_is_open_once() {
    let model = title();
    let store = open(&model);
    assert_eq!(kind(open_with(&model, Options::default())), Kind::InUse);
    drop(store);
    open(&model);
}

/// The launcher was ended while the title ran. Its lock is taken over, so that it does not start the title again.
#[test]
fn the_lock_of_a_launcher_that_was_ended() {
    use crate::files::Files;
    let model = title();
    let launcher = model.lock(Path::new("/t/lock"), true).unwrap();
    // Every other program has to wait until the title has ended.
    assert_eq!(kind(open_with(&model, Options::default())), Kind::InUse);
    let mut store = open_with(&model, Options { is_player: true, ..Options::default() }).unwrap();
    save(&mut store, A, "one");
    drop(launcher);
    save(&mut store, A, "two");
    assert!(model.lock(Path::new("/t/lock"), true).is_err());
    drop(store);
    let mut store = open(&model);
    assert!(model.lock(Path::new("/t/lock"), true).is_err(), "the launcher does not start the title meanwhile");
    save(&mut store, A, "three");
    drop(store);
    assert!(model.lock(Path::new("/t/lock"), true).is_ok());
}

#[test]
fn two_titles_with_one_original() {
    let model = title();
    let mut first = open_with(&model, originals()).unwrap();
    let mut second = Store::open_on(Box::new(model.clone()), Path::new("/u"), originals()).unwrap();
    let own = Path::new(OWN);
    first.load(own).unwrap();
    assert_eq!(kind(second.load(own)), Kind::InUse);
    first.save(own, b"first").unwrap();
    // The file is another one now, and it is locked as well.
    assert_eq!(kind(second.load(own)), Kind::InUse);
    assert_eq!(kind(second.save(own, b"second")), Kind::InUse);
    drop(first);
    assert_eq!(second.load(own).unwrap(), b"first");
    second.save(own, b"second").unwrap();
    assert_eq!(second.sessions().unwrap()[0].copies[0].of, own);
    assert_eq!(second.sessions().unwrap()[0].copies[0].at.parent().unwrap().file_name().unwrap(), "games");
}

// ------------------------------------------------------------------------------------------------------ history

#[test]
fn the_last_five_sessions() {
    let model = title();
    for version in 0..12 {
        save(&mut open(&model), A, &format!("version {version}"));
    }
    let store = open(&model);
    let sessions = store.sessions().unwrap();
    assert_eq!(sessions.iter().map(|session| session.number).collect::<Vec<_>>(), [8, 9, 10, 11, 12]);
    assert_eq!(told(&model, &sessions[4]), [format!("{A}=version 10")]);
    assert_eq!(told(&model, &sessions[0]), [format!("{A}=version 6")]);
}

#[test]
fn room_for_the_history() {
    let model = title();
    let options = Options { limits: Limits { sessions: 5, bytes: 25 }, ..Options::default() };
    for version in 0..6 {
        save(&mut open_with(&model, options).unwrap(), A, &format!("0123456{version}"));
    }
    let mut store = open(&model);
    assert_eq!(store.sessions().unwrap().len(), 3);
    // The newest stays, however large it is.
    assert_eq!(store.make_room().unwrap(), 16);
    assert_eq!(all(&model, &store), [(Some(Why::Start), vec![format!("{A}=01234564")])]);
    assert_eq!(store.make_room().unwrap(), 0);
}

/// Someone deleted a disk. Its last state lies in an old session, and that session stays.
#[test]
fn the_last_copy_of_a_lost_disk_is_not_tidied_away() {
    let model = title();
    save(&mut open(&model), B, "b");
    save(&mut open(&model), A, "0");
    crate::files::Files::remove(&model, Path::new(B)).unwrap();
    for version in 1..9 {
        save(&mut open(&model), A, &format!("{version}"));
    }
    let mut store = open(&model);
    let first = store.sessions().unwrap()[0].clone();
    assert_eq!(told(&model, &first), [format!("{B}=old")]);
    // Three sessions with one byte each go. The newest stays, and so does the last copy.
    assert_eq!(store.make_room().unwrap(), 4);
    assert_eq!(all(&model, &store).len(), 2);
    store.go_back(&first.name).unwrap();
    assert_eq!(model.get(B).unwrap(), b"old");
}

/// A disk that is gone does not stop the tidying up. Its last copy stays, alone, and brings back only that disk.
#[test]
fn a_lost_disk_does_not_stop_the_limit() {
    use crate::files::Files;
    for fat in [false, true] {
        let model = title();
        model.plan(Plan { fat, ..Plan::default() });
        let mut store = open(&model);
        save(&mut store, A, "0");
        save(&mut store, B, "b");
        drop(store);
        model.remove(Path::new(B)).unwrap();
        for version in 1..30 {
            save(&mut open(&model), A, &format!("{version}"));
        }
        let mut store = open(&model);
        let sessions = store.sessions().unwrap();
        assert_eq!(sessions.len(), 6, "{sessions:#?}");
        assert_eq!(sessions.iter().filter(|session| session.is_rest).count(), 1);
        assert!(sessions[0].is_rest && sessions[0].name.ends_with(" last copies"), "{}", sessions[0].name);
        assert_eq!(told(&model, &sessions[0]), [format!("{B}=old")]);
        assert_eq!(model.paths().iter().filter(|path| path.contains("/history/0001")).count(), 2, "and its note");
        // Only this disk, although the other one had another state in those days too.
        let done = store.go_back(&sessions[0].name).unwrap();
        assert_eq!(done.files.iter().map(|file| file.file.to_str().unwrap()).collect::<Vec<_>>(), [B]);
        assert_eq!((model.get(A).unwrap(), model.get(B).unwrap()), (b"29".to_vec(), b"old".to_vec()));
        // It is not gone any more, so it needs no last copy.
        assert_eq!(store.sessions().unwrap().len(), 5);
        drop(store);
        assert_eq!(open(&model).sessions().unwrap().len(), 5);
        assert!(!model.paths().iter().any(|path| path.contains("last copies")));
    }
}

/// Two disks are gone, one after the other. Each keeps one copy, the newest one.
#[test]
fn several_lost_disks() {
    use crate::files::Files;
    let model = title();
    let limits = Limits { sessions: 2, bytes: u64::MAX };
    let start = || open_with(&model, Options { limits, ..Options::default() }).unwrap();
    let c = "/t/media/c.hdm";
    model.put(c, b"old");
    for version in 1..4 {
        let mut store = start();
        [A, B, c].iter().for_each(|file| _ = save(&mut store, file, &format!("{version}")));
    }
    model.remove(Path::new(B)).unwrap();
    for version in 4..8 {
        let mut store = start();
        [A, c].iter().for_each(|file| _ = save(&mut store, file, &format!("{version}")));
    }
    model.remove(Path::new(c)).unwrap();
    (8..12).for_each(|version| _ = save(&mut start(), A, &format!("{version}")));
    let store = start();
    let kept: Vec<_> = store.sessions().unwrap().iter().map(|session| told(&model, session)).collect();
    let wanted = [format!("{B}=2"), format!("{c}=6"), format!("{A}=9"), format!("{A}=10")];
    assert_eq!(kept, wanted.map(|one| vec![one]));
}

/// The power fails, or the program is ended, while a session becomes one that has only the last copy of a lost disk.
/// That copy is always there and whole, and so is what is shown of every other state.
#[test]
fn a_stop_while_a_last_copy_is_put_aside() {
    use crate::files::Files;
    let limits = Limits { sessions: 1, bytes: u64::MAX };
    let start = |model: &Model| open_with(model, Options { limits, ..Options::default() }).unwrap();
    for fat in [false, true] {
        let mut looked = 0;
        for stop in 0.. {
            let model = title();
            model.plan(Plan { fat, ..Plan::default() });
            let mut store = start(&model);
            save(&mut store, B, "b");
            save(&mut store, A, "one");
            drop(store);
            model.remove(Path::new(B)).unwrap();
            model.settle();
            let mut store = start(&model);
            model.plan(Plan { stop_at: Some(stop), fat, ..Plan::default() });
            _ = store.save(Path::new(A), b"two");
            let is_over = !model.was_stopped();
            for disk in model.after_power_failure().into_iter().chain([model.after_kill()]) {
                looked += 1;
                for again in 0..2 {
                    let mut store = start(&disk);
                    let sessions = store.sessions().unwrap();
                    let copies: Vec<_> = sessions.iter().flat_map(|session| told(&disk, session)).collect();
                    assert!(copies.contains(&format!("{B}=old")), "{stop} {again} {copies:?}");
                    let good = ["old", "one"].map(|state| format!("{A}={state}"));
                    assert!(copies.iter().all(|copy| copy.starts_with(B) || good.contains(copy)), "{stop} {copies:?}");
                    if again == 1 {
                        store.go_back(&sessions[0].name).unwrap();
                        assert_eq!(disk.get(B).unwrap(), b"old", "{stop}");
                    }
                }
            }
            if is_over {
                break;
            }
        }
        assert!(looked > 40, "{looked}");
    }
}

/// Programs in `drive_c` can call their files what they like. Such a file is not taken for an unfinished one of ours.
#[test]
fn a_file_with_the_ending_part() {
    for fat in [false, true] {
        for files in [["data", "data.part"], ["data.part", "data"]] {
            let model = title();
            model.plan(Plan { fat, ..Plan::default() });
            let paths = files.map(|name| format!("/t/drive_c/{name}"));
            for path in &paths {
                model.put(path, format!("{path} old").as_bytes());
            }
            for path in &paths {
                save(&mut open(&model), path, &format!("{path} new"));
            }
            for _ in 0..2 {
                let store = open(&model);
                let wanted = paths.each_ref().map(|path| (Some(Why::Start), vec![format!("{path}={path} old")]));
                assert_eq!(all(&model, &store), wanted, "fat {fat}");
            }
            let mut store = open(&model);
            let first = store.sessions().unwrap()[0].name.clone();
            store.go_back(&first).unwrap();
            for path in &paths {
                assert_eq!(model.get(path).unwrap(), format!("{path} old").as_bytes(), "fat {fat}");
            }
        }
    }
}

/// Files with our own names are removed at the next start. So nothing is saved under such a name and called good.
#[test]
fn no_save_gets_the_name_of_an_unfinished_file() {
    let model = title();
    let mut store = open(&model);
    for name in [".axp98-1.part", ".axp98-twin-1.part", ".axp98-0123456789abcdef.part"] {
        for folder in ["/t/media", "/t/drive_c", "/t/drive_c/sub"] {
            assert_eq!(kind(store.save(&Path::new(folder).join(name), b"new")), Kind::WrongPlace, "{folder} {name}");
        }
    }
}

#[test]
fn files_of_the_user_in_a_session_stay() {
    let model = title();
    let mut store = open(&model);
    let session = save(&mut store, A, "one").kept.unwrap();
    model.put(&format!("/t/history/{session}/notes.txt"), b"mine");
    model.put(&format!("/t/history/{session}/.directory"), b"of a file manager");
    drop(store);
    crate::files::Files::make_folder(&model, Path::new(&format!("/t/history/{session}/mine"))).unwrap();
    let own = ["mine/list", "mine/list.part"].map(|name| format!("/t/history/{session}/{name}"));
    own.iter().for_each(|path| model.put(path, b"mine"));
    model.put("/t/history/backup.part", b"mine");
    drop(open(&model));
    assert!(own.iter().all(|path| model.get(path).is_some()), "{:#?}", model.paths());
    assert!(model.get("/t/history/backup.part").is_some());
    save(&mut open(&model), A, "two");
    let mut store = open(&model);
    store.make_room().unwrap();
    assert_eq!(model.get(&format!("/t/history/own files of {session}/notes.txt")).unwrap(), b"mine");
    assert_eq!(store.sessions().unwrap().len(), 1);
}

#[test]
fn a_damaged_note_does_no_harm() {
    let model = title();
    let session = save(&mut open(&model), A, "one").kept.unwrap();
    model.put(&format!("/t/history/{session}/session.json"), b"{\"began\": tomo");
    model.put("/t/history/readme.txt", b"not a session");
    let mut store = open(&model);
    let sessions = store.sessions().unwrap();
    assert_eq!((sessions[0].began, sessions[0].why, sessions[0].number), (None, None, 1));
    assert_eq!(save(&mut store, A, "two").kept.unwrap()[..4], *"0002");
    store.go_back(&session).unwrap();
    assert_eq!(model.get(A).unwrap(), b"old");
}

#[test]
fn names_of_sessions() {
    let at = |seconds| UNIX_EPOCH + Duration::from_secs(seconds);
    // Compared with `date -u -d @SECONDS`.
    for (seconds, offset, wanted) in [
        (0, None, "0007 1970-01-01 00.00.00 UTC"),
        (951_827_696, None, "0007 2000-02-29 12.34.56 UTC"),
        (1_798_761_599, None, "0007 2026-12-31 23.59.59 UTC"),
        (1_798_761_599, Some(3600), "0007 2027-01-01 00.59.59"),
        (1_798_761_600, Some(-18_000), "0007 2026-12-31 19.00.00"),
        (4_107_542_400, None, "0007 2100-03-01 00.00.00 UTC"),
        (100, Some(-3600), "0007 1970-01-01 00.00.00"),
    ] {
        assert_eq!(history::name(7, at(seconds), offset), wanted);
    }
    assert_eq!(history::name(12345, at(0), Some(0)), "12345 1970-01-01 00.00.00");
}

// ------------------------------------------------------------------------------------------------------ going back

#[test]
fn going_back_and_forward_again() {
    let model = title();
    let mut store = open(&model);
    let first = save(&mut store, A, "one").kept.unwrap();
    drop(store);
    let mut store = open(&model);
    save(&mut store, A, "two");
    save(&mut store, B, "b two");
    let done = store.go_back(&first).unwrap();
    assert_eq!(
        done.files.iter().map(|file| (file.file.to_str().unwrap(), file.is_later)).collect::<Vec<_>>(),
        [(A, false), (B, false)]
    );
    assert_eq!((model.get(A).unwrap(), model.get(B).unwrap()), (b"old".to_vec(), b"old".to_vec()));
    assert!(store.unfinished().is_none());
    let again = store.go_back(&first).unwrap();
    assert_eq!((done.is_changed, again.is_changed, again.before), (true, false, None));
    // The title goes on from there. The state that was brought back is kept again.
    save(&mut store, A, "three");
    store.go_back(&done.before.unwrap()).unwrap();
    assert_eq!((model.get(A).unwrap(), model.get(B).unwrap()), (b"two".to_vec(), b"b two".to_vec()));
    assert_eq!(kind(store.go_back("0099 never")), Kind::NoSuchSession);
}

/// Another program, for example the older launcher, changed a disk between two of our sessions.
#[test]
fn a_state_that_nobody_kept_is_named() {
    let model = title();
    let first = save(&mut open(&model), A, "one").kept.unwrap();
    model.put(B, b"written by another program");
    let mut store = open(&model);
    save(&mut store, B, "ours");
    let done = store.go_back(&first).unwrap();
    assert_eq!(done.files.iter().map(|file| file.is_later).collect::<Vec<_>>(), [false, true]);
}

#[test]
fn going_back_leaves_originals_alone_in_a_title_with_copies() {
    let model = title();
    let mut store = open_with(&model, originals()).unwrap();
    let session = store.save(Path::new(OWN), b"new").unwrap().kept.unwrap();
    store.save(Path::new(A), b"new").unwrap();
    drop(store);
    let done = open(&model).go_back(&session).unwrap();
    assert_eq!(done.left_alone, [PathBuf::from(OWN)]);
    assert_eq!((model.get(OWN).unwrap(), model.get(A).unwrap()), (b"new".to_vec(), b"old".to_vec()));
    open_with(&model, originals()).unwrap().go_back(&session).unwrap();
    assert_eq!(model.get(OWN).unwrap(), b"old");
}

/// The first disk cannot be replaced, so the second is not touched; the second cannot, so the first is put back.
#[test]
fn going_back_does_all_or_nothing() {
    for protected in [A, B] {
        let model = title();
        let mut store = open(&model);
        let session = save(&mut store, A, "one").kept.unwrap();
        save(&mut store, B, "one");
        model.protect(protected, true);
        assert_eq!(kind(store.go_back(&session)), Kind::WriteProtected);
        assert_eq!((model.get(A).unwrap(), model.get(B).unwrap()), (b"one".to_vec(), b"one".to_vec()));
        assert!(store.unfinished().is_none());
    }
}

/// When going back was good, the state from before is in the history, whatever failed on the way.
#[test]
fn the_way_forward_stays_open() {
    for fat in [false, true] {
        for step in 0.. {
            let model = title();
            let session = save(&mut open(&model), A, "one").kept.unwrap();
            let mut store = open(&model);
            save(&mut store, B, "one");
            model.plan(Plan { fail_at: Some((step, 5)), fat, ..Plan::default() });
            let result = store.go_back(&session);
            let steps = model.steps().len();
            model.mend();
            let now = (model.get(A).unwrap(), model.get(B).unwrap());
            match result {
                Ok(done) => {
                    assert_eq!(now, (b"old".to_vec(), b"old".to_vec()), "step {step}");
                    let kept = all(&model, &store).pop().unwrap();
                    assert_eq!(
                        kept,
                        (Some(Why::GoingBack), vec![format!("{A}=one"), format!("{B}=one")]),
                        "step {step}"
                    );
                    assert_eq!(done.before, store.sessions().unwrap().pop().map(|session| session.name));
                }
                Err(_) if now == (b"one".to_vec(), b"one".to_vec()) => {
                    // Everything is as before, so there is nothing to ask the user.
                    assert!(store.unfinished().is_none() || steps <= step, "{:?}", model.steps().get(step));
                }
                Err(_) => assert!(store.unfinished().is_some(), "{step}"),
            }
            if steps <= step {
                break;
            }
        }
    }
}

#[test]
fn an_interrupted_way_back_can_be_forgotten() {
    let model = title();
    let mut store = open(&model);
    let session = save(&mut store, A, "one").kept.unwrap();
    model.put("/t/history/going-back", session.as_bytes());
    assert_eq!(store.unfinished().unwrap().name, session);
    store.forget_unfinished().unwrap();
    store.forget_unfinished().unwrap();
    assert!(store.unfinished().is_none());
    assert_eq!(model.get(A).unwrap(), b"one");
}

// ------------------------------------------------------------------------------------------------------ new files

#[test]
fn a_new_disk_replaces_nothing() {
    for fat in [false, true] {
        let model = title();
        model.plan(Plan { fat, ..Plan::default() });
        let mut store = open(&model);
        let names = ["user.hdm", "user.hdm", "a.hdm", "no ending"].map(|name| {
            let path = store.add(name.as_ref(), b"blank").unwrap();
            path.file_name().unwrap().to_str().unwrap().to_owned()
        });
        assert_eq!(names, ["user.hdm", "user (2).hdm", "a (2).hdm", "no ending"]);
        assert_eq!(model.get(A).unwrap(), b"old");
        for name in ["", ".", "..", "a/b.hdm", "/a.hdm", ".axp98-1.part"] {
            assert_eq!(kind(store.add(name.as_ref(), b"blank")), Kind::WrongPlace, "{name}");
        }
        // Its first save keeps the empty disk.
        save(&mut store, "/t/media/user.hdm", "saved");
        assert_eq!(all(&model, &store), [(Some(Why::Start), vec!["/t/media/user.hdm=blank".into()])]);
        assert!(!model.paths().iter().any(|path| path.contains(".part")));
    }
}

// ------------------------------------------------------------------------------------------------------ the writer

const SECOND: Duration = Duration::from_secs(1);

fn writer(model: &Model) -> Writer {
    let writer = Writer::new(open(model), Timing { large: 100, again: SECOND / 50, ..Timing::default() }).unwrap();
    writer.load(Path::new(A)).unwrap();
    writer.load(Path::new(B)).unwrap();
    writer
}

fn failed(outcome: Outcome) -> Vec<Kind> {
    match outcome {
        Outcome::Failed(files) => files.into_iter().map(|(_, error)| error.kind).collect(),
        other => panic!("{other:?}"),
    }
}

#[test]
fn when_a_file_is_due() {
    let model = title();
    let writer = writer(&model);
    let (a, b, start) = (Path::new(A), Path::new(B), Instant::now());
    let after = |tenths: u32| start + SECOND / 10 * tenths;
    let none: [PathBuf; 0] = [];
    assert_eq!(writer.due(start, Moment::Pause), none);
    writer.wrote(a, start);
    assert_eq!(writer.due(after(9), Moment::Running), none);
    writer.wrote(a, after(9));
    assert_eq!(writer.due(after(18), Moment::Running), none);
    assert_eq!(writer.due(after(18), Moment::Pause), [a]);
    assert_eq!(writer.due(after(19), Moment::Running), [a]);
    // It never stops writing: after 30 seconds the file is due all the same.
    (0..300).for_each(|tenth| writer.wrote(a, after(tenth)));
    assert_eq!(writer.due(after(299), Moment::Running), none);
    writer.wrote(a, after(300));
    assert_eq!(writer.due(after(300), Moment::Running), [a]);
    writer.give(a, vec![1; 101]);
    assert_eq!(writer.due(after(400), Moment::Pause), none);
    // Now it is a large one.
    writer.wrote(a, after(400));
    writer.wrote(b, after(400));
    assert_eq!(writer.due(after(900), Moment::Running), [b]);
    assert_eq!(writer.due(after(900), Moment::Pause), [a, b]);
    assert_eq!(writer.unsaved(), [a, b]);
}

/// Whoever loads the disks before the writer is made, as a player has to when it asks `check` first, or afterwards
/// through the store: the size of an image is known from the start.
#[test]
fn a_large_image_that_was_loaded_by_the_store() {
    let model = title();
    let (a, b, own) = (Path::new(A), Path::new(B), Path::new(OWN));
    let new = Path::new("/t/media/new.hdi");
    model.put(A, &[1; 101]);
    model.put(OWN, &[1; 101]);
    let mut store = open_with(&model, originals()).unwrap();
    store.load(a).unwrap();
    store.load(b).unwrap();
    let writer = Writer::new(store, Timing { large: 100, ..Timing::default() }).unwrap();
    writer.store().load(own).unwrap();
    assert_eq!(writer.store().add("new.hdi".as_ref(), &[1; 101]).unwrap(), new);
    let start = Instant::now();
    [a, b, own, new].iter().for_each(|file| writer.wrote(file, start));
    assert_eq!(writer.due(start + SECOND * 60, Moment::Running), [b]);
    assert_eq!(writer.due(start, Moment::Pause), [own, a, b, new]);
}

#[test]
fn a_failure_is_told_once_and_tried_again() {
    let model = title();
    let writer = writer(&model);
    model.plan(Plan { room: Some(12), ..Plan::default() });
    let a = Path::new(A);
    writer.wrote(a, Instant::now());
    writer.give(a, b"0123456789".to_vec());
    assert_eq!(failed(writer.wait(SECOND * 5)), [Kind::DiskFull]);
    std::thread::sleep(SECOND / 5);
    assert_eq!(writer.unsaved(), [a]);
    let news = writer.news();
    assert!(
        matches!(&news[..], [News::Failed { file, error }] if file == a && error.kind == Kind::DiskFull),
        "{news:?}"
    );
    assert_eq!(kind(writer.go_back("0001")), Kind::Unsaved);
    assert_eq!(model.get(A).unwrap(), b"old");
    // The user makes room. Nobody has to press a button.
    model.mend();
    std::thread::sleep(SECOND / 5);
    assert_eq!(writer.wait(SECOND * 5), Outcome::Done);
    assert_eq!(model.get(A).unwrap(), b"0123456789");
    assert!(matches!(&writer.news()[..], [News::Saved { saved, .. }] if saved.written));
    assert!(writer.unsaved().is_empty());
}

#[test]
fn a_newer_image_takes_the_place_of_one_that_failed() {
    let model = title();
    let writer = writer(&model);
    model.plan(Plan { fail_at: Some((0, 5)), fails_on: true, ..Plan::default() });
    let a = Path::new(A);
    writer.give(a, b"first".to_vec());
    assert_eq!(failed(writer.wait(SECOND * 5)), [Kind::DeviceError]);
    writer.wrote(a, Instant::now());
    model.mend();
    writer.give(a, b"second".to_vec());
    assert_eq!(writer.wait(SECOND * 5), Outcome::Done);
    assert_eq!(model.get(A).unwrap(), b"second");
    drop(writer);
    assert_eq!(model.get(A).unwrap(), b"second");
}

/// The machine hands over a newer image while the older one is being saved.
#[test]
fn a_newer_image_during_a_save() {
    for fails in [false, true] {
        let model = title();
        let writer = Writer::new(open(&model), Timing { again: SECOND * 600, ..Timing::default() }).unwrap();
        let store = writer.store();
        writer.give(Path::new(A), b"first".to_vec());
        // The thread has taken it and waits for the store now.
        std::thread::sleep(SECOND / 5);
        writer.give(Path::new(A), b"second".to_vec());
        if fails {
            model.plan(Plan { fail_at: Some((0, 5)), ..Plan::default() });
        }
        drop(store);
        assert_eq!(writer.wait(SECOND * 5), Outcome::Done);
        assert_eq!(model.get(A).unwrap(), b"second");
        assert_eq!(writer.news().len(), 2);
    }
}

#[test]
fn the_user_decides_about_what_cannot_be_saved() {
    let model = title();
    let writer = writer(&model);
    model.put("/stick/a.hdm", b"something else");
    model.protect("/t/media", true);
    writer.give(Path::new(A), b"played long".to_vec());
    assert_eq!(failed(writer.wait(SECOND * 5)), [Kind::NoPermission]);
    model.protect("/stick", true);
    assert_eq!(kind(writer.save_elsewhere(Path::new("/stick"))), Kind::NoPermission);
    assert_eq!(writer.unsaved().len(), 1);
    model.protect("/stick", false);
    assert_eq!(writer.save_elsewhere(Path::new("/stick")).unwrap(), [PathBuf::from("/stick/a (2).hdm")]);
    assert_eq!(model.get("/stick/a (2).hdm").unwrap(), b"played long");
    assert_eq!(writer.wait(SECOND), Outcome::Done);
    writer.give(Path::new(B), b"not wanted".to_vec());
    assert_eq!(failed(writer.wait(SECOND * 5)), [Kind::NoPermission]);
    writer.give_up();
    assert_eq!(writer.wait(SECOND), Outcome::Done);
    model.protect("/t/media", false);
    drop(writer);
    assert_eq!((model.get(A).unwrap(), model.get(B).unwrap()), (b"old".to_vec(), b"old".to_vec()));
}

/// Whoever forgets to wait does not lose anything either.
#[test]
fn the_end_waits_for_the_disk() {
    let model = title();
    let writer = writer(&model);
    writer.give(Path::new(A), b"last a".to_vec());
    writer.give(Path::new(B), b"last b".to_vec());
    drop(writer);
    assert_eq!((model.get(A).unwrap(), model.get(B).unwrap()), (b"last a".to_vec(), b"last b".to_vec()));
}

#[test]
fn going_back_through_the_writer() {
    let model = title();
    let writer = writer(&model);
    writer.give(Path::new(A), b"new".to_vec());
    assert_eq!(writer.wait(SECOND * 5), Outcome::Done);
    writer.wrote(Path::new(A), Instant::now());
    let session = writer.store().sessions().unwrap()[0].name.clone();
    assert_eq!(kind(writer.go_back(&session)), Kind::Unsaved);
    writer.give(Path::new(A), b"newer".to_vec());
    assert_eq!(writer.wait(SECOND * 5), Outcome::Done);
    writer.go_back(&session).unwrap();
    assert_eq!(writer.load(Path::new(A)).unwrap(), b"old");
}

/// A finished file and a leftover with the same content. On FAT the two can be one after a power failure.
#[test]
fn a_leftover_that_looks_like_the_disk() {
    for fat in [false, true] {
        let model = title();
        model.plan(Plan { fat, ..Plan::default() });
        let content = b"no other disk has this".to_vec();
        model.put(A, &content);
        let mut store = open(&model);
        let leftover = "/t/media/.axp98-0123456789abcdef.part";
        model.put(leftover, &content);
        store.tidy().unwrap();
        assert!(model.get(leftover).is_none());
        assert_eq!(model.paths().iter().filter(|path| path.contains("twin")).count(), usize::from(fat));
        store.save(Path::new(A), b"new").unwrap();
        drop(store);
        drop(open(&model));
        assert_eq!(model.get(A).unwrap(), b"new");
        assert_eq!(model.paths().iter().filter(|path| path.contains("twin")).count(), usize::from(fat));
    }
}

/// On FAT the name that is gone has to be on the disk before the new one leads to the blocks. Otherwise two names could
/// lead to them after a power failure. The store can live with that, but the repair program of the user empties one of
/// the two files, and it can be the disk.
#[test]
fn the_order_at_the_end_of_a_save() {
    let model = title();
    let mut store = open(&model);
    store.save(Path::new(A), b"new").unwrap();
    let steps = model.steps();
    let rename = steps.iter().position(|step| step.starts_with("rename /t/media/")).unwrap();
    assert_eq!(steps[rename + 1..rename + 3], ["sync folder /t/media".to_owned(), format!("sync {A}")]);
}

/// Everything fails from some step on, also the tidying up. As long as the title runs, no power failure can make it
/// worse, half a copy is never shown as an earlier state, and the next save works as if nothing had been.
#[test]
fn a_failure_with_all_that_follows() {
    for (fat, fails_on) in [(false, false), (false, true), (true, false), (true, true)] {
        for step in 0..60 {
            let model = title();
            let old = model.get(A).unwrap();
            let mut store = open(&model);
            model.plan(Plan { fail_at: Some((step, 5)), fails_on, fat, ..Plan::default() });
            let first = store.save(Path::new(A), b"one");
            for disk in model.after_power_failure() {
                let now = disk.get(A).unwrap();
                assert!(now == old || now == b"one", "{now:?} after an error at {step}, fat {fat}");
            }
            model.mend();
            // A disk that is full needs the room.
            assert!(
                fails_on || !model.paths().iter().any(|path| path.contains("/.axp98-")),
                "error at {step}, fat {fat}"
            );
            for copy in store.sessions().unwrap().iter().flat_map(|session| &session.copies) {
                assert_eq!(model.get(copy.at.to_str().unwrap()).unwrap(), old, "error at {step}, fat {fat}");
            }
            if first.is_err() && model.get(A).unwrap() == old {
                let second = store.save(Path::new(A), b"two").unwrap();
                assert!(second.not_kept.is_none(), "{second:?} after {step}, fat {fat}");
                let copy = store.sessions().unwrap()[0].copies[0].at.clone();
                let kept = model.certain(copy.to_str().unwrap());
                assert_eq!(kept, Some(old), "error at {step}, fat {fat}, {fails_on} {:#?}", model.steps());
            }
        }
    }
}

/// Going back also brings back a disk that the user has removed. There is nothing to keep of it, so the first step is
/// already the new file. Whenever the power fails, the disks belong together or the user is told.
#[test]
fn a_way_back_for_a_disk_that_is_gone() {
    use crate::files::Files;
    let mut mixed = 0;
    for stop in 0..200 {
        let model = title();
        let old = [A, B].map(|file| model.get(file));
        let mut store = open(&model);
        store.save(Path::new(A), b"one").unwrap();
        store.save(Path::new(B), b"one").unwrap();
        model.remove(Path::new(A)).unwrap();
        model.settle();
        let session = store.sessions().unwrap()[0].name.clone();
        model.plan(Plan { stop_at: Some(stop), ..Plan::default() });
        let done = store.go_back(&session);
        for disk in model.after_power_failure() {
            let now = [A, B].map(|file| disk.get(file));
            if now != old && now != [None, Some(b"one".to_vec())] {
                mixed += 1;
                let store = open(&disk);
                assert_eq!(store.unfinished().map(|session| session.name), Some(session.clone()), "stopped at {stop}");
            }
        }
        if done.is_ok() {
            assert!(mixed > 10, "{mixed}");
            return;
        }
    }
    panic!("it never ended");
}

/// Another program writes to the disk at some moment of a save. Its version is then on the disk or in the history. It
/// can only be overlooked in the time of the single step that puts the new file in its place.
#[test]
fn another_program_writes_during_a_save() {
    for (fat, is_second) in [(false, false), (false, true), (true, false), (true, true)] {
        let mut lost = Vec::new();
        for step in 0.. {
            let model = title();
            let mut store = open(&model);
            if is_second {
                save(&mut store, A, "zero");
            }
            model.plan(Plan { guest: Some((step, A, b"other")), fat, ..Plan::default() });
            _ = store.save(Path::new(A), b"one");
            let Some(during) = model.steps().get(step).cloned() else { break };
            if !model.paths().iter().any(|path| model.get(path).unwrap() == b"other") {
                lost.push(during);
            }
        }
        // At the first save, the file has a second name in the history, and the other program writes to both.
        assert_eq!(lost.len(), usize::from(fat || is_second), "{lost:?}");
        assert!(lost.iter().all(|step| step.starts_with("rename /t/media/")), "{lost:?}");
    }
}

/// The history has the state from the start of a session. A disk that was made in this session had none.
#[test]
fn a_disk_that_is_new_in_this_session() {
    let model = title();
    let mut store = open(&model);
    let new = "/t/media/c.hdm";
    assert_eq!(save(&mut store, new, "one").kept, None);
    assert_eq!(save(&mut store, new, "two").kept, None);
    assert_eq!(all(&model, &store), []);
}
