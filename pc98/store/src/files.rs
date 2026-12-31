// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The few things that the store asks of a file system, each a single step that the system does whole or not at all.
//!
//! They are behind a trait for one reason: the tests put a model of a file system in its place that stops, fails or
//! loses its power at any step (`model.rs`).

use std::{
    ffi::OsString,
    fs::{self, File, OpenOptions, TryLockError},
    io::{self, Write},
    os::unix::fs::{MetadataExt, OpenOptionsExt, PermissionsExt, fchown},
    path::{Path, PathBuf},
    time::SystemTime,
};

/// What a name leads to.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum What {
    File,
    Folder,
    Link,
    /// A device or something else.
    Other,
}

/// What the file system says about a file.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Stat {
    pub what: What,
    pub device: u64,
    pub inode: u64,
    pub size: u64,
    pub modified: SystemTime,
    /// How many names the file has.
    pub names: u64,
    pub mode: u32,
    pub owner: (u32, u32),
}

impl Stat {
    pub fn is_same_file(&self, other: &Self) -> bool {
        (self.device, self.inode) == (other.device, other.inode)
    }

    /// The same file, and nobody wrote to it in between.
    pub fn is_unchanged(&self, before: &Self) -> bool {
        self.is_same_file(before) && (self.size, self.modified) == (before.size, before.modified)
    }
}

/// Held as long as this value lives.
pub(crate) type Lock = Box<dyn Send>;

/// A file that stays open. Its content stays on the disk as long, also after it has lost its name.
pub(crate) type Hold = Box<dyn Send>;

/// A file that is being written and that nobody uses yet.
pub(crate) trait NewFile {
    fn write(&mut self, bytes: &[u8]) -> io::Result<()>;
    /// Returns when everything is on the disk itself. With `lock`, the file is locked from now on.
    fn finish(self: Box<Self>, lock: bool) -> io::Result<(Stat, Option<Lock>)>;
}

pub(crate) trait Files: Send + Sync {
    fn now(&self) -> SystemTime;
    /// About the name itself: a link is not followed.
    fn stat(&self, path: &Path) -> io::Result<Stat>;
    fn list(&self, folder: &Path) -> io::Result<Vec<OsString>>;
    fn read(&self, path: &Path) -> io::Result<Vec<u8>>;
    /// Does the file hold exactly these bytes?
    fn holds(&self, path: &Path, bytes: &[u8]) -> io::Result<bool>;
    /// Makes a file that must not exist yet, with the owner and the rights of another one.
    fn create(&self, path: &Path, like: Option<&Stat>) -> io::Result<Box<dyn NewFile>>;
    /// Copies into a file that must not exist yet, with shared blocks where possible, and returns when it is on the disk.
    fn copy(&self, from: &Path, to: &Path) -> io::Result<()>;
    fn sync_file(&self, path: &Path) -> io::Result<()>;
    fn hold(&self, path: &Path) -> io::Result<Hold>;
    /// On FAT, the new name leads to the content only after `sync_folder` **and** `sync_file`, in this order.
    fn rename(&self, from: &Path, to: &Path) -> io::Result<()>;
    /// Gives a file a second name. Fails when that name is taken.
    fn link(&self, from: &Path, to: &Path) -> io::Result<()>;
    fn remove(&self, path: &Path) -> io::Result<()>;
    fn make_folder(&self, path: &Path) -> io::Result<()>;
    fn remove_folder(&self, path: &Path) -> io::Result<()>;
    /// Returns when the names in this folder are on the disk itself.
    fn sync_folder(&self, path: &Path) -> io::Result<()>;
    /// May this file be written? Nothing is written.
    fn may_write(&self, path: &Path) -> io::Result<()>;
    /// The same place without links in the path.
    fn real_path(&self, path: &Path) -> io::Result<PathBuf>;
    /// Locks a file without waiting; `WouldBlock` when another program has it.
    fn lock(&self, path: &Path, create: bool) -> io::Result<(Lock, Stat)>;
}

/// The files of this computer.
pub(crate) struct Linux;

const EBADF: i32 = 9;
const EINVAL: i32 = 22;

fn about(data: &fs::Metadata) -> io::Result<Stat> {
    let kind = data.file_type();
    Ok(Stat {
        what: if kind.is_file() {
            What::File
        } else if kind.is_dir() {
            What::Folder
        } else if kind.is_symlink() {
            What::Link
        } else {
            What::Other
        },
        device: data.dev(),
        inode: data.ino(),
        size: data.size(),
        modified: data.modified()?,
        names: data.nlink(),
        mode: data.mode() & 0o7777,
        owner: (data.uid(), data.gid()),
    })
}

fn try_lock(file: &File) -> io::Result<()> {
    file.try_lock().map_err(|error| match error {
        TryLockError::WouldBlock => io::ErrorKind::WouldBlock.into(),
        TryLockError::Error(error) => error,
    })
}

impl NewFile for File {
    fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
        self.write_all(bytes)
    }

    fn finish(self: Box<Self>, lock: bool) -> io::Result<(Stat, Option<Lock>)> {
        self.sync_all()?;
        let stat = about(&self.metadata()?)?;
        // Some network file systems have no locks. The save is good without one.
        let lock = if lock && try_lock(&self).is_ok() { Some(self as Lock) } else { None };
        Ok((stat, lock))
    }
}

impl Files for Linux {
    fn now(&self) -> SystemTime {
        SystemTime::now()
    }

    fn stat(&self, path: &Path) -> io::Result<Stat> {
        about(&fs::symlink_metadata(path)?)
    }

    fn list(&self, folder: &Path) -> io::Result<Vec<OsString>> {
        let mut names = fs::read_dir(folder)?.map(|entry| Ok(entry?.file_name())).collect::<io::Result<Vec<_>>>()?;
        names.sort();
        Ok(names)
    }

    fn read(&self, path: &Path) -> io::Result<Vec<u8>> {
        fs::read(path)
    }

    fn holds(&self, path: &Path, bytes: &[u8]) -> io::Result<bool> {
        let (mut file, mut left) = (File::open(path)?, bytes);
        let mut block = vec![0; 1 << 20];
        loop {
            let count = io::Read::read(&mut file, &mut block)?;
            if count == 0 {
                return Ok(left.is_empty());
            }
            match left.strip_prefix(&block[..count]) {
                Some(rest) => left = rest,
                None => return Ok(false),
            }
        }
    }

    fn create(&self, path: &Path, like: Option<&Stat>) -> io::Result<Box<dyn NewFile>> {
        let mut options = OpenOptions::new();
        options.write(true).create_new(true);
        if like.is_some() {
            options.mode(0o600);
        }
        let file = options.open(path)?;
        if let Some(like) = like {
            let own = file.metadata()?;
            if (own.uid(), own.gid()) != like.owner {
                // Only allowed for some groups. The file is still good when it is refused.
                _ = fchown(&file, Some(like.owner.0), Some(like.owner.1))
                    .or_else(|_| fchown(&file, None, Some(like.owner.1)));
            }
            // FAT has no such rights and may refuse. The save matters more than its rights.
            _ = file.set_permissions(fs::Permissions::from_mode(like.mode));
        }
        Ok(Box::new(file))
    }

    fn copy(&self, from: &Path, to: &Path) -> io::Result<()> {
        let mut from = File::open(from)?;
        let mut to = OpenOptions::new().write(true).create_new(true).open(to)?;
        // On Linux this ends in copy_file_range, which shares the blocks where the file system can.
        io::copy(&mut from, &mut to)?;
        to.set_modified(from.metadata()?.modified()?)?;
        to.sync_all()
    }

    fn sync_file(&self, path: &Path) -> io::Result<()> {
        File::open(path)?.sync_all()
    }

    fn hold(&self, path: &Path) -> io::Result<Hold> {
        Ok(Box::new(File::open(path)?))
    }

    fn rename(&self, from: &Path, to: &Path) -> io::Result<()> {
        fs::rename(from, to)
    }

    fn link(&self, from: &Path, to: &Path) -> io::Result<()> {
        fs::hard_link(from, to)
    }

    fn remove(&self, path: &Path) -> io::Result<()> {
        fs::remove_file(path)
    }

    fn make_folder(&self, path: &Path) -> io::Result<()> {
        fs::create_dir(path)
    }

    fn remove_folder(&self, path: &Path) -> io::Result<()> {
        fs::remove_dir(path)
    }

    fn sync_folder(&self, path: &Path) -> io::Result<()> {
        match File::open(path)?.sync_all() {
            // Some network and FUSE file systems have no such call for folders. More cannot be done there.
            Err(error)
                if error.kind() == io::ErrorKind::Unsupported
                    || matches!(error.raw_os_error(), Some(EINVAL | EBADF)) =>
            {
                Ok(())
            }
            other => other,
        }
    }

    fn may_write(&self, path: &Path) -> io::Result<()> {
        OpenOptions::new().write(true).open(path).map(drop)
    }

    fn real_path(&self, path: &Path) -> io::Result<PathBuf> {
        fs::canonicalize(path)
    }

    fn lock(&self, path: &Path, create: bool) -> io::Result<(Lock, Stat)> {
        let file = if create {
            OpenOptions::new().write(true).create(true).truncate(false).open(path)?
        } else {
            File::open(path)?
        };
        try_lock(&file)?;
        let stat = about(&file.metadata()?)?;
        Ok((Box::new(file), stat))
    }
}
