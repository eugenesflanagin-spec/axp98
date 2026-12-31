// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Which engine runs the titles. This is the only place that names one.

use pc98_contract::{engine::Build, pattern};

/// The engine. Until the real one is there, the test-pattern engine of the contract: a moving picture, a tone, and
/// drives that work, so that everything around the engine can be used and tested.
pub const BUILD: Build = pattern::build;
