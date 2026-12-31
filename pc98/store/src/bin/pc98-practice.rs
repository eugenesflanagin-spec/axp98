// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! For the tests only: a machine that writes nothing but random numbers to its disks. It is ended by force, loses its
//! power or its room, and afterwards `check` tells whether every disk is whole and how new it is.
//!
//! Each version of a disk is another random image that carries its number, so a mixture of two versions, a part of one
//! and zeros are all found.

use std::{
    collections::BTreeMap,
    env, fs,
    io::Write,
    path::{Path, PathBuf},
    process::ExitCode,
    thread,
    time::{Duration, Instant},
};

use pc98_contract::job::Saves;
use pc98_store::{Kind, Moment, Options, Outcome, SaveError, Store, Timing, Writer, ending};

const HELP: &str = "\
pc98-practice run FOLDER FILES SIZE [ROUNDS [PAUSE [QUIET]]]
    Writes FILES disks of SIZE bytes in FOLDER/media. ROUNDS: 0 for no end. PAUSE between two writes and QUIET before
    a save, in milliseconds. After the last round it ends when all is saved, or with 1 after 20 failures. It says \"wrote DISK VERSION\", then \"saved DISK VERSION\" or \"failed DISK KIND\".
pc98-practice check FOLDER
    Says \"DISK VERSION\" for each disk, \"history SESSION DISK VERSION\", and \"unfinished SESSION\" when a way back
    was interrupted. Ends with 1 when a disk is not whole.
pc98-practice image DISK VERSION SIZE
    Writes this version of a disk to the standard output.

When AXP98_PRACTICE_ORIGINALS names a folder, the disks are there and not in FOLDER/media, as originals of the user.";

fn main() -> ExitCode {
    let words: Vec<String> = env::args().skip(1).collect();
    let words: Vec<&str> = words.iter().map(String::as_str).collect();
    let number = |place: usize, default: u64| words.get(place).map_or(Some(default), |word| word.parse().ok());
    let done = match words[..] {
        ["run", folder, _, _, ..] => {
            let (Some(files), Some(size)) = (number(2, 1), number(3, 0)) else { return help() };
            let (Some(rounds), Some(pause), Some(quiet)) = (number(4, 0), number(5, 0), number(6, 0)) else {
                return help();
            };
            run(Path::new(folder), files, size as usize, rounds, [pause, quiet].map(Duration::from_millis))
        }
        ["check", folder] => check(Path::new(folder)),
        ["image", ..] => {
            let (Some(disk), Some(version), Some(size)) = (number(1, 0), number(2, 0), number(3, 0)) else {
                return help();
            };
            let done = std::io::stdout().write_all(&image(disk, version, size as usize));
            done.map(|()| ExitCode::SUCCESS).map_err(SaveError::from)
        }
        _ => return help(),
    };
    match done {
        Ok(code) => code,
        Err(error) => {
            say(&format!("error {:?} {error}", error.kind));
            ExitCode::from(if error.kind == Kind::InUse { 4 } else { 1 })
        }
    }
}

fn help() -> ExitCode {
    eprintln!("{HELP}");
    ExitCode::from(2)
}

/// The next of a row of random numbers: an xorshift generator with the shifts 13, 7 and 17.
fn random(state: &mut u64) -> u64 {
    *state ^= *state << 13;
    *state ^= *state >> 7;
    *state ^= *state << 17;
    *state
}

/// Version `version` of a disk.
fn image(disk: u64, version: u64, size: usize) -> Vec<u8> {
    let mut state = (disk + 1) << 40 | (version + 1);
    let mut out = [disk.to_le_bytes(), version.to_le_bytes()].concat();
    while out.len() < size {
        out.extend_from_slice(&random(&mut state).to_le_bytes());
    }
    out.truncate(size.max(16));
    out
}

/// The disk and the version, if the image is whole.
fn version(bytes: &[u8]) -> Option<(u64, u64)> {
    let (numbers, _) = bytes.as_chunks::<8>();
    let (disk, version) = (u64::from_le_bytes(*numbers.first()?), u64::from_le_bytes(*numbers.get(1)?));
    (disk < 1 << 20 && image(disk, version, bytes.len()) == bytes).then_some((disk, version))
}

/// One line that is out of the program before anything else happens.
fn say(line: &str) {
    let mut out = std::io::stdout().lock();
    _ = out.write_all(format!("{line}\n").as_bytes()).and_then(|()| out.flush());
}

/// The folder of the disks, and how the store is opened for them.
fn place(title: &Path) -> (PathBuf, Options) {
    match env::var_os("AXP98_PRACTICE_ORIGINALS") {
        Some(folder) => (folder.into(), Options { saves: Saves::Original, ..Options::default() }),
        None => (title.join("media"), Options::default()),
    }
}

fn run(
    folder: &Path,
    files: u64,
    size: usize,
    rounds: u64,
    [pause, quiet]: [Duration; 2],
) -> Result<ExitCode, SaveError> {
    ending::watch();
    let folder = std::path::absolute(folder)?;
    let (media, mut options) = place(&folder);
    // It stands for the player, so the launcher may hold its lock.
    options.is_player = true;
    let path = |disk: u64| media.join(format!("Disk {:02} - Practice.hdm", disk + 1));
    let mut store = Store::open(&folder, options)?;
    let mut versions = BTreeMap::new();
    for disk in 0..files {
        if !path(disk).exists() {
            store.save(&path(disk), &image(disk, 0, size))?;
        }
        let Some((_, version)) = version(&store.load(&path(disk))?) else {
            say(&format!("broken {disk}"));
            return Ok(ExitCode::FAILURE);
        };
        versions.insert(path(disk), (disk, version));
    }
    let writer = Writer::new(store, Timing { quiet, again: Duration::from_millis(50), ..Timing::default() })?;
    say("ready");

    let mut state = u64::from(std::process::id()) << 20 | 1;
    let (mut round, mut failures) = (0, 0);
    while !ending::asked() {
        if rounds == 0 || round < rounds {
            round += 1;
            let file = path(random(&mut state) % files);
            if let Some((disk, version)) = versions.get_mut(&file) {
                *version += 1;
                writer.wrote(&file, Instant::now());
                say(&format!("wrote {disk} {version}"));
            }
        } else if writer.unsaved().is_empty() {
            return Ok(ExitCode::SUCCESS);
        }
        if save(&writer, &versions, size, Moment::Running) {
            failures = 0;
        } else {
            failures += 1;
            if rounds != 0 && failures > 20 {
                writer.give_up();
                return Ok(ExitCode::FAILURE);
            }
        }
        thread::sleep(pause.max(Duration::from_micros(100)));
    }
    let is_safe = save(&writer, &versions, size, Moment::Pause);
    say("ended");
    Ok(if is_safe { ExitCode::SUCCESS } else { ExitCode::FAILURE })
}

/// What the machine thread does in every turn.
fn save(writer: &Writer, versions: &BTreeMap<PathBuf, (u64, u64)>, size: usize, moment: Moment) -> bool {
    let due = writer.due(Instant::now(), moment);
    for file in &due {
        let (disk, version) = versions[file];
        writer.give(file, image(disk, version, size));
    }
    match writer.wait(Duration::from_secs(60)) {
        Outcome::Done => {
            due.iter().for_each(|file| say(&format!("saved {} {}", versions[file].0, versions[file].1)));
            true
        }
        Outcome::Failed(files) => {
            files.iter().for_each(|(file, error)| say(&format!("failed {} {:?}", versions[file].0, error.kind)));
            false
        }
        Outcome::Busy => {
            say("busy");
            false
        }
    }
}

fn check(folder: &Path) -> Result<ExitCode, SaveError> {
    let folder = std::path::absolute(folder)?;
    let mut code = ExitCode::SUCCESS;
    let mut tell = |what: &str, file: &Path| -> Result<(), SaveError> {
        match version(&fs::read(file)?) {
            Some((disk, version)) => say(&format!("{what}{disk} {version}")),
            None => {
                say(&format!("BROKEN {what}{}", file.display()));
                code = ExitCode::FAILURE;
            }
        }
        Ok(())
    };
    // First as another program sees it, before the store tidies up.
    let (media, options) = place(&folder);
    let mut files: Vec<PathBuf> =
        fs::read_dir(media)?.map(|entry| Ok(entry?.path())).collect::<std::io::Result<_>>()?;
    files.sort();
    for file in files.iter().filter(|file| file.extension().is_some_and(|ending| ending == "hdm")) {
        tell("", file)?;
    }
    let store = Store::open(&folder, options)?;
    for session in store.sessions()? {
        for copy in &session.copies {
            tell(&format!("history {} ", session.number), &copy.at)?;
        }
    }
    if let Some(session) = store.unfinished() {
        say(&format!("unfinished {}", session.number));
    }
    Ok(code)
}
