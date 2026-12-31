// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The saves of a PC-98 title: written so that none is ever lost or half written, with earlier ones to go back to.
//!
//! [`Store`] is the part that writes. [`Writer`] runs it in a thread of its own and knows when it is time to save.
//! [`ending`] notices that the desktop session ends. `README.md` in this folder explains the rules.

pub mod ending;
mod error;
mod files;
mod history;
mod store;
mod writer;

pub use error::{Kind, Result, SaveError};
pub use history::{Copy, Limits, Session, Why};
pub use store::{Options, Returned, Saved, Store, WentBack};
pub use writer::{Moment, News, Outcome, Timing, Writer};

#[cfg(test)]
mod model;
#[cfg(test)]
mod proof;
#[cfg(test)]
mod tests;
