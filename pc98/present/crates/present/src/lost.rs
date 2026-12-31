// Copyright (C) 2026 by Eugene Flanagin. Licensed under BSD-3-Clause; see ../../../LICENSE.

//! The connection to the desktop breaks: the X server or the Wayland compositor has crashed, or it has ended before its
//! programs when the user logs out.
//!
//! A window cannot come back from that, but a program may have something to save. Without this file it could not. Xlib
//! ends the whole program from inside of the next call, in whatever thread that is. With Wayland, SDL 3.4 sends an
//! event, but while it waits for the monitor to show a picture of OpenGL it can wait for ever and never send it. So a
//! thread of its own looks at the connection.

use std::{
    ffi::{CStr, c_int, c_short, c_ulong, c_void},
    io::{PipeReader, PipeWriter, pipe},
    os::fd::{AsRawFd, BorrowedFd, OwnedFd},
    sync::OnceLock,
    thread::JoinHandle,
};

use sdl3::{Error, video::Window};

use crate::wayland::{RTLD_NOW, dlopen, dlsym};

#[repr(C)]
struct PollFd {
    fd: c_int,
    events: c_short,
    revents: c_short,
}

unsafe extern "C" {
    fn poll(places: *mut PollFd, count: c_ulong, milliseconds: c_int) -> c_int;
}

/// The other side sends nothing any more. That the connection is closed or broken is always told.
const POLLRDHUP: c_short = 0x2000;

/// A handler of Xlib for broken connections. It must not return; when it does, Xlib ends the program.
type Handler = unsafe extern "C" fn(*mut c_void) -> c_int;

static WORK: OnceLock<fn()> = OnceLock::new();

unsafe extern "C" fn broken(_display: *mut c_void) -> c_int {
    if let Some(work) = WORK.get() {
        work();
    }
    0
}

/// Looks for a function in a library that SDL has loaded already.
fn find(library: &CStr, name: &CStr) -> Result<*mut c_void, Error> {
    // Safety: both are C strings. The library is never closed.
    let found = unsafe {
        let library = dlopen(library.as_ptr(), RTLD_NOW);
        if library.is_null() { std::ptr::null_mut() } else { dlsym(library, name.as_ptr()) }
    };
    if found.is_null() { Err(Error(format!("{} is not there", name.to_string_lossy()))) } else { Ok(found) }
}

/// The connection of this window as a file of our own, so that it stays valid when SDL closes its one.
fn connection(library: &CStr, name: &CStr, display: *mut c_void) -> Result<OwnedFd, Error> {
    let function = find(library, name)?;
    // Safety: `XConnectionNumber` and `wl_display_get_fd` have this form and only read a number of the display, which
    // is that of an open window. SDL has the file open during this call.
    let copy = unsafe {
        let number = std::mem::transmute::<*mut c_void, unsafe extern "C" fn(*mut c_void) -> c_int>(function);
        BorrowedFd::borrow_raw(number(display)).try_clone_to_owned()
    };
    copy.map_err(|error| Error(error.to_string()))
}

/// Waits until the other side of a connection is gone: true. False when nobody wants to know it any more.
fn wait(connection: &OwnedFd, stop: &PipeReader) -> bool {
    let place = |fd, events| PollFd { fd, events, revents: 0 };
    let mut places = [place(connection.as_raw_fd(), POLLRDHUP), place(stop.as_raw_fd(), 0)];
    // Safety: two valid places. A signal can end the waiting before its time.
    while unsafe { poll(places.as_mut_ptr(), 2, -1) } <= 0 {}
    places[1].revents == 0
}

/// Looks at the connection until it is dropped. That must be before the window closes: SDL ends the connection then,
/// and that looks the same from here.
#[derive(Debug)]
#[must_use]
pub struct Watch(Option<(PipeWriter, JoinHandle<()>)>);

impl Drop for Watch {
    fn drop(&mut self) {
        if let Some((stop, thread)) = self.0.take() {
            drop(stop);
            // If the work has begun, it ends the program, and this waits for that.
            _ = thread.join();
        }
    }
}

/// Does `work` when the connection to the desktop breaks, once for each thread that finds out: a thread that waits for
/// it, and with X11 also every other thread, in the middle of a call of SDL. So `work` must end the program, or not
/// return. A window that belongs to no desktop needs nothing of this. Only the first `work` of a program counts.
pub fn when_lost(window: &Window, work: fn()) -> Result<Watch, Error> {
    let connection = if let Some((display, _)) = window.wayland() {
        connection(c"libwayland-client.so.0", c"wl_display_get_fd", display)?
    } else if let Some(display) = window.x11() {
        let function = find(c"libX11.so.6", c"XSetIOErrorHandler")?;
        _ = WORK.set(work);
        // Safety: the function has this form in every version of Xlib. It is for all connections of the program: SDL
        // has a second one, which other threads use to wake the one that waits for events.
        unsafe {
            let set =
                std::mem::transmute::<*mut c_void, unsafe extern "C" fn(Option<Handler>) -> *mut c_void>(function);
            set(Some(broken));
        }
        connection(c"libX11.so.6", c"XConnectionNumber", display)?
    } else {
        return Ok(Watch(None));
    };
    let start = || {
        let (stopped, stop) = pipe()?;
        let thread = std::thread::Builder::new().name("desktop".into()).spawn(move || {
            if wait(&connection, &stopped) {
                work();
            }
        })?;
        Ok(Watch(Some((stop, thread))))
    };
    start().map_err(|error: std::io::Error| Error(error.to_string()))
}

#[cfg(test)]
mod tests {
    use std::{os::unix::net::UnixStream, sync::mpsc::channel, time::Duration};

    use super::*;

    #[test]
    fn the_other_side_is_gone() {
        let (ours, theirs) = UnixStream::pair().unwrap();
        let ours = OwnedFd::from(ours);
        let (tell, told) = channel();
        let (stopped, _stop) = pipe().unwrap();
        std::thread::spawn(move || tell.send(wait(&ours, &stopped)).unwrap());
        // Something to read is nothing special.
        std::io::Write::write_all(&mut &theirs, b"event").unwrap();
        assert!(told.recv_timeout(Duration::from_millis(200)).is_err());
        drop(theirs);
        assert!(told.recv_timeout(Duration::from_secs(5)).unwrap());
    }

    #[test]
    fn the_watch_ends_before_the_window() {
        let (ours, theirs) = UnixStream::pair().unwrap();
        let (stopped, stop) = pipe().unwrap();
        let connection = OwnedFd::from(ours.try_clone().unwrap());
        let thread = std::thread::spawn(move || assert!(!wait(&connection, &stopped)));
        drop(Watch(Some((stop, thread))));
        // As Xlib does it: this ends the connection for every copy of the file.
        ours.shutdown(std::net::Shutdown::Both).unwrap();
        drop(theirs);
    }
}
