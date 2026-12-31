// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Earlier saves without a window: for a title whose window does not open any more, and for scripts.

use std::{
    env,
    ffi::OsString,
    io::Read,
    path::{Path, PathBuf},
    process::ExitCode,
};

use pc98_contract::job::Saves;
use pc98_store::{Kind, Options, SaveError, Store, Why};

const HELP: &str = "\
pc98-store list FOLDER             the earlier sessions of a title, the oldest first
pc98-store go-back FOLDER SESSION  gives its disks the state that they had when that session began
pc98-store save FOLDER FILE        replaces one disk with the bytes from the standard input

With --originals as the first word, the last two also write to the user's own disk images outside FOLDER. That is right
for a title that saves into the originals. Without it they are left alone.

FOLDER is the folder of the title, with media in it. The title must not be running, neither in a window of axp98 nor in
an emulator that pc98run has started. Nothing is done then.
A session with \"last copies\" in its name brings back only the disks that it has, those that are gone from the title.
Going back keeps the present state first, as a session of its own, so it can be taken back.
Exit codes: 0 good, 1 failed, 2 wrong command line, 4 the title is running.";

fn main() -> ExitCode {
    let words: Vec<OsString> = env::args_os().skip(1).collect();
    let mut words: Vec<&Path> = words.iter().map(Path::new).collect();
    let saves = if words.first().is_some_and(|word| *word == "--originals") {
        words.remove(0);
        Saves::Original
    } else {
        Saves::Copy
    };
    let done = match words[..] {
        [command, folder] if command == "list" => list(folder),
        [command, folder, session] if command == "go-back" => go_back(folder, session, saves),
        [command, folder, file] if command == "save" => save(folder, file, saves),
        [word] if word == "--help" || word == "-h" => {
            println!("{HELP}");
            return ExitCode::SUCCESS;
        }
        _ => {
            eprintln!("{HELP}");
            return ExitCode::from(2);
        }
    };
    match done {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("pc98-store: {error}");
            ExitCode::from(if error.kind == Kind::InUse { 4 } else { 1 })
        }
    }
}

fn full(path: &Path) -> Result<PathBuf, SaveError> {
    Ok(std::path::absolute(path)?)
}

fn open(folder: &Path, saves: Saves) -> Result<Store, SaveError> {
    // The store makes its locks in every folder that it gets. After a typing mistake that is the wrong one.
    if !["manifest.json", "media", "drive_c", "history"].iter().any(|name| folder.join(name).exists()) {
        return Err(SaveError::new(
            Kind::WrongPlace,
            "This is not the folder of a title: it has no manifest.json, media or drive_c.",
        ));
    }
    Store::open(&full(folder)?, Options { saves, ..Options::default() })
}

fn list(folder: &Path) -> Result<(), SaveError> {
    let store = open(folder, Saves::Copy)?;
    for session in store.sessions()? {
        let why = match session.why {
            Some(Why::GoingBack) => ", before going back",
            Some(Why::Outside) => ", from another program",
            Some(Why::Start) | None => "",
        };
        println!("{}{why}", session.name);
        for copy in &session.copies {
            let name = copy.of.strip_prefix(store.title()).unwrap_or(&copy.of);
            println!("    {} ({} KiB)", name.display(), copy.size.div_ceil(1024));
        }
    }
    if let Some(session) = store.unfinished() {
        println!(
            "Going back to \"{}\" was interrupted. Do it again, or play on with the disks as they are.",
            session.name
        );
    }
    Ok(())
}

fn go_back(folder: &Path, session: &Path, saves: Saves) -> Result<(), SaveError> {
    let done = open(folder, saves)?.go_back(&session.to_string_lossy())?;
    for file in &done.files {
        let note =
            if file.is_later { " (its state from that day is not known; this is the oldest one after it)" } else { "" };
        println!("{}{note}", file.file.display());
    }
    for file in &done.left_alone {
        println!("{}: left alone, because it is an original (see --originals)", file.display());
    }
    match done.before {
        Some(name) => println!("The state from before is kept as \"{name}\"."),
        None if done.is_changed => println!("There was no state from before to keep."),
        None => println!("Nothing was different."),
    }
    Ok(())
}

fn save(folder: &Path, file: &Path, saves: Saves) -> Result<(), SaveError> {
    let mut bytes = Vec::new();
    std::io::stdin().read_to_end(&mut bytes)?;
    let saved = open(folder, saves)?.save(&full(file)?, &bytes)?;
    if let Some(error) = saved.not_kept {
        eprintln!("pc98-store: saved, but the former state could not be kept. {error}");
    }
    Ok(())
}
