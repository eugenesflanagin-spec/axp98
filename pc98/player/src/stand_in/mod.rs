// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Small replacements for three crates that are written at the same time as this program. Each has the names and the
//! functions of the crate that takes its place, as far as `pc98play` uses them:
//!
//! | Here | Later | What is missing here |
//! |---|---|---|
//! | [`panel`] | `pc98-panel` | Japanese texts, settings pages, disks named on the screen |
//! | [`store`] | `pc98-store` | history by itself, files changed by others, locks |
//! | [`media`] | `pc98-media` | every form of image that the engine does not read itself |
//!
//! To change over, the crate goes into `Cargo.toml` and the line in `main.rs` that names the module here is replaced.

pub mod media;
pub mod panel;
pub mod store;
