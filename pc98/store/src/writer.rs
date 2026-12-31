// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! When to save, and a thread that does it.
//!
//! The way of one change:
//!
//! 1. The program writes to a disk. The machine thread sees it in `drive_activity` and calls [`Writer::wrote`].
//! 2. In every turn it asks [`Writer::due`] which images it should read out of the machine now. That is one second
//!    after the last write, or at once at certain moments ([`Moment`]).
//! 3. It hands them over with [`Writer::give`]. From then on the machine may do what it wants.
//! 4. The writer thread saves, and [`Writer::news`] tells how it went.
//!
//! Until a file is saved, its bytes stay in memory. A failure changes nothing about that.

use std::{
    collections::BTreeMap,
    ffi::OsStr,
    panic::{AssertUnwindSafe, catch_unwind},
    path::{Path, PathBuf},
    sync::{Arc, Condvar, Mutex, MutexGuard, PoisonError},
    thread::{self, JoinHandle},
    time::{Duration, Instant},
};

use crate::{
    error::{Kind, Result, SaveError},
    store::{Saved, Sizes, Store, WentBack},
};

/// When files are saved. The values are starting values and were not measured with real titles.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Timing {
    /// So long after the last write.
    pub quiet: Duration,
    /// So long after the first unsaved write, when a program never stops writing.
    pub longest: Duration,
    /// Larger images are saved only at a [`Moment::Pause`], because reading one out stops the machine for too long.
    pub large: usize,
    /// So long after a failure it is tried again.
    pub again: Duration,
}

impl Default for Timing {
    fn default() -> Self {
        Self {
            quiet: Duration::from_secs(1),
            longest: Duration::from_secs(30),
            large: 64 << 20,
            again: Duration::from_secs(10),
        }
    }
}

/// Which files are due.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Moment {
    /// The title is running.
    Running,
    /// Everything that is not saved: the panel was opened, the window lost the focus or is closing, a disk is about to
    /// be taken out, the desktop session ends.
    Pause,
}

/// Something that the user or a test may want to know.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum News {
    /// A file was saved.
    Saved {
        /// The file.
        file: PathBuf,
        /// How.
        saved: Saved,
    },
    /// A file could not be saved. Its bytes are still in memory, and it is tried again. The same failure is told once.
    Failed {
        /// The file.
        file: PathBuf,
        /// Why.
        error: SaveError,
    },
}

/// What waiting for the disk has brought.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Outcome {
    /// Everything that was handed over is on the disk.
    Done,
    /// These files could not be saved. **A disk must not be taken out and the window must not close** before the user
    /// has decided.
    Failed(Vec<(PathBuf, SaveError)>),
    /// The time is over and the disk is still busy.
    Busy,
}

#[derive(Default)]
struct Disk {
    /// First and last write of the machine that is not in `bytes`.
    written: Option<(Instant, Instant)>,
    /// Handed over and not saved.
    bytes: Option<Arc<Vec<u8>>>,
    failed: Option<(SaveError, Instant)>,
}

#[derive(Default)]
struct State {
    disks: BTreeMap<PathBuf, Disk>,
    news: Vec<News>,
    is_busy: bool,
    is_ending: bool,
}

struct Shared {
    state: Mutex<State>,
    /// Something to do for the thread.
    work: Condvar,
    /// The thread has finished something.
    done: Condvar,
    store: Mutex<Store>,
    sizes: Sizes,
    timing: Timing,
}

/// Saves the files of a title in a thread of its own. All calls can come from any thread, and only those that say so
/// wait for the disk.
///
/// When it is dropped, it tries once more to save what was handed over. Whoever wants to know the result asks
/// [`wait`](Self::wait) before.
pub struct Writer {
    shared: Arc<Shared>,
    thread: Option<JoinHandle<()>>,
}

fn open<T>(lock: &Mutex<T>) -> MutexGuard<'_, T> {
    // A thread that failed while it held the lock has not left anything half done here: every change is one step.
    lock.lock().unwrap_or_else(PoisonError::into_inner)
}

impl Writer {
    /// Starts the thread.
    ///
    /// # Errors
    ///
    /// When the system gives no more threads.
    pub fn new(store: Store, timing: Timing) -> Result<Self> {
        let shared = Arc::new(Shared {
            state: Mutex::default(),
            work: Condvar::new(),
            done: Condvar::new(),
            sizes: store.sizes(),
            store: Mutex::new(store),
            timing,
        });
        let own = shared.clone();
        let thread = thread::Builder::new().name("saves".into()).spawn(move || own.run())?;
        Ok(Self { shared, thread: Some(thread) })
    }

    fn state(&self) -> MutexGuard<'_, State> {
        open(&self.shared.state)
    }

    /// Reads a file of the title for the machine. Waits for the disk.
    ///
    /// # Errors
    ///
    /// Those of [`Store::load`].
    pub fn load(&self, file: &Path) -> Result<Vec<u8>> {
        open(&self.shared.store).load(file)
    }

    /// The machine wrote to this file.
    pub fn wrote(&self, file: &Path, now: Instant) {
        let mut state = self.state();
        let disk = state.disks.entry(file.to_owned()).or_default();
        disk.written = Some((disk.written.map_or(now, |(first, _)| first), now));
    }

    /// The files whose image should be read out of the machine and handed over now.
    pub fn due(&self, now: Instant, moment: Moment) -> Vec<PathBuf> {
        let timing = self.shared.timing;
        let is_due = |disk: &Disk| {
            let Some((first, last)) = disk.written else { return false };
            moment == Moment::Pause
                || now.saturating_duration_since(last) >= timing.quiet
                || now.saturating_duration_since(first) >= timing.longest
        };
        let state = self.state();
        let mut due: Vec<_> =
            state.disks.iter().filter(|(_, disk)| is_due(disk)).map(|(file, _)| file.clone()).collect();
        drop(state);
        if moment == Moment::Running {
            let sizes = open(&self.shared.sizes);
            due.retain(|file| sizes.get(file).is_none_or(|size| *size <= timing.large));
        }
        due
    }

    /// Hands over the whole image of a file, with everything that the machine has written. It replaces an older one
    /// that is not saved yet, and it is tried at once, also after a failure.
    pub fn give(&self, file: &Path, bytes: Vec<u8>) {
        open(&self.shared.sizes).insert(file.to_owned(), bytes.len());
        let mut state = self.state();
        let disk = state.disks.entry(file.to_owned()).or_default();
        disk.written = None;
        disk.bytes = Some(Arc::new(bytes));
        self.try_again_now(&mut state);
    }

    fn try_again_now(&self, state: &mut State) {
        let now = Instant::now();
        for (_, when) in state.disks.values_mut().filter_map(|disk| disk.failed.as_mut()) {
            *when = now;
        }
        self.shared.work.notify_all();
    }

    /// Tries everything that failed again now, for the button "Try again".
    pub fn try_again(&self) {
        self.try_again_now(&mut self.state());
    }

    /// What happened since the last call.
    pub fn news(&self) -> Vec<News> {
        std::mem::take(&mut self.state().news)
    }

    /// The files with changes that are not on the disk, whether the machine still has them or we do.
    pub fn unsaved(&self) -> Vec<PathBuf> {
        let is_unsaved = |disk: &Disk| disk.written.is_some() || disk.bytes.is_some();
        self.state().disks.iter().filter(|(_, disk)| is_unsaved(disk)).map(|(file, _)| file.clone()).collect()
    }

    /// Waits until everything that was handed over is on the disk, or has failed. It does not know what the machine
    /// still has: before it, [`due`](Self::due) with [`Moment::Pause`] and [`give`](Self::give).
    ///
    /// This is the question before a disk is taken out and before the window closes.
    pub fn wait(&self, limit: Duration) -> Outcome {
        let end = Instant::now() + limit;
        let mut state = self.state();
        loop {
            let now = Instant::now();
            let open = |disk: &Disk| disk.bytes.is_some() && disk.failed.as_ref().is_none_or(|(_, when)| *when <= now);
            if !state.is_busy && !state.disks.values().any(open) {
                let failed = state.disks.iter().filter(|(_, disk)| disk.bytes.is_some());
                let failed = failed.filter_map(|(file, disk)| Some((file.clone(), disk.failed.as_ref()?.0.clone())));
                let failed: Vec<_> = failed.collect();
                return if failed.is_empty() { Outcome::Done } else { Outcome::Failed(failed) };
            }
            if now >= end {
                return Outcome::Busy;
            }
            state = self.shared.done.wait_timeout(state, end - now).unwrap_or_else(PoisonError::into_inner).0;
        }
    }

    /// Writes everything that could not be saved into a folder that the user names, and returns the new files. They
    /// count as saved then. Waits for the disk.
    ///
    /// # Errors
    ///
    /// When a file cannot be written there. It still counts as not saved.
    pub fn save_elsewhere(&self, folder: &Path) -> Result<Vec<PathBuf>> {
        let waiting = |disk: &Disk| disk.bytes.clone();
        let files: Vec<_> =
            self.state().disks.iter().filter_map(|(file, disk)| Some((file.clone(), waiting(disk)?))).collect();
        let mut out = Vec::new();
        for (file, bytes) in files {
            let name = file.file_name().unwrap_or(OsStr::new("disk"));
            out.push(open(&self.shared.store).save_elsewhere(folder, name, &bytes)?);
            self.shared.finish(&file, &bytes);
        }
        Ok(out)
    }

    /// The user wants to end without saving. Everything that is not on the disk is forgotten.
    pub fn give_up(&self) {
        for disk in self.state().disks.values_mut() {
            (disk.written, disk.bytes, disk.failed) = (None, None, None);
        }
    }

    /// Goes back to an earlier session ([`Store::go_back`]). The title has to stand still, and afterwards all files
    /// are loaded again into a new machine. Waits for the disk.
    ///
    /// # Errors
    ///
    /// [`Kind::Unsaved`] when something is not saved yet, because it would be missing in the state that is kept.
    pub fn go_back(&self, session: &str) -> Result<WentBack> {
        // While the store is held, the thread cannot save anything.
        let mut store = open(&self.shared.store);
        if !self.unsaved().is_empty() {
            return Err(SaveError::new(
                Kind::Unsaved,
                "Something is not saved yet, so going back is not possible now.",
            ));
        }
        store.go_back(session)
    }

    /// The store itself, for everything that is rare: earlier sessions, a new disk, making room. As long as the caller
    /// holds it, nothing is saved.
    pub fn store(&self) -> impl std::ops::DerefMut<Target = Store> + '_ {
        open(&self.shared.store)
    }
}

impl Drop for Writer {
    fn drop(&mut self) {
        let mut state = self.state();
        state.is_ending = true;
        self.try_again_now(&mut state);
        drop(state);
        if let Some(thread) = self.thread.take() {
            _ = thread.join();
        }
    }
}

impl Shared {
    fn run(&self) {
        let mut state = open(&self.state);
        loop {
            let now = Instant::now();
            let ready = |disk: &Disk| disk.failed.as_ref().is_none_or(|(_, when)| *when <= now);
            let next = state
                .disks
                .iter()
                .filter(|(_, disk)| ready(disk))
                .find_map(|(file, disk)| Some((file.clone(), disk.bytes.clone()?)));
            let Some((file, bytes)) = next else {
                if state.is_ending {
                    return;
                }
                let waiting = state.disks.values().filter(|disk| disk.bytes.is_some());
                let when = waiting.filter_map(|disk| disk.failed.as_ref().map(|(_, when)| *when)).min();
                state = match when {
                    None => self.work.wait(state).unwrap_or_else(PoisonError::into_inner),
                    Some(when) => {
                        let time = when.saturating_duration_since(now);
                        self.work.wait_timeout(state, time).unwrap_or_else(PoisonError::into_inner).0
                    }
                };
                continue;
            };
            state.is_busy = true;
            drop(state);
            // A mistake of ours must not end this thread, because then nothing would be saved any more.
            let result = catch_unwind(AssertUnwindSafe(|| open(&self.store).save(&file, &bytes)))
                .unwrap_or_else(|_| Err(SaveError::new(Kind::Other, "There is a mistake in the program that saves.")));
            match result {
                Ok(saved) => {
                    self.finish(&file, &bytes);
                    state = open(&self.state);
                    state.news.push(News::Saved { file, saved });
                }
                Err(error) => {
                    state = open(&self.state);
                    self.note_failure(&mut state, file, &bytes, error);
                }
            }
            state.is_busy = false;
            self.done.notify_all();
        }
    }

    fn note_failure(&self, state: &mut State, file: PathBuf, bytes: &Arc<Vec<u8>>, error: SaveError) {
        // At the end everything is tried once.
        let pause = if state.is_ending { Duration::from_secs(1 << 30) } else { self.timing.again };
        let Some(disk) = state.disks.get_mut(&file) else { return };
        let Some(now) = &disk.bytes else {
            // It was saved elsewhere or given up while we tried.
            return;
        };
        // Newer bytes came while we tried the older ones, and those are tried at once.
        let is_newer = !Arc::ptr_eq(now, bytes);
        let is_known = disk.failed.as_ref().is_some_and(|(before, _)| *before == error);
        disk.failed = Some((error.clone(), Instant::now() + if is_newer { Duration::ZERO } else { pause }));
        if !is_known {
            state.news.push(News::Failed { file, error });
        }
    }

    /// These bytes are safe now. If the machine has handed over newer ones meanwhile, those are still waiting.
    fn finish(&self, file: &Path, bytes: &Arc<Vec<u8>>) {
        if let Some(disk) = open(&self.state).disks.get_mut(file)
            && disk.bytes.as_ref().is_some_and(|now| Arc::ptr_eq(now, bytes))
        {
            (disk.bytes, disk.failed) = (None, None);
        }
        self.done.notify_all();
    }
}
