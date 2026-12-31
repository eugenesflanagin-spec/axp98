// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Why something could not be saved.

use std::{fmt, io};

use pc98_contract::form::Word;

/// The kinds of [`SaveError`]. Each has a fixed word, so that a message in another language can be found for it.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Kind {
    /// No room, or the user's quota is used up.
    DiskFull,
    /// The folder may not be written.
    NoPermission,
    /// The file itself may not be written.
    WriteProtected,
    /// The file system was mounted for reading only, or the kernel made it so after an error.
    ReadOnly,
    /// The folder or the file is gone, for example with a stick that was pulled out.
    Missing,
    /// The storage device reported an error.
    DeviceError,
    /// The file system does not allow files of this size.
    TooLarge,
    /// Another program has the title or the disk in use.
    InUse,
    /// Another program changed the file, and its version could not be kept.
    ChangedOutside,
    /// The engine gave an image without any bytes, which is never right.
    EmptyImage,
    /// Something is not saved yet, so this cannot be done now.
    Unsaved,
    /// There is no such earlier session.
    NoSuchSession,
    /// The place is not one where saves may go.
    WrongPlace,
    /// Anything else.
    Other,
}

impl Word for Kind {
    const WORDS: &'static [(&'static str, Self)] = &[
        ("disk-full", Self::DiskFull),
        ("no-permission", Self::NoPermission),
        ("write-protected", Self::WriteProtected),
        ("read-only", Self::ReadOnly),
        ("missing", Self::Missing),
        ("device-error", Self::DeviceError),
        ("too-large", Self::TooLarge),
        ("in-use", Self::InUse),
        ("changed-outside", Self::ChangedOutside),
        ("empty-image", Self::EmptyImage),
        ("unsaved", Self::Unsaved),
        ("no-such-session", Self::NoSuchSession),
        ("wrong-place", Self::WrongPlace),
        ("other", Self::Other),
    ];
}

/// Why something could not be saved. Nothing is lost by it: the file still has its last complete content.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SaveError {
    /// For the program.
    pub kind: Kind,
    /// For a person: one sentence in English without a path.
    pub reason: String,
}

/// The result of everything that touches a save.
pub type Result<T> = std::result::Result<T, SaveError>;

const EIO: i32 = 5;
const ENXIO: i32 = 6;
const ENODEV: i32 = 19;

impl SaveError {
    /// Makes an error.
    pub fn new(kind: Kind, reason: impl Into<String>) -> Self {
        Self { kind, reason: reason.into() }
    }
}

impl From<io::Error> for SaveError {
    fn from(error: io::Error) -> Self {
        use io::ErrorKind as E;
        let (kind, reason) = match error.kind() {
            E::StorageFull => (Kind::DiskFull, "The disk is full."),
            E::QuotaExceeded => (Kind::DiskFull, "Your share of this disk is used up."),
            E::PermissionDenied => (Kind::NoPermission, "You may not write in this folder."),
            E::ReadOnlyFilesystem => (Kind::ReadOnly, "This disk can only be read at the moment."),
            E::NotFound | E::NotADirectory => (Kind::Missing, "The folder or the file is no longer there."),
            E::FileTooLarge => (Kind::TooLarge, "Files of this size are not possible on this disk."),
            E::StaleNetworkFileHandle => (Kind::DeviceError, "The connection to this disk was lost."),
            _ if matches!(error.raw_os_error(), Some(EIO | ENXIO | ENODEV)) => {
                (Kind::DeviceError, "The disk reported an error.")
            }
            _ => return Self::new(Kind::Other, format!("The system says: {error}.")),
        };
        Self::new(kind, reason)
    }
}

impl fmt::Display for SaveError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        out.write_str(&self.reason)
    }
}

impl std::error::Error for SaveError {}
