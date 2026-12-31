// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Stands in for the crate `pc98-store`: files are written safely, but there is no history by itself. Someone can put
//! files into `history/<number and name>/media`, and `go_back` takes them from there.

use std::{
    ffi::OsStr,
    fmt,
    fs::{self, File, OpenOptions},
    io::{self, Write},
    os::unix::fs::{OpenOptionsExt, PermissionsExt},
    path::{Component, Path, PathBuf},
};

use pc98_contract::job::Saves;

/// Why something could not be saved.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SaveError {
    /// One sentence for a person, without a path.
    pub reason: String,
}

impl SaveError {
    fn new(reason: &str) -> Self {
        Self { reason: reason.into() }
    }
}

impl From<io::Error> for SaveError {
    fn from(error: io::Error) -> Self {
        let reason = match error.kind() {
            io::ErrorKind::StorageFull => "The disk is full.".into(),
            io::ErrorKind::QuotaExceeded => "Your share of this disk is used up.".into(),
            io::ErrorKind::PermissionDenied => "The folder may not be written.".into(),
            io::ErrorKind::ReadOnlyFilesystem => "This place can only be read.".into(),
            io::ErrorKind::NotFound => "The folder is gone.".into(),
            _ => error.to_string(),
        };
        Self { reason }
    }
}

impl fmt::Display for SaveError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        out.write_str(&self.reason)
    }
}

/// How a [`Store`] works.
#[derive(Debug, Clone, Copy)]
pub struct Options {
    /// From the job. With [`Saves::Copy`] only files below the title's folder are written.
    pub saves: Saves,
    /// Seconds that local time is ahead of UTC, for the names of sessions.
    #[expect(dead_code, reason = "only the real store makes sessions")]
    pub utc_offset: Option<i32>,
    /// How many sessions are kept.
    #[expect(dead_code, reason = "as above")]
    pub limits: Limits,
}

/// The real store has numbers here.
#[derive(Debug, Clone, Copy, Default)]
pub struct Limits;

impl Default for Options {
    fn default() -> Self {
        Self { saves: Saves::Copy, utc_offset: None, limits: Limits }
    }
}

/// What a save did besides saving. Nothing of this happens here.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Saved {
    /// The former state could not be kept, for this reason.
    pub not_kept: Option<SaveError>,
    /// Another program had changed the file. Its version is in the history.
    pub changed_outside: bool,
}

/// An earlier session.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Session {
    /// The name of its folder.
    pub name: String,
    /// The files that were changed in it.
    pub copies: Vec<Copy>,
}

/// An earlier state of a file.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Copy {
    /// The file that it belongs to.
    pub of: PathBuf,
}

/// The saves of one title.
pub struct Store {
    title: PathBuf,
    options: Options,
}

impl Store {
    /// Opens the folder of a title.
    pub fn open(title: &Path, options: Options) -> Result<Self, SaveError> {
        let title = title.canonicalize().map_err(|_| SaveError::new("The folder of the title is not there."))?;
        Ok(Self { title, options })
    }

    /// Writes an image to its file. The file always has either the old or the new content, never a part of it.
    pub fn save(&mut self, file: &Path, bytes: &[u8]) -> Result<Saved, SaveError> {
        // Behind a link lies the real file, and the link has to stay.
        let file = file.canonicalize()?;
        if self.options.saves == Saves::Copy && !file.starts_with(&self.title) {
            return Err(SaveError::new("This disk does not lie in the folder of the title, so it is not changed."));
        }
        let meta = fs::metadata(&file)?;
        if meta.permissions().readonly() {
            return Err(SaveError::new("The file is write-protected."));
        }
        let folder = file.parent().ok_or_else(|| SaveError::new("The folder is gone."))?;
        let temporary = Self::write_beside(folder, bytes, meta.permissions().mode() & 0o777)?;
        let result = fs::rename(&temporary, &file).and_then(|()| File::open(folder)?.sync_all());
        if result.is_err() {
            _ = fs::remove_file(&temporary);
        }
        Ok(result.map(|()| Saved::default())?)
    }

    fn write_beside(folder: &Path, bytes: &[u8], mode: u32) -> io::Result<PathBuf> {
        let path = folder.join(format!(".pc98play-{}.tmp", std::process::id()));
        _ = fs::remove_file(&path);
        let mut file = OpenOptions::new().write(true).create_new(true).mode(mode).open(&path)?;
        let result = file.write_all(bytes).and_then(|()| file.sync_all());
        if let Err(error) = result {
            _ = fs::remove_file(&path);
            return Err(error);
        }
        Ok(path)
    }

    /// Makes a new file in `media`. If the name is taken, the file gets a number. Nothing is ever replaced.
    pub fn add(&mut self, name: &OsStr, bytes: &[u8]) -> Result<PathBuf, SaveError> {
        if !matches!(Path::new(name).components().collect::<Vec<_>>()[..], [Component::Normal(_)]) {
            return Err(SaveError::new("This cannot be the name of a file."));
        }
        let folder = self.title.join("media");
        fs::create_dir_all(&folder)?;
        let temporary = Self::write_beside(&folder, bytes, 0o600)?;
        let (stem, ending) = (Path::new(name).file_stem().unwrap_or(name), Path::new(name).extension());
        let result = (1..1000).find_map(|number| {
            let mut numbered = stem.to_owned();
            if number > 1 {
                numbered.push(format!(" ({number})"));
            }
            if let Some(ending) = ending {
                numbered.push(".");
                numbered.push(ending);
            }
            let path = folder.join(numbered);
            match fs::hard_link(&temporary, &path) {
                Err(error) if error.kind() == io::ErrorKind::AlreadyExists => None,
                other => Some(other.map(|()| path)),
            }
        });
        _ = fs::remove_file(&temporary);
        Ok(result.unwrap_or_else(|| Err(io::ErrorKind::AlreadyExists.into()))?)
    }

    /// The earlier sessions, the oldest first. Their names begin with a number.
    pub fn sessions(&self) -> Result<Vec<Session>, SaveError> {
        let folders = fs::read_dir(self.title.join("history")).into_iter().flatten().flatten();
        let mut sessions: Vec<_> = folders
            .filter_map(|entry| {
                let name = entry.file_name().into_string().ok().filter(|name| number(name).is_some())?;
                let files = fs::read_dir(entry.path().join("media")).ok()?.flatten();
                let copies = files.map(|file| Copy { of: self.title.join("media").join(file.file_name()) }).collect();
                Some(Session { name, copies })
            })
            .collect();
        sessions.sort_by_key(|session| number(&session.name));
        Ok(sessions)
    }

    /// The session to which someone went back when the program was stopped in the middle. This is not noticed here.
    pub fn unfinished(&self) -> Option<Session> {
        None
    }

    /// Puts the files of an earlier session back into `media`. What is there now becomes a session first.
    pub fn go_back(&mut self, session: &str) -> Result<(), SaveError> {
        let sessions = self.sessions()?;
        let Some(wanted) = sessions.iter().find(|known| known.name == session) else {
            return Err(SaveError::new("There is no such earlier session."));
        };
        let history = self.title.join("history");
        let last = sessions.last().and_then(|session| number(&session.name)).unwrap_or(0);
        let before = history.join(format!("{:04} before going back", last + 1)).join("media");
        fs::create_dir_all(&before)?;
        let files: Vec<_> = wanted.copies.iter().map(|copy| &copy.of).filter(|file| file.is_file()).collect();
        for file in &files {
            fs::copy(file, before.join(file.file_name().unwrap_or_default()))?;
        }
        for file in files {
            let old = history.join(session).join("media").join(file.file_name().unwrap_or_default());
            self.save(file, &fs::read(old)?)?;
        }
        Ok(())
    }
}

/// The number at the beginning of the name of a session.
fn number(name: &str) -> Option<u32> {
    name.split(' ').next()?.parse().ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Folder(PathBuf);

    impl Folder {
        fn new(name: &str) -> Self {
            let path = std::env::temp_dir().join(format!("pc98play-store-{}-{name}", std::process::id()));
            _ = fs::remove_dir_all(&path);
            fs::create_dir_all(path.join("media")).unwrap();
            Self(path.canonicalize().unwrap())
        }
    }

    impl Drop for Folder {
        fn drop(&mut self) {
            _ = fs::remove_dir_all(&self.0);
        }
    }

    fn names(folder: &Path) -> Vec<String> {
        let mut names: Vec<_> =
            fs::read_dir(folder).unwrap().map(|entry| entry.unwrap().file_name().into_string().unwrap()).collect();
        names.sort();
        names
    }

    #[test]
    fn a_save_replaces_the_whole_file() {
        let folder = Folder::new("save");
        let file = folder.0.join("media/a.hdm");
        fs::write(&file, b"old").unwrap();
        let mut store = Store::open(&folder.0, Options { saves: Saves::Copy, ..Options::default() }).unwrap();
        store.save(&file, b"new one").unwrap();
        assert_eq!(fs::read(&file).unwrap(), b"new one");
        assert_eq!(names(&folder.0.join("media")), ["a.hdm"]);
    }

    #[test]
    fn the_users_own_file_stays_as_it_is() {
        let (folder, other) = (Folder::new("own"), Folder::new("other"));
        let file = other.0.join("media/own.hdm");
        fs::write(&file, b"original").unwrap();
        // Also through a link that lies in the folder of the title.
        let link = folder.0.join("media/link.hdm");
        std::os::unix::fs::symlink(&file, &link).unwrap();
        let mut store = Store::open(&folder.0, Options { saves: Saves::Copy, ..Options::default() }).unwrap();
        assert!(store.save(&file, b"changed").is_err());
        assert!(store.save(&link, b"changed").is_err());
        assert_eq!(fs::read(&file).unwrap(), b"original");
        let mut store = Store::open(&folder.0, Options { saves: Saves::Original, ..Options::default() }).unwrap();
        store.save(&file, b"changed").unwrap();
        assert_eq!(fs::read(&file).unwrap(), b"changed");
    }

    #[test]
    fn new_files_replace_nothing() {
        let folder = Folder::new("add");
        let mut store = Store::open(&folder.0, Options { saves: Saves::Copy, ..Options::default() }).unwrap();
        let first = store.add("User disk.hdm".as_ref(), b"1").unwrap();
        let second = store.add("User disk.hdm".as_ref(), b"2").unwrap();
        assert_ne!(first, second);
        assert_eq!(names(&folder.0.join("media")), ["User disk (2).hdm", "User disk.hdm"]);
        for bad in ["", ".", "..", "a/b", "/a"] {
            assert!(store.add(bad.as_ref(), b"3").is_err(), "{bad}");
        }
    }

    #[test]
    fn going_back_keeps_the_present_state() {
        let folder = Folder::new("back");
        let file = folder.0.join("media/a.hdm");
        fs::write(&file, b"now").unwrap();
        fs::create_dir_all(folder.0.join("history/0004 monday/media")).unwrap();
        fs::write(folder.0.join("history/0004 monday/media/a.hdm"), b"then").unwrap();
        let mut store = Store::open(&folder.0, Options::default()).unwrap();
        assert!(store.go_back("0005 tuesday").is_err());
        store.go_back("0004 monday").unwrap();
        assert_eq!(fs::read(&file).unwrap(), b"then");
        store.go_back("0005 before going back").unwrap();
        assert_eq!(fs::read(&file).unwrap(), b"now");
        let names: Vec<_> = store.sessions().unwrap().into_iter().map(|session| session.name).collect();
        assert_eq!(names, ["0004 monday", "0005 before going back", "0006 before going back"]);
    }
}
