// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Why something cannot be used.

use std::fmt;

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

    pub(crate) fn file(what: impl fmt::Display, error: &std::io::Error) -> Self {
        Self::new(Kind::File, format!("{what}: {error}"))
    }
}

impl fmt::Display for MediaError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        out.write_str(&self.reason)
    }
}

impl std::error::Error for MediaError {}
