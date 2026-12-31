// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The desktop goes away under the window: it has crashed, or it has ended before its programs when the user logs out.
//!
//! The thread that finds out does the last work and ends the program. That can be any thread, in the middle of a call
//! of SDL, and the main thread may never come back from such a call. So nothing here waits for the main thread, and the
//! thread of the machine, which has to save, must not be the one that finds out: see [`mail`](crate::mail).

use std::{
    panic::{AssertUnwindSafe, catch_unwind},
    sync::{Mutex, MutexGuard, PoisonError},
};

use pc98_contract::control::exit;

use crate::system;

type Work = Box<dyn FnOnce() -> u8 + Send>;

enum Plan {
    /// There is nothing to do yet.
    Nothing,
    Work(Work),
    /// A thread does the work. It ends the program.
    UnderWay,
}

static PLAN: Mutex<Plan> = Mutex::new(Plan::Nothing);

fn plan() -> MutexGuard<'static, Plan> {
    PLAN.lock().unwrap_or_else(PoisonError::into_inner)
}

fn wait_for_the_end() -> ! {
    loop {
        std::thread::park();
    }
}

/// From now on this is the last work, and the program ends with the code that it returns. When another thread is doing
/// the last work already, this does not return, so that the program does not end too early.
pub fn when_lost(work: impl FnOnce() -> u8 + Send + 'static) {
    let mut plan = plan();
    if matches!(*plan, Plan::UnderWay) {
        drop(plan);
        wait_for_the_end();
    }
    let before = std::mem::replace(&mut *plan, Plan::Work(Box::new(work)));
    drop(plan);
    drop(before);
}

/// The desktop is gone. Never returns.
pub fn lost() {
    let plan = std::mem::replace(&mut *plan(), Plan::UnderWay);
    let work = match plan {
        Plan::UnderWay => wait_for_the_end(),
        Plan::Nothing => None,
        Plan::Work(work) => Some(work),
    };
    eprintln!("pc98play: The connection to the desktop is broken.");
    let code = work.and_then(|work| catch_unwind(AssertUnwindSafe(work)).ok());
    system::end_at_once(code.unwrap_or(exit::FAILED))
}
