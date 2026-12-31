// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The disks of the title: which one is in which drive, what is not saved yet, and the thread that saves.

use std::{
    borrow::Cow,
    path::{Path, PathBuf},
    sync::{
        Arc, Mutex, PoisonError,
        mpsc::{self, Receiver, Sender},
    },
    thread::JoinHandle,
};

use pc98_contract::{
    engine::{Disk, Drive, Engine, ErrorKind, ImageKind},
    form::Word,
    job::{Job, Saves},
};

use crate::{
    media::Image,
    panel::{DiskFact, Inside, Trouble},
    store::{Options, SaveError, Saved, Store},
    system,
};

/// So long after the last write a disk is saved, in seconds of the machine.
const QUIET: f64 = 1.0;
/// A program that writes without a pause is saved so long after its first write.
const LONGEST: f64 = 10.0;
/// So long after a failure it is tried again by itself.
const AGAIN: f64 = 10.0;
/// Reading a larger image back takes so long that the sound would stop. It is saved only when the title pauses anyway.
const LARGE: usize = 64 << 20;

/// A disk that can be put into a drive.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Entry {
    /// Its number in the title, if it has one.
    pub number: Option<u32>,
    /// Its name for people.
    pub label: String,
    /// The image.
    pub file: PathBuf,
    /// Write-protected.
    pub protect: bool,
}

impl Entry {
    /// How messages call it.
    pub fn name(&self) -> String {
        match self.number {
            Some(number) if self.label.is_empty() => format!("Disk {number}"),
            Some(number) => format!("Disk {number} ({})", self.label),
            None => self.label.clone(),
        }
    }
}

/// A disk whose content is newer than its file.
#[derive(Debug, Clone, Copy, PartialEq)]
struct Unsaved {
    first: f64,
    last: f64,
}

/// An image on its way to the file.
struct Work {
    drive: Drive,
    entry: Entry,
    image: Vec<u8>,
}

/// How a save ended.
pub struct Wrote {
    /// The drive that the disk was in.
    pub drive: Drive,
    /// The disk.
    pub entry: Entry,
    /// What else happened to the file, or why it is not saved.
    pub result: Result<Saved, SaveError>,
}

impl Wrote {
    /// The same as a message.
    pub fn trouble(&self) -> Option<Trouble> {
        let error = self.result.as_ref().err()?;
        Some(Trouble::new("save-failed").with("disk", self.entry.name()).because(&*error.reason))
    }

    /// The disk is saved, but there is something that the user should know.
    pub fn notes(&self) -> Vec<String> {
        let Ok(saved) = &self.result else { return Vec::new() };
        let disk = self.entry.name();
        let changed = saved
            .changed_outside
            .then(|| format!("Another program had changed {disk}. Its version is kept with the earlier saves."));
        let not_kept = saved
            .not_kept
            .as_ref()
            .map(|error| format!("{disk} is saved, but its earlier state could not be kept. {}", error.reason));
        changed.into_iter().chain(not_kept).collect()
    }
}

/// The floppies, hard disks and CD of a running title.
pub struct Disks {
    store: Arc<Mutex<Store>>,
    work: Option<Sender<Work>>,
    results: Receiver<Wrote>,
    writer: Option<JoinHandle<()>>,
    /// Saves that are not finished.
    pending: usize,
    /// All floppies of the title.
    pub list: Vec<Entry>,
    inside: [Option<Entry>; 4],
    /// Form and size of the images in the drives.
    forms: [Option<(ImageKind, usize)>; 4],
    unsaved: [Option<Unsaved>; 4],
    in_work: [bool; 4],
    /// The CD: its file and its name.
    pub cd: Option<(PathBuf, String)>,
    /// Files that the user has added, and the private copy that was made of each.
    copies: Vec<(PathBuf, Entry)>,
    saves: Saves,
}

/// Everything that is in the drives at one moment.
#[derive(Debug, Clone)]
pub struct Contents {
    inside: [Option<Entry>; 4],
    /// Form and size of the images in the drives.
    forms: [Option<(ImageKind, usize)>; 4],
    cd: Option<(PathBuf, String)>,
}

/// Two disks of a job must not be one file: each drive would save its own state over that of the other. Only when both
/// are write-protected, nothing can happen.
pub fn one_file_each(job: &Job) -> Result<(), String> {
    let floppies =
        job.floppies.iter().enumerate().map(|(at, disk)| (format!("floppies[{at}]"), &disk.file, disk.protect));
    let hard_disks =
        job.hard_disks.iter().enumerate().map(|(at, disk)| (format!("hard_disks[{at}]"), &disk.file, false));
    let mut known: Vec<(String, PathBuf, bool)> = Vec::new();
    for (disk, file, protect) in floppies.chain(hard_disks) {
        // A file that is not there is told later, in words for the user.
        let Ok(file) = file.canonicalize() else { continue };
        let is_same = |(_, other, both): &&(String, PathBuf, bool)| *other == file && !(protect && *both);
        if let Some((other, ..)) = known.iter().find(is_same) {
            return Err(format!("{disk}.file: is the same file as {other}.file"));
        }
        known.push((disk, file, protect));
    }
    Ok(())
}

/// The kind of a problem that came from a file and not from the engine.
pub fn file_trouble(name: &str, error: impl std::fmt::Display) -> Trouble {
    Trouble::new("file").because(format!("{name}: {}", system::words(error)))
}

/// Makes the name of a file from the name of a disk.
fn file_name(label: &str, ending: &str) -> String {
    let mut name: String =
        label.chars().map(|letter| if letter == '/' || letter.is_control() { '-' } else { letter }).collect();
    while name.len() > 100 {
        name.pop();
    }
    format!("{}.{ending}", name.trim_start_matches('.'))
}

/// Reads all disks of a file for a drive. True: what the engine gives back later may take the place of the whole file.
/// That is not so when the image had to be converted, or when there is more in the file than this one disk.
fn read_file(drive: Drive, entry: &Entry) -> Result<(Vec<Disk>, bool), Trouble> {
    let trouble = |reason: String| Trouble::new("bad-image").because(format!("{}: {reason}", entry.name()));
    let of_file = |error: String| file_trouble(&entry.name(), error);
    let image = Image::open(&entry.file).map_err(|error| of_file(error.to_string()))?;
    let size = std::fs::metadata(&entry.file).map_err(|error| of_file(error.to_string()))?.len();
    let mut same = false;
    let mut disks = Vec::new();
    for number in 0..image.disks().max(1) {
        let (kind, bytes) = image.for_engine(number).map_err(|error| trouble(error.to_string()))?;
        if kind.is_hard_disk() == drive.is_floppy() {
            return Err(trouble("this kind of image does not fit into the drive".into()));
        }
        same = matches!(bytes, Cow::Borrowed(bytes) if bytes.len() as u64 == size);
        disks.push(Disk { drive, image: bytes.into_owned(), kind, protect: entry.protect });
    }
    Ok((disks, same))
}

/// Reads an image for a drive.
pub fn read(drive: Drive, entry: &Entry) -> Result<Disk, Trouble> {
    let (mut disks, same) = read_file(drive, entry)?;
    if !same && !entry.protect {
        // To save the disk would destroy the rest of the file, or give it another form than its name says.
        return Err(Trouble::new("private-copy-only").because(entry.name()));
    }
    Ok(disks.swap_remove(0))
}

/// The disks that are in the drives at the start, read by as many helpers as there are processors.
pub fn read_all(entries: &[(Drive, Entry)]) -> Result<Vec<Disk>, Trouble> {
    let at_once = std::thread::available_parallelism().map_or(1, usize::from);
    let mut disks = Vec::new();
    for part in entries.chunks(at_once) {
        let part: Vec<_> = std::thread::scope(|scope| {
            let helpers: Vec<_> = part.iter().map(|(drive, entry)| scope.spawn(|| read(*drive, entry))).collect();
            helpers.into_iter().map(|helper| helper.join().expect("a helper does not panic")).collect()
        });
        for disk in part {
            disks.push(disk?);
        }
    }
    Ok(disks)
}

impl Disks {
    /// Takes the disks of the job. Nothing is read yet.
    pub fn new(job: &Job) -> Result<Self, SaveError> {
        let utc_offset = system::seconds_ahead_of_utc(std::time::SystemTime::now());
        let options = Options { saves: job.saves, utc_offset, ..Options::default() };
        let store = Arc::new(Mutex::new(Store::open(&job.title_folder, options)?));
        let (work, orders) = mpsc::channel::<Work>();
        let (answers, results) = mpsc::channel();
        let for_writer = store.clone();
        let writer = std::thread::Builder::new().name("saves".into()).spawn(move || {
            for Work { drive, entry, image } in orders {
                let mut store = for_writer.lock().unwrap_or_else(PoisonError::into_inner);
                let result = store.save(&entry.file, &image);
                drop(store);
                if answers.send(Wrote { drive, entry, result }).is_err() {
                    break;
                }
            }
        })?;
        let entry = |number, label: &str, file: &Path, protect| Entry {
            number,
            label: label.to_owned(),
            file: file.to_owned(),
            protect,
        };
        let mut inside = [const { None }; 4];
        for floppy in &job.floppies {
            if let Some(drive) = floppy.drive {
                inside[drive as usize] = Some(entry(Some(floppy.number), &floppy.label, &floppy.file, floppy.protect));
            }
        }
        for disk in &job.hard_disks {
            inside[disk.drive as usize] = Some(entry(None, &disk.label, &disk.file, false));
        }
        let list = job.floppies.iter().map(|disk| entry(Some(disk.number), &disk.label, &disk.file, disk.protect));
        Ok(Self {
            store,
            work: Some(work),
            results,
            writer: Some(writer),
            pending: 0,
            list: list.collect(),
            inside,
            forms: [None; 4],
            unsaved: [None; 4],
            in_work: [false; 4],
            cd: job.cd.as_ref().map(|cd| (cd.file.clone(), cd.label.clone())),
            copies: Vec::new(),
            saves: job.saves,
        })
    }

    /// Reads what is in the drives.
    pub fn read_all(&mut self) -> Result<Vec<Disk>, Trouble> {
        let entries: Vec<_> =
            Drive::ALL[..4].iter().filter_map(|drive| Some((*drive, self.inside[*drive as usize].clone()?))).collect();
        let disks = read_all(&entries)?;
        for disk in &disks {
            self.forms[disk.drive as usize] = Some((disk.kind, disk.image.len()));
        }
        Ok(disks)
    }

    fn store(&self) -> std::sync::MutexGuard<'_, Store> {
        self.store.lock().unwrap_or_else(PoisonError::into_inner)
    }

    /// The disk in a drive.
    pub fn inside(&self, drive: Drive) -> Option<&Entry> {
        self.inside.get(drive as usize)?.as_ref()
    }

    /// The form of the image in a drive.
    pub fn kind(&self, drive: Drive) -> Option<ImageKind> {
        self.forms.get(drive as usize)?.map(|(kind, _)| kind)
    }

    /// A disk goes into a drive that is empty.
    pub fn put(&mut self, drive: Drive, entry: Entry, form: (ImageKind, usize)) {
        self.inside[drive as usize] = Some(entry);
        self.forms[drive as usize] = Some(form);
        self.unsaved[drive as usize] = None;
    }

    /// A drive is empty now.
    pub fn take(&mut self, drive: Drive) {
        self.inside[drive as usize] = None;
        self.unsaved[drive as usize] = None;
    }

    /// The program has written to a disk.
    pub fn written(&mut self, drive: Drive, now: f64) {
        if let Some(unsaved) = self.unsaved.get_mut(drive as usize) {
            unsaved.get_or_insert(Unsaved { first: now, last: now }).last = now;
        }
    }

    /// Names of the disks that are not saved.
    pub fn unsaved(&self) -> Vec<String> {
        (0..4)
            .filter(|at| self.unsaved[*at].is_some() || self.in_work[*at])
            .filter_map(|at| self.inside[at].as_ref().map(Entry::name))
            .collect()
    }

    fn start(&mut self, engine: &dyn Engine, drive: Drive) {
        let at = drive as usize;
        let (Some(entry), Some(work)) = (self.inside[at].clone(), &self.work) else { return };
        let Some(image) = engine.image_bytes(drive) else { return };
        self.unsaved[at] = None;
        if work.send(Work { drive, entry, image }).is_ok() {
            self.in_work[at] = true;
            self.pending += 1;
        }
    }

    /// Begins to save the disks whose time has come. This does not wait.
    pub fn save_when_quiet(&mut self, engine: &dyn Engine, now: f64) {
        for drive in &Drive::ALL[..4] {
            let at = *drive as usize;
            if let Some(unsaved) = self.unsaved[at]
                && !self.in_work[at]
                && self.forms[at].is_none_or(|(_, size)| size <= LARGE)
                && (now - unsaved.last >= QUIET || now - unsaved.first >= LONGEST)
            {
                self.start(engine, *drive);
            }
        }
    }

    fn finished(&mut self, wrote: Wrote, now: f64) -> Wrote {
        let at = wrote.drive as usize;
        self.pending -= 1;
        self.in_work[at] = false;
        if wrote.result.is_err() {
            // `last` lies in the future, so that the next try comes after some time.
            let wait = AGAIN - QUIET;
            let unsaved = self.unsaved[at].get_or_insert(Unsaved { first: now, last: now });
            unsaved.first = now;
            unsaved.last = now + wait;
        }
        wrote
    }

    /// The saves that have ended since the last call.
    pub fn results(&mut self, now: f64) -> Vec<Wrote> {
        let results: Vec<_> = self.results.try_iter().collect();
        results.into_iter().map(|wrote| self.finished(wrote, now)).collect()
    }

    /// Saves everything, or one drive, and waits until it is done.
    pub fn save_now(&mut self, engine: &dyn Engine, only: Option<Drive>, now: f64) -> Vec<Wrote> {
        let mut results = self.wait(now);
        for drive in &Drive::ALL[..4] {
            if only.is_none_or(|only| only == *drive) && self.unsaved[*drive as usize].is_some() {
                self.start(engine, *drive);
            }
        }
        results.extend(self.wait(now));
        results
    }

    /// Waits until no save is under way.
    pub fn wait(&mut self, now: f64) -> Vec<Wrote> {
        let mut results = Vec::new();
        while self.pending > 0 {
            match self.results.recv() {
                Ok(wrote) => {
                    let wrote = self.finished(wrote, now);
                    results.push(wrote);
                }
                Err(_) => break,
            }
        }
        results
    }

    /// A disk by its number in the title.
    pub fn by_number(&self, number: u32) -> Option<Entry> {
        self.list.iter().find(|entry| entry.number == Some(number)).cloned()
    }

    /// A disk image that does not belong to the title yet. The machine writes only to a private copy of it, except
    /// when the user has chosen to change his own files.
    pub fn by_file(&mut self, file: &Path) -> Result<Entry, Trouble> {
        let label = file.file_stem().unwrap_or_default().to_string_lossy().into_owned();
        let trouble = |error: String| file_trouble(&label, error);
        let real = file.canonicalize().map_err(|error| trouble(system::words(error)))?;
        if let Some(entry) = self.list.iter().find(|entry| entry.file.canonicalize().is_ok_and(|known| known == real)) {
            return Ok(entry.clone());
        }
        let entry = Entry { number: None, label: label.clone(), file: real.clone(), protect: false };
        if self.saves == Saves::Original {
            return Ok(entry);
        }
        if let Some((_, copy)) = self.copies.iter().find(|(original, _)| *original == real) {
            return Ok(copy.clone());
        }
        // Only what can be used is copied.
        let (disks, same) = read_file(Drive::Fdd1, &entry)?;
        let several = disks.len() > 1;
        let mut copies = Vec::new();
        for (disk, number) in disks.iter().zip(1..) {
            let label = if several { format!("{label} ({number})") } else { label.clone() };
            let name = if same {
                file.file_name().unwrap_or_default().to_owned()
            } else {
                file_name(&label, disk.kind.word()).into()
            };
            let file = self.store().add(&name, &disk.image).map_err(|error| trouble(error.reason))?;
            copies.push(Entry { file, label, ..entry.clone() });
        }
        if several {
            // The others are wanted later. So all of them get a number, and the panel shows them.
            for copy in &mut copies {
                copy.number = Some(self.next_number());
                self.list.push(copy.clone());
            }
        }
        let first = copies.swap_remove(0);
        self.copies.push((real, first.clone()));
        Ok(first)
    }

    /// The number of a floppy that comes to the title.
    fn next_number(&self) -> u32 {
        self.list.iter().filter_map(|entry| entry.number).max().unwrap_or(0) + 1
    }

    /// Makes a file for a new disk and adds it to the title.
    pub fn add_new(&mut self, label: &str, ending: &str, image: &[u8]) -> Result<Entry, Trouble> {
        let name = file_name(label, ending);
        let file = self.store().add(name.as_ref(), image).map_err(|error| file_trouble(label, error.reason))?;
        let entry = Entry { number: Some(self.next_number()), label: label.to_owned(), file, protect: false };
        self.list.push(entry.clone());
        Ok(entry)
    }

    /// Names of the earlier sessions.
    pub fn sessions(&self) -> Vec<String> {
        // A history that cannot be read must not stop the title.
        self.store().sessions().unwrap_or_default().into_iter().map(|session| session.name).collect()
    }

    /// The session to which someone went back when the program was stopped in the middle.
    pub fn unfinished(&self) -> Option<String> {
        self.store().unfinished().map(|session| session.name)
    }

    /// Puts the files of an earlier session back.
    pub fn go_back(&mut self, session: &str) -> Result<(), SaveError> {
        self.store().go_back(session).map(|_| ())
    }

    /// What is in the drives now.
    pub fn contents(&self) -> Contents {
        Contents { inside: self.inside.clone(), forms: self.forms, cd: self.cd.clone() }
    }

    /// The machine was set back to a moment when this was in the drives. Its disks differ from the files then.
    pub fn go_back_to(&mut self, contents: Contents, now: f64) {
        self.inside = contents.inside;
        self.forms = contents.forms;
        self.cd = contents.cd;
        for at in 0..4 {
            let writable = self.inside[at].as_ref().filter(|entry| !entry.protect);
            self.unsaved[at] = writable.map(|_| Unsaved { first: now, last: now });
        }
    }

    /// For the panel: all disks, the two floppy drives, the CD.
    pub fn facts(&self) -> (Vec<DiskFact>, [Option<Inside>; 2], Option<Inside>) {
        let disks = self.list.iter().filter_map(|entry| {
            Some(DiskFact { number: entry.number?, label: entry.label.clone(), protect: entry.protect, size: None })
        });
        let inside = |drive| {
            self.inside(drive).map(|entry| Inside {
                number: entry.number,
                label: entry.label.clone(),
                protect: entry.protect,
            })
        };
        let cd = self.cd.as_ref().map(|(_, label)| Inside { number: None, label: label.clone(), protect: true });
        (disks.collect(), [inside(Drive::Fdd1), inside(Drive::Fdd2)], cd)
    }
}

impl Drop for Disks {
    /// Waits for the last save.
    fn drop(&mut self) {
        self.work = None;
        if let Some(writer) = self.writer.take() {
            _ = writer.join();
        }
    }
}

/// True for the errors that say: this title or this computer cannot do it.
pub fn cannot(kind: ErrorKind) -> bool {
    matches!(kind, ErrorKind::WrongModel | ErrorKind::NotSupported | ErrorKind::NoSuchDrive)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn what_the_user_hears_about_a_save() {
        let entry = Entry { number: Some(2), label: "Data".into(), file: "/x".into(), protect: false };
        let mut wrote = Wrote { drive: Drive::Fdd1, entry, result: Ok(Saved::default()) };
        assert!(wrote.notes().is_empty() && wrote.trouble().is_none());
        let full = SaveError::from(std::io::Error::from(std::io::ErrorKind::StorageFull));
        let mut saved = Saved::default();
        (saved.changed_outside, saved.not_kept) = (true, Some(full.clone()));
        wrote.result = Ok(saved);
        assert_eq!(
            wrote.notes(),
            [
                "Another program had changed Disk 2 (Data). Its version is kept with the earlier saves.",
                "Disk 2 (Data) is saved, but its earlier state could not be kept. The disk is full."
            ]
        );
        wrote.result = Err(full);
        assert!(wrote.notes().is_empty());
        assert_eq!(wrote.trouble().unwrap().detail, "The disk is full.");
    }

    #[test]
    fn names_of_files() {
        assert_eq!(file_name("../a/b\n", "hdm"), "-a-b-.hdm");
        assert_eq!(file_name(&"\u{65E5}".repeat(100), "d88"), format!("{}.d88", "\u{65E5}".repeat(33)));
    }
}
