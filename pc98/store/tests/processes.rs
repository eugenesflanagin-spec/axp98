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
use pc98_store::{Kind, Moment, Options, Outcome, Store, Timing, Writer};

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
