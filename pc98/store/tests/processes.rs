// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The store on a real file system, with real processes that are ended by force, and with the test-pattern engine in
//! place of a machine.
//!
//! The files lie in the folder that `AXP98_STORE_FOLDER` names, otherwise in cargo's folder for tests. The kind of
//! file system matters, so `check.sh` runs these tests on more than one.

use std::{
    env, fs,
    io::{BufRead, BufReader},
    os::unix::fs::{MetadataExt, PermissionsExt, symlink},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    thread,
    time::{Duration, Instant},
};

use pc98_contract::{
    engine::{Disk, Drive, Engine, ImageKind, MachineJob},
    job::{Bios, BootDevice, DosVersion, Model, Saves, SoundBoard},
    keys, pattern,
    roms::RomSet,
};
use pc98_store::{Kind, Limits, Moment, Options, Outcome, Store, Timing, Writer};

const PRACTICE: &str = env!("CARGO_BIN_EXE_pc98-practice");
const TOOL: &str = env!("CARGO_BIN_EXE_pc98-store");

/// A folder of its own for each test, removed at the end when the test was good.
struct Folder(PathBuf);

impl Folder {
    fn new(name: &str) -> Self {
        let above = env::var_os("AXP98_STORE_FOLDER").map_or(env!("CARGO_TARGET_TMPDIR").into(), PathBuf::from);
        let folder = above.join(format!("{name}-{}", std::process::id()));
        fs::create_dir_all(folder.join("title/media")).unwrap();
        Self(folder)
    }

    fn title(&self) -> PathBuf {
        self.0.join("title")
    }

    fn media(&self, name: &str) -> PathBuf {
        self.title().join("media").join(name)
    }
}

impl Drop for Folder {
    fn drop(&mut self) {
        if !thread::panicking() {
            fs::remove_dir_all(&self.0).unwrap();
        }
    }
}

fn practice(folder: &Folder, words: &str) -> Child {
    let mut words: Vec<&str> = words.split(' ').collect();
    let title = folder.title();
    words.insert(1, title.to_str().unwrap());
    Command::new(PRACTICE).args(words).stdout(Stdio::piped()).spawn().unwrap()
}

/// The disks that `check` finds, `{(disk, version)}`. It fails when anything is not whole.
fn versions(folder: &Folder) -> Vec<(usize, u64)> {
    let done = Command::new(PRACTICE).arg("check").arg(folder.title()).output().unwrap();
    let text = String::from_utf8(done.stdout).unwrap();
    assert!(done.status.success(), "{text}");
    let lines = text.lines().filter(|line| !line.starts_with("history"));
    lines.map(|line| line.split_once(' ').unwrap()).map(|(a, b)| (a.parse().unwrap(), b.parse().unwrap())).collect()
}

/// The last version of each disk that a line with this word names.
fn last(lines: &[String], word: &str, disks: usize) -> Vec<u64> {
    let mut out = vec![0; disks];
    for line in lines {
        let parts: Vec<&str> = line.split(' ').collect();
        if parts[0] == word {
            out[parts[1].parse::<usize>().unwrap()] = parts[2].parse().unwrap();
        }
    }
    out
}

fn rest(child: &mut Child) -> Vec<String> {
    BufReader::new(child.stdout.take().unwrap()).lines().map_while(Result::ok).collect()
}

fn ask_to_end(child: &Child, signal: &str) {
    assert!(Command::new("kill").args([signal, &child.id().to_string()]).status().unwrap().success());
}

/// Milestone M3, line 3, first half: ended by force at random moments while writing.
#[test]
fn killed_while_writing() {
    let folder = Folder::new("killed");
    let (mut before, mut in_the_middle, mut random) = (vec![0; 3], 0, 88_172_645_463_325_252_u64);
    for round in 0..60 {
        let mut child = practice(&folder, "run 3 1261568");
        random ^= random << 13;
        random ^= random >> 7;
        random ^= random << 17;
        thread::sleep(Duration::from_micros(5_000 + random % 120_000));
        child.kill().unwrap();
        let lines = rest(&mut child);
        child.wait().unwrap();
        // A line can be cut off. It counts for nothing.
        let (saved, wrote) = (last(&lines, "saved", 3), last(&lines, "wrote", 3));
        let is_unfinished = |name: &str| name.ends_with(".part");
        let names = fs::read_dir(folder.title().join("media")).unwrap().map(|entry| entry.unwrap().file_name());
        in_the_middle += usize::from(names.into_iter().any(|name| is_unfinished(name.to_str().unwrap())));
        for (disk, version) in versions(&folder) {
            let (least, most) = (saved[disk].max(before[disk]), wrote[disk].max(before[disk]));
            assert!((least..=most).contains(&version), "round {round}, disk {disk}: {version} {least} {most}");
            before[disk] = version;
        }
    }
    println!("60 times ended by force, {in_the_middle} of them in the middle of a file; {before:?} versions");
    assert!(before.iter().sum::<u64>() > 60);
}

/// Milestone M3, line 3, second half: the desktop session ends in the second after a write, before the save is due.
#[test]
fn asked_to_end_after_a_write() {
    let folder = Folder::new("asked");
    for signal in ["-TERM", "-HUP", "-INT"] {
        let mut child = practice(&folder, "run 2 1261568 1 5 1000");
        let mut lines = Vec::new();
        let mut out = BufReader::new(child.stdout.take().unwrap());
        while lines.last().is_none_or(|line: &String| !line.starts_with("wrote")) {
            let mut line = String::new();
            assert!(out.read_line(&mut line).unwrap() > 0, "{lines:?}");
            lines.push(line.trim_end().to_owned());
        }
        let wrote = lines.last().unwrap().replace("wrote", "saved");
        let start = Instant::now();
        ask_to_end(&child, signal);
        lines = out.lines().map_while(Result::ok).collect();
        assert!(child.wait().unwrap().success());
        assert!(start.elapsed() < Duration::from_millis(900), "it was asked before the save was due");
        assert_eq!(lines, [wrote.clone(), "ended".into()], "{signal}");
        let (disk, version) = wrote[6..].split_once(' ').unwrap();
        assert!(versions(&folder).contains(&(disk.parse().unwrap(), version.parse().unwrap())));
    }
}

#[test]
fn a_second_program_is_refused() {
    let folder = Folder::new("second");
    let mut first = practice(&folder, "run 1 20000 0 5");
    let mut ready = String::new();
    let mut out = BufReader::new(first.stdout.take().unwrap());
    out.read_line(&mut ready).unwrap();
    assert_eq!(ready, "ready\n");
    let list = || Command::new(TOOL).arg("list").arg(folder.title()).output().unwrap();
    let second = list();
    assert_eq!(second.status.code(), Some(4));
    assert_eq!(String::from_utf8(second.stderr).unwrap(), "pc98-store: This title is already running.\n");
    // The lock of the launcher was free, so the running title has it now.
    let lock = fs::File::open(folder.title().join("lock")).unwrap();
    assert!(lock.try_lock().is_err());
    ask_to_end(&first, "-TERM");
    out.lines().for_each(drop);
    assert!(first.wait().unwrap().success());
    assert!(lock.try_lock().is_ok());
    // Now this test has it, as the launcher has while one of its own engines runs.
    assert_eq!(list().status.code(), Some(4));
    drop(lock);
    assert!(list().status.success());
}

#[test]
fn a_folder_that_may_not_be_written() {
    let folder = Folder::new("rights");
    let (file, media) = (folder.media("a.hdm"), folder.title().join("media"));
    fs::write(&file, "old").unwrap();
    let rights = |path: &Path, mode| fs::set_permissions(path, fs::Permissions::from_mode(mode)).unwrap();
    let mut store = Store::open(&folder.title(), Options::default()).unwrap();
    store.check(&file).unwrap();

    rights(&media, 0o555);
    if fs::write(media.join("x"), "x").is_ok() {
        panic!("this test needs a user who is not root");
    }
    assert_eq!(store.check(&file).unwrap_err().kind, Kind::NoPermission);
    assert_eq!(store.save(&file, b"new").unwrap_err().kind, Kind::NoPermission);
    rights(&media, 0o755);

    rights(&file, 0o444);
    assert_eq!(store.check(&file).unwrap_err().kind, Kind::WriteProtected);
    assert_eq!(store.save(&file, b"new").unwrap_err().kind, Kind::WriteProtected);
    assert_eq!(fs::read(&file).unwrap(), b"old");
    rights(&file, 0o640);
    store.save(&file, b"new").unwrap();
    assert_eq!(fs::metadata(&file).unwrap().mode() & 0o777, 0o640);
    drop(store);

    rights(&folder.title(), 0o555);
    fs::remove_file(folder.title().join("writer.lock")).unwrap_err();
    let mut store = Store::open(&folder.title(), Options::default()).unwrap();
    // No history is possible, because its folder is there but cannot get a new session. The save is good.
    rights(&folder.title().join("history"), 0o555);
    let saved = store.save(&file, b"newer").unwrap();
    assert_eq!(saved.not_kept.unwrap().kind, Kind::NoPermission);
    assert_eq!(fs::read(&file).unwrap(), b"newer");
    rights(&folder.title(), 0o755);
    rights(&folder.title().join("history"), 0o755);
}

/// The former state is the old file itself, under a second name: no copy, no room, no time.
#[test]
fn how_the_former_state_is_kept() {
    let folder = Folder::new("kept");
    let file = folder.media("a.hdm");
    fs::write(&file, "old").unwrap();
    let inode = fs::metadata(&file).unwrap().ino();
    let mut store = Store::open(&folder.title(), Options::default()).unwrap();
    store.save(&file, b"new").unwrap();
    let copy = store.sessions().unwrap()[0].copies[0].clone();
    assert_eq!(fs::read(&copy.at).unwrap(), b"old");
    assert_eq!(fs::metadata(&copy.at).unwrap().ino(), inode);
    assert_eq!((fs::metadata(&file).unwrap().nlink(), fs::metadata(&copy.at).unwrap().nlink()), (1, 1));
    // A program that writes into the disk, as the emulators of version 1 do, does not reach it.
    fs::OpenOptions::new().append(true).open(&file).unwrap().set_len(0).unwrap();
    assert_eq!(fs::read(&copy.at).unwrap(), b"old");
}

/// `--saves original`: the file of the user is reached through a link, has a second name and rights of its own.
#[test]
fn an_original_of_the_user() {
    let folder = Folder::new("original");
    let (real, second, link) = (folder.0.join("real.hdm"), folder.0.join("second.hdm"), folder.0.join("link.hdm"));
    fs::write(&real, "old").unwrap();
    fs::set_permissions(&real, fs::Permissions::from_mode(0o600)).unwrap();
    let day = fs::metadata(&real).unwrap().modified().unwrap() - Duration::from_secs(86_400);
    fs::File::options().write(true).open(&real).unwrap().set_modified(day).unwrap();
    fs::hard_link(&real, &second).unwrap();
    symlink("real.hdm", &link).unwrap();
    let options = Options { saves: Saves::Original, ..Options::default() };
    let mut store = Store::open(&folder.title(), options).unwrap();
    assert_eq!(store.load(&link).unwrap(), b"old");
    store.save(&link, b"new").unwrap();
    assert!(fs::symlink_metadata(&link).unwrap().is_symlink());
    assert_eq!(fs::read(&real).unwrap(), b"new");
    assert_eq!(fs::metadata(&real).unwrap().mode() & 0o777, 0o600);
    // Someone can write to the second name, so the history has a copy of its own, with the old date.
    fs::write(&second, "changed").unwrap();
    let copy = store.sessions().unwrap()[0].copies[0].clone();
    assert_eq!(copy.of, fs::canonicalize(&real).unwrap());
    assert_eq!((fs::read(&copy.at).unwrap(), copy.written), (b"old".to_vec(), day));
    assert_eq!(fs::read_dir(&folder.0).unwrap().count(), 4, "nothing else is left in the folder of the user");
}

/// A link in `media` leads to a disk elsewhere. That one is only read, as all originals.
#[test]
fn a_link_in_the_private_folder() {
    let folder = Folder::new("link");
    let (other, file) = (folder.0.join("elsewhere.hdm"), folder.media("a.hdm"));
    fs::write(&other, "old").unwrap();
    symlink(&other, &file).unwrap();
    let mut store = Store::open(&folder.title(), Options::default()).unwrap();
    assert_eq!(store.load(&file).unwrap(), b"old");
    store.save(&file, b"new").unwrap();
    assert_eq!((fs::read(&other).unwrap(), fs::read(&file).unwrap()), (b"old".to_vec(), b"new".to_vec()));
    let copy = store.sessions().unwrap()[0].copies[0].at.clone();
    assert!(fs::symlink_metadata(&copy).unwrap().is_file());
    assert_eq!(fs::read(&copy).unwrap(), b"old");
}

fn run(words: &[&Path], input: &str) -> (Option<i32>, String) {
    use std::io::Write;
    let mut tool = Command::new(TOOL);
    tool.args(words).stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped());
    let mut child = tool.spawn().unwrap();
    // A program that refuses does not read it.
    _ = child.stdin.take().unwrap().write_all(input.as_bytes());
    let done = child.wait_with_output().unwrap();
    (done.status.code(), String::from_utf8([done.stdout, done.stderr].concat()).unwrap())
}

fn inside(folder: &Path) -> Vec<String> {
    let names = fs::read_dir(folder).unwrap().map(|entry| entry.unwrap().file_name().into_string().unwrap());
    let mut names: Vec<_> = names.collect();
    names.sort();
    names
}

/// Links that someone made inside `history`, to the disks themselves or to a folder elsewhere. What they lead to is
/// never read as an earlier state, and above all never removed.
///
/// Every link in this test stays in the folder of the test. Do not add one that leads out of it, least of all
/// `original` to `/`: if the store ever followed it again, this test would remove the files of whoever runs it.
#[test]
fn links_in_the_history() {
    let folder = Folder::new("history-links");
    let (title, history, other) = (folder.title(), folder.title().join("history"), folder.0.join("other"));
    let disks = ["a.hdm", "b.hdm"].map(|name| folder.media(name));
    disks.iter().for_each(|disk| fs::write(disk, "0").unwrap());
    fs::create_dir(&other).unwrap();
    for name in ["a.hdm", "x.part", ".hidden", "session.json"] {
        fs::write(other.join(name), "mine").unwrap();
    }
    fs::create_dir(title.join("drive_c")).unwrap();
    fs::write(title.join("drive_c/a.hdm"), "0").unwrap();
    let save = |version: u32| {
        let mut store = Store::open(&title, Options::default()).unwrap();
        let session = store.save(&disks[0], version.to_string().as_bytes()).unwrap().kept.unwrap();
        disks.iter().for_each(|disk| assert!(disk.exists(), "{disk:?} is gone after save {version}"));
        history.join(session)
    };
    // In a session of ours, which is tidied away later: a link beside the copies and one among them.
    let session = save(1);
    symlink("../../media", session.join("drive_c")).unwrap();
    symlink(&other, session.join("media/deeper")).unwrap();
    // In folders that only look like sessions.
    for (name, inside, to) in [
        ("0001 mine", "media", Path::new("../../media")),
        ("0002 mine", "media", &other),
        ("0002 mine", "original", &other),
        (".removing-0001 mine", "media", Path::new("../../media")),
    ] {
        fs::create_dir_all(history.join(name)).unwrap();
        symlink(to, history.join(name).join(inside)).unwrap();
    }
    for (name, to) in [("0003 mine", "../media"), (".removing-0003 mine", "../../other"), (".removing-4", "../media")] {
        symlink(to, history.join(name)).unwrap();
    }
    for version in 2..10 {
        save(version);
    }
    let mut store = Store::open(&title, Options::default()).unwrap();
    let sessions = store.sessions().unwrap();
    assert_eq!(sessions.len(), 5, "{sessions:#?}");
    assert!(sessions.iter().all(|session| session.copies.len() == 1), "{sessions:#?}");
    store.make_room().unwrap();
    store.go_back(&sessions[4].name).unwrap();
    assert_eq!(fs::read(&disks[0]).unwrap(), b"8");
    assert_eq!(fs::read(&disks[1]).unwrap(), b"0");
    assert_eq!(inside(&other), [".hidden", "a.hdm", "session.json", "x.part"]);
    assert_eq!(inside(&title.join("media")), ["a.hdm", "b.hdm"]);
    // The links are the user's, so they are still somewhere.
    assert!(history.join("own files of 0001 mine/media").is_symlink());
    let name = session.file_name().unwrap().to_str().unwrap();
    assert_eq!(inside(&history.join(format!("own files of {name}"))), ["drive_c", "media"]);
}

/// The same with a mounted folder, which no look at a name can tell from a real one. The session that seems to be there
/// is the oldest one, so it would be tidied away.
#[test]
fn a_mounted_folder_in_the_history() {
    let folder = Folder::new("history-mount");
    let (title, disk) = (folder.title(), folder.media("a.hdm"));
    let point = title.join("history/0001 mine/media");
    fs::write(&disk, "0").unwrap();
    fs::write(folder.media("b.hdm"), "0").unwrap();
    fs::create_dir_all(&point).unwrap();
    let script = "mount --bind \"$1/media\" \"$2\" || exit 99
        for version in 1 2 3 4 5 6 7; do echo $version | \"$0\" save \"$1\" \"$1/media/a.hdm\" || exit; done
        ! \"$0\" list \"$1\" | grep mine";
    let mut words = Command::new("unshare");
    words.args(["--user", "--map-root-user", "--mount", "sh", "-c", script]).args([Path::new(TOOL), &title, &point]);
    match words.output() {
        Ok(done) if done.status.code() != Some(99) && !done.stderr.starts_with(b"unshare") => {
            assert!(done.status.success(), "{done:?}");
            assert_eq!(
                (fs::read(&disk).unwrap(), inside(&title.join("media"))),
                (b"7\n".to_vec(), vec!["a.hdm".into(), "b.hdm".into()])
            );
            assert_eq!(Store::open(&title, Options::default()).unwrap().sessions().unwrap().len(), 5);
        }
        other => println!("not tested: this system does not let a user mount a folder: {other:?}"),
    }
}

/// The folder `history` itself is a link. Earlier states are then not kept, and the user is told why.
#[test]
fn the_history_is_a_link() {
    let folder = Folder::new("history-is-link");
    let (title, disk, other) = (folder.title(), folder.media("a.hdm"), folder.0.join("other"));
    fs::create_dir_all(other.join("0001 mine/media")).unwrap();
    fs::write(other.join("0001 mine/media/a.hdm"), "mine").unwrap();
    fs::write(&disk, "old").unwrap();
    symlink(&other, title.join("history")).unwrap();
    let mut store =
        Store::open(&title, Options { limits: Limits { sessions: 1, bytes: 0 }, ..Options::default() }).unwrap();
    let saved = store.save(&disk, b"new").unwrap();
    assert_eq!(saved.not_kept.unwrap().kind, Kind::WrongPlace);
    assert_eq!(store.sessions().unwrap_err().kind, Kind::WrongPlace);
    assert_eq!(store.go_back("0001 mine").unwrap_err().kind, Kind::WrongPlace);
    assert_eq!(fs::read(&disk).unwrap(), b"new");
    assert_eq!(inside(&other), ["0001 mine"]);
    assert_eq!(fs::read(other.join("0001 mine/media/a.hdm")).unwrap(), b"mine");
}

/// A folder in the title that is a link leads out of it. With private copies nothing is written there.
#[test]
fn a_link_that_leads_out_of_the_title() {
    let folder = Folder::new("links-out");
    let (title, outside) = (folder.title(), folder.0.join("outside"));
    fs::create_dir_all(outside.join("deep")).unwrap();
    fs::create_dir(title.join("drive_c")).unwrap();
    fs::write(outside.join("GAME.DAT"), "original").unwrap();
    symlink(&outside, title.join("drive_c/sub")).unwrap();
    symlink("../media", title.join("drive_c/same")).unwrap();
    let file = title.join("drive_c/sub/GAME.DAT");
    let mut store = Store::open(&title, Options::default()).unwrap();
    for name in ["GAME.DAT", "NEW.DAT", "deep/NEW.DAT", "other/NEW.DAT"] {
        let file = title.join("drive_c/sub").join(name);
        assert_eq!(store.save(&file, b"changed").unwrap_err().kind, Kind::WrongPlace, "{name}");
        assert_eq!(store.check(&file).unwrap_err().kind, Kind::WrongPlace, "{name}");
        assert_eq!(store.load(&file).unwrap_err().kind, Kind::WrongPlace, "{name}");
    }
    assert_eq!((inside(&outside), inside(&outside.join("deep"))), (vec!["GAME.DAT".into(), "deep".into()], vec![]));
    assert_eq!(fs::read(outside.join("GAME.DAT")).unwrap(), b"original");
    // A link that stays in the title leads to the same file, and that is one file for the store as well.
    fs::write(folder.media("a.hdm"), "0").unwrap();
    store.save(&title.join("drive_c/same/a.hdm"), b"1").unwrap();
    assert_eq!(store.save(&folder.media("a.hdm"), b"2").unwrap().kept, None);
    assert_eq!(store.sessions().unwrap()[0].copies[0].of, folder.media("a.hdm"));
    drop(store);

    // Whoever chose the originals gets them, with a lock and with a history.
    let options = Options { saves: Saves::Original, ..Options::default() };
    let mut store = Store::open(&title, options).unwrap();
    store.save(&file, b"chosen").unwrap();
    assert_eq!(fs::read(outside.join("GAME.DAT")).unwrap(), b"chosen");
    let session = store.sessions().unwrap().pop().unwrap();
    assert_eq!(session.copies[0].of, fs::canonicalize(&outside).unwrap().join("GAME.DAT"));
    drop(store);
    // It was a real folder in those days, and its state is not brought back through the link now.
    let copy = title.join("history").join(&session.name).join("drive_c/sub/deeper/GAME.DAT");
    fs::create_dir_all(copy.parent().unwrap()).unwrap();
    fs::write(copy, "earlier").unwrap();
    let mut store = Store::open(&title, Options::default()).unwrap();
    assert_eq!(store.go_back(&session.name).unwrap_err().kind, Kind::WrongPlace);
    assert_eq!(inside(&outside), ["GAME.DAT", "deep"]);
    drop(store);

    // Going back through a link that stays in the title: it fails at the second disk, and the first is put back.
    let session = {
        let mut store = Store::open(&title, Options::default()).unwrap();
        store.save(&folder.media("a.hdm"), b"3").unwrap();
        store.save(&folder.media("b.hdm"), b"b").unwrap();
        store.save(&folder.media("b.hdm"), b"b 2").unwrap();
        store.sessions().unwrap().pop().unwrap().name
    };
    let session_folder = title.join("history").join(&session);
    fs::create_dir_all(session_folder.join("drive_c/same")).unwrap();
    fs::rename(session_folder.join("media/a.hdm"), session_folder.join("drive_c/same/a.hdm")).unwrap();
    fs::write(session_folder.join("media/b.hdm"), "").unwrap();
    let mut store = Store::open(&title, Options::default()).unwrap();
    assert_eq!(store.go_back(&session).unwrap_err().kind, Kind::EmptyImage);
    assert_eq!(fs::read(folder.media("a.hdm")).unwrap(), b"3");
    assert!(store.unfinished().is_none());
    drop(store);
    fs::remove_file(session_folder.join("media/b.hdm")).unwrap();

    // The whole media folder is such a link: a new disk does not go there either.
    fs::rename(title.join("media"), folder.0.join("media")).unwrap();
    symlink("../media", title.join("media")).unwrap();
    let mut store = Store::open(&title, Options::default()).unwrap();
    assert_eq!(store.add("new.hdm".as_ref(), b"new").unwrap_err().kind, Kind::WrongPlace);
    assert_eq!(inside(&folder.0.join("media")), ["a.hdm", "b.hdm"]);
    drop(store);

    // A link to the whole folder of the title is a good way to have it on another disk.
    let way = folder.0.join("way");
    symlink("title", &way).unwrap();
    fs::remove_file(title.join("media")).unwrap();
    fs::rename(folder.0.join("media"), title.join("media")).unwrap();
    let mut store = Store::open(&way, Options::default()).unwrap();
    store.save(&way.join("media/a.hdm"), b"4").unwrap();
    assert_eq!(fs::read(folder.media("a.hdm")).unwrap(), b"4");
}

/// With `--originals`, a link of the user leads back into the title. The same places are forbidden as without it.
#[test]
fn an_original_that_leads_into_the_title() {
    let folder = Folder::new("links-in");
    let title = folder.title();
    fs::write(title.join("manifest.json"), "{\"format\": 1}").unwrap();
    fs::write(folder.media("a.hdm"), "0").unwrap();
    symlink(title.join("manifest.json"), folder.0.join("list.hdm")).unwrap();
    symlink(folder.media("a.hdm"), folder.0.join("disk.hdm")).unwrap();
    symlink(&title, folder.0.join("way")).unwrap();
    let options = Options { saves: Saves::Original, ..Options::default() };
    let mut store = Store::open(&title, options).unwrap();
    for name in ["list.hdm", "way/manifest.json", "way/new.hdm", "way/history/new.hdm", "way/lock"] {
        assert_eq!(store.save(&folder.0.join(name), b"rubbish").unwrap_err().kind, Kind::WrongPlace, "{name}");
    }
    assert_eq!(fs::read(title.join("manifest.json")).unwrap(), b"{\"format\": 1}");
    store.save(&folder.0.join("disk.hdm"), b"1").unwrap();
    assert_eq!(
        (fs::read(folder.media("a.hdm")).unwrap(), folder.0.join("disk.hdm").is_symlink()),
        (b"1".to_vec(), true)
    );
    let copy = store.sessions().unwrap()[0].copies[0].clone();
    assert_eq!((copy.of, copy.at.parent().unwrap().file_name().unwrap()), (folder.media("a.hdm"), "media".as_ref()));
}

/// `pc98run` 0.1.1 runs a title with one of its own engines, which writes into the disk itself. It holds its lock. The
/// command line then changes nothing, or the next save of that engine would go into the file that is now history.
#[test]
fn the_launcher_runs_the_title() {
    let folder = Folder::new("launcher-runs");
    let (title, disk) = (folder.title(), folder.media("a.hdm"));
    fs::write(&disk, "old").unwrap();
    let session = {
        let mut store = Store::open(&title, Options::default()).unwrap();
        store.save(&disk, b"new").unwrap().kept.unwrap()
    };
    let lock = fs::File::create(title.join("lock")).unwrap();
    lock.try_lock().unwrap();
    let number = fs::metadata(&disk).unwrap().ino();
    let told = (Some(4), "pc98-store: This title is already running.\n".to_owned());
    assert_eq!(run(&["go-back".as_ref(), &title, session.as_ref()], ""), told);
    assert_eq!(run(&["save".as_ref(), &title, &disk], "newer"), told);
    assert_eq!(run(&["--originals".as_ref(), "save".as_ref(), &title, &disk], "newer"), told);
    assert_eq!((fs::read(&disk).unwrap(), fs::metadata(&disk).unwrap().ino()), (b"new".to_vec(), number));
    drop(lock);
    assert_eq!(run(&["go-back".as_ref(), &title, session.as_ref()], "").0, Some(0));
    assert_eq!(fs::read(&disk).unwrap(), b"old");
}

/// A typing mistake names a folder that is no title. Nothing is written there.
#[test]
fn a_folder_that_is_no_title() {
    let folder = Folder::new("no-title");
    let other = folder.0.join("other");
    fs::create_dir(&other).unwrap();
    fs::write(other.join("letter.txt"), "mine").unwrap();
    let file = other.join("media/a.hdm");
    let commands: [&[&Path]; 3] =
        [&["list".as_ref(), &other], &["go-back".as_ref(), &other, "0001".as_ref()], &["save".as_ref(), &other, &file]];
    for words in commands {
        let (code, told) = run(words, "new");
        assert_eq!(code, Some(1), "{told}");
        assert!(told.starts_with("pc98-store: This is not the folder of a title"), "{told}");
        assert_eq!(inside(&other), ["letter.txt"], "{words:?}");
    }
    // A title without any disk yet is one.
    fs::write(other.join("manifest.json"), "{}").unwrap();
    assert_eq!(run(&["list".as_ref(), &other], ""), (Some(0), String::new()));
}

/// Only a disk that was gone comes back, so there was no state from before. That is not "nothing".
#[test]
fn a_disk_comes_back_alone() {
    let folder = Folder::new("alone");
    let (title, disk) = (folder.title(), folder.media("a.hdm"));
    fs::write(&disk, "old").unwrap();
    let session = Store::open(&title, Options::default()).unwrap().save(&disk, b"new").unwrap().kept.unwrap();
    fs::remove_file(&disk).unwrap();
    let (code, told) = run(&["go-back".as_ref(), &title, session.as_ref()], "");
    assert_eq!((code, fs::read(&disk).unwrap()), (Some(0), b"old".to_vec()));
    assert!(told.contains("a.hdm") && !told.contains("Nothing was different"), "{told}");
    let (_, told) = run(&["go-back".as_ref(), &title, session.as_ref()], "");
    assert!(told.contains("Nothing was different"), "{told}");
}

/// Names of old Japanese files are often no UTF-8.
#[test]
fn a_name_that_is_not_utf_8() {
    use std::{ffi::OsStr, os::unix::ffi::OsStrExt};
    let folder = Folder::new("names");
    let file = folder.title().join("media").join(OsStr::from_bytes(b"\x83Q\x81[\x83\x80.hdm"));
    if fs::write(&file, "old").is_err() {
        println!("not tested: this file system allows only UTF-8 names");
        return;
    }
    let mut store = Store::open(&folder.title(), Options::default()).unwrap();
    let session = store.save(&file, b"new").unwrap().kept.unwrap();
    store.go_back(&session).unwrap();
    assert_eq!(fs::read(&file).unwrap(), b"old");
}

// ------------------------------------------------------------------------------------ with an engine behind it

fn machine(image: Vec<u8>) -> Box<dyn Engine> {
    let job = MachineJob {
        model: Model::Pc9801Ra,
        mhz: None,
        dos: DosVersion::Dos620,
        bios: Bios::Hle,
        boot: BootDevice::Fdd1,
        date: None,
        board: SoundBoard::Board86,
        adpcm_ram: false,
        sample_rate: 48_000,
        disks: vec![floppy(image)],
        cd: None,
    };
    pattern::build(&job, &RomSet::blank()).unwrap()
}

fn floppy(image: Vec<u8>) -> Disk {
    Disk { drive: Drive::Fdd1, image, kind: ImageKind::Hdm, protect: false }
}

/// A key goes down and up. `f2` lets the test pattern write to the first drive.
fn press(engine: &mut dyn Engine, key: &str) {
    let code = keys::code(key).unwrap();
    engine.key(code);
    engine.key(code | keys::RELEASED);
}

/// Everything that the machine has written is handed over and waited for, as before every change of a disk.
fn save_all(engine: &mut dyn Engine, writer: &Writer, file: &Path) -> Outcome {
    if engine.drive_activity().of(Drive::Fdd1).written {
        writer.wrote(file, Instant::now());
    }
    for file in writer.due(Instant::now(), Moment::Pause) {
        writer.give(&file, engine.image_bytes(Drive::Fdd1).unwrap());
    }
    writer.wait(Duration::from_secs(30))
}

/// Milestone M3, line 4: what was written in the same moment as a change of disks is there when the disk comes back,
/// and after a restart. If it cannot be saved, the disk stays in the drive.
#[test]
fn a_write_at_the_moment_of_a_disk_change() {
    let folder = Folder::new("engine");
    let file = folder.media("Disk 01 - User.hdm");
    fs::write(&file, vec![0; 1_261_568]).unwrap();
    let writer = |quiet| {
        let store = Store::open(&folder.title(), Options::default()).unwrap();
        Writer::new(store, Timing { quiet, ..Timing::default() }).unwrap()
    };
    let saves = writer(Duration::from_secs(1));
    let mut engine = machine(saves.load(&file).unwrap());
    let end = 1_261_568 - 4;

    press(&mut *engine, "f2");
    engine.run(1000);
    assert_eq!(save_all(&mut *engine, &saves, &file), Outcome::Done);
    engine.eject(Drive::Fdd1).unwrap();
    let image = saves.load(&file).unwrap();
    assert_eq!(image[end..], [1, 0, 0, 0]);
    engine.insert(floppy(image)).unwrap();

    // The same with a folder that cannot be written.
    let second = engine.cpu_hz() as u64;
    engine.run(second);
    press(&mut *engine, "f2");
    engine.run(1000);
    let media = folder.title().join("media");
    fs::set_permissions(&media, fs::Permissions::from_mode(0o555)).unwrap();
    let Outcome::Failed(files) = save_all(&mut *engine, &saves, &file) else { panic!("this cannot have worked") };
    assert_eq!(files[0].1.kind, Kind::NoPermission);
    // So the disk is not taken out, and the program goes on writing to it.
    press(&mut *engine, "f2");
    engine.run(1000);
    fs::set_permissions(&media, fs::Permissions::from_mode(0o755)).unwrap();
    assert_eq!(save_all(&mut *engine, &saves, &file), Outcome::Done);
    drop((engine, saves));

    // After a restart.
    let saves = writer(Duration::ZERO);
    let image = saves.load(&file).unwrap();
    assert_eq!(image[end..], [3, 0, 0, 0]);
    let store = saves.store();
    let kept = store.sessions().unwrap();
    assert_eq!(kept.len(), 1);
    assert_eq!(fs::read(&kept[0].copies[0].at).unwrap(), vec![0; 1_261_568]);
}
