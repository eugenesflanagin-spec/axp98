// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Why something cannot be used.

use std::{fmt, io};

/// The result of nearly every function here.
pub type Result<T> = std::result::Result<T, MediaError>;

/// What went wrong, for the program.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Kind {
    /// The file is no disk image, or no patch.
    Unknown,
    /// We know what it is, but nothing here can read it.
    Unsupported,
    /// The file is cut short, or its parts contradict each other.
    Damaged,
    /// It is, or would become, larger than anything of its kind.
    TooLarge,
    /// A patch that was made for another file.
    WrongFile,
    /// The computer could not read or write a file.
    File,
}

/// The kind of the fault and one sentence in English for a person. It holds no path, only names inside a folder.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MediaError {
    /// For the program.
    pub kind: Kind,
    /// For a person.
    pub reason: String,
}

impl MediaError {
    /// Makes an error.
    pub fn new(kind: Kind, reason: impl Into<String>) -> Self {
        Self { kind, reason: reason.into() }
    }

    pub(crate) fn damaged(reason: impl Into<String>) -> Self {
        Self::new(Kind::Damaged, reason)
    }

    /// Makes an error for a file that the computer could not read or write. `what` is the beginning of the sentence,
    /// for example "the image cannot be read".
    pub fn file(what: impl fmt::Display, error: &io::Error) -> Self {
        Self::new(Kind::File, format!("{what}: {}", in_words(error)))
    }
}

/// Why the computer could not read or write a file, for a person.
pub(crate) fn in_words(error: &io::Error) -> String {
    use io::ErrorKind as Fault;
    let known = match error.kind() {
        Fault::NotFound => "it is not there",
        Fault::PermissionDenied => "you do not have the right to do this",
        Fault::AlreadyExists => "a file with this name is already there",
        Fault::StorageFull | Fault::QuotaExceeded => "there is no room left",
        Fault::ReadOnlyFilesystem => "this place can only be read",
        Fault::IsADirectory => "it is a folder",
        Fault::NotADirectory => "a file is where a folder should be",
        Fault::CrossesDevices => "the two folders are not on the same file system",
        // The words of the system, without its number.
        _ => return error.to_string().split(" (os error").next().unwrap_or_default().to_owned(),
    };
    known.to_owned()
}

impl fmt::Display for MediaError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        out.write_str(&self.reason)
    }
}

impl std::error::Error for MediaError {}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn faults_of_the_computer_in_words() {
        // The numbers of Linux: not there, not allowed, already there, no folder, no room, too many links.
        for (number, wanted) in [
            (2, "it is not there"),
            (13, "you do not have the right to do this"),
            (17, "a file with this name is already there"),
            (20, "a file is where a folder should be"),
            (28, "there is no room left"),
            (40, "Too many levels of symbolic links"),
        ] {
            assert_eq!(in_words(&io::Error::from_raw_os_error(number)), wanted);
        }
        assert_eq!(MediaError::file("it failed", &io::Error::other("a reason")).reason, "it failed: a reason");
    }
}
