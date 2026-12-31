// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The disks of the title: which one is in which drive, what is not saved yet, and the thread that saves.

use std::{
    path::{Path, PathBuf},
    sync::{
        Arc, Mutex, PoisonError,
        mpsc::{self, Receiver, Sender},
    },
    thread::JoinHandle,
};

use pc98_contract::{
    engine::{Disk, Drive, Engine, ErrorKind, ImageKind},
    job::{Job, Saves},
};

use crate::{
    media::Image,
    panel::{DiskFact, Inside, Trouble},
    store::{Options, SaveError, Store},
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
    /// Why it is not saved.
    pub result: Result<(), SaveError>,
}

impl Wrote {
    /// The same as a message.
    pub fn trouble(&self) -> Option<Trouble> {
        let error = self.result.as_ref().err()?;
        Some(Trouble::new("save-failed").with("disk", self.entry.name()).because(&*error.reason))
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
    /// Files that the user has added, and the private copies that were made of them.
    copies: Vec<(PathBuf, PathBuf)>,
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

/// The kind of a problem that came from a file and not from the engine.
pub fn file_trouble(name: &str, error: impl std::fmt::Display) -> Trouble {
    Trouble::new("file").because(format!("{name}: {}", system::words(error)))
}

/// Reads an image for a drive.
pub fn read(drive: Drive, entry: &Entry) -> Result<Disk, Trouble> {
    let trouble = |reason: String| Trouble::new("bad-image").because(format!("{}: {reason}", entry.name()));
    let image = Image::open(&entry.file).map_err(|error| file_trouble(&entry.name(), error))?;
    let (kind, bytes) = image.for_engine(0).map_err(|error| trouble(error.to_string()))?;
    if kind.is_hard_disk() == drive.is_floppy() {
        return Err(trouble("this kind of image does not fit into the drive".into()));
    }
    Ok(Disk { drive, image: bytes.into_owned(), kind, protect: entry.protect })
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
        let store = Arc::new(Mutex::new(Store::open(&job.title_folder, Options { saves: job.saves })?));
        let (work, orders) = mpsc::channel::<Work>();
        let (answers, results) = mpsc::channel();
        let for_writer = store.clone();
        let writer = std::thread::Builder::new().name("saves".into()).spawn(move || {
            for Work { drive, entry, image } in orders {
                let mut store = for_writer.lock().unwrap_or_else(PoisonError::into_inner);
                let result = store.save(&entry.file, &image).map(|_| ());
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
        let mut entry = Entry { number: None, label: label.clone(), file: real.clone(), protect: false };
        if self.saves == Saves::Original {
            return Ok(entry);
        }
        if let Some((_, copy)) = self.copies.iter().find(|(original, _)| *original == real) {
            entry.file = copy.clone();
            return Ok(entry);
        }
        // Only what can be used is copied.
        read(Drive::Fdd1, &entry)?;
        let bytes = std::fs::read(&real).map_err(|error| trouble(system::words(error)))?;
        let name = file.file_name().unwrap_or_default();
        entry.file = self.store().add(name, &bytes).map_err(|error| trouble(error.reason))?;
        self.copies.push((real, entry.file.clone()));
        Ok(entry)
    }

    /// Makes a file for a new disk and adds it to the title.
    pub fn add_new(&mut self, label: &str, ending: &str, image: &[u8]) -> Result<Entry, Trouble> {
        let mut name: String =
            label.chars().map(|letter| if letter == '/' || letter.is_control() { '-' } else { letter }).collect();
        while name.len() > 100 {
            name.pop();
        }
        let name = format!("{}.{ending}", name.trim_start_matches('.'));
        let file = self.store().add(name.as_ref(), image).map_err(|error| file_trouble(label, error.reason))?;
        let number = self.list.iter().filter_map(|entry| entry.number).max().unwrap_or(0) + 1;
        let entry = Entry { number: Some(number), label: label.to_owned(), file, protect: false };
        self.list.push(entry.clone());
        Ok(entry)
    }

    /// Names of the earlier sessions.
    pub fn sessions(&self) -> Vec<String> {
        self.store().sessions()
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
