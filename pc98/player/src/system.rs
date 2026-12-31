// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The few calls to the system that Rust's library does not have.
#![allow(unsafe_code)]

use std::{
    ffi::{c_int, c_long, c_short, c_ulong},
    os::{fd::AsRawFd, unix::net::UnixStream},
    sync::atomic::{AtomicU32, Ordering},
    time::{SystemTime, UNIX_EPOCH},
};

#[repr(C)]
struct PollFd {
    fd: c_int,
    events: c_short,
    revents: c_short,
}

/// Room for 1,024 processors, the size of `cpu_set_t`.
type Processors = [u64; 16];

/// `struct tm` of the C libraries on Linux.
#[repr(C)]
#[derive(Default)]
struct Calendar {
    /// Second, minute, hour, day, month, year, day of the week, day of the year, summer time.
    parts: [c_int; 9],
    seconds_east: c_long,
    zone: usize,
}

unsafe extern "C" {
    fn localtime_r(time: *const i64, calendar: *mut Calendar) -> *mut Calendar;
    fn signal(number: c_int, handler: usize) -> usize;
    fn poll(places: *mut PollFd, count: c_ulong, milliseconds: c_int) -> c_int;
    fn umask(mask: u32) -> u32;
    fn sched_getaffinity(process: c_int, size: usize, processors: *mut Processors) -> c_int;
    fn sched_setaffinity(process: c_int, size: usize, processors: *const Processors) -> c_int;
    fn _exit(code: c_int) -> !;
}

const SIGHUP: c_int = 1;
const SIGINT: c_int = 2;
const SIGTERM: c_int = 15;
const POLLERR: c_short = 8;
const POLLHUP: c_short = 16;

static SIGNALS: AtomicU32 = AtomicU32::new(0);

extern "C" fn count(_number: c_int) {
    SIGNALS.fetch_add(1, Ordering::Relaxed);
}

/// From now on the signals that ask a program to end are counted and do nothing else.
pub fn catch_signals() {
    for number in [SIGHUP, SIGINT, SIGTERM] {
        // Safety: the handler only changes an atomic number, which is allowed in a signal handler.
        unsafe { signal(number, count as extern "C" fn(c_int) as usize) };
    }
}

/// How many signals have come.
pub fn signals() -> u32 {
    SIGNALS.load(Ordering::Relaxed)
}

/// Ends the program without the work that libraries do at the end. They could wait for a desktop that is gone.
pub fn end_at_once(code: u8) -> ! {
    // Safety: the call has no conditions.
    unsafe { _exit(code.into()) }
}

/// True when the other side has closed the connection completely, so that nobody can read an answer.
pub fn is_closed(stream: &UnixStream) -> bool {
    let mut place = PollFd { fd: stream.as_raw_fd(), events: 0, revents: 0 };
    // Safety: one valid place, and no waiting.
    let count = unsafe { poll(&raw mut place, 1, 0) };
    count > 0 && place.revents & (POLLHUP | POLLERR) != 0
}

/// Does something while new files are for this user only. Must be called before other threads make files.
pub fn for_this_user_only<T>(work: impl FnOnce() -> T) -> T {
    // Safety: the call only exchanges a number of the process.
    let before = unsafe { umask(0o177) };
    let result = work();
    // Safety: as above.
    unsafe { umask(before) };
    result
}

/// How many seconds the clock of the user is ahead of UTC at this time.
pub fn seconds_ahead_of_utc(time: SystemTime) -> Option<i32> {
    let time = i64::try_from(time.duration_since(UNIX_EPOCH).ok()?.as_secs()).ok()?;
    let mut calendar = Calendar::default();
    // Safety: both places are valid. The function reads the time zone of the user and writes only to `calendar`.
    let result = unsafe { localtime_r(&raw const time, &raw mut calendar) };
    if result.is_null() { None } else { calendar.seconds_east.try_into().ok() }
}

/// Keeps the program, with all threads that it starts later, on so many processors.
pub fn limit_processors(number: u32) {
    let mut allowed: Processors = [0; 16];
    // Safety: the size is that of the place.
    if unsafe { sched_getaffinity(0, size_of::<Processors>(), &raw mut allowed) } < 0 {
        return;
    }
    let chosen = first(allowed, number);
    // Safety: as above.
    unsafe { sched_setaffinity(0, size_of::<Processors>(), &raw const chosen) };
}

/// The first processors of a set.
fn first(allowed: Processors, number: u32) -> Processors {
    let mut left = number.max(1);
    allowed.map(|word| {
        (0..64).map(|bit| word & (1 << bit)).filter(|bit| *bit != 0).fold(0, |chosen, bit| {
            if left == 0 {
                return chosen;
            }
            left -= 1;
            chosen | bit
        })
    })
}

/// The words of an error of the system for a person: without the number that Rust adds.
pub fn words(error: impl std::fmt::Display) -> String {
    let text = error.to_string();
    let end = text.rfind(" (os error ").filter(|_| text.ends_with(')'));
    text[..end.unwrap_or(text.len())].to_owned()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_first_processors() {
        let mut allowed = [0; 16];
        allowed[0] = 0b1011_0000;
        allowed[2] = 0b11;
        let mut wanted = [0; 16];
        wanted[0] = 0b1_0000;
        assert_eq!(first(allowed, 1), wanted);
        wanted[0] = 0b1011_0000;
        wanted[2] = 0b1;
        assert_eq!(first(allowed, 4), wanted);
        assert_eq!(first(allowed, 100), allowed);
    }

    #[test]
    fn a_closed_connection_is_seen() {
        let (ours, theirs) = UnixStream::pair().unwrap();
        assert!(!is_closed(&ours));
        // Only one half: the other side still wants to read.
        theirs.shutdown(std::net::Shutdown::Write).unwrap();
        assert!(!is_closed(&ours));
        drop(theirs);
        assert!(is_closed(&ours));
    }

    #[test]
    fn the_clock_of_the_user() {
        // The same question to another program: summer and winter.
        for seconds in [1_700_000_000, 1_720_000_000] {
            let answer =
                std::process::Command::new("date").arg(format!("--date=@{seconds}")).arg("+%z").output().unwrap();
            let zone: i32 = String::from_utf8(answer.stdout).unwrap().trim().parse().unwrap();
            let expected = (zone / 100 * 60 + zone % 100) * 60;
            let time = UNIX_EPOCH + std::time::Duration::from_secs(seconds);
            assert_eq!(seconds_ahead_of_utc(time), Some(expected));
        }
    }

    #[test]
    fn errors_have_no_numbers() {
        let error = std::io::Error::from_raw_os_error(2);
        assert_eq!(words(&error), "No such file or directory");
        assert_eq!(words("the image is empty (sector 3)"), "the image is empty (sector 3)");
        assert_eq!(words(""), "");
    }
}
