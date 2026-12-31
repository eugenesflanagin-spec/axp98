// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Earlier saves, in the folder `history` of a title.
//!
//! Every session in which something was saved has a folder there, `0007 2026-12-30 21.05.12`. It holds the files that
//! were changed in that session **as they were before it**, under the same path as in the folder of the title. So the
//! state at the start of a session is: for each file the copy in that session or in the first later one that has a
//! copy, otherwise the file as it is now.
//!
//! The number in front orders the sessions. The date does not, because a clock can be wrong.
//!
//! The files are ordinary disk images. A user can copy them by hand with any file manager.

use std::{
    collections::BTreeMap,
    ffi::{OsStr, OsString},
    io,
    path::{Component, Path, PathBuf},
    time::{Duration, SystemTime, UNIX_EPOCH},
};

use pc98_contract::{
    form::Word,
    json::{self, Value},
};

use crate::files::{Files, Stat, What};

/// The folder in the folder of a title.
pub(crate) const FOLDER: &str = "history";
/// The note in the folder of a session.
pub(crate) const NOTE: &str = "session.json";
/// Files of the user outside the folder of the title lie below this name, with their full path.
pub(crate) const ORIGINAL: &str = "original";
/// Folders of a title that hold saves.
pub(crate) const PLACES: [&str; 2] = ["media", "drive_c"];
/// The name of the session to which a go-back is under way.
pub(crate) const GOING_BACK: &str = "going-back";
/// A session with this in front of its name is being removed.
const REMOVING: &str = ".removing-";

/// Why a session was begun.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Why {
    /// The first save after the title was started.
    Start,
    /// Someone went back to an earlier session. This one holds what was there before.
    GoingBack,
    /// Another program had changed a file. This session holds the version of that program.
    Outside,
}

impl Word for Why {
    const WORDS: &'static [(&'static str, Self)] =
        &[("start", Self::Start), ("going-back", Self::GoingBack), ("outside", Self::Outside)];
}

/// An earlier state of one file.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Copy {
    /// The file that it belongs to.
    pub of: PathBuf,
    /// Where the earlier state lies.
    pub at: PathBuf,
    /// Its size.
    pub size: u64,
    /// When this state was written.
    pub written: SystemTime,
}

/// One session in the history of a title.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Session {
    /// The name of its folder. The command `go-back` takes it.
    pub name: String,
    /// Its place in the order.
    pub number: u32,
    /// When it began. Unknown when its note is damaged.
    pub began: Option<SystemTime>,
    /// Why it was begun. Unknown when its note is damaged.
    pub why: Option<Why>,
    /// The files that were changed in it, as they were before.
    pub copies: Vec<Copy>,
}

/// All sessions of a title, the oldest first. Those without any copy are left out.
pub(crate) fn read(files: &dyn Files, title: &Path) -> io::Result<Vec<Session>> {
    let mut sessions = all(files, title)?;
    sessions.retain(|session| !session.copies.is_empty());
    Ok(sessions)
}

/// The same with empty ones.
pub(crate) fn all(files: &dyn Files, title: &Path) -> io::Result<Vec<Session>> {
    let history = title.join(FOLDER);
    let names = match files.list(&history) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        names => names?,
    };
    let mut sessions = Vec::new();
    for name in names {
        let Some((name, number)) = name.to_str().and_then(|name| Some((name, number(name)?))) else { continue };
        let folder = history.join(name);
        if files.stat(&folder)?.what != What::Folder {
            continue;
        }
        let mut copies = Vec::new();
        for place in PLACES {
            collect(files, &folder.join(place), &title.join(place), &mut copies)?;
        }
        collect(files, &folder.join(ORIGINAL), Path::new("/"), &mut copies)?;
        let (began, why) = note(files, &folder);
        sessions.push(Session { name: name.to_owned(), number, began, why, copies });
    }
    sessions.sort_by(|a, b| (a.number, &a.name).cmp(&(b.number, &b.name)));
    Ok(sessions)
}

/// `0007 2026-12-30 21.05.12` is number 7.
fn number(name: &str) -> Option<u32> {
    let (digits, _) = name.split_once(' ')?;
    if digits.len() < 4 || !digits.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    digits.parse().ok()
}

fn collect(files: &dyn Files, folder: &Path, of: &Path, out: &mut Vec<Copy>) -> io::Result<()> {
    let names = match files.list(folder) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(()),
        names => names?,
    };
    for name in &names {
        if is_temporary(name) || names.contains(&mark(name)) {
            continue;
        }
        let (at, of) = (folder.join(name), of.join(name));
        let stat = files.stat(&at)?;
        match stat.what {
            What::File => out.push(Copy { of, at, size: stat.size, written: stat.modified }),
            What::Folder => collect(files, &at, &of, out)?,
            What::Link | What::Other => {}
        }
    }
    Ok(())
}

fn note(files: &dyn Files, folder: &Path) -> (Option<SystemTime>, Option<Why>) {
    let Ok(text) = files.read(&folder.join(NOTE)) else { return (None, None) };
    let Ok(Value::Object(fields)) = json::parse(&text) else { return (None, None) };
    let field = |name: &str| fields.iter().find(|(key, _)| key == name).map(|(_, value)| value);
    let began = match field("began") {
        Some(Value::Number(seconds)) => {
            Duration::try_from_secs_f64(*seconds).ok().and_then(|since| UNIX_EPOCH.checked_add(since))
        }
        _ => None,
    };
    let why = match field("why") {
        Some(Value::Text(word)) => Why::from_word(word),
        _ => None,
    };
    (began, why)
}

pub(crate) fn note_text(began: SystemTime, why: Why) -> String {
    let seconds = began.duration_since(UNIX_EPOCH).unwrap_or_default().as_secs_f64();
    Value::Object(vec![
        ("format".into(), Value::Number(1.0)),
        ("began".into(), Value::Number(seconds)),
        ("why".into(), Value::Text(why.word().into())),
    ])
    .pretty()
}

/// The files at the start of this session: each file with the copy that has its state. `None` when there is no such
/// session.
pub(crate) fn state_at(sessions: &[Session], name: &str) -> Option<BTreeMap<PathBuf, Copy>> {
    let first = sessions.iter().position(|session| session.name == name)?;
    let mut state = BTreeMap::new();
    for copy in sessions[first..].iter().flat_map(|session| &session.copies) {
        state.entry(copy.of.clone()).or_insert_with(|| copy.clone());
    }
    Some(state)
}

/// Where the earlier state of a file lies in the folder of a session.
pub(crate) fn place(title: &Path, file: &Path) -> PathBuf {
    match file.strip_prefix(title) {
        Ok(inside) => inside.to_owned(),
        Err(_) => {
            let parts = file.components().filter(|part| matches!(part, Component::Normal(_)));
            [ORIGINAL.as_ref()].into_iter().chain(parts.map(Component::as_os_str)).collect()
        }
    }
}

/// A file that was not finished, by us or by `pc98run`, which gives such files the same ending.
pub(crate) fn is_temporary(name: &OsStr) -> bool {
    name.as_encoded_bytes().ends_with(b".part")
}

/// As long as a file with this name lies beside a copy, the copy is not complete.
///
/// A copy is not renamed when it is complete, as the disks are. After a power failure on FAT, both names could lead to
/// the same blocks, and removing one file would destroy the other. This mark is empty, so it has no blocks.
pub(crate) fn mark(name: &OsStr) -> OsString {
    [name, OsStr::new(".part")].into_iter().collect()
}

/// Copies the state of a file into the history. When this returns without an error, the copy is on the disk itself.
pub(crate) fn copy(files: &dyn Files, from: &Path, to: &Path) -> io::Result<()> {
    let (folder, mark) = beside(to);
    let done = files.create(&mark, None).and_then(|file| file.finish(false)).and_then(|_| {
        files.sync_folder(folder)?;
        files.copy(from, to)?;
        files.sync_folder(folder)?;
        files.remove(&mark)?;
        files.sync_folder(folder)
    });
    if done.is_err() {
        _ = forget_copy(files, to);
    }
    done
}

/// Removes a copy that is not complete, or of which nobody knows whether it is.
pub(crate) fn forget_copy(files: &dyn Files, copy: &Path) -> io::Result<()> {
    let (folder, mark) = beside(copy);
    let is_missing = |path: &Path| files.stat(path).is_err_and(|error| error.kind() == io::ErrorKind::NotFound);
    if is_missing(copy) && is_missing(&mark) {
        return Ok(());
    }
    let remove = |path: &Path| match files.remove(path) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
        done => done,
    };
    remove(copy)?;
    // The mark goes last, so the copy is never without it.
    files.sync_folder(folder)?;
    remove(&mark)?;
    files.sync_folder(folder)
}

fn beside(copy: &Path) -> (&Path, PathBuf) {
    let mark = copy.with_file_name(mark(copy.file_name().unwrap_or_default()));
    (copy.parent().unwrap_or(Path::new("/")), mark)
}

/// The name of a new session.
pub(crate) fn name(number: u32, now: SystemTime, utc_offset: Option<i32>) -> String {
    let seconds = now.duration_since(UNIX_EPOCH).unwrap_or_default().as_secs() as i64;
    let seconds = (seconds + i64::from(utc_offset.unwrap_or(0))).max(0);
    let (mut days, second) = (seconds / 86400, seconds % 86400);
    let is_leap = |year: i64| year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
    let mut year = 1970;
    while days >= 365 + i64::from(is_leap(year)) {
        days -= 365 + i64::from(is_leap(year));
        year += 1;
    }
    let lengths = [31, 28 + i64::from(is_leap(year)), 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    let mut month = 0;
    while days >= lengths[month] {
        days -= lengths[month];
        month += 1;
    }
    let zone = if utc_offset.is_some() { "" } else { " UTC" };
    format!(
        "{number:04} {year:04}-{:02}-{:02} {:02}.{:02}.{:02}{zone}",
        month + 1,
        days + 1,
        second / 3600,
        second / 60 % 60,
        second % 60
    )
}

/// Tidies up what an interrupted run left, before anything else happens in this title.
pub(crate) fn repair(files: &dyn Files, title: &Path) -> io::Result<()> {
    let history = title.join(FOLDER);
    let names = match files.list(&history) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(()),
        names => names?,
    };
    for name in names {
        if name.to_str().is_some_and(|name| name.starts_with(REMOVING)) {
            empty(files, &history.join(name))?;
        } else if is_temporary(&name) {
            files.remove(&history.join(name))?;
        }
    }
    for session in all(files, title)? {
        let folder = history.join(&session.name);
        let mut left = session.copies.len();
        for copy in &session.copies {
            // The run was stopped after the old state had got its second name and before the new one was in place. The
            // file still is that state, and a program that writes into it would change the "earlier" one as well.
            let is_the_file = |now: Stat| Ok::<_, io::Error>(now.is_same_file(&files.stat(&copy.at)?));
            if files.stat(&copy.of).is_ok_and(|now| is_the_file(now).unwrap_or(false)) {
                files.remove(&copy.at)?;
                left -= 1;
            }
        }
        remove_temporary(files, &folder)?;
        if left == 0 {
            remove(files, &history, &session.name)?;
        }
    }
    Ok(())
}

/// Copies that are not complete, with their marks.
fn remove_temporary(files: &dyn Files, folder: &Path) -> io::Result<()> {
    for name in files.list(folder)? {
        let path = folder.join(&name);
        match files.stat(&path)?.what {
            What::Folder => remove_temporary(files, &path)?,
            What::File if is_temporary(&name) => forget_copy(files, &path.with_extension(""))?,
            _ => {}
        }
    }
    Ok(())
}

/// Takes a session away. Its new name says that it is no longer whole, and that is on the disk before the first file
/// goes, so no half session can ever be taken for a good one.
pub(crate) fn remove(files: &dyn Files, history: &Path, name: &str) -> io::Result<()> {
    let leaving = history.join(format!("{REMOVING}{name}"));
    files.rename(&history.join(name), &leaving)?;
    files.sync_folder(history)?;
    empty(files, &leaving)
}

/// Removes our own files in a folder, and the folder when nothing else is in it. Whatever a user has put there stays,
/// under a name that is no session.
fn empty(files: &dyn Files, leaving: &Path) -> io::Result<()> {
    for place in PLACES.into_iter().chain([ORIGINAL]) {
        remove_tree(files, &leaving.join(place))?;
    }
    for name in files.list(leaving)? {
        let path = leaving.join(&name);
        // File managers leave hidden files of their own.
        if (name == NOTE || name.as_encoded_bytes().starts_with(b".")) && files.stat(&path)?.what == What::File {
            files.remove(&path)?;
        }
    }
    if files.list(leaving)?.is_empty() {
        return files.remove_folder(leaving);
    }
    let old = leaving.file_name().and_then(OsStr::to_str).unwrap_or_default().trim_start_matches(REMOVING);
    // When that name is taken, the folder keeps the one it has. Nothing of the user's is removed either way.
    _ = files.rename(leaving, &leaving.with_file_name(format!("own files of {old}")));
    Ok(())
}

fn remove_tree(files: &dyn Files, folder: &Path) -> io::Result<()> {
    let names = match files.list(folder) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(()),
        names => names?,
    };
    for name in names {
        let path = folder.join(name);
        match files.stat(&path)?.what {
            What::Folder => remove_tree(files, &path)?,
            _ => files.remove(&path)?,
        }
    }
    files.remove_folder(folder)
}

/// How much history a title may have.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Limits {
    /// Sessions.
    pub sessions: usize,
    /// Bytes in all of them together.
    pub bytes: u64,
}

impl Default for Limits {
    fn default() -> Self {
        Self { sessions: 5, bytes: 500_000_000 }
    }
}

/// Removes the oldest sessions until the rest is within the limits, and returns how many bytes they had. It goes
/// strictly from the oldest on, because an earlier state can lie in a later session. Two things always stay: the
/// newest session, and a copy that is the last one of a file that is gone.
pub(crate) fn clean(files: &dyn Files, title: &Path, limits: Limits) -> io::Result<u64> {
    let sessions = read(files, title)?;
    let size = |session: &Session| session.copies.iter().map(|copy| copy.size).sum::<u64>();
    let (mut count, mut bytes, mut freed) = (sessions.len(), sessions.iter().map(size).sum::<u64>(), 0);
    for (place, session) in sessions.iter().enumerate() {
        if count <= 1 || (count <= limits.sessions && bytes <= limits.bytes) {
            break;
        }
        let is_last = |copy: &Copy| {
            files.stat(&copy.of).is_err()
                && !sessions[place + 1..].iter().flat_map(|later| &later.copies).any(|later| later.of == copy.of)
        };
        if session.copies.iter().any(is_last) {
            break;
        }
        remove(files, &title.join(FOLDER), &session.name)?;
        count -= 1;
        bytes -= size(session);
        freed += size(session);
    }
    Ok(freed)
}
