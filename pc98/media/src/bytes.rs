// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Reading numbers from a file that may lie about everything. No function here can go past the end.

/// All numbers in the files are stored with the low byte first.
pub(crate) trait Bytes {
    /// `length` bytes from `at`, or nothing when they are not all there.
    fn part(&self, at: usize, length: usize) -> Option<&[u8]>;

    fn word(&self, at: usize) -> Option<usize> {
        self.part(at, 2).map(|two| usize::from(u16::from_le_bytes([two[0], two[1]])))
    }

    fn double(&self, at: usize) -> Option<usize> {
        self.part(at, 4).map(|four| u32::from_le_bytes([four[0], four[1], four[2], four[3]]) as usize)
    }
}

impl Bytes for [u8] {
    fn part(&self, at: usize, length: usize) -> Option<&[u8]> {
        self.get(at..at.checked_add(length)?)
    }
}

pub(crate) fn put_word(out: &mut [u8], at: usize, value: u16) {
    out[at..at + 2].copy_from_slice(&value.to_le_bytes());
}

pub(crate) fn put_double(out: &mut [u8], at: usize, value: u32) {
    out[at..at + 4].copy_from_slice(&value.to_le_bytes());
}
