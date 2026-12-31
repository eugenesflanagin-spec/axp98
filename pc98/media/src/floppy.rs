// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! A floppy disk as every image form tells it: tracks with sectors, each with its own number, size and marks.

use std::{borrow::Cow, ops::Range};

use pc98_contract::sha256;

use crate::{
    bytes::{put_double, put_word},
    error::{Kind, MediaError, Result},
};

/// Tracks that a D88 image can hold: 82 cylinders with two sides. Only an FDI image can have more.
pub const MAX_TRACKS: usize = 164;
/// Sectors on one track. No real disk has more than 26 of them that can be read normally; protected ones have a few
/// more.
pub const MAX_SECTORS: usize = 64;
/// Bytes on one track. A track holds about 10,400 bytes; sectors that overlap on purpose can claim more.
pub const MAX_TRACK: usize = 32 * 1024;
/// The bytes that formatting leaves behind.
pub(crate) const FILLER: [u8; 3] = [0, 0xE5, 0xF6];

/// The kind of disk, as a D88 image names it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Media {
    /// 320 KB.
    Dd2d,
    /// 640 or 720 KB.
    Dd,
    /// 1.2 or 1.44 MB.
    Hd,
}

/// One sector.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Sector<'a> {
    /// Cylinder, side, number and size code, as they are written in front of the sector. They can be different from
    /// the place where the sector lies.
    pub id: [u8; 4],
    /// Written with single density (FM), as on the first track of a BASIC disk.
    pub single: bool,
    /// It has the mark of a deleted sector.
    pub deleted: bool,
    /// The answer of the disk BIOS when it was read, 0 for good.
    pub status: u8,
    /// What is in it.
    pub data: Cow<'a, [u8]>,
}

impl<'a> Sector<'a> {
    /// A good sector whose data have the size that `size_code` says.
    pub(crate) fn plain(track: usize, number: usize, data: &'a [u8]) -> Self {
        let size_code = (data.len() / 128).trailing_zeros() as u8;
        Self {
            id: [(track / 2) as u8, (track % 2) as u8, number as u8, size_code],
            single: false,
            deleted: false,
            status: 0,
            data: Cow::Borrowed(data),
        }
    }
}

/// One disk.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Floppy<'a> {
    /// The name inside the image, in Shift-JIS.
    pub label: Vec<u8>,
    /// The write-protect tab is set.
    pub protect: bool,
    /// The kind of disk.
    pub media: Media,
    /// The tracks: cylinder 0 side 0, cylinder 0 side 1, cylinder 1 side 0, and so on.
    pub tracks: Vec<Vec<Sector<'a>>>,
    /// Of two sectors with the same number on a track, only the first counts for [`flat`](Self::flat). So it is with
    /// D88 images, and `pc98run` has the same rule.
    pub first_counts: bool,
}

/// Every sector of a disk in one row, for reading files. Not for copying a disk: marks and unusual numbers are lost.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Flat {
    /// The sectors of each track in the order of their numbers. Every track has the same length, the most common one.
    pub data: Vec<u8>,
    /// The most common size of a sector.
    pub sector: usize,
    /// The most common number of sectors on a track.
    pub sectors: usize,
    /// The size of the first sector on the first track.
    pub first: usize,
}

/// The standard sizes of a plain image: bytes in a sector, sectors on a track, cylinders. They all have two sides.
pub(crate) const PLAIN: [(usize, usize, usize); 5] =
    [(1024, 8, 77), (512, 15, 80), (512, 18, 80), (512, 9, 80), (512, 8, 80)];

pub(crate) const fn plain_size((sector, sectors, cylinders): (usize, usize, usize)) -> usize {
    sector * sectors * cylinders * 2
}

/// Size of an HDM image.
pub const HDM_SIZE: usize = plain_size(PLAIN[0]);

/// The most common value; the one that comes first when two are equally common.
fn usual(values: impl Iterator<Item = usize>) -> Option<usize> {
    let mut counted: Vec<(usize, usize)> = Vec::new();
    for value in values {
        match counted.iter_mut().find(|(known, _)| *known == value) {
            Some((_, count)) => *count += 1,
            None => counted.push((value, 1)),
        }
    }
    let most = counted.iter().map(|(_, count)| *count).max()?;
    counted.iter().find(|(_, count)| *count == most).map(|(value, _)| *value)
}

fn length(sectors: &[Sector<'_>]) -> usize {
    sectors.iter().map(|sector| sector.data.len()).sum()
}

impl<'a> Floppy<'a> {
    pub(crate) fn new(media: Media) -> Self {
        Self { label: Vec::new(), protect: false, media, tracks: Vec::new(), first_counts: false }
    }

    /// Puts a sector at the end of a track. Refuses what no disk can hold, so a damaged table cannot make us use much
    /// memory.
    pub(crate) fn add(&mut self, track: usize, sector: Sector<'a>) -> Result<()> {
        if self.tracks.len() <= track {
            self.tracks.resize_with(track + 1, Vec::new);
        }
        let sectors = &mut self.tracks[track];
        if sectors.len() == MAX_SECTORS || length(sectors) + sector.data.len() > MAX_TRACK {
            return Err(MediaError::damaged(format!("track {track} claims more sectors than any disk can hold")));
        }
        sectors.push(sector);
        Ok(())
    }

    /// A disk whose tracks all have the same sectors, numbered from 1. `data` holds them one after the other.
    pub(crate) fn from_plain(data: &'a [u8], sector: usize, sectors: usize, media: Media) -> Result<Self> {
        let mut disk = Self::new(media);
        for (track, sectors) in data.chunks(sector * sectors).enumerate() {
            for (index, body) in sectors.chunks(sector).enumerate() {
                disk.add(track, Sector::plain(track, index + 1, body))?;
            }
        }
        Ok(disk)
    }

    /// The sectors of the disk in one row.
    pub fn flat(&self) -> Flat {
        let tracks: Vec<Vec<&[u8]>> = self.tracks.iter().map(|sectors| self.in_order(sectors)).collect();
        let filled = || tracks.iter().filter(|sectors| !sectors.is_empty());
        let track = usual(filled().map(|sectors| sectors.iter().map(|data| data.len()).sum())).unwrap_or(0);
        let mut data = Vec::with_capacity(track * tracks.len());
        for (number, sectors) in tracks.iter().enumerate() {
            let end = (number + 1) * track;
            for body in sectors {
                data.extend_from_slice(&body[..body.len().min(end - data.len())]);
            }
            data.resize(end, 0);
        }
        Flat {
            data,
            sector: usual(filled().flatten().map(|data| data.len())).unwrap_or(0),
            sectors: usual(filled().map(Vec::len)).unwrap_or(0),
            first: tracks.first().and_then(|sectors| sectors.first()).map_or(0, |data| data.len()),
        }
    }

    fn in_order<'s>(&self, sectors: &'s [Sector<'_>]) -> Vec<&'s [u8]> {
        let mut found: Vec<(u8, &[u8])> = Vec::with_capacity(sectors.len());
        for sector in sectors {
            if !self.first_counts || found.iter().all(|(number, _)| *number != sector.id[2]) {
                found.push((sector.id[2], &sector.data));
            }
        }
        found.sort_by_key(|(number, _)| *number);
        found.into_iter().map(|(_, data)| data).collect()
    }

    /// SHA-256 over the decoded sectors without the filler at the end. It is the `sectors_sha256` of a manifest: the
    /// same disk has the same sum in every image form.
    pub fn sector_sum(&self) -> String {
        let flat = self.flat();
        let data = flat.standard().map_or(&*flat.data, |range| &flat.data[range]);
        sha256::hex(&data[..end_without_filler(data)])
    }

    /// The disk as a plain 1.2 MB image, if it is exactly that: every track is there with the usual sectors, good and
    /// in their usual places. More tracks are allowed when they are empty.
    pub fn to_hdm(&self) -> Option<Vec<u8>> {
        for (track, sectors) in self.tracks.iter().enumerate() {
            let mut seen = 0u8;
            for sector in sectors {
                let [cylinder, side, number, size_code] = sector.id;
                let place = [usize::from(cylinder), usize::from(side)] == [track / 2, track % 2];
                let good = !sector.single && !sector.deleted && sector.status == 0 && sector.data.len() == 1024;
                if !place || !good || size_code != 3 || !(1..=8).contains(&number) || seen & 1 << (number - 1) != 0 {
                    return None;
                }
                seen |= 1 << (number - 1);
            }
            if seen != 0xFF {
                return None;
            }
        }
        let mut data = self.flat().data;
        if !is_filler(data.get(HDM_SIZE..)?) {
            return None;
        }
        data.truncate(HDM_SIZE);
        Some(data)
    }

    /// The disk as a D88 image, which can hold everything that this type can.
    ///
    /// # Errors
    ///
    /// When there are sectors behind the last track that a D88 image has room for ([`MAX_TRACKS`]).
    pub fn to_d88(&self) -> Result<Vec<u8>> {
        const HEADER: usize = 0x2B0;
        if self.tracks.iter().skip(MAX_TRACKS).any(|sectors| !sectors.is_empty()) {
            return Err(MediaError::new(
                Kind::TooLarge,
                "this disk has more than 82 cylinders, and a D88 image has no room for them",
            ));
        }
        let mut out = vec![0; HEADER];
        let label = &self.label[..self.label.len().min(16)];
        out[..label.len()].copy_from_slice(label);
        out[0x1A] = if self.protect { 0x10 } else { 0 };
        out[0x1B] = match self.media {
            Media::Dd2d => 0x00,
            Media::Dd => 0x10,
            Media::Hd => 0x20,
        };
        for (number, sectors) in self.tracks.iter().take(MAX_TRACKS).enumerate() {
            if sectors.is_empty() {
                continue;
            }
            let start = out.len() as u32;
            put_double(&mut out, 0x20 + 4 * number, start);
            for sector in sectors {
                let mut head = [0; 16];
                head[..4].copy_from_slice(&sector.id);
                put_word(&mut head, 4, sectors.len() as u16);
                head[6] = if sector.single { 0x40 } else { 0 };
                head[7] = if sector.deleted { 0x10 } else { 0 };
                head[8] = sector.status;
                put_word(&mut head, 14, sector.data.len() as u16);
                out.extend_from_slice(&head);
                out.extend_from_slice(&sector.data);
            }
        }
        let size = out.len() as u32;
        put_double(&mut out, 0x1C, size);
        Ok(out)
    }
}

impl Flat {
    /// The part that a plain image of a standard size would hold, or nothing when this is no standard disk or has
    /// data behind that part.
    fn standard(&self) -> Option<Range<usize>> {
        let shape = PLAIN.into_iter().find(|(sector, sectors, _)| (*sector, *sectors) == (self.sector, self.sectors));
        let size = plain_size(shape.filter(|_| self.first == self.sector)?);
        let rest = self.data.get(size..).unwrap_or_default();
        is_filler(rest).then_some(0..size.min(self.data.len()))
    }
}

fn is_filler(data: &[u8]) -> bool {
    end_without_filler(data) == 0
}

fn end_without_filler(data: &[u8]) -> usize {
    data.iter().rposition(|byte| !FILLER.contains(byte)).map_or(0, |last| last + 1)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn disk(tracks: usize) -> Vec<u8> {
        (0..tracks * 8192).map(|at| (at / 1024 % 251 + 1) as u8).collect()
    }

    #[test]
    fn a_plain_disk_comes_back() {
        let data = disk(154);
        let floppy = Floppy::from_plain(&data, 1024, 8, Media::Hd).unwrap();
        assert_eq!(floppy.to_hdm().unwrap(), data);
        let flat = floppy.flat();
        assert_eq!((flat.sector, flat.sectors, flat.first), (1024, 8, 1024));
        assert_eq!(flat.data, data);
    }

    #[test]
    fn filler_at_the_end_does_not_count() {
        let data = disk(10);
        let short = Floppy::from_plain(&data, 1024, 8, Media::Hd).unwrap();
        assert!(short.to_hdm().is_none());
        let mut plain = data.clone();
        plain.resize(HDM_SIZE, 0xE5);
        let whole = Floppy::from_plain(&plain, 1024, 8, Media::Hd).unwrap();
        assert_eq!(whole.sector_sum(), short.sector_sum());
        let mut longer = plain.clone();
        longer.extend_from_slice(&[0xF6; 8192]);
        let longer = Floppy::from_plain(&longer, 1024, 8, Media::Hd).unwrap();
        assert_eq!(longer.sector_sum(), short.sector_sum());
        assert_eq!(longer.to_hdm().unwrap(), plain);
    }

    #[test]
    fn unusual_disks_do_not_become_plain() {
        let data = disk(154);
        let good = Floppy::from_plain(&data, 1024, 8, Media::Hd).unwrap();
        let changes: [fn(&mut Floppy<'_>); 9] = [
            |disk| disk.tracks[3][2].status = 0xB0,
            |disk| disk.tracks[3][2].deleted = true,
            |disk| disk.tracks[3][2].single = true,
            |disk| disk.tracks[3][2].id[0] = 40,
            |disk| disk.tracks[3][2].id[2] = 9,
            |disk| disk.tracks[3][2].id[2] = 1,
            |disk| _ = disk.tracks[3].pop(),
            |disk| disk.tracks[3].clear(),
            |disk| disk.tracks[3][2].data = Cow::Owned(vec![1; 512]),
        ];
        for (number, change) in changes.iter().enumerate() {
            let mut bad = good.clone();
            change(&mut bad);
            assert!(bad.to_hdm().is_none(), "change {number}");
        }
    }

    #[test]
    fn the_track_length_that_most_tracks_have_counts() {
        let long = [7; 1024];
        let mut disk = Floppy::new(Media::Hd);
        for track in [0, 1, 3] {
            for number in 1..=2 {
                disk.add(track, Sector::plain(track, number, &long)).unwrap();
            }
        }
        disk.tracks[1].push(Sector::plain(1, 3, &long));
        disk.tracks[3].pop();
        disk.tracks.push(vec![Sector::plain(4, 2, &[2; 1024]), Sector::plain(4, 1, &[1; 1024])]);
        let flat = disk.flat();
        assert_eq!(flat.data.len(), 5 * 2048);
        assert!(flat.data[..4096].iter().all(|byte| *byte == 7));
        assert!(flat.data[4096..6144].iter().all(|byte| *byte == 0));
        assert_eq!([flat.data[8192], flat.data[9216]], [1, 2]);
    }

    #[test]
    fn impossible_tracks_are_refused() {
        let data = [0; 128];
        let mut disk = Floppy::new(Media::Hd);
        for number in 0..MAX_SECTORS {
            disk.add(0, Sector::plain(0, number, &data)).unwrap();
        }
        assert!(disk.add(0, Sector::plain(0, 1, &data)).is_err());
        let large = vec![0; MAX_TRACK];
        disk.add(1, Sector::plain(1, 1, &large)).unwrap();
        assert!(disk.add(1, Sector::plain(1, 1, &data)).is_err());
    }
}
