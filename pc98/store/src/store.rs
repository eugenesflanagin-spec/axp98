// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The files of one title: reading them, replacing them, going back.

use std::{
    collections::{HashMap, HashSet},
    ffi::{OsStr, OsString},
    io,
    path::{Component, Path, PathBuf},
    sync::{Arc, Mutex, PoisonError},
    thread,
    time::Duration,
};

use pc98_contract::job::Saves;

use crate::{
    error::{Kind, Result, SaveError},
    files::{Files, Hold, Linux, Lock, Stat, What},
    history::{self, Limits, Session, Why},
};

/// Locked as long as a store works in this title. The launcher's own lock is the file `lock`.
const LOCK: &str = "writer.lock";
/// The lock of `pc98run`. It holds it while `pc98play` runs.
const LAUNCHER_LOCK: &str = "lock";

/// How a [`Store`] works.
#[derive(Debug, Clone, Copy)]
pub struct Options {
    /// From the job. With [`Saves::Copy`] the store writes only below `media` and `drive_c` of the title.
    pub saves: Saves,
    /// Seconds that local time is ahead of UTC, for the names of sessions. Without it they have UTC and say so.
    pub utc_offset: Option<i32>,
    /// How much history is kept.
    pub limits: Limits,
    /// This program is the one that `pc98run` has started and waits for. `pc98run` holds its lock then, and that is
    /// right. For every other program a lock that is held means that the title is running, perhaps with an engine that
    /// writes into the disks themselves, so [`Store::open`] refuses.
    pub is_player: bool,
}

impl Default for Options {
    fn default() -> Self {
        Self { saves: Saves::Copy, utc_offset: None, limits: Limits::default(), is_player: false }
    }
}

/// What a save did.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Saved {
    /// False when the file already had exactly this content.
    pub written: bool,
    /// The session that holds the former state, when this save put it there.
    pub kept: Option<String>,
    /// The file is saved, but its former state could not be kept, for this reason.
    pub not_kept: Option<SaveError>,
    /// Another program had changed the file since we read or wrote it. Its version is in the session `kept`.
    pub changed_outside: bool,
}

/// One file after going back.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Returned {
    /// The file.
    pub file: PathBuf,
    /// The state that it has now was written after the session began: the file was changed by another program in
    /// between, or did not exist yet, and its state from that day is not known.
    pub is_later: bool,
}

/// What going back did.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct WentBack {
    /// The files that have an earlier state now.
    pub files: Vec<Returned>,
    /// The session that holds the state from before. `None` when there was none to keep: nothing was different, or only
    /// files came back that were gone.
    pub before: Option<String>,
    /// False when nothing was different.
    pub is_changed: bool,
    /// The user's own files, which were left alone because this title now saves into private copies.
    pub left_alone: Vec<PathBuf>,
}

/// Why files are replaced.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Purpose {
    /// The machine wrote to a disk.
    Save,
    /// The user wants an earlier state back.
    GoBack,
}

/// Files that may share their blocks with a disk, see [`Store::discard`].
const TWIN: &str = ".axp98-twin-";

/// How often something is tried again when another program is quicker.
const TRIES: usize = 20;

/// The size of each file that was loaded or made, by the path that the caller knows. The writer needs it, and cannot
/// wait for the store.
pub(crate) type Sizes = Arc<Mutex<HashMap<PathBuf, usize>>>;

/// The session that is written now.
struct Current {
    name: String,
    folder: PathBuf,
}

/// The saves of one title. Only one store can be open for a title at any time, in all programs together.
///
/// Everything here waits for the disk. [`Writer`](crate::Writer) does it in a thread of its own.
pub struct Store {
    files: Box<dyn Files>,
    title: PathBuf,
    options: Options,
    /// `None` until there is something to keep.
    current: Option<Current>,
    /// Files whose state from before this session is safe, or that had none.
    settled: HashSet<PathBuf>,
    /// What we last read or wrote.
    known: HashMap<PathBuf, Stat>,
    /// Files whose last save ended with an error at the very end. Nobody knows what is on the disk. It can be the
    /// former file, so that one stays open, or FAT would give its blocks to others.
    doubtful: HashMap<PathBuf, Vec<Hold>>,
    /// New folders that may not be on the disk, after an error. They are made again, because the system tells such an
    /// error only once.
    unsure: HashSet<PathBuf>,
    originals: HashMap<PathBuf, Lock>,
    sizes: Sizes,
    launcher: Option<Lock>,
    _lock: Lock,
}

impl Store {
    /// Opens the folder of a title and tidies up after a run that was stopped.
    ///
    /// # Errors
    ///
    /// [`Kind::InUse`] when another program has this title open, or when `pc98run` runs it and did not start this
    /// program ([`Options::is_player`]). Otherwise when the folder cannot be written.
    pub fn open(title: &Path, options: Options) -> Result<Self> {
        Self::open_on(Box::new(Linux), title, options)
    }

    pub(crate) fn open_on(files: Box<dyn Files>, title: &Path, options: Options) -> Result<Self> {
        if !title.is_absolute() {
            return Err(SaveError::new(Kind::WrongPlace, "The folder of the title has no full path."));
        }
        // First that of the launcher. In the other order, a player that it has just started could find ours taken.
        let launcher = match options.is_player {
            true => None,
            false => Some(Self::lock_title(&*files, &title.join(LAUNCHER_LOCK))?),
        };
        let lock = Self::lock_title(&*files, &title.join(LOCK))?;
        let mut store = Self {
            files,
            title: title.to_owned(),
            options,
            current: None,
            settled: HashSet::new(),
            known: HashMap::new(),
            doubtful: HashMap::new(),
            unsure: HashSet::new(),
            originals: HashMap::new(),
            sizes: Sizes::default(),
            launcher,
            _lock: lock,
        };
        store.guard();
        // The launcher has made these folders and has not waited until they were on the disk.
        for folder in title.ancestors() {
            _ = store.files.sync_folder(folder);
        }
        // Something that cannot be tidied up now does no harm: unfinished files have names that nobody reads.
        _ = store.tidy();
        Ok(store)
    }

    /// A program that has just ended can hold its lock a moment longer: a process that it started has a copy of
    /// everything that was open until it becomes another program.
    fn lock_title(files: &dyn Files, path: &Path) -> Result<Lock> {
        for _ in 0..TRIES {
            match files.lock(path, true) {
                Ok((lock, _)) => return Ok(lock),
                Err(error) if error.kind() == io::ErrorKind::WouldBlock => thread::sleep(Duration::from_millis(10)),
                Err(error) => return Err(error.into()),
            }
        }
        Err(SaveError::new(Kind::InUse, "This title is already running."))
    }

    pub(crate) fn tidy(&self) -> io::Result<()> {
        for place in history::PLACES {
            self.remove_unfinished(&self.title.join(place))?;
        }
        history::repair(&*self.files, &self.title)
    }

    fn remove_unfinished(&self, folder: &Path) -> io::Result<()> {
        for name in history::names_in(&*self.files, folder)?.iter().filter(|name| is_unfinished(name)) {
            self.discard(&folder.join(name))?;
        }
        Ok(())
    }

    /// Removes a file that was not finished, if there is one.
    ///
    /// After a power failure on FAT it can have the same blocks as the file that it was to become. Removing it would
    /// destroy that one. So it gets another name there and is never touched again.
    fn discard(&self, temporary: &Path) -> io::Result<()> {
        let size = match self.files.stat(temporary) {
            Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(()),
            stat => stat?.size,
        };
        let folder = temporary.parent().unwrap_or(Path::new("/"));
        let is_twin = |name: &OsString| {
            let path = folder.join(name);
            !history::is_own_name(name)
                && self.files.stat(&path).is_ok_and(|stat| stat.what == What::File && stat.size == size)
                && self.files.read(temporary).is_ok_and(|bytes| self.files.holds(&path, &bytes).unwrap_or(false))
        };
        if size == 0 || !self.files.list(folder).unwrap_or_default().iter().any(is_twin) {
            return self.files.remove(temporary);
        }
        let free = (1u32..).map(|number| folder.join(format!("{TWIN}{number}.part")));
        for path in free.take(1000) {
            match self.files.link(temporary, &path) {
                // Where a file can have two names, it cannot share its blocks unknowingly.
                Ok(()) => {
                    self.files.remove(&path)?;
                    return self.files.remove(temporary);
                }
                Err(error) if error.kind() == io::ErrorKind::AlreadyExists => {}
                Err(_) if self.files.stat(&path).is_ok() => {}
                Err(_) => return self.files.rename(temporary, &path),
            }
        }
        Err(io::ErrorKind::AlreadyExists.into())
    }

    /// The launcher holds its lock while the player runs. If it was ended, its lock is free, and it would start the
    /// title a second time. So the player takes the lock as soon as it can get it. Other programs have it already.
    fn guard(&mut self) {
        if self.launcher.is_none() {
            self.launcher = self.files.lock(&self.title.join(LAUNCHER_LOCK), true).ok().map(|(lock, _)| lock);
        }
    }

    /// The folder of the title.
    pub fn title(&self) -> &Path {
        &self.title
    }

    pub(crate) fn sizes(&self) -> Sizes {
        self.sizes.clone()
    }

    fn note_size(&self, file: &Path, size: usize) {
        self.sizes.lock().unwrap_or_else(PoisonError::into_inner).insert(file.to_owned(), size);
    }

    /// The path of a file with all links in its folders followed. The file itself can be missing, and folders too.
    fn real_place(&self, file: &Path) -> io::Result<PathBuf> {
        for above in file.ancestors().skip(1) {
            match self.files.real_path(above) {
                Err(error) if error.kind() == io::ErrorKind::NotFound => {}
                real => return Ok(real?.join(file.strip_prefix(above).unwrap_or(file))),
            }
        }
        Err(io::ErrorKind::NotFound.into())
    }

    /// A path that begins in the folder of the title, when saves may go there.
    fn in_title(&self, inside: &Path) -> Result<PathBuf> {
        let mut parts = inside.components().map(Component::as_os_str);
        let is_good = parts.next().is_some_and(|place| history::PLACES.iter().any(|good| place == *good));
        if is_good && parts.next().is_some() {
            return Ok(self.title.join(inside));
        }
        Err(SaveError::new(Kind::WrongPlace, "Saves do not go to this place in the folder of the title."))
    }

    /// Where this file really lies, when saves may go there. What counts is the place to which the links in the path
    /// lead, not the path: a folder in the title can be a link to the originals of the user.
    fn target(&self, file: &Path) -> Result<PathBuf> {
        let wrong = |reason: &str| Err(SaveError::new(Kind::WrongPlace, reason));
        let is_plain = |part: Component| matches!(part, Component::Normal(_) | Component::RootDir);
        if !file.is_absolute() || !file.components().all(is_plain) || file.file_name().is_none() {
            return wrong("This is not the full path of a file.");
        }
        if file.file_name().is_some_and(history::is_own_name) {
            return wrong("Only files that are not finished have such a name, and they are removed at the next start.");
        }
        let title = self.files.real_path(&self.title)?;
        let place = self.real_place(file)?;
        if let Ok(inside) = place.strip_prefix(&title) {
            return self.in_title(inside);
        }
        if self.options.saves != Saves::Original {
            return wrong(if file.starts_with(&self.title) {
                "A folder of this title is a link to another place, and this title saves into private copies only."
            } else {
                "This title saves into private copies, and this file is not one."
            });
        }
        let real = match self.files.real_path(file) {
            Err(error) if error.kind() == io::ErrorKind::NotFound => place,
            real => real?,
        };
        // The user's file can be a link that leads back to us.
        match real.strip_prefix(&title) {
            Ok(inside) => self.in_title(inside),
            Err(_) => Ok(real),
        }
    }

    fn is_original(&self, target: &Path) -> bool {
        !target.starts_with(&self.title)
    }

    /// Two titles can use the same original, and each writes the whole file. So only one of them may have it.
    fn lock_original(&mut self, target: &Path) -> Result<()> {
        if !self.is_original(target) || self.originals.contains_key(target) {
            return Ok(());
        }
        for _ in 0..TRIES {
            match self.files.lock(target, false) {
                Ok((lock, locked)) => {
                    // The other title may have put a new file there in this moment.
                    if self.files.stat(target)?.is_same_file(&locked) {
                        self.originals.insert(target.to_owned(), lock);
                        return Ok(());
                    }
                }
                Err(error) if error.kind() == io::ErrorKind::WouldBlock => {
                    return Err(SaveError::new(Kind::InUse, "Another title has this disk in use."));
                }
                // There is no file yet, or this file system has no locks.
                Err(_) => return Ok(()),
            }
        }
        Err(SaveError::new(Kind::InUse, "Another title has this disk in use."))
    }

    /// Reads a file of the title. The store remembers in which state it was, so it notices later when another program
    /// has written to it.
    ///
    /// # Errors
    ///
    /// When the file cannot be read, may not be used, or another title has it.
    pub fn load(&mut self, file: &Path) -> Result<Vec<u8>> {
        let target = self.target(file)?;
        self.lock_original(&target)?;
        if self.is_original(&target) {
            // Ours, from a run that was stopped. The name depends on the title, so nobody else is writing it.
            _ = self.discard(&self.temporary(&target));
        }
        for _ in 0..TRIES {
            let before = self.files.stat(&target)?;
            let bytes = self.files.read(&target)?;
            if self.files.stat(&target)?.is_unchanged(&before) {
                self.known.insert(target, before);
                self.note_size(file, bytes.len());
                return Ok(bytes);
            }
        }
        Err(SaveError::new(Kind::ChangedOutside, "Another program is changing this disk right now."))
    }

    /// Can this file be saved? Asked at the start, so that a user does not learn it after an hour of playing. A full
    /// disk is not found by this.
    ///
    /// # Errors
    ///
    /// What a save would say.
    pub fn check(&mut self, file: &Path) -> Result<()> {
        let target = self.target(file)?;
        self.lock_original(&target)?;
        self.may_replace(&target)?;
        let temporary = self.temporary(&target);
        _ = self.discard(&temporary);
        drop(self.files.create(&temporary, None)?);
        Ok(self.files.remove(&temporary)?)
    }

    /// The state of the file, or `None` when there is none. A file that its owner has protected stays as it is,
    /// although only the rights of the folder count for replacing it.
    fn may_replace(&self, target: &Path) -> Result<Option<Stat>> {
        let stat = match self.files.stat(target) {
            Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(None),
            stat => stat?,
        };
        match stat.what {
            What::Folder | What::Other => {
                return Err(SaveError::new(
                    Kind::WrongPlace,
                    "Something that is not a file has the name of this file.",
                ));
            }
            // A link in a private folder is replaced by a real file, and what it leads to is only read.
            What::Link => return Ok(Some(stat)),
            What::File => {}
        }
        self.files.may_write(target).map_err(|error| match error.kind() {
            io::ErrorKind::PermissionDenied => SaveError::new(Kind::WriteProtected, "This file is write-protected."),
            _ => error.into(),
        })?;
        Ok(Some(stat))
    }

    /// The name under which a file is written until it is complete. `pc98run` takes nothing with this ending for a
    /// disk. The digits keep two titles apart that write originals in one folder.
    fn temporary(&self, target: &Path) -> PathBuf {
        let whose = [self.title.as_os_str().as_encoded_bytes(), target.as_os_str().as_encoded_bytes()].join(&0);
        target.with_file_name(history::own_name(&whose))
    }

    fn write_new(
        &self,
        path: &Path,
        bytes: &[u8],
        like: Option<&Stat>,
        lock: bool,
    ) -> io::Result<(Stat, Option<Lock>)> {
        let mut file = self.files.create(path, like)?;
        // In pieces, so that no single step is long.
        for piece in bytes.chunks(4 << 20) {
            file.write(piece)?;
        }
        file.finish(lock)
    }

    /// Makes a folder in the title, and those above it. Other places are left as they are.
    fn make_folders(&mut self, folder: &Path) -> io::Result<()> {
        let mut path = self.title.clone();
        for part in folder.strip_prefix(&self.title).unwrap_or(Path::new("")) {
            let above = path.clone();
            path.push(part);
            if self.unsure.contains(&path) {
                match self.files.remove_folder(&path) {
                    Err(error) if error.kind() == io::ErrorKind::NotFound => {}
                    // Someone uses it already, so it cannot be made again.
                    Err(error) if error.kind() == io::ErrorKind::DirectoryNotEmpty => self.files.sync_folder(&above)?,
                    done => done?,
                }
                self.unsure.remove(&path);
            }
            match self.files.make_folder(&path) {
                Ok(()) => {
                    self.unsure.insert(path.clone());
                    self.files.sync_folder(&above)?;
                    self.unsure.remove(&path);
                }
                Err(error) if error.kind() == io::ErrorKind::AlreadyExists => {}
                Err(error) => return Err(error),
            }
        }
        Ok(())
    }

    /// Replaces the content of a file. When this returns without an error, the new content is on the disk itself.
    /// Whatever happens before, the file has either its former content or the new one, whole.
    ///
    /// The first save of a file in a session keeps its former state in the history.
    ///
    /// # Errors
    ///
    /// The former content is still there (or, after an error in the last step, perhaps already the new one). The
    /// caller keeps the bytes and tries again.
    pub fn save(&mut self, file: &Path, bytes: &[u8]) -> Result<Saved> {
        self.guard();
        self.replace(file, bytes, Purpose::Save)
    }

    fn replace(&mut self, file: &Path, bytes: &[u8], purpose: Purpose) -> Result<Saved> {
        let target = self.target(file)?;
        if bytes.is_empty() {
            return Err(SaveError::new(Kind::EmptyImage, "The disk image has no content, so it was not saved."));
        }
        self.lock_original(&target)?;
        let folder = target.parent().unwrap_or(Path::new("/")).to_owned();
        // Someone may have removed media.
        self.make_folders(&folder)?;
        let before = self.may_replace(&target)?;
        let is_known = |now: &Stat| self.known.get(&target).is_none_or(|known| now.is_unchanged(known));
        let changed_outside = before.as_ref().is_some_and(|now| !is_known(now));

        if let Some(now) = before.filter(|now| now.what == What::File && now.size == bytes.len() as u64)
            && !self.doubtful.contains_key(&target)
            && self.files.holds(&target, bytes).unwrap_or(false)
        {
            self.files.sync_file(&target)?;
            self.files.sync_folder(&folder)?;
            self.known.insert(target, now);
            return Ok(Saved::default());
        }

        let temporary = self.temporary(&target);
        _ = self.discard(&temporary);
        let original = self.is_original(&target);
        let result = self
            .write_new(&temporary, bytes, before.as_ref().filter(|now| now.what == What::File), original)
            .map_err(SaveError::from)
            .and_then(|written| {
                let is_file = before.is_some_and(|before| before.what == What::File);
                let former = if is_file { Some(self.files.hold(&target)?) } else { None };
                let saved = self.keep_former(&target, before, changed_outside, purpose)?;
                // Nothing may come in between: `keep_former` has just looked whether the file is still the same.
                self.files.rename(&temporary, &target)?;
                Ok((written, saved, former))
            });
        let ((stat, lock), mut saved, former) = match result {
            Ok(done) => done,
            Err(error) => {
                _ = self.files.remove(&temporary);
                return Err(error);
            }
        };
        saved.written = true;
        self.known.insert(target.clone(), stat);
        // What is there now is from this session, so there is nothing more to keep.
        self.settled.insert(target.clone());
        if original {
            match lock {
                Some(lock) => self.originals.insert(target.clone(), lock),
                None => self.originals.remove(&target),
            };
        }
        self.doubtful.entry(target.clone()).or_default().extend(former);
        self.files.sync_folder(&folder)?;
        self.files.sync_file(&target)?;
        self.doubtful.remove(&target);
        if saved.kept.is_some() {
            // Too much history is no reason to call a good save a bad one.
            _ = history::clean(&*self.files, &self.title, self.options.limits);
        }
        Ok(saved)
    }

    /// Before a file is replaced: puts its state into the history if this session has not done so yet, or if someone
    /// else has changed it.
    fn keep_former(
        &mut self,
        target: &Path,
        before: Option<Stat>,
        changed_outside: bool,
        purpose: Purpose,
    ) -> Result<Saved> {
        let mut saved = Saved { changed_outside, ..Saved::default() };
        let Some(before) = before else { return Ok(saved) };
        let is_settled = self.settled.contains(target);
        if !is_settled || changed_outside {
            let why = match purpose {
                Purpose::GoBack => Why::GoingBack,
                Purpose::Save if is_settled => Why::Outside,
                Purpose::Save => Why::Start,
            };
            if is_settled {
                self.end_session();
            }
            match self.keep(target, &before, why) {
                Ok(name) => saved.kept = Some(name),
                Err(error) if changed_outside => {
                    let reason = format!(
                        "Another program has changed this disk, and its version could not be kept. {}",
                        error.reason
                    );
                    return Err(SaveError::new(Kind::ChangedOutside, reason));
                }
                // The present state would be lost without a word.
                Err(error) if purpose == Purpose::GoBack => return Err(error),
                // The user played on from that state, and the new one is worth more. The caller is told.
                Err(error) => saved.not_kept = Some(error),
            }
        }
        // The last look before the file is replaced. A program that comes now, in the time of one system call, would
        // still be overlooked; two programs that know of each other use the lock.
        if self.files.stat(target).is_ok_and(|now| !now.is_unchanged(&before)) {
            return Err(SaveError::new(Kind::ChangedOutside, "Another program is changing this disk right now."));
        }
        Ok(saved)
    }

    fn keep(&mut self, target: &Path, before: &Stat, why: Why) -> Result<String> {
        let place = history::place(&self.title, target);
        let session = self.session(why)?;
        let (name, folder) = (session.name.clone(), session.folder.clone());
        let copy = folder.join(&place);
        let above = copy.parent().unwrap_or(&folder).to_owned();
        self.make_folders(&above)?;
        if before.what == What::File {
            // Another program may have written it a moment ago without waiting for the disk.
            self.files.sync_file(target)?;
        }
        // From an earlier try that failed.
        history::forget_copy(&*self.files, &copy)?;
        // The file gets a second name, so its state costs neither time nor room. Its first name goes to the new file
        // afterwards. When it has more names already, someone may write to it under one of them.
        if before.what != What::File || before.names != 1 || self.files.link(target, &copy).is_err() {
            history::copy(&*self.files, target, &copy)?;
        }
        self.files.sync_folder(&above)?;
        self.settled.insert(target.to_owned());
        Ok(name)
    }

    /// The folder of the history. When it is a link, it is not used at all, because nobody knows whose files are there.
    fn history(&self) -> Result<PathBuf> {
        let history = self.title.join(history::FOLDER);
        if self.files.stat(&history).is_ok_and(|stat| stat.what == What::Link) {
            return Err(SaveError::new(
                Kind::WrongPlace,
                "The folder \"history\" is a link, and earlier states are only kept in a real folder.",
            ));
        }
        Ok(history)
    }

    fn end_session(&mut self) -> Option<Current> {
        self.settled.clear();
        self.current.take()
    }

    fn session(&mut self, why: Why) -> Result<&Current> {
        if self.current.is_none() {
            let history = self.history()?;
            self.make_folders(&history)?;
            let last = history::all(&*self.files, &self.title)?.last().map_or(0, |session| session.number);
            let now = self.files.now();
            let name = history::name(last.saturating_add(1), now, self.options.utc_offset);
            let folder = history.join(&name);
            let note = folder.join(history::NOTE);
            self.files.make_folder(&folder)?;
            let done = self
                .write_new(&note, history::note_text(now, why).as_bytes(), None, false)
                .and_then(|_| self.files.sync_folder(&folder))
                .and_then(|()| self.files.sync_folder(&history));
            if let Err(error) = done {
                _ = self.files.remove(&note);
                _ = self.files.remove_folder(&folder);
                return Err(error.into());
            }
            self.current = Some(Current { name, folder });
        }
        self.current.as_ref().ok_or_else(|| SaveError::new(Kind::Other, "There is no session."))
    }

    /// Makes a new file in `media`, for a new save disk or a disk that the user adds. If the name is taken, the file
    /// gets a number: `User disk (2).hdm`. Nothing is ever replaced.
    ///
    /// # Errors
    ///
    /// When it cannot be written. Then there is no new file.
    pub fn add(&mut self, name: &OsStr, bytes: &[u8]) -> Result<PathBuf> {
        check_name(name)?;
        let target = self.target(&self.title.join(history::PLACES[0]).join(name))?;
        let media = target.parent().unwrap_or(Path::new("/"));
        self.make_folders(media)?;
        let (path, stat) = self.add_in(media, name, bytes)?;
        self.known.insert(path.clone(), stat);
        self.note_size(&path, bytes.len());
        Ok(path)
    }

    /// Writes an image that could not be saved to a place that the user names, for example on another disk. Nothing is
    /// replaced there either. Returns the path of the new file.
    ///
    /// # Errors
    ///
    /// When it cannot be written there.
    pub fn save_elsewhere(&self, folder: &Path, name: &OsStr, bytes: &[u8]) -> Result<PathBuf> {
        Ok(self.add_in(folder, name, bytes)?.0)
    }

    fn add_in(&self, folder: &Path, name: &OsStr, bytes: &[u8]) -> Result<(PathBuf, Stat)> {
        check_name(name)?;
        let temporary = self.temporary(&folder.join(name));
        _ = self.discard(&temporary);
        let result = self.write_new(&temporary, bytes, None, false).and_then(|(stat, _)| {
            let path = self.take_free_name(&temporary, folder, name)?;
            Ok((path, stat))
        });
        if result.is_err() {
            _ = self.files.remove(&temporary);
        }
        let (path, stat) = result?;
        if let Err(error) = self.files.sync_folder(folder).and_then(|()| self.files.sync_file(&path)) {
            _ = self.files.remove(&path);
            return Err(error.into());
        }
        Ok((path, stat))
    }

    fn take_free_name(&self, temporary: &Path, folder: &Path, name: &OsStr) -> io::Result<PathBuf> {
        for number in 1.. {
            let path = folder.join(numbered(name, number));
            match self.files.link(temporary, &path) {
                Ok(()) => {
                    _ = self.files.remove(temporary);
                    return Ok(path);
                }
                // The name is taken, or there are no second names here, for example on FAT.
                Err(_) => match self.files.stat(&path) {
                    Ok(_) => {}
                    Err(error) if error.kind() == io::ErrorKind::NotFound => {
                        self.files.rename(temporary, &path)?;
                        return Ok(path);
                    }
                    Err(error) => return Err(error),
                },
            }
        }
        Err(io::ErrorKind::AlreadyExists.into())
    }

    /// The earlier sessions, the oldest first.
    ///
    /// # Errors
    ///
    /// When the folder cannot be read.
    pub fn sessions(&self) -> Result<Vec<Session>> {
        self.history()?;
        Ok(history::read(&*self.files, &self.title)?)
    }

    /// Gives the files the state that they had when a session began. The present state is kept first, in a session of
    /// its own, so this can be taken back by going back to that one.
    ///
    /// Files that were not changed since then stay as they are. The caller loads all files again afterwards.
    ///
    /// # Errors
    ///
    /// When one file cannot be written, the files that were already done get their present state again, and all is as
    /// it was. If not even that works, [`unfinished`](Self::unfinished) tells so from then on.
    pub fn go_back(&mut self, session: &str) -> Result<WentBack> {
        self.guard();
        let sessions = self.sessions()?;
        let Some(state) = history::state_at(&sessions, session) else {
            return Err(SaveError::new(Kind::NoSuchSession, "This earlier session is no longer there."));
        };
        let began = sessions.iter().find(|one| one.name == session).and_then(|one| one.began);
        let mut result = WentBack::default();
        let mut wanted = Vec::new();
        for copy in state.into_values() {
            if self.options.saves != Saves::Original && self.is_original(&copy.of) {
                result.left_alone.push(copy.of);
                continue;
            }
            // Its folder can be a link by now, so the place can be another one.
            wanted.push(history::Copy { of: self.check_place(&copy.of)?, ..copy });
        }

        self.end_session();
        // Nothing may be tidied away now: the oldest session can be the one that is wanted.
        let limits = std::mem::replace(&mut self.options.limits, Limits { sessions: usize::MAX, bytes: u64::MAX });
        let done = self.go_back_to(session, &wanted);
        self.options.limits = limits;
        // The next save begins a new session, which keeps the state that was just brought back.
        result.before = self.end_session().map(|current| current.name);
        result.is_changed = done?;
        result.files = wanted
            .into_iter()
            .map(|copy| Returned { is_later: began.is_some_and(|began| copy.written > began), file: copy.of })
            .collect();
        Ok(result)
    }

    /// Like [`check`](Self::check), but the folder of a private file may be missing. Returns where the file really lies.
    fn check_place(&mut self, file: &Path) -> Result<PathBuf> {
        let target = self.target(file)?;
        self.make_folders(target.parent().unwrap_or(Path::new("/")))?;
        self.check(&target)?;
        Ok(target)
    }

    /// Tells whether anything was different.
    fn go_back_to(&mut self, session: &str, wanted: &[history::Copy]) -> Result<bool> {
        let sign = self.title.join(history::FOLDER).join(history::GOING_BACK);
        _ = self.files.remove(&sign);
        let begun = self
            .write_new(&sign, session.as_bytes(), None, false)
            .and_then(|_| self.files.sync_folder(&self.title.join(history::FOLDER)));
        if let Err(error) = begun {
            self.end_sign(&sign);
            return Err(error.into());
        }
        let (mut touched, mut is_changed) = (Vec::new(), false);
        for copy in wanted {
            touched.push(&copy.of);
            let bytes = self.files.read(&copy.at).map_err(SaveError::from);
            match bytes.and_then(|bytes| self.replace(&copy.of, &bytes, Purpose::GoBack)) {
                Ok(done) => is_changed |= done.written,
                Err(error) => {
                    self.undo(&touched)?;
                    self.end_sign(&sign);
                    return Err(error);
                }
            }
        }
        self.end_sign(&sign);
        Ok(is_changed)
    }

    /// Gives files the state that this session has kept.
    fn undo(&mut self, files: &[&PathBuf]) -> Result<()> {
        let Some(current) = &self.current else { return Ok(()) };
        let folder = current.folder.clone();
        // The others were not changed yet, and what lies in the history for them may be half a copy.
        let kept: Vec<_> = files.iter().filter(|file| self.settled.contains(**file)).collect();
        for file in kept {
            match self.files.read(&folder.join(history::place(&self.title, file))) {
                Ok(bytes) => _ = self.replace(file, &bytes, Purpose::GoBack)?,
                // There was no such file.
                Err(error) if error.kind() == io::ErrorKind::NotFound => {}
                Err(error) => return Err(error.into()),
            }
        }
        Ok(())
    }

    /// When the sign cannot be removed, the user is asked once more about something that is done. That does no harm.
    fn end_sign(&self, sign: &Path) {
        _ = self.files.remove(sign);
        _ = self.files.sync_folder(&self.title.join(history::FOLDER));
    }

    /// The session to which someone went back when the program was stopped in the middle. Each disk is whole, but some
    /// may have the earlier state and some the later one. Nothing is done about it without the user, who may have
    /// played on with another program: [`go_back`](Self::go_back) does it again, and
    /// [`forget_unfinished`](Self::forget_unfinished) leaves the disks as they are.
    pub fn unfinished(&self) -> Option<Session> {
        let name = self.files.read(&self.title.join(history::FOLDER).join(history::GOING_BACK)).ok()?;
        self.sessions().ok()?.into_iter().find(|session| session.name.as_bytes() == name)
    }

    /// The disks stay as they are.
    ///
    /// # Errors
    ///
    /// When the folder cannot be written.
    pub fn forget_unfinished(&mut self) -> Result<()> {
        let history = self.title.join(history::FOLDER);
        match self.files.remove(&history.join(history::GOING_BACK)) {
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
            done => Ok(done.and_then(|()| self.files.sync_folder(&history))?),
        }
    }

    /// Removes all earlier sessions but the newest, for a disk that is full. Returns how many bytes they had. It is
    /// never done without the user.
    ///
    /// # Errors
    ///
    /// When the folder cannot be written.
    pub fn make_room(&mut self) -> Result<u64> {
        Ok(history::clean(&*self.files, &self.title, Limits { sessions: 1, bytes: 0 })?)
    }
}

/// A file of ours that can go, unlike a twin.
fn is_unfinished(name: &OsStr) -> bool {
    history::is_own_name(name) && !name.as_encoded_bytes().starts_with(TWIN.as_bytes())
}

fn check_name(name: &OsStr) -> Result<()> {
    if Path::new(name).file_name() != Some(name) || history::is_own_name(name) {
        return Err(SaveError::new(Kind::WrongPlace, "This cannot be the name of a file."));
    }
    Ok(())
}

/// `Disk.hdm`, `Disk (2).hdm`, `Disk (3).hdm`.
fn numbered(name: &OsStr, number: u32) -> OsString {
    if number < 2 {
        return name.to_owned();
    }
    let name = Path::new(name);
    let mut out = name.file_stem().unwrap_or_default().to_owned();
    out.push(format!(" ({number})"));
    if let Some(ending) = name.extension() {
        out.push(".");
        out.push(ending);
    }
    out
}
