// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! A file system in memory for the tests. It can stop the program before any step, let any step fail, and it knows
//! everything that a disk may hold after the power fails.
//!
//! It promises only what Linux promises, which is less than most file systems do:
//!
//! - Bytes of a file are on the disk after the file was synced. Before that, the disk may have none of them, a part,
//!   all, or zeros in their place.
//! - A change of a name (new, renamed, removed) is on the disk after its folder was synced. Before that, **any
//!   selection** of the changes may be there, also a later one without an earlier one.
//! - One change of a name is there or not there, never half.
//! - After a sync that failed, a later one can say that all is well although what the first one was about never
//!   reached the disk. Linux tells an error once and then takes the data for written.
//!
//! With [`Plan::fat`] it is worse, as on a memory stick:
//!
//! - A file has one name, so there are no links.
//! - A new name of a file leads to nothing until **the file** is synced again. Syncing the folder is not enough.
//! - The blocks of a file that is replaced or removed are free at once, although its name may come back after a power
//!   failure. Only as long as someone has the file open they stay.
//! - After a power failure the old and the new name can both be there and lead to the same blocks. Whoever removes one
//!   of the two files then destroys the other.

use std::{
    collections::{BTreeMap, BTreeSet, HashSet},
    ffi::OsString,
    io,
    path::{Path, PathBuf},
    sync::{Arc, Mutex, MutexGuard, PoisonError},
    time::{Duration, SystemTime, UNIX_EPOCH},
};

use crate::files::{Files, Hold, Lock, NewFile, Stat, What};

const ROOT: u64 = 1;

#[derive(Debug, Clone, PartialEq, Eq, Default)]
struct Node {
    is_folder: bool,
    names: BTreeMap<OsString, u64>,
    bytes: Vec<u8>,
    modified: u64,
    read_only: bool,
    /// The blocks on the disk. Two files with the same ones only exist on FAT after a power failure.
    blocks: u64,
}

/// One change of one or two names in one folder.
#[derive(Debug, Clone)]
struct Change {
    folder: u64,
    names: Vec<(OsString, Option<u64>)>,
    /// A sync has failed, so no later one says anything about this change.
    is_doubtful: bool,
    /// On FAT: this change is on the disk after this file was synced.
    by_file: Option<u64>,
}

/// What a test wants to happen.
#[derive(Debug, Clone, Copy, Default)]
pub(crate) struct Plan {
    /// Before this step the program is stopped or the power fails. Every later step fails too.
    pub stop_at: Option<usize>,
    /// This step fails with this error number.
    pub fail_at: Option<(usize, i32)>,
    /// All steps after it fail as well.
    pub fails_on: bool,
    /// Room for this many bytes.
    pub room: Option<usize>,
    /// Just before this step, another program writes these bytes into a file.
    pub guest: Option<(usize, &'static str, &'static [u8])>,
    /// A file system such as FAT.
    pub fat: bool,
}

#[derive(Debug, Clone, Default)]
struct World {
    /// As running programs see it.
    now: BTreeMap<u64, Node>,
    /// What is certainly on the disk.
    disk: BTreeMap<u64, Node>,
    /// Changes of names that are not certain yet, in their order.
    open: Vec<Change>,
    /// Files with bytes that are not certain yet.
    unsynced: BTreeSet<u64>,
    /// Those of them for which a sync has failed.
    doubtful: BTreeSet<u64>,
    /// Blocks that are free, so that anything may be in them.
    free: BTreeSet<u64>,
    /// Files that someone has open, and those of them whose blocks become free afterwards.
    held: BTreeMap<u64, (u32, bool)>,
    next: u64,
    step: usize,
    clock: u64,
    plan: Plan,
    steps: Vec<String>,
    locks: HashSet<u64>,
}

/// The model. Clones share one world, as two programs on one computer do.
#[derive(Clone, Default)]
pub(crate) struct Model(Arc<Mutex<World>>);

const ENOSPC: i32 = 28;
const EPERM: i32 = 1;
const EACCES: i32 = 13;
/// A stopped program gets this from every step. No real step gives it here.
const STOPPED: i32 = 125;

fn error(number: i32) -> io::Error {
    io::Error::from_raw_os_error(number)
}

fn missing() -> io::Error {
    io::ErrorKind::NotFound.into()
}

impl World {
    /// Every call that changes something is a step.
    fn step(&mut self, text: String) -> io::Result<()> {
        let step = self.step;
        if self.plan.stop_at.is_some_and(|stop| step >= stop) {
            return Err(error(STOPPED));
        }
        self.step += 1;
        self.clock += 1;
        self.steps.push(text);
        if let Some((_, path, bytes)) = self.plan.guest.filter(|(at, _, _)| *at == step)
            && let Ok(inode) = self.find(Path::new(path))
        {
            self.overwrite(inode, bytes);
        }
        match self.plan.fail_at {
            Some((at, number)) if step == at || (self.plan.fails_on && step > at) => Err(error(number)),
            _ => Ok(()),
        }
    }

    fn overwrite(&mut self, inode: u64, bytes: &[u8]) {
        self.unsynced.insert(inode);
        self.clock += 1;
        let modified = self.clock;
        let node = self.now.get_mut(&inode).unwrap();
        (node.bytes, node.modified) = (bytes.to_vec(), modified);
    }

    fn stopped(&self) -> io::Result<()> {
        match self.plan.stop_at {
            Some(stop) if self.step >= stop => Err(error(STOPPED)),
            _ => Ok(()),
        }
    }

    fn find(&self, path: &Path) -> io::Result<u64> {
        let mut at = ROOT;
        for name in path.iter().skip(1) {
            let node = self.now.get(&at).ok_or_else(missing)?;
            if !node.is_folder {
                return Err(io::ErrorKind::NotADirectory.into());
            }
            at = *node.names.get(name).ok_or_else(missing)?;
        }
        Ok(at)
    }

    fn place(&self, path: &Path) -> io::Result<(u64, OsString)> {
        Ok((self.find(path.parent().unwrap())?, path.file_name().unwrap().to_owned()))
    }

    fn node(&self, path: &Path) -> io::Result<&Node> {
        Ok(&self.now[&self.find(path)?])
    }

    fn change(&mut self, folder: u64, names: Vec<(OsString, Option<u64>)>) -> io::Result<()> {
        if self.now[&folder].read_only {
            return Err(error(EACCES));
        }
        apply(&mut self.now, folder, &names);
        self.open.push(Change { folder, names, is_doubtful: false, by_file: None });
        Ok(())
    }

    /// A file has lost its name. On FAT others may use its blocks from now on.
    fn release(&mut self, inode: u64) {
        if !self.plan.fat || self.now[&inode].is_folder {
            return;
        }
        if let Some((_, is_released)) = self.held.get_mut(&inode) {
            *is_released = true;
            return;
        }
        let blocks = self.now[&inode].blocks;
        self.free.insert(blocks);
        for (_, node) in self.now.iter_mut().filter(|(other, node)| **other != inode && node.blocks == blocks) {
            node.bytes = b"someone else's".to_vec();
        }
    }

    fn used(&self) -> usize {
        self.reachable().iter().map(|inode| self.now[inode].bytes.len()).sum()
    }

    fn reachable(&self) -> BTreeSet<u64> {
        let (mut found, mut open) = (BTreeSet::new(), vec![ROOT]);
        while let Some(inode) = open.pop() {
            if let Some(node) = self.now.get(&inode)
                && found.insert(inode)
            {
                open.extend(node.names.values());
            }
        }
        found
    }
}

fn apply(nodes: &mut BTreeMap<u64, Node>, folder: u64, names: &[(OsString, Option<u64>)]) {
    let Some(node) = nodes.get_mut(&folder) else { return };
    for (name, inode) in names {
        match inode {
            Some(inode) => _ = node.names.insert(name.clone(), *inode),
            None => _ = node.names.remove(name),
        }
    }
}

impl Model {
    /// An empty disk with these folders on it.
    pub fn new(folders: &[&str]) -> Self {
        let mut world = World { next: ROOT + 1, clock: 1000, ..World::default() };
        world.now.insert(ROOT, Node { is_folder: true, ..Node::default() });
        let model = Self(Arc::new(Mutex::new(world)));
        for folder in folders {
            model.make_folder(Path::new(folder)).unwrap();
        }
        model.settle();
        model
    }

    fn world(&self) -> MutexGuard<'_, World> {
        self.0.lock().unwrap_or_else(PoisonError::into_inner)
    }

    /// Writes a file as another program does, and everything is on the disk.
    pub fn put(&self, path: &str, bytes: &[u8]) {
        self.put_loosely(path, bytes);
        self.settle();
    }

    /// The same without a sync, as most programs do it.
    pub fn put_loosely(&self, path: &str, bytes: &[u8]) {
        let path = Path::new(path);
        {
            let mut world = self.world();
            let inode = world.find(path).unwrap_or_else(|_| {
                let inode = world.next;
                world.next += 1;
                let (folder, name) = world.place(path).unwrap();
                world.now.insert(inode, Node { blocks: inode, ..Node::default() });
                world.disk.insert(inode, Node { blocks: inode, ..Node::default() });
                world.change(folder, vec![(name, Some(inode))]).unwrap();
                inode
            });
            world.overwrite(inode, bytes);
        }
    }

    pub fn protect(&self, path: &str, read_only: bool) {
        let mut world = self.world();
        let inode = world.find(Path::new(path)).unwrap();
        world.now.get_mut(&inode).unwrap().read_only = read_only;
        drop(world);
        self.settle();
    }

    pub fn get(&self, path: &str) -> Option<Vec<u8>> {
        self.world().node(Path::new(path)).ok().map(|node| node.bytes.clone())
    }

    pub fn is_fat(&self) -> bool {
        self.world().plan.fat
    }

    /// The content that this file has after a power failure, whatever else happens to the disk. `None` when that is
    /// not certain.
    pub fn certain(&self, path: &str) -> Option<Vec<u8>> {
        let (world, mut at) = (self.world(), ROOT);
        for name in Path::new(path).iter().skip(1) {
            let is_this = |change: &Change| change.folder == at && change.names.iter().any(|(one, _)| one == name);
            if world.open.iter().any(is_this) {
                return None;
            }
            at = *world.disk.get(&at)?.names.get(name)?;
        }
        let is_certain = !world.unsynced.contains(&at) && !world.free.contains(&world.disk[&at].blocks);
        is_certain.then(|| world.disk[&at].bytes.clone())
    }

    /// Every path of a file, for a look at the whole disk.
    pub fn paths(&self) -> Vec<String> {
        let world = self.world();
        let files = contents(&world.now).into_iter().filter(|(_, inode, _)| !world.now[inode].is_folder);
        let mut out: Vec<_> = files.map(|(path, ..)| path.to_str().unwrap().to_owned()).collect();
        out.sort();
        out
    }

    /// Two disks with the same value have the same files with the same content.
    pub fn contents(&self) -> Vec<(PathBuf, u64, Vec<u8>)> {
        contents(&self.world().now)
    }

    /// Everything reaches the disk.
    pub fn settle(&self) {
        let mut world = self.world();
        world.disk = world.now.clone();
        world.open.clear();
        world.unsynced.clear();
        world.doubtful.clear();
        world.free.clear();
    }

    pub fn plan(&self, plan: Plan) {
        let mut world = self.world();
        world.plan = plan;
        world.step = 0;
        world.steps.clear();
    }

    /// Whatever failed works again.
    pub fn mend(&self) {
        let mut world = self.world();
        world.plan = Plan { fat: world.plan.fat, ..Plan::default() };
    }

    pub fn steps(&self) -> Vec<String> {
        self.world().steps.clone()
    }

    pub fn was_stopped(&self) -> bool {
        self.world().stopped().is_err()
    }

    /// The program was ended, but the computer runs on: everything that was done is there. All locks are free.
    pub fn after_kill(&self) -> Self {
        let mut world = self.world().clone();
        world.plan = Plan { fat: world.plan.fat, ..Plan::default() };
        world.step = 0;
        world.locks.clear();
        for (inode, (_, is_released)) in std::mem::take(&mut world.held) {
            if is_released {
                world.release(inode);
            }
        }
        Self(Arc::new(Mutex::new(world)))
    }

    /// Every disk that the power failure can leave behind, as a computer that was started again. Each different disk
    /// comes once.
    pub fn after_power_failure(&self) -> Vec<Self> {
        let world = self.world();
        let changes = world.open.len();
        assert!(changes <= 12, "{changes} changes are open at once: {:?}", world.steps);
        let unsynced: Vec<u64> = world.unsynced.iter().copied().collect();
        assert!(unsynced.len() <= 3);
        let (mut out, mut seen) = (Vec::new(), HashSet::new());
        for selection in 0..1u32 << changes {
            let mut names = world.disk.clone();
            for (place, change) in world.open.iter().enumerate() {
                if selection >> place & 1 == 0 {
                    continue;
                }
                // Something that has a name now exists, with whatever of it is certain.
                for inode in change.names.iter().filter_map(|(_, inode)| *inode) {
                    let (is_folder, blocks) = (world.now[&inode].is_folder, world.now[&inode].blocks);
                    names.entry(inode).or_insert_with(|| Node { is_folder, blocks, ..Node::default() });
                }
                apply(&mut names, change.folder, &change.names);
            }
            for variant in 0..4usize.pow(unsynced.len() as u32) {
                let mut disk = names.clone();
                for (place, inode) in unsynced.iter().enumerate() {
                    let Some(node) = disk.get_mut(inode) else { continue };
                    let bytes = &world.now[inode].bytes;
                    match variant / 4usize.pow(place as u32) % 4 {
                        0 => {}
                        1 => node.bytes = bytes[..bytes.len() / 2].to_vec(),
                        2 => node.bytes = vec![0; bytes.len()],
                        _ => node.bytes = bytes.clone(),
                    }
                }
                let mut next = world.next;
                if world.plan.fat {
                    for node in disk.values_mut().filter(|node| world.free.contains(&node.blocks)) {
                        node.bytes = b"someone else's".to_vec();
                    }
                    split_names(&mut disk, &mut next);
                }
                if !seen.insert(contents(&disk)) {
                    continue;
                }
                let plan = Plan { fat: world.plan.fat, ..Plan::default() };
                out.push(Self(Arc::new(Mutex::new(World {
                    now: disk.clone(),
                    disk,
                    next,
                    clock: world.clock,
                    plan,
                    ..World::default()
                }))));
            }
        }
        out
    }
}

/// Everything that can be reached: path, file, content. Two names of one file have the same number.
fn contents(nodes: &BTreeMap<u64, Node>) -> Vec<(PathBuf, u64, Vec<u8>)> {
    let (mut out, mut open) = (Vec::new(), vec![(PathBuf::from("/"), ROOT)]);
    while let Some((path, inode)) = open.pop() {
        let node = &nodes[&inode];
        open.extend(node.names.iter().map(|(name, inode)| (path.join(name), *inode)));
        out.push((path, inode, node.bytes.clone()));
    }
    out
}

/// Two names of one file on FAT are two files with the same blocks.
fn split_names(disk: &mut BTreeMap<u64, Node>, next: &mut u64) {
    let mut seen = HashSet::new();
    for folder in contents(disk).into_iter().map(|(_, inode, _)| inode).collect::<BTreeSet<_>>() {
        for (name, inode) in disk[&folder].names.clone() {
            if !seen.insert(inode) {
                let copy = disk[&inode].clone();
                disk.insert(*next, copy);
                disk.get_mut(&folder).unwrap().names.insert(name, *next);
                *next += 1;
            }
        }
    }
}

struct Writing {
    model: Model,
    inode: u64,
}

impl NewFile for Writing {
    fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
        // Two pieces, so that a stop in the middle of a file is seen as well.
        let (first, second) = bytes.split_at(bytes.len() / 2);
        for piece in [first, second] {
            let mut world = self.model.world();
            world.step(format!("write {} bytes", piece.len()))?;
            if world.plan.room.is_some_and(|room| world.used() + piece.len() > room) {
                return Err(error(ENOSPC));
            }
            let clock = world.clock;
            let node = world.now.get_mut(&self.inode).unwrap();
            node.bytes.extend_from_slice(piece);
            node.modified = clock;
            world.unsynced.insert(self.inode);
        }
        Ok(())
    }

    fn finish(self: Box<Self>, lock: bool) -> io::Result<(Stat, Option<Lock>)> {
        let mut world = self.model.world();
        sync(&mut world, self.inode, "sync file".into())?;
        let stat = stat(&world, self.inode);
        let lock = lock.then(|| self.model.take(&mut world, self.inode)).flatten();
        Ok((stat, lock))
    }
}

/// The bytes of a file reach the disk. Its name does not.
fn sync(world: &mut World, inode: u64, step: String) -> io::Result<()> {
    if let Err(error) = world.step(step) {
        if world.stopped().is_ok() {
            if world.unsynced.contains(&inode) {
                world.doubtful.insert(inode);
            }
            let changes = world.open.iter_mut().filter(|change| change.by_file == Some(inode));
            changes.for_each(|change| change.is_doubtful = true);
        }
        return Err(error);
    }
    if !world.doubtful.contains(&inode) {
        let node = world.now[&inode].clone();
        world.disk.insert(inode, node);
        world.unsynced.remove(&inode);
    }
    make_certain(world, |change| change.by_file == Some(inode) && !change.is_doubtful);
    Ok(())
}

/// These changes are on the disk now. What happened to the same names before no longer matters.
fn make_certain(world: &mut World, is_certain: impl Fn(&Change) -> bool) {
    let mut left: Vec<Change> = Vec::new();
    for change in std::mem::take(&mut world.open) {
        if !is_certain(&change) {
            left.push(change);
            continue;
        }
        for inode in change.names.iter().filter_map(|(_, inode)| *inode) {
            let (is_folder, blocks) = (world.now[&inode].is_folder, world.now[&inode].blocks);
            world.disk.entry(inode).or_insert_with(|| Node { is_folder, blocks, ..Node::default() });
        }
        apply(&mut world.disk, change.folder, &change.names);
        for old in left.iter_mut().filter(|old| old.folder == change.folder) {
            old.names.retain(|(name, _)| !change.names.iter().any(|(new, _)| new == name));
        }
    }
    left.retain(|change| !change.names.is_empty());
    world.open = left;
}

fn stat(world: &World, inode: u64) -> Stat {
    let node = &world.now[&inode];
    let folders = world.reachable();
    let names = folders.iter().flat_map(|one| world.now[one].names.values()).filter(|&&one| one == inode);
    Stat {
        what: if node.is_folder { What::Folder } else { What::File },
        device: 0,
        inode,
        size: node.bytes.len() as u64,
        modified: UNIX_EPOCH + Duration::from_secs(node.modified),
        names: if world.plan.fat { 1 } else { names.count() as u64 },
        mode: 0o644,
        owner: (0, 0),
    }
}

struct Held {
    model: Model,
    inode: u64,
}

impl Drop for Held {
    fn drop(&mut self) {
        self.model.world().locks.remove(&self.inode);
    }
}

/// An open file.
struct Open {
    model: Model,
    inode: u64,
}

impl Drop for Open {
    fn drop(&mut self) {
        let mut world = self.model.world();
        // After a power failure nothing is closed any more. When only the program was ended, `after_kill` does it.
        if world.stopped().is_err() {
            return;
        }
        let Some((count, is_released)) = world.held.remove(&self.inode) else { return };
        if count > 1 {
            world.held.insert(self.inode, (count - 1, is_released));
        } else if is_released {
            world.release(self.inode);
        }
    }
}

impl Model {
    fn take(&self, world: &mut World, inode: u64) -> Option<Lock> {
        world.locks.insert(inode).then(|| Box::new(Held { model: self.clone(), inode }) as Lock)
    }

    fn make(&self, path: &Path, is_folder: bool) -> io::Result<u64> {
        let mut world = self.world();
        world.step(format!("make {}", path.display()))?;
        if world.find(path).is_ok() {
            return Err(io::ErrorKind::AlreadyExists.into());
        }
        let (folder, name) = world.place(path)?;
        let inode = world.next;
        world.next += 1;
        let modified = world.clock;
        world.now.insert(inode, Node { is_folder, modified, blocks: inode, ..Node::default() });
        if let Err(error) = world.change(folder, vec![(name, Some(inode))]) {
            world.now.remove(&inode);
            return Err(error);
        }
        world.disk.insert(inode, Node { is_folder, modified, blocks: inode, ..Node::default() });
        Ok(inode)
    }

    fn drop_name(&self, path: &Path, is_folder: bool) -> io::Result<()> {
        let mut world = self.world();
        world.stopped()?;
        let inode = world.find(path)?;
        world.step(format!("remove {}", path.display()))?;
        assert_eq!(world.now[&inode].is_folder, is_folder, "{path:?}");
        if !world.now[&inode].names.is_empty() {
            return Err(io::ErrorKind::DirectoryNotEmpty.into());
        }
        let (folder, name) = world.place(path)?;
        world.change(folder, vec![(name, None)])?;
        world.release(inode);
        Ok(())
    }
}

impl Files for Model {
    fn now(&self) -> SystemTime {
        UNIX_EPOCH + Duration::from_secs(self.world().clock)
    }

    fn stat(&self, path: &Path) -> io::Result<Stat> {
        let world = self.world();
        world.stopped()?;
        Ok(stat(&world, world.find(path)?))
    }

    fn list(&self, folder: &Path) -> io::Result<Vec<OsString>> {
        let world = self.world();
        world.stopped()?;
        Ok(world.node(folder)?.names.keys().cloned().collect())
    }

    fn read(&self, path: &Path) -> io::Result<Vec<u8>> {
        let world = self.world();
        world.stopped()?;
        Ok(world.node(path)?.bytes.clone())
    }

    fn holds(&self, path: &Path, bytes: &[u8]) -> io::Result<bool> {
        Ok(self.read(path)? == bytes)
    }

    fn create(&self, path: &Path, _like: Option<&Stat>) -> io::Result<Box<dyn NewFile>> {
        let inode = self.make(path, false)?;
        Ok(Box::new(Writing { model: self.clone(), inode }))
    }

    fn copy(&self, from: &Path, to: &Path) -> io::Result<()> {
        let (bytes, modified) = (self.read(from)?, self.world().node(from)?.modified);
        let inode = self.make(to, false)?;
        let mut file = Box::new(Writing { model: self.clone(), inode });
        file.write(&bytes)?;
        self.world().now.get_mut(&inode).unwrap().modified = modified;
        file.finish(false).map(drop)
    }

    fn sync_file(&self, path: &Path) -> io::Result<()> {
        let mut world = self.world();
        world.stopped()?;
        let inode = world.find(path)?;
        sync(&mut world, inode, format!("sync {}", path.display()))
    }

    fn hold(&self, path: &Path) -> io::Result<Hold> {
        let mut world = self.world();
        world.step(format!("open {}", path.display()))?;
        let inode = world.find(path)?;
        world.held.entry(inode).or_default().0 += 1;
        Ok(Box::new(Open { model: self.clone(), inode }))
    }

    fn rename(&self, from: &Path, to: &Path) -> io::Result<()> {
        assert_eq!(from.parent(), to.parent(), "a move to another folder is not one step on every file system");
        let mut world = self.world();
        world.step(format!("rename {} {}", from.display(), to.display()))?;
        let inode = world.find(from)?;
        if let Ok(old) = world.find(to)
            && (world.now[&old].is_folder != world.now[&inode].is_folder || !world.now[&old].names.is_empty())
        {
            return Err(io::ErrorKind::AlreadyExists.into());
        }
        let ((folder, from), (_, to)) = (world.place(from)?, world.place(to)?);
        let old = world.now[&folder].names.get(&to).copied();
        world.change(folder, vec![(from.clone(), None), (to.clone(), Some(inode))])?;
        if world.plan.fat && !world.now[&inode].is_folder {
            world.open.pop();
            let change =
                |name, inode, by_file| Change { folder, names: vec![(name, inode)], is_doubtful: false, by_file };
            world.open.push(change(from, None, None));
            if old.is_none() {
                let empty = world.next;
                world.next += 1;
                world.now.insert(empty, Node { blocks: empty, ..Node::default() });
                world.open.push(change(to.clone(), Some(empty), None));
            }
            world.open.push(change(to, Some(inode), Some(inode)));
        }
        if let Some(old) = old {
            world.release(old);
        }
        Ok(())
    }

    fn link(&self, from: &Path, to: &Path) -> io::Result<()> {
        let mut world = self.world();
        world.step(format!("link {} {}", from.display(), to.display()))?;
        if world.plan.fat {
            return Err(error(EPERM));
        }
        if world.find(to).is_ok() {
            return Err(io::ErrorKind::AlreadyExists.into());
        }
        let inode = world.find(from)?;
        let (folder, name) = world.place(to)?;
        world.change(folder, vec![(name, Some(inode))])
    }

    fn remove(&self, path: &Path) -> io::Result<()> {
        self.drop_name(path, false)
    }

    fn make_folder(&self, path: &Path) -> io::Result<()> {
        self.make(path, true).map(drop)
    }

    fn remove_folder(&self, path: &Path) -> io::Result<()> {
        self.drop_name(path, true)
    }

    fn sync_folder(&self, path: &Path) -> io::Result<()> {
        let mut world = self.world();
        world.stopped()?;
        let folder = world.find(path)?;
        if let Err(error) = world.step(format!("sync folder {}", path.display())) {
            let changes = world.open.iter_mut().filter(|change| change.folder == folder && change.by_file.is_none());
            changes.for_each(|change| change.is_doubtful = true);
            return Err(error);
        }
        let is_certain = |change: &Change| change.folder == folder && !change.is_doubtful && change.by_file.is_none();
        make_certain(&mut world, is_certain);
        Ok(())
    }

    fn may_write(&self, path: &Path) -> io::Result<()> {
        let world = self.world();
        world.stopped()?;
        if world.node(path)?.read_only { Err(error(EACCES)) } else { Ok(()) }
    }

    fn real_path(&self, path: &Path) -> io::Result<PathBuf> {
        self.world().find(path).map(|_| path.to_owned())
    }

    fn lock(&self, path: &Path, create: bool) -> io::Result<(Lock, Stat)> {
        self.world().stopped()?;
        if create && self.world().find(path).is_err() {
            self.make(path, false)?;
        }
        let mut world = self.world();
        let inode = world.find(path)?;
        let lock = self.take(&mut world, inode).ok_or(io::ErrorKind::WouldBlock)?;
        Ok((lock, stat(&world, inode)))
    }
}
