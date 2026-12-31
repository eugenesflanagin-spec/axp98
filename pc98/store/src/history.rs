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
//! A session with ` last copies` at the end of its name is the rest of one that was tidied away. It has only the last
//! copies of files that are gone, and says nothing about any other file.
//!
//! **No link is followed in here.** A link can lead to the disks themselves, and whoever tidies up behind it removes
//! them.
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
    sha256,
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
/// A session with this at the end of its name has only the last copies of files that are gone.
const REST: &str = " last copies";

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
    /// The session itself was tidied away. Only the last copies of files that are gone are left of it. Going back to
    /// it brings back these files and changes no other.
    pub is_rest: bool,
}

/// All sessions of a title, the oldest first. Those without any copy are left out.
pub(crate) fn read(files: &dyn Files, title: &Path) -> io::Result<Vec<Session>> {
    let mut sessions = all(files, title)?;
    for session in sessions.iter_mut().filter(|session| session.is_rest) {
        // The others were to be removed, and after a power failure nobody knows what is in them.
        session.copies.retain(|copy| is_gone(files, copy));
    }
    sessions.retain(|session| !session.copies.is_empty());
    Ok(sessions)
}

fn is_gone(files: &dyn Files, copy: &Copy) -> bool {
    files.stat(&copy.of).is_err()
}

/// What has this name, without following a link. `None` when nothing has it.
fn what(files: &dyn Files, path: &Path) -> io::Result<Option<What>> {
    match files.stat(path) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(None),
        stat => Ok(Some(stat?.what)),
    }
}

/// The names in a folder, or none when there is no folder with this name. A link to a folder is not one.
pub(crate) fn names_in(files: &dyn Files, folder: &Path) -> io::Result<Vec<OsString>> {
    if what(files, folder)? == Some(What::Folder) { files.list(folder) } else { Ok(Vec::new()) }
}

/// Every session as it is on the disk, with empty ones and with everything that is in a rest.
pub(crate) fn all(files: &dyn Files, title: &Path) -> io::Result<Vec<Session>> {
    let history = title.join(FOLDER);
    let names = match what(files, &history)? {
        None => return Ok(Vec::new()),
        Some(What::Folder) => files.list(&history)?,
        Some(_) => return Err(io::ErrorKind::NotADirectory.into()),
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
        sessions.push(Session { name: name.to_owned(), number, began, why, copies, is_rest: name.ends_with(REST) });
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

/// Is this file in the history not a copy at all, but the disk, which has only this one name? Then the path leads out of
/// the history without a link that could be seen, for example because a folder is mounted here. Whoever removes such a
/// "copy" removes the disk.
fn is_the_disk(files: &dyn Files, at: &Stat, of: &Path) -> bool {
    at.names < 2 && files.stat(of).is_ok_and(|disk| disk.is_same_file(at))
}

fn collect(files: &dyn Files, folder: &Path, of: &Path, out: &mut Vec<Copy>) -> io::Result<()> {
    let names = names_in(files, folder)?;
    for name in &names {
        if is_own_name(name) || names.contains(&mark(name)) {
            continue;
        }
        let (at, of) = (folder.join(name), of.join(name));
        let stat = files.stat(&at)?;
        match stat.what {
            What::File if is_the_disk(files, &stat, &of) => {}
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
    // After a rest, sessions are missing. So nobody knows the state of any other file in those days.
    let end = if sessions[first].is_rest { first + 1 } else { sessions.len() };
    let mut state = BTreeMap::new();
    for copy in sessions[first..end].iter().flat_map(|session| &session.copies) {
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

/// A name that only our own files have, those that are not finished. The ending alone says nothing: a program in
/// `drive_c` can have a file `data.part`.
pub(crate) fn is_own_name(name: &OsStr) -> bool {
    let name = name.as_encoded_bytes();
    name.starts_with(b".axp98-") && name.ends_with(b".part")
}

/// The name of a file of ours that belongs to something with the name `whose`.
pub(crate) fn own_name(whose: &[u8]) -> OsString {
    format!(".axp98-{}.part", &sha256::hex(whose)[..16]).into()
}

/// As long as a file with this name lies beside a copy, the copy is not complete.
///
/// A copy is not renamed when it is complete, as the disks are. After a power failure on FAT, both names could lead to
/// the same blocks, and removing one file would destroy the other. This mark is empty, so it has no blocks.
pub(crate) fn mark(name: &OsStr) -> OsString {
    own_name(name.as_encoded_bytes())
}

/// Copies the state of a file into the history. The copy is complete and its content is on the disk itself, but its
/// name only after the next `sync_folder`.
pub(crate) fn copy(files: &dyn Files, from: &Path, to: &Path) -> io::Result<()> {
    let (folder, mark) = beside(to);
    let done = files.create(&mark, None).and_then(|file| file.finish(false)).and_then(|_| {
        files.sync_folder(folder)?;
        files.copy(from, to)?;
        files.remove(&mark)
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
    remove_if_there(files, copy)?;
    // The mark goes last, so the copy is never without it.
    files.sync_folder(folder)?;
    remove_if_there(files, &mark)?;
    files.sync_folder(folder)
}

fn remove_if_there(files: &dyn Files, path: &Path) -> io::Result<()> {
    match files.remove(path) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
        done => done,
    }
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
    if what(files, &history)? != Some(What::Folder) {
        return Ok(());
    }
    for name in files.list(&history)? {
        let path = history.join(&name);
        if name.to_str().is_some_and(|name| name.starts_with(REMOVING)) && files.stat(&path)?.what == What::Folder {
            empty(files, &path)?;
        }
    }
    let sessions = all(files, title)?;
    for (place, session) in sessions.iter().enumerate() {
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
        remove_incomplete(files, &history.join(&session.name))?;
        if left == 0 {
            remove(files, &history, &session.name)?;
        } else if session.is_rest {
            retire(files, &history, &sessions, place)?;
        }
    }
    Ok(())
}

/// Copies that are not complete, with their marks.
fn remove_incomplete(files: &dyn Files, folder: &Path) -> io::Result<()> {
    let names = names_in(files, folder)?;
    let mut marks = Vec::new();
    for name in &names {
        let path = folder.join(name);
        match files.stat(&path)?.what {
            What::Folder => remove_incomplete(files, &path)?,
            What::File if is_own_name(name) => marks.push(path),
            What::File if names.contains(&mark(name)) => forget_copy(files, &path)?,
            _ => {}
        }
    }
    // Those that are left have no copy.
    marks.iter().try_for_each(|mark| remove_if_there(files, mark))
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
    let title = leaving.parent().and_then(Path::parent).unwrap_or(Path::new("/"));
    for place in PLACES {
        remove_tree(files, &leaving.join(place), &title.join(place))?;
    }
    remove_tree(files, &leaving.join(ORIGINAL), Path::new("/"))?;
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

/// Removes the copies of the files in the folder `of`. Links stay, because they are not ours. Then their folder stays
/// too.
fn remove_tree(files: &dyn Files, folder: &Path, of: &Path) -> io::Result<()> {
    if what(files, folder)? != Some(What::Folder) {
        return Ok(());
    }
    for name in files.list(folder)? {
        let (path, of) = (folder.join(&name), of.join(&name));
        let stat = files.stat(&path)?;
        match stat.what {
            What::Folder => remove_tree(files, &path, &of)?,
            What::File if !is_the_disk(files, &stat, &of) => files.remove(&path)?,
            _ => {}
        }
    }
    match files.remove_folder(folder) {
        Err(error) if error.kind() == io::ErrorKind::DirectoryNotEmpty => Ok(()),
        done => done,
    }
}

/// How much history a title may have. What is left of older sessions, because it is the last copy of a file that is
/// gone, comes on top of it.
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

/// Removes the oldest sessions until the others are within the limits, and returns how many bytes they had. It goes
/// strictly from the oldest on, because an earlier state can lie in a later session. Two things always stay: the
/// newest session, and a copy that is the last one of a file that is gone.
pub(crate) fn clean(files: &dyn Files, title: &Path, limits: Limits) -> io::Result<u64> {
    let mut sessions = all(files, title)?;
    sessions.retain(|session| !session.copies.is_empty());
    let size = |session: &Session| session.copies.iter().map(|copy| copy.size).sum::<u64>();
    let whole: Vec<_> = sessions.iter().filter(|session| !session.is_rest).collect();
    let (mut count, mut bytes, mut freed) = (whole.len(), whole.into_iter().map(size).sum::<u64>(), 0);
    for (place, session) in sessions.iter().enumerate() {
        if !session.is_rest {
            if count <= 1 || (count <= limits.sessions && bytes <= limits.bytes) {
                break;
            }
            count -= 1;
            bytes -= size(session);
        }
        freed += retire(files, &title.join(FOLDER), &sessions, place)?;
    }
    Ok(freed)
}

/// Takes a session away, but for the last copies of files that are gone. Returns how many bytes that gave back.
fn retire(files: &dyn Files, history: &Path, sessions: &[Session], place: usize) -> io::Result<u64> {
    let session = &sessions[place];
    let is_last = |copy: &&Copy| {
        is_gone(files, copy)
            && !sessions[place + 1..].iter().flat_map(|later| &later.copies).any(|later| later.of == copy.of)
    };
    let (last, others): (Vec<_>, Vec<_>) = session.copies.iter().partition(is_last);
    if last.is_empty() {
        remove(files, history, &session.name)?;
    } else {
        let old = history.join(&session.name);
        let mut rest = old.clone();
        if !session.is_rest {
            // From now on, nobody takes it for a whole session.
            rest = history.join(format!("{}{REST}", session.name));
            files.rename(&old, &rest)?;
            files.sync_folder(history)?;
        }
        for copy in &others {
            // If the power fails now, some can come back. The next start removes them again.
            remove_if_there(files, &rest.join(copy.at.strip_prefix(&old).unwrap_or(&copy.at)))?;
        }
    }
    Ok(others.iter().map(|copy| copy.size).sum())
}
