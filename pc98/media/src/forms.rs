// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The readers for each form of a floppy image. A form is what a program of the time, or an emulator, made up; none of
//! them has an official description. The layouts come from `pc98run`, whose makers read them in Neko Project II kai,
//! from Neetan, and from looking at images. `README.md` has the credits.
//!
//! Every reader gives a plain error for a file that is cut short or contradicts itself.

use std::{borrow::Cow, ops::Range};

use crate::{
    bytes::Bytes,
    error::{Kind, MediaError, Result},
    floppy::{Floppy, MAX_SECTORS, MAX_TRACKS, Media, PLAIN, Sector, plain_size},
};

/// Disks in one D88 file.
pub(crate) const MAX_DISKS: usize = 64;
/// Sectors and bytes on an ordinary track of a 1.2 MB BASIC disk. The first track has sectors of half the size.
const BASIC_SECTORS: usize = 26;
const BASIC_TRACK: usize = BASIC_SECTORS * 256;
const BASIC_TRACKS: usize = 154;
/// Size of an HDB image: the plain sectors of such a disk.
pub(crate) const BASIC_SIZE: usize = (BASIC_TRACKS - 1) * BASIC_TRACK + BASIC_TRACK / 2;

fn cut(what: &str) -> MediaError {
    MediaError::damaged(format!("this {what} image is cut short"))
}

fn sector_size(size_code: u8) -> Result<usize> {
    if size_code > 7 {
        return Err(MediaError::damaged("the image names a sector size that does not exist"));
    }
    Ok(128 << size_code)
}

// ------------------------------------------------------------------------------------------------------------- D88

/// Where each disk of a D88 file lies. Empty when the file is no D88 image. One more than [`MAX_DISKS`] means that the
/// file holds too many.
pub(crate) fn d88_disks(file: &[u8]) -> Vec<Range<usize>> {
    let (mut disks, mut at) = (Vec::new(), 0);
    while disks.len() <= MAX_DISKS
        && let Some(size) = file.get(at..).and_then(d88_size)
    {
        disks.push(at..at + size);
        at += size;
    }
    disks
}

/// The size of the D88 disk at the beginning of `data`, or nothing when there is none.
fn d88_size(data: &[u8]) -> Option<usize> {
    let size = data.double(0x1C)?;
    let good = matches!(data[0x1A], 0 | 0x10)
        && matches!(data[0x1B], 0 | 0x10 | 0x20 | 0x30 | 0x40)
        && (0x2A0..=data.len()).contains(&size);
    if !good {
        return None;
    }
    let tracks: Vec<usize> = (0..160).map(|track| data.double(0x20 + 4 * track)).collect::<Option<_>>()?;
    let used = || tracks.iter().filter(|start| **start != 0);
    let first = used().min().copied().unwrap_or(size);
    (matches!(first, 0x2A0 | 0x2B0) && used().all(|start| *start < size)).then_some(size)
}

/// Why `file`, which is called a D88 image, is none.
pub(crate) fn d88_fault(file: &[u8]) -> MediaError {
    match file.double(0x1C) {
        Some(size) if size > file.len() && size < 1 << 24 => cut("D88"),
        _ => MediaError::damaged("this is no D88 image, or its beginning is damaged"),
    }
}

/// Reads one disk of a D88 file.
pub(crate) fn d88(data: &[u8]) -> Result<Floppy<'_>> {
    let mut disk = Floppy::new(match data[0x1B] {
        0x00 => Media::Dd2d,
        0x10 | 0x30 | 0x40 => Media::Dd,
        _ => Media::Hd,
    });
    disk.first_counts = true;
    disk.label = until_zero(&data[..16]).to_vec();
    disk.protect = data[0x1A] != 0;
    let starts: Vec<usize> = (0..MAX_TRACKS).map(|track| data.double(0x20 + 4 * track).unwrap_or(0)).collect();
    // An older form of the header has room for only 160 tracks.
    let first = starts[..160].iter().filter(|start| **start != 0).min().copied().unwrap_or(0x2A0);
    for (track, start) in starts.iter().copied().enumerate().take((first - 0x20) / 4) {
        if start == 0 {
            continue;
        }
        let end = starts.iter().filter(|next| **next > start).min().copied().unwrap_or(data.len());
        let sectors = match d88_track(data, start, false) {
            Some((sectors, behind)) if behind <= end => sectors,
            usual => match d88_track(data, start, true) {
                Some((sectors, behind)) if behind == end => sectors,
                _ => usual.map(|(sectors, _)| sectors).ok_or_else(|| {
                    MediaError::damaged(format!("track {track} of this D88 disk goes past the end of the disk"))
                })?,
            },
        };
        for sector in sectors {
            // More than any disk can hold is left out, as `pc98run` does it. The engine sees the image itself.
            if disk.add(track, sector).is_err() {
                break;
            }
        }
    }
    Ok(disk)
}

/// Reads the sectors of a track, and the place behind the last one. `None` when one goes past the end of the disk.
///
/// Some programs wrote the size 0 for a sector that could not be read, but left the room for it. With `room` a sector
/// of size 0 has that room. (Neetan knows this form too; the rule when to expect it is from there.)
fn d88_track(data: &[u8], start: usize, room: bool) -> Option<(Vec<Sector<'_>>, usize)> {
    let mut at = start;
    let count = data.word(at + 4).unwrap_or(0).min(MAX_SECTORS);
    let mut sectors = Vec::with_capacity(count);
    for _ in 0..count {
        let Some(head) = data.part(at, 16) else { break };
        let size = match head.word(14) {
            Some(0) if room => sector_size(head[3]).ok()?,
            size => size?,
        };
        sectors.push(Sector {
            id: [head[0], head[1], head[2], head[3]],
            single: head[6] & 0x40 != 0,
            deleted: head[7] != 0,
            status: head[8],
            data: Cow::Borrowed(data.part(at + 16, size)?),
        });
        at += 16 + size;
    }
    Some((sectors, at))
}

fn until_zero(text: &[u8]) -> &[u8] {
    text.split(|byte| *byte == 0).next().unwrap_or_default()
}

// ------------------------------------------------------------------------------------------------------------- NFD

/// The sectors of an NFD image lie one after the other behind the header, in the order of the table.
struct Behind<'a> {
    file: &'a [u8],
    at: usize,
}

impl<'a> Behind<'a> {
    fn sector(&mut self, entry: &[u8]) -> Result<Sector<'a>> {
        let size = sector_size(entry[3])?;
        let data = self.file.part(self.at, size).ok_or_else(|| cut("NFD"))?;
        self.at += size;
        Ok(Sector {
            id: [entry[0], entry[1], entry[2], entry[3]],
            single: entry[4] == 0,
            deleted: entry[5] != 0,
            status: entry[6],
            data: Cow::Borrowed(data),
        })
    }
}

/// Reads a floppy image of T98-Next, revision 0 or 1.
pub(crate) fn nfd(file: &[u8]) -> Result<Floppy<'_>> {
    let fault = || cut("NFD");
    let table = |at, length| file.part(at, length).ok_or_else(fault);
    let header = file.double(0x110).ok_or_else(fault)?;
    if header < 0x120 {
        return Err(MediaError::damaged("the header of this NFD image has an impossible length"));
    }
    let mut disk = Floppy::new(Media::Hd);
    disk.protect = table(0x114, 1)?[0] != 0;
    let mut behind = Behind { file, at: header };
    let mut kind = None;
    match file[13] {
        b'0' => {
            for (index, entry) in table(0x120, 163 * 26 * 16)?.chunks(16).enumerate() {
                if entry[0] != 0xFF {
                    kind.get_or_insert(entry[10]);
                    disk.add(index / 26, behind.sector(entry)?)?;
                }
            }
        }
        b'1' => {
            for track in 0..MAX_TRACKS {
                let start = file.double(0x120 + 4 * track).ok_or_else(fault)?;
                if start == 0 {
                    continue;
                }
                let counts = table(start, 16)?;
                let (sectors, reads) = (counts.word(0).unwrap_or(0), counts.word(2).unwrap_or(0));
                if sectors > 256 || reads > 256 {
                    return Err(MediaError::damaged(format!(
                        "the table of track {track} in this NFD image is damaged"
                    )));
                }
                for entry in table(start + 16, sectors * 16)?.chunks(16) {
                    kind.get_or_insert(entry[11]);
                    let sector = behind.sector(entry)?;
                    // More readings of the same sector may follow it.
                    behind.at += sector.data.len() * usize::from(entry[10]);
                    disk.add(track, sector)?;
                }
                // Readings of whole tracks for copy protection. They are no sectors.
                for entry in table(start + 16 + sectors * 16, reads * 16)?.chunks(16) {
                    behind.at += entry.double(10).unwrap_or(0) * (1 + usize::from(entry[9]));
                }
            }
        }
        _ => return Err(MediaError::new(Kind::Unsupported, "nobody here knows this revision of an NFD image")),
    }
    if behind.at > file.len() {
        return Err(fault());
    }
    disk.media = if kind == Some(0x10) { Media::Dd } else { Media::Hd };
    Ok(disk)
}

// ------------------------------------------------------------------------------------------------------------- FDD

/// Reads a floppy image of Virtual98, which begins with "VFD1.". A table of 160 tracks with 26 sectors tells where
/// each sector lies, or which byte fills it.
pub(crate) fn vfdd(file: &[u8]) -> Result<Floppy<'_>> {
    const TABLE: usize = 0xDC;
    let table = file.part(TABLE, 160 * 26 * 12).ok_or_else(|| cut("FDD"))?;
    let mut disk = Floppy::new(Media::Dd);
    disk.label = until_zero(&file[8..32]).to_vec();
    for (index, entry) in table.chunks(12).enumerate() {
        if entry[0] == 0xFF {
            continue;
        }
        let size = sector_size(entry[3])?;
        let data = match entry.double(8) {
            Some(start) if start != 0xFFFF_FFFF => Cow::Borrowed(file.part(start, size).ok_or_else(|| cut("FDD"))?),
            _ => Cow::Owned(vec![entry[4]; size]),
        };
        if entry[7] != 0 {
            disk.media = Media::Hd;
        }
        let id = [entry[0], entry[1], entry[2], entry[3]];
        disk.add(index / 26, Sector { id, single: entry[6] == 0, deleted: entry[5] != 0, status: 0, data })?;
    }
    Ok(disk)
}

// ----------------------------------------------------------------------------------------------------- DCP and DCU

/// Shapes of the disks that a DCP image names with its first byte: bytes in a sector, sectors on a track, tracks.
const DCP: [(u8, usize, usize, usize); 9] = [
    (0x01, 1024, 8, 154),
    (0x02, 512, 15, 160),
    (0x03, 512, 18, 160),
    (0x04, 512, 8, 160),
    (0x05, 512, 9, 160),
    (0x08, 1024, 9, 154),
    (DCP_BASIC, 256, 26, 154),
    (0x19, 256, 16, 160),
    (0x21, 256, 26, 154),
];
const DCP_BASIC: u8 = 0x11;
const DCP_HEADER: usize = 162;

/// What stands on a track that a copying program did not store: zeros between other tracks, so that the sum of the
/// sectors is the one that `pc98run` computes, and what formatting writes behind the last one.
static ZERO: [u8; 1024] = [0; 1024];
static FORMATTED: [u8; 1024] = [0xE5; 1024];

/// Reads a DCP or DCU image: a list of the tracks that are in use, and these tracks.
pub(crate) fn dcp(file: &[u8]) -> Result<Floppy<'_>> {
    let list = file.part(1, 160).filter(|_| file.len() >= DCP_HEADER).ok_or_else(|| cut("DCP"))?;
    let Some((kind, sector, sectors, tracks)) = DCP.into_iter().find(|shape| shape.0 == file[0]) else {
        return Err(MediaError::new(
            Kind::Unsupported,
            format!("this DCP image is of a kind that nobody here knows ({:02X}h)", file[0]),
        ));
    };
    if list.iter().any(|mark| *mark > 1) {
        return Err(MediaError::damaged("the list of tracks in this DCP image is damaged"));
    }
    let size = |track| if track == 0 && kind == DCP_BASIC { sector / 2 } else { sector };
    let length = |tracks: &[usize]| tracks.iter().map(|track| size(*track) * sectors).sum::<usize>();
    let body = &file[DCP_HEADER..];
    // Many images hold every track although the list marks only some; the length of the file tells. The mark behind
    // the last track is set in all of them and means nothing.
    let all: Vec<usize> = (0..tracks).collect();
    let marked: Vec<usize> = (0..tracks).filter(|track| list[*track] == 1).collect();
    let farther: Vec<usize> = (0..160).filter(|track| list[*track] == 1).collect();
    let stored = [all, marked, farther]
        .into_iter()
        .find(|tracks| !tracks.is_empty() && length(tracks) == body.len())
        .ok_or_else(|| MediaError::damaged("this DCP image is cut short, or its list of tracks is damaged"))?;
    let double = matches!(kind, 0x04 | 0x05 | 0x19);
    let mut disk = Floppy::new(if double { Media::Dd } else { Media::Hd });
    let last = stored.last().copied().unwrap_or(0);
    let mut at = 0;
    for track in 0..tracks.max(last + 1) {
        let here = stored.binary_search(&track).is_ok();
        for number in 1..=sectors {
            let data = match here {
                true => &body[at..at + size(track)],
                false if track < last => &ZERO[..size(track)],
                false => &FORMATTED[..size(track)],
            };
            at += if here { data.len() } else { 0 };
            let single = track == 0 && kind == DCP_BASIC;
            disk.add(track, Sector { single, ..Sector::plain(track, number, data) })?;
        }
    }
    Ok(disk)
}

// ------------------------------------------------------------------------------------------------------------- 2HD

/// True for the index file of a 2HD image. Its sectors lie in a second file with the ending `.dat`.
pub(crate) fn is_2hd_index(file: &[u8]) -> bool {
    file.starts_with(b"ver 1.")
}

/// Reads a 2HD image: `index` lists the sectors of each track, `sectors` holds those that are not filled with one
/// byte.
pub(crate) fn two_hd<'a>(index: &[u8], sectors: &'a [u8]) -> Result<Floppy<'a>> {
    let fault = || MediaError::damaged("the index of this 2HD image is damaged or cut short");
    // "ver 1.10", two spaces and the number of cylinders; version 1.20 has one byte more.
    let mut at = match index.part(4, 4) {
        Some(b"1.10") => 11,
        Some(b"1.20") => 12,
        _ => return Err(MediaError::new(Kind::Unsupported, "nobody here knows this version of a 2HD image")),
    };
    let mut disk = Floppy::new(Media::Hd);
    let (mut track, mut from) = (0, 0);
    while at < index.len() {
        let head = index.part(at, 2).ok_or_else(fault)?;
        at += 2;
        if track == MAX_TRACKS {
            return Err(fault());
        }
        for entry in index.part(at, usize::from(head[0]) * 8).ok_or_else(fault)?.chunks(8) {
            let size = sector_size(entry[5])?;
            let data = if entry[0] == 0 {
                let data = sectors.part(from, size).ok_or_else(|| cut("2HD"))?;
                from += size;
                Cow::Borrowed(data)
            } else {
                Cow::Owned(vec![entry[1]; size])
            };
            let id = [entry[2], entry[3], entry[4], entry[5]];
            disk.add(track, Sector { id, single: head[1] == 0, deleted: false, status: 0, data })?;
        }
        at += usize::from(head[0]) * 8;
        track += 1;
    }
    if from != sectors.len() {
        return Err(MediaError::damaged("the two files of this 2HD image do not belong together"));
    }
    Ok(disk)
}

// ----------------------------------------------------------------------------------------------------- plain sectors

/// The shape of a plain image: bytes in a sector and sectors on a track.
pub(crate) fn plain_shape(size: usize) -> Option<(usize, usize)> {
    PLAIN.into_iter().find(|shape| plain_size(*shape) == size).map(|(sector, sectors, _)| (sector, sectors))
}

/// Reads the plain sectors of a disk with one of the standard sizes, or of a 1.2 MB BASIC disk.
pub(crate) fn plain(data: &[u8]) -> Result<Floppy<'_>> {
    if data.len() == BASIC_SIZE {
        return basic(&data[..BASIC_TRACK / 2], &data[BASIC_TRACK / 2..]);
    }
    let (sector, sectors) =
        plain_shape(data.len()).ok_or_else(|| MediaError::damaged("this image has an unusual length"))?;
    let double = matches!((sector, sectors), (512, 8 | 9));
    Floppy::from_plain(data, sector, sectors, if double { Media::Dd } else { Media::Hd })
}

fn basic<'a>(first: &'a [u8], rest: &'a [u8]) -> Result<Floppy<'a>> {
    let mut disk = Floppy::new(Media::Hd);
    for (index, data) in first.chunks(128).enumerate() {
        disk.add(0, Sector { single: true, ..Sector::plain(0, index + 1, data) })?;
    }
    for (index, data) in rest.chunks(256).enumerate() {
        let track = 1 + index / BASIC_SECTORS;
        disk.add(track, Sector::plain(track, index % BASIC_SECTORS + 1, data))?;
    }
    Ok(disk)
}

/// Bytes in front of the sectors of a FIM or DIP image.
const FIM_HEADER: usize = 256;

/// Reads a FIM or DIP image: 256 bytes about the disk, and its plain sectors.
pub(crate) fn fim(file: &[u8]) -> Result<Floppy<'_>> {
    let body = file.get(FIM_HEADER..).ok_or_else(|| cut("FIM or DIP"))?;
    if body.len() != BASIC_TRACKS * BASIC_TRACK {
        return plain(body);
    }
    // A BASIC disk with a full place for the first track. Its sectors of half the size fill only the first half.
    let (first, rest) = body.split_at(BASIC_TRACK);
    let (used, spare) = first.split_at(BASIC_TRACK / 2);
    if spare.iter().all(|byte| *byte == spare[0]) {
        return basic(used, rest);
    }
    Floppy::from_plain(body, 256, BASIC_SECTORS, Media::Hd)
}

/// The header that FDI and HDI images share.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Anex86 {
    /// Kind of floppy.
    pub kind: usize,
    /// Length of the header.
    pub header: usize,
    /// Length of the sectors.
    pub size: usize,
    /// Bytes in a sector.
    pub sector: usize,
    /// Sectors on a track.
    pub sectors: usize,
    /// Sides or heads.
    pub heads: usize,
    /// Cylinders.
    pub cylinders: usize,
}

impl Anex86 {
    /// Reads the header. `None` when it contradicts itself, so the file is something else.
    pub fn read(file: &[u8]) -> Option<Self> {
        let field = |number: usize| file.double(number * 4);
        let head = Self {
            kind: field(1)?,
            header: field(2)?,
            size: field(3)?,
            sector: field(4)?,
            sectors: field(5)?,
            heads: field(6)?,
            cylinders: field(7)?,
        };
        let shape = matches!(head.sector, 128 | 256 | 512 | 1024 | 2048)
            && (1..=255).contains(&head.sectors)
            && (1..=255).contains(&head.heads)
            && (1..=65535).contains(&head.cylinders);
        // Neetan writes the number of sectors where Anex86 writes the number of bytes.
        let sectors = head.sectors.checked_mul(head.heads)?.checked_mul(head.cylinders)?;
        let size = sectors.checked_mul(head.sector)?;
        let good =
            field(0)? == 0 && shape && (32..=65536).contains(&head.header) && [size, sectors].contains(&head.size);
        good.then_some(Self { size, ..head })
    }

    /// True for the header of a floppy.
    pub fn is_floppy(&self) -> bool {
        self.heads <= 2 && self.cylinders <= 86 && self.size <= 3 << 20
    }

    /// Reads the floppy behind the header.
    pub fn floppy<'a>(&self, file: &'a [u8]) -> Result<Floppy<'a>> {
        let data = file.part(self.header, self.size).ok_or_else(|| cut("FDI"))?;
        let media = match self.kind & 0xF0 {
            0x10 | 0x70 | 0xF0 => Media::Dd,
            0x50 | 0xD0 => Media::Dd2d,
            _ => Media::Hd,
        };
        Floppy::from_plain(data, self.sector, self.sectors, media)
    }
}
