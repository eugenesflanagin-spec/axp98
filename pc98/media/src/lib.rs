// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Disk images, patches and a hard disk made from a folder.
//!
//! - [`Image`] opens every form of a disk image that PC-98 programs come in and turns it into one that an engine
//!   reads.
//! - [`volume`] makes a hard disk from a folder and brings changed files back into it.
//! - [`patch`] applies IPS and BPS patches to a copy.
//! - [`sjis`] is the one table between Unicode and Shift-JIS.
//!
//! Every file is treated as if somebody had made it to do harm. Whatever is in it, the answer is a value or a
//! [`MediaError`] with one plain sentence. Nothing here changes an image that it opened.

mod bytes;
// mod crc32;
mod error;
// pub mod fat;
pub mod floppy;
mod forms;
pub mod hard_disk;
// pub mod names;
mod open;
// pub mod patch;
pub mod sjis;
// pub mod volume;

pub use error::{Kind, MediaError, Result};
pub use open::{Form, Image, NewFloppy};
