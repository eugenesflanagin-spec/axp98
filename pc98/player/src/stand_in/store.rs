// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Stands in for the crate `pc98-store`: files are written safely, but there is no history by itself. Someone can put
//! files into `history/<name>/`, and `go_back` takes them from there.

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
    pub fn save(&mut self, file: &Path, bytes: &[u8]) -> Result<(), SaveError> {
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
        Ok(result?)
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

    /// The names of the earlier sessions, the oldest first.
    pub fn sessions(&self) -> Vec<String> {
        let folders = fs::read_dir(self.title.join("history")).into_iter().flatten().flatten();
        let mut names: Vec<_> = folders
            .filter(|entry| entry.file_type().is_ok_and(|kind| kind.is_dir()))
            .filter_map(|entry| entry.file_name().into_string().ok())
            .collect();
        names.sort();
        names
    }

    /// Puts the files of an earlier session back into `media`. What is there now becomes a session first.
    pub fn go_back(&mut self, session: &str) -> Result<(), SaveError> {
        if !self.sessions().iter().any(|name| name == session) {
            return Err(SaveError::new("There is no such earlier session."));
        }
        let (history, media) = (self.title.join("history"), self.title.join("media"));
        let files: Vec<PathBuf> = fs::read_dir(history.join(session))?
            .flatten()
            .map(|entry| entry.path())
            .filter(|path| path.is_file() && media.join(path.file_name().unwrap_or_default()).is_file())
            .collect();
        let before = (1..).map(|number| history.join(format!("before-{session}-{number}"))).find(|path| !path.exists());
        let before = before.expect("there is always a free number");
        fs::create_dir(&before)?;
        for file in &files {
            let name = file.file_name().unwrap_or_default();
            fs::copy(media.join(name), before.join(name))?;
        }
        for file in &files {
            self.save(&media.join(file.file_name().unwrap_or_default()), &fs::read(file)?)?;
        }
        Ok(())
    }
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
        let mut store = Store::open(&folder.0, Options { saves: Saves::Copy }).unwrap();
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
        let mut store = Store::open(&folder.0, Options { saves: Saves::Copy }).unwrap();
        assert!(store.save(&file, b"changed").is_err());
        assert!(store.save(&link, b"changed").is_err());
        assert_eq!(fs::read(&file).unwrap(), b"original");
        let mut store = Store::open(&folder.0, Options { saves: Saves::Original }).unwrap();
        store.save(&file, b"changed").unwrap();
        assert_eq!(fs::read(&file).unwrap(), b"changed");
    }

    #[test]
    fn new_files_replace_nothing() {
        let folder = Folder::new("add");
        let mut store = Store::open(&folder.0, Options { saves: Saves::Copy }).unwrap();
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
        fs::create_dir_all(folder.0.join("history/monday")).unwrap();
        fs::write(folder.0.join("history/monday/a.hdm"), b"then").unwrap();
        let mut store = Store::open(&folder.0, Options { saves: Saves::Copy }).unwrap();
        assert!(store.go_back("tuesday").is_err());
        store.go_back("monday").unwrap();
        assert_eq!(fs::read(&file).unwrap(), b"then");
        store.go_back("before-monday-1").unwrap();
        assert_eq!(fs::read(&file).unwrap(), b"now");
    }
}
