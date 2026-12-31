// Copyright (C) 2026 by Eugene Flanagin. Licensed under BSD-3-Clause, like the rest of this folder.

//! Changing the encoding of a text, and the small letters that SDL brings for debugging.

use std::ffi::{CStr, CString, c_void};

use sdl3_sys::{
    render::{
        SDL_CreateSoftwareRenderer, SDL_DestroyRenderer, SDL_RenderClear, SDL_RenderDebugText, SDL_RenderPresent,
        SDL_SetRenderDrawColor,
    },
    stdinc::{SDL_free, SDL_iconv_string},
};

use crate::{Error, surface::Surface};

/// Changes `text` from one encoding into another, by names such as `UTF-8` and `CP932`. What is wrong in the first or
/// does not exist in the second encoding is left out. `None` when the system does not know an encoding or `text` holds
/// a zero byte.
pub fn recode(text: &[u8], from: &CStr, to: &CStr) -> Option<Vec<u8>> {
    if text.is_empty() || text.contains(&0) {
        return text.is_empty().then(Vec::new);
    }
    // Safety: valid C strings and a valid range of bytes. The result is null or a C string of SDL.
    unsafe {
        let made = SDL_iconv_string(to.as_ptr(), from.as_ptr(), text.as_ptr().cast(), text.len());
        if made.is_null() {
            return None;
        }
        let bytes = CStr::from_ptr(made).to_bytes().to_vec();
        SDL_free(made.cast::<c_void>());
        Some(bytes)
    }
}

/// The 95 printable ASCII characters from the space on, 8 x 8 points each, the highest bit on the left. SDL draws them
/// with a free font (font8x8 by Daniel Hepper, public domain).
pub fn debug_letters() -> Result<Vec<[u8; 8]>, Error> {
    let text: String = (' '..='~').collect();
    let width = text.len() * 8;
    let surface = Surface::from_rgba8(width as u32, 8, &vec![0; width * 32])?;
    let line = CString::new(text).map_err(|error| Error(error.to_string()))?;
    // Safety: the surface lives longer than its renderer, which is destroyed here.
    let drawn = unsafe {
        let renderer = SDL_CreateSoftwareRenderer(surface.raw());
        if renderer.is_null() {
            return Err(crate::get_error());
        }
        let drawn = SDL_SetRenderDrawColor(renderer, 0, 0, 0, 255)
            && SDL_RenderClear(renderer)
            && SDL_SetRenderDrawColor(renderer, 255, 255, 255, 255)
            && SDL_RenderDebugText(renderer, 0.0, 0.0, line.as_ptr())
            && SDL_RenderPresent(renderer);
        SDL_DestroyRenderer(renderer);
        drawn
    };
    if !drawn {
        return Err(crate::get_error());
    }
    let points = surface.to_rgba8()?;
    let row = |letter: usize, y: usize| {
        (0..8).fold(0, |bits, x| bits << 1 | u8::from(points[(y * width + letter * 8 + x) * 4] > 127))
    };
    Ok((0..width / 8).map(|letter| std::array::from_fn(|y| row(letter, y))).collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn japanese_text_goes_both_ways() {
        let bytes = recode("ディスク A".as_bytes(), c"UTF-8", c"CP932").unwrap();
        assert_eq!(bytes, b"\x83\x66\x83\x42\x83\x58\x83\x4E A");
        assert_eq!(recode(&bytes, c"CP932", c"UTF-8").unwrap(), "ディスク A".as_bytes());
        assert_eq!(recode("a€b".as_bytes(), c"UTF-8", c"CP932").unwrap(), b"ab");
        assert_eq!(recode(b"a", c"UTF-8", c"no-such-encoding"), None);
        assert_eq!(recode(b"", c"UTF-8", c"CP932"), Some(Vec::new()));
        assert_eq!(recode(b"a\0b", c"UTF-8", c"CP932"), None);
    }

    #[test]
    fn letters() {
        let letters = debug_letters().unwrap();
        assert_eq!(letters.len(), 95);
        assert_eq!(letters[0], [0; 8]);
        assert!(letters[1..].iter().all(|letter| letter.iter().any(|row| *row != 0)));
        // The minus is a single line.
        let minus = letters[usize::from(b'-' - b' ')];
        assert_eq!(minus.iter().filter(|row| **row != 0).count(), 1);
    }
}
