// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! What the parts of the PC-98 half of axp98 agree on. `README.md` in this folder is the introduction.
//!
//! | Interface | Here | File form |
//! |---|---|---|
//! | I1 engine | [`engine`], and [`pattern`], an engine for tests | - |
//! | I2 job | [`job`] | `job.schema.json` |
//! | I3 control, events, questions | [`control`] | `control.schema.json` |
//! | I4 manifest of a title | only `pc98run` reads and writes it | `manifest.schema.json` |
//! | I5 font, drums, ROM pieces | [`roms`], [`text::Font`] | `assets.md`, `piece.schema.json` |

pub mod control;
pub mod engine;
pub mod form;
pub mod job;
pub mod json;
pub mod keys;
pub mod pattern;
pub mod roms;
pub mod sha256;
pub mod text;
