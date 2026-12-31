// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! IPS and BPS patches, the two forms in which translations are given away.
//!
//! The original stays as it is; the answer is a new file. A BPS patch knows for which file it was made, an IPS patch
//! does not.
//!
//! BPS was designed by Near (byuu), who gave its description to the public. IPS comes from the early 1990s and has
//! no known author.

use crate::{
    crc32::crc32,
    error::{Kind, MediaError, Result},
};

/// The form of a patch.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PatchForm {
    /// A list of places and new bytes. It reaches the first 16 MB of a file.
    Ips,
    /// It holds the sums of the old and the new file.
    Bps,
}

/// The new file.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Patched {
    /// Its contents.
    pub data: Vec<u8>,
    /// The form of the patch.
    pub form: PatchForm,
    /// The patch knew its original, and this was the right one. For an IPS patch nobody can say that.
    pub checked: bool,
    /// Something is different from the original. An IPS patch that changes nothing was probably applied before.
    pub changed: bool,
}

/// All bytes that an IPS patch may write. It could write the same place again and again to keep us busy; a real patch
/// writes each of its 16 MB once.
const IPS_WORK: usize = 256 << 20;
/// How much larger than the original a file can become through a BPS patch.
const BPS_GROWTH: usize = 64 << 20;

fn damaged() -> MediaError {
    MediaError::damaged("this patch is damaged or cut short")
}

/// The form of a patch by its first bytes.
pub fn form_of(patch: &[u8]) -> Result<PatchForm> {
    const OTHER: [(&[u8], &str); 5] = [
        (b"IPS32", "an IPS32 patch"),
        (b"UPS1", "a UPS patch"),
        (b"\xD6\xC3\xC4", "an xdelta patch"),
        (b"BSDIFF", "a bsdiff patch"),
        (b"PPF", "a PPF patch"),
    ];
    if patch.starts_with(b"PATCH") {
        return Ok(PatchForm::Ips);
    }
    if patch.starts_with(b"BPS1") {
        return Ok(PatchForm::Bps);
    }
    Err(match OTHER.iter().find(|(mark, _)| patch.starts_with(mark)) {
        Some((_, what)) => {
            MediaError::new(Kind::Unsupported, format!("this is {what}; only IPS and BPS patches can be used"))
        }
        None => MediaError::new(Kind::Unknown, "this is no IPS or BPS patch"),
    })
}

/// Applies a patch to a copy of `original`.
pub fn apply(original: &[u8], patch: &[u8]) -> Result<Patched> {
    let form = form_of(patch)?;
    let data = match form {
        PatchForm::Ips => ips(original, &patch[5..])?,
        PatchForm::Bps => bps(original, patch)?,
    };
    Ok(Patched { form, checked: form == PatchForm::Bps, changed: data != original, data })
}

/// Takes bytes from the front.
struct Front<'a>(&'a [u8]);

impl<'a> Front<'a> {
    fn take(&mut self, count: usize) -> Result<&'a [u8]> {
        let (taken, rest) = self.0.split_at_checked(count).ok_or_else(damaged)?;
        self.0 = rest;
        Ok(taken)
    }

    /// A number with its high byte first.
    fn number(&mut self, bytes: usize) -> Result<usize> {
        Ok(self.take(bytes)?.iter().fold(0, |sum, byte| sum << 8 | usize::from(*byte)))
    }

    /// A number of BPS: seven bits in each byte, the lowest first; the last byte has its high bit set. Each further
    /// byte adds one, so that no number can be written in two ways.
    fn packed(&mut self) -> Result<usize> {
        let (mut sum, mut unit) = (0usize, 1usize);
        loop {
            let byte = usize::from(self.take(1)?[0]);
            sum = (byte & 0x7F).checked_mul(unit).and_then(|part| sum.checked_add(part)).ok_or_else(damaged)?;
            if byte & 0x80 != 0 {
                return Ok(sum);
            }
            unit = unit.checked_mul(128).ok_or_else(damaged)?;
            sum = sum.checked_add(unit).ok_or_else(damaged)?;
        }
    }
}

fn ips(original: &[u8], records: &[u8]) -> Result<Vec<u8>> {
    let mut out = original.to_vec();
    let mut rest = Front(records);
    let mut work = 0;
    loop {
        let mark = rest.take(3)?;
        // The end mark can also be the place 454F46h. It is the end only when nothing follows, or the new length.
        if mark == b"EOF" && matches!(rest.0.len(), 0 | 3) {
            break;
        }
        let place = Front(mark).number(3)?;
        let count = rest.number(2)?;
        let (count, bytes) = match count {
            0 => {
                let count = rest.number(2)?;
                (count, Err(rest.take(1)?[0]))
            }
            _ => (count, Ok(rest.take(count)?)),
        };
        work += count;
        if work > IPS_WORK {
            return Err(damaged());
        }
        if out.len() < place + count {
            out.resize(place + count, 0);
        }
        let target = &mut out[place..place + count];
        match bytes {
            Ok(bytes) => target.copy_from_slice(bytes),
            Err(byte) => target.fill(byte),
        }
    }
    if rest.0.len() == 3 {
        out.truncate(rest.number(3)?);
    }
    Ok(out)
}

fn bps(original: &[u8], patch: &[u8]) -> Result<Vec<u8>> {
    let (body, sums) = patch.split_last_chunk::<12>().ok_or_else(damaged)?;
    let sum = |at: usize| u32::from_le_bytes([sums[at], sums[at + 1], sums[at + 2], sums[at + 3]]);
    if crc32(&patch[..patch.len() - 4]) != sum(8) {
        return Err(damaged());
    }
    let mut rest = Front(body.get(4..).ok_or_else(damaged)?);
    let (source, target) = (rest.packed()?, rest.packed()?);
    let words = rest.packed()?;
    rest.take(words)?;
    let ours = crc32(original);
    if source != original.len() || ours != sum(0) {
        let done = target == original.len() && ours == sum(4);
        let reason = if done {
            "this patch was already applied to this file"
        } else if source != original.len() {
            "this patch was made for another file: its original has another length"
        } else {
            "this patch was made for another file, or this one was changed"
        };
        return Err(MediaError::new(Kind::WrongFile, reason));
    }
    if target > source.saturating_add(BPS_GROWTH) {
        return Err(MediaError::new(Kind::TooLarge, "this patch would make a gigantic file"));
    }
    let mut out: Vec<u8> = Vec::new();
    let (mut from_source, mut from_target) = (0usize, 0usize);
    // Where the next copy begins: a distance from the end of the last one, with its sign in the lowest bit.
    let step = |rest: &mut Front<'_>, place: usize| {
        let distance = rest.packed()?;
        let moved = if distance & 1 == 1 {
            place.checked_sub(distance >> 1)
        } else {
            place.checked_add(distance >> 1)
        };
        moved.ok_or_else(damaged)
    };
    while !rest.0.is_empty() {
        let action = rest.packed()?;
        let count = (action >> 2) + 1;
        if count > target - out.len() {
            return Err(damaged());
        }
        match action & 3 {
            0 => {
                let same = original.get(out.len()..out.len() + count).ok_or_else(damaged)?;
                out.extend_from_slice(same);
            }
            1 => out.extend_from_slice(rest.take(count)?),
            2 => {
                let place = step(&mut rest, from_source)?;
                from_source = place.checked_add(count).ok_or_else(damaged)?;
                out.extend_from_slice(original.get(place..from_source).ok_or_else(damaged)?);
            }
            _ => {
                let place = step(&mut rest, from_target)?;
                if place >= out.len() {
                    return Err(damaged());
                }
                from_target = place + count;
                // It may read what it has just written.
                let mut left = count;
                while left > 0 {
                    let piece = left.min(out.len() - place);
                    out.extend_from_within(place..place + piece);
                    left -= piece;
                }
            }
        }
    }
    if out.len() != target || crc32(&out) != sum(4) {
        return Err(damaged());
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ips_file(records: &[u8]) -> Vec<u8> {
        [b"PATCH", records].concat()
    }

    fn packed(mut number: usize) -> Vec<u8> {
        let mut out = Vec::new();
        loop {
            let low = (number & 0x7F) as u8;
            number >>= 7;
            if number == 0 {
                out.push(0x80 | low);
                return out;
            }
            out.push(low);
            number -= 1;
        }
    }

    fn bps_file(source: &[u8], target: &[u8], actions: &[u8]) -> Vec<u8> {
        let head = [packed(source.len()), packed(target.len()), packed(2)].concat();
        let mut out = [b"BPS1", &head[..], b"hi", actions].concat();
        out.extend_from_slice(&crc32(source).to_le_bytes());
        out.extend_from_slice(&crc32(target).to_le_bytes());
        let sum = crc32(&out);
        out.extend_from_slice(&sum.to_le_bytes());
        out
    }

    #[test]
    fn ips_records() {
        let done = apply(b"abcdef", &ips_file(b"\0\0\x01\0\x02XY\0\0\x05\0\0\0\x03zEOF")).unwrap();
        assert_eq!(done.data, b"aXYdezzz");
        assert!(done.changed && !done.checked);
        assert_eq!(apply(b"ab", &ips_file(b"\0\0\x04\0\x01cEOF")).unwrap().data, b"ab\0\0c");
        assert_eq!(apply(b"abcdef", &ips_file(b"EOF\0\0\x03")).unwrap().data, b"abc");
        assert!(!apply(b"abc", &ips_file(b"\0\0\x01\0\x01bEOF")).unwrap().changed);
        assert_eq!(apply(b"", &ips_file(b"EOF")).unwrap().data, b"");
    }

    #[test]
    fn the_end_mark_as_a_place() {
        let original = vec![0; 0x454F46 + 4];
        let done = apply(&original, &ips_file(b"EOF\0\x02okEOF")).unwrap();
        assert_eq!(&done.data[0x454F46..], b"ok\0\0");
        let done = apply(&original, &ips_file(b"EOF\0\x01oEOF")).unwrap();
        assert_eq!(done.data[0x454F46], b'o');
    }

    #[test]
    fn damaged_ips() {
        for records in [&b""[..], b"\0\0", b"\0\0\x01\0\x05ab", b"\0\0\x01\0\x01b", b"\0\0\x01\0\0\0", b"EO", b"EOFab"] {
            assert_eq!(apply(b"abc", &ips_file(records)).unwrap_err().kind, Kind::Damaged, "{records:?}");
        }
        // Writes 64 KB again and again.
        let busy = ips_file(&b"\0\0\0\0\0\xFF\xFF\0".repeat(1 << 20));
        assert_eq!(apply(b"abc", &busy).unwrap_err().kind, Kind::Damaged);
    }

    #[test]
    fn bps_actions() {
        let source = b"hello world";
        let target = b"hello, world world!!!!!";
        let mut actions = Vec::new();
        actions.extend(packed((5 - 1) << 2)); // "hello" from the same place
        actions.extend(packed((1 - 1) << 2 | 1));
        actions.push(b',');
        actions.extend(packed((6 - 1) << 2 | 2)); // " world" from the source
        actions.extend(packed(5 << 1));
        actions.extend(packed((6 - 1) << 2 | 3)); // " world" from what was written
        actions.extend(packed(6 << 1));
        actions.extend(packed((1 - 1) << 2 | 1));
        actions.push(b'!');
        actions.extend(packed((4 - 1) << 2 | 3)); // it reads its own signs
        actions.extend(packed(6 << 1));
        let patch = bps_file(source, target, &actions);
        let done = apply(source, &patch).unwrap();
        assert_eq!(done.data, target);
        assert!(done.checked && done.changed);
        let error = apply(target, &patch).unwrap_err();
        assert_eq!((error.kind, &*error.reason), (Kind::WrongFile, "this patch was already applied to this file"));
        assert_eq!(apply(b"hello World", &patch).unwrap_err().kind, Kind::WrongFile);
        assert_eq!(apply(b"hello", &patch).unwrap_err().kind, Kind::WrongFile);
        for end in 0..patch.len() {
            assert!(apply(source, &patch[..end]).is_err(), "cut at {end}");
        }
        for at in 0..patch.len() * 8 {
            let mut bad = patch.clone();
            bad[at / 8] ^= 1 << (at % 8);
            assert!(apply(source, &bad).is_err(), "bit {at}");
        }
    }

    /// Patches with a correct sum whose actions make no sense.
    #[test]
    fn hostile_bps() {
        let source = b"0123456789";
        let far = packed(usize::MAX / 2);
        for (name, actions) in [
            ("nothing", Vec::new()),
            ("more than the target holds", packed(100 << 2)),
            ("a gigantic count", far.clone()),
            ("bytes that are not there", packed(9 << 2 | 1)),
            ("before the source", [packed(9 << 2 | 2), packed(3)].concat()),
            ("behind the source", [packed(9 << 2 | 2), packed(2)].concat()),
            ("far behind the source", [packed(9 << 2 | 2), far.clone()].concat()),
            ("before anything was written", [packed(9 << 2 | 3), packed(0)].concat()),
            ("far behind the target", [packed(0), packed(8 << 2 | 3), far].concat()),
            ("a number without an end", vec![0; 40]),
        ] {
            let error = apply(source, &bps_file(source, b"abcdefghij", &actions)).unwrap_err();
            assert_eq!(error.kind, Kind::Damaged, "{name}");
        }
        let mut huge = [b"BPS1", &packed(source.len())[..], &packed(1 << 40), &packed(0)].concat();
        huge.extend_from_slice(&crc32(source).to_le_bytes());
        huge.extend_from_slice(&[0; 4]);
        let sum = crc32(&huge);
        huge.extend_from_slice(&sum.to_le_bytes());
        assert_eq!(apply(source, &huge).unwrap_err().kind, Kind::TooLarge);
    }

    #[test]
    fn other_patches() {
        for (patch, kind) in [
            (&b"UPS1xxxx"[..], Kind::Unsupported),
            (b"\xD6\xC3\xC4\0", Kind::Unsupported),
            (b"PPF30", Kind::Unsupported),
            (b"", Kind::Unknown),
            (b"MZ", Kind::Unknown),
        ] {
            assert_eq!(apply(b"abc", patch).unwrap_err().kind, kind);
        }
    }
}
