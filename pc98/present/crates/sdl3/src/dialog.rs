// Copyright (C) 2026 by Eugene Flanagin. Licensed under BSD-3-Clause, like the rest of this folder.

//! The desktop's own dialogs: choosing a file, and a plain message.

use std::{
    ffi::{CStr, CString, OsStr, c_char, c_int, c_void},
    os::unix::ffi::{OsStrExt, OsStringExt},
    path::{Path, PathBuf},
};

use sdl3_sys::{
    dialog::{SDL_DialogFileFilter, SDL_ShowOpenFileDialog},
    messagebox::{SDL_MESSAGEBOX_ERROR, SDL_ShowSimpleMessageBox},
};

use crate::{Error, video::Window};

/// What the user chose: a file, nothing (the dialog was closed), or an error of the desktop.
pub type Choice = Result<Option<PathBuf>, Error>;

/// Everything that must live until SDL calls back.
struct Waiting {
    done: Box<dyn FnOnce(Choice) + Send>,
    /// Name and pattern of each filter. The list for SDL points into them.
    _words: Vec<(CString, CString)>,
    filters: Vec<SDL_DialogFileFilter>,
    folder: Option<CString>,
}

/// Asks for a file to open with the dialog of the desktop. The call returns at once; `done` gets the answer later,
/// maybe on another thread. The program must go on taking events.
///
/// A filter is a name for the user and endings such as `d88;hdm`.
pub fn open_file(
    window: &Window,
    filters: &[(&str, &str)],
    folder: Option<&Path>,
    done: impl FnOnce(Choice) + Send + 'static,
) -> Result<(), Error> {
    let word = |text: &[u8]| CString::new(text).map_err(|_| Error("a NUL cannot be in a file dialog".into()));
    let words = filters
        .iter()
        .map(|(name, pattern)| Ok((word(name.as_bytes())?, word(pattern.as_bytes())?)))
        .collect::<Result<Vec<_>, Error>>()?;
    // SDL takes the last part for a file name, unless a slash follows.
    let folder = folder.map(|folder| word(&[folder.as_os_str().as_bytes(), b"/"].concat())).transpose()?;
    let list = words
        .iter()
        .map(|(name, pattern)| SDL_DialogFileFilter { name: name.as_ptr(), pattern: pattern.as_ptr() })
        .collect();
    let waiting = Box::new(Waiting { done: Box::new(done), _words: words, filters: list, folder });
    let (filters, count) = (waiting.filters.as_ptr(), waiting.filters.len() as c_int);
    let folder = waiting.folder.as_ref().map_or(std::ptr::null(), |folder| folder.as_ptr());
    // Safety: the window is valid. The filters and the folder live in `waiting`, which only the callback frees.
    unsafe {
        SDL_ShowOpenFileDialog(
            Some(chosen),
            Box::into_raw(waiting).cast(),
            window.raw(),
            filters,
            count,
            folder,
            false,
        );
    }
    Ok(())
}

unsafe extern "C" fn chosen(waiting: *mut c_void, files: *const *const c_char, _filter: c_int) {
    // Safety: this is the box of `open_file`, and SDL calls back exactly once.
    let waiting = unsafe { Box::from_raw(waiting.cast::<Waiting>()) };
    let choice = if files.is_null() {
        Err(crate::get_error())
    } else {
        // Safety: a list of C strings with a null pointer at its end, valid during this call.
        let first = unsafe { *files };
        Ok((!first.is_null()).then(|| {
            // Safety: see above.
            let name = unsafe { CStr::from_ptr(first) }.to_bytes().to_vec();
            PathBuf::from(std::ffi::OsString::from_vec(name))
        }))
    };
    (waiting.done)(choice);
}

/// Shows a message with one button, without a window of ours. The call returns when the user has closed it.
pub fn message(title: &str, text: &str) -> Result<(), Error> {
    let line = |text: &str| CString::new(text.replace('\0', " ")).unwrap_or_default();
    let (title, text) = (line(title), line(text));
    // Safety: two valid C strings; no parent window is allowed.
    let ok = unsafe {
        SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, title.as_ptr(), text.as_ptr(), std::ptr::null_mut())
    };
    if ok { Ok(()) } else { Err(crate::get_error()) }
}

/// The path in an event of SDL, which is a C string without a promise about its encoding.
///
/// # Safety
///
/// `text` is null or a valid C string.
pub(crate) unsafe fn path(text: *const c_char) -> PathBuf {
    if text.is_null() {
        return PathBuf::new();
    }
    // Safety: the caller promises it.
    PathBuf::from(OsStr::from_bytes(unsafe { CStr::from_ptr(text) }.to_bytes()))
}
