// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Notices that the program is asked to end: SIGTERM (logout, shutdown, `kill`), SIGHUP (its terminal was closed) and
//! SIGINT (Ctrl+C). Without this the program would be gone at once, with everything that was not saved.
//!
//! After a logout the desktop waits some time before it ends a program by force, usually longer than a minute. A save
//! takes a small part of a second.
//!
//! SDL can watch signals too. Whoever uses that instead has to look after SIGHUP himself.

use std::sync::atomic::{AtomicBool, Ordering};

static ASKED: AtomicBool = AtomicBool::new(false);

const SIGNALS: [i32; 3] = [1, 2, 15];

// The standard library has no call for signals, but every Rust program on Linux is linked with the C library, which has.
#[allow(unsafe_code)]
unsafe extern "C" {
    fn signal(number: i32, handler: extern "C" fn(i32)) -> usize;
}

extern "C" fn note(_: i32) {
    ASKED.store(true, Ordering::SeqCst);
}

/// From now on these signals do not end the program; [`asked`] tells that one came.
pub fn watch() {
    for number in SIGNALS {
        // SAFETY: the handler has the right type and only stores into an atomic value, which is allowed in a handler.
        #[allow(unsafe_code)]
        unsafe {
            signal(number, note);
        }
    }
}

/// Has the program been asked to end?
pub fn asked() -> bool {
    ASKED.load(Ordering::SeqCst)
}
