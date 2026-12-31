// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Font, drums and ROM pieces.

use std::path::Path;

use pc98_contract::{
    job::RomFiles,
    roms::{RomPiece, RomSet},
    text::FONT_SIZE,
};
use pc98_present::sdl3::text::debug_letters;

use crate::system;

/// A font with the letters of SDL, which are simple and free, until our own font is there. Japanese letters are empty.
fn plain_font() -> Vec<u8> {
    let mut font = vec![0; FONT_SIZE];
    for (code, letter) in (0x20_usize..).zip(debug_letters().unwrap_or_default()) {
        font[code * 8..][..8].copy_from_slice(&letter);
        for (row, line) in letter.iter().enumerate() {
            font[0x800 + code * 16 + row * 2..][..2].fill(*line);
        }
    }
    font
}

/// The files of the job, and our own parts for those that it does not name. The error has no path.
pub fn load(files: &RomFiles) -> Result<RomSet, String> {
    let mut roms = RomSet { font: plain_font(), ..RomSet::blank() };
    let read = |path: &Path| std::fs::read(path).map_err(|error| format!("{}: {}", name(path), system::words(error)));
    if let Some(path) = &files.font {
        roms.font = read(path)?;
    }
    if let Some(path) = &files.drums {
        roms.drums = read(path)?;
    }
    for path in files.pieces.iter().flatten() {
        let piece = RomPiece::load(path).map_err(|error| format!("{}: {}", name(path), error.reason))?;
        if !piece.base {
            roms.pieces.push(piece);
        } else if roms.base.replace(piece).is_some() {
            return Err(format!("{}: there is already a base image", name(path)));
        }
    }
    roms.check().map_err(|error| error.to_string())?;
    Ok(roms)
}

fn name(path: &Path) -> String {
    path.file_name().unwrap_or_default().to_string_lossy().into_owned()
}
