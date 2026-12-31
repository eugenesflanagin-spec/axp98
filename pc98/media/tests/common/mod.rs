// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Makes disk images of every form for the tests. Nothing here uses the crate, so a mistake in a reader cannot hide
//! behind the same mistake in a writer. All contents are computed; no real disk is in this repository.

#![allow(dead_code)]

/// A small generator of numbers that only look random. The same seed gives the same numbers.
pub struct Dice(pub u64);

impl Dice {
    pub fn next(&mut self) -> u64 {
        // xorshift64*, by George Marsaglia and Sebastiano Vigna.
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        self.0.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }

    pub fn below(&mut self, limit: usize) -> usize {
        (self.next() % limit.max(1) as u64) as usize
    }
}

/// Contents of a disk: every sector different, without zeros.
pub fn content(size: usize, sector: usize) -> Vec<u8> {
    (0..size)
        .map(|at| {
            let (number, place) = (at / sector, at % sector);
            match place {
                0 => (number % 255 + 1) as u8,
                1 => (number / 255 + 1) as u8,
                _ => ((number * 7 + place * 13) % 255 + 1) as u8,
            }
        })
        .collect()
}

/// A track for the builders: sectors with their numbers.
pub struct Track {
    pub single: bool,
    pub sectors: Vec<(u8, Vec<u8>)>,
}

/// The tracks of plain sectors with one size.
pub fn tracks(data: &[u8], sector: usize, sectors: usize) -> Vec<Track> {
    data.chunks(sector * sectors)
        .map(|track| Track {
            single: false,
            sectors: track.chunks(sector).enumerate().map(|(n, body)| (n as u8 + 1, body.to_vec())).collect(),
        })
        .collect()
}

/// The tracks of a 1.2 MB BASIC disk.
pub fn basic_tracks(data: &[u8]) -> Vec<Track> {
    let (first, rest) = data.split_at(26 * 128);
    let mut all = tracks(first, 128, 26);
    all[0].single = true;
    all.extend(tracks(rest, 256, 26));
    all
}

fn size_code(body: &[u8]) -> u8 {
    (body.len() / 128).trailing_zeros() as u8
}

fn put(out: &mut [u8], at: usize, bytes: &[u8]) {
    out[at..at + bytes.len()].copy_from_slice(bytes);
}

pub fn d88(tracks: &[Track], label: &[u8], protect: bool, media: u8) -> Vec<u8> {
    let mut out = vec![0; 0x2B0];
    put(&mut out, 0, label);
    out[0x1A] = if protect { 0x10 } else { 0 };
    out[0x1B] = media;
    for (number, track) in tracks.iter().enumerate() {
        if track.sectors.is_empty() {
            continue;
        }
        let start = (out.len() as u32).to_le_bytes();
        put(&mut out, 0x20 + 4 * number, &start);
        for (sector, body) in &track.sectors {
            let mut head = [0; 16];
            put(&mut head, 0, &[(number / 2) as u8, (number % 2) as u8, *sector, size_code(body)]);
            put(&mut head, 4, &(track.sectors.len() as u16).to_le_bytes());
            head[6] = if track.single { 0x40 } else { 0 };
            put(&mut head, 14, &(body.len() as u16).to_le_bytes());
            out.extend_from_slice(&head);
            out.extend_from_slice(body);
        }
    }
    let size = (out.len() as u32).to_le_bytes();
    put(&mut out, 0x1C, &size);
    out
}

pub fn anex86(kind: u32, data: &[u8], [sector, sectors, heads, cylinders]: [u32; 4]) -> Vec<u8> {
    let mut out = vec![0; 4096];
    for (n, value) in [0, kind, 4096, data.len() as u32, sector, sectors, heads, cylinders].into_iter().enumerate() {
        put(&mut out, 4 * n, &value.to_le_bytes());
    }
    out.extend_from_slice(data);
    out
}

pub fn nfd0(tracks: &[Track]) -> Vec<u8> {
    const HEADER: usize = 0x120 + 163 * 26 * 16;
    let mut out = vec![0; HEADER];
    put(&mut out, 0, b"T98FDDIMAGE.R0\0");
    put(&mut out, 0x110, &(HEADER as u32).to_le_bytes());
    out[0x115] = 2;
    out[0x120..].fill(0xFF);
    for (number, track) in tracks.iter().enumerate() {
        for (index, (sector, body)) in track.sectors.iter().enumerate() {
            let place = [(number / 2) as u8, (number % 2) as u8, *sector, size_code(body)];
            let mut entry = [0; 16];
            put(&mut entry, 0, &place);
            entry[4] = u8::from(!track.single);
            entry[10] = 0x90;
            put(&mut out, 0x120 + (number * 26 + index) * 16, &entry);
            out.extend_from_slice(body);
        }
    }
    out
}

/// `again` sectors have a second reading behind them, and each track has a reading of the whole track.
pub fn nfd1(tracks: &[Track], again: bool) -> Vec<u8> {
    let extra = if again { 1 } else { 0 };
    let header = 0x120 + 164 * 4 + tracks.iter().map(|t| 16 + 16 * (t.sectors.len() + extra)).sum::<usize>();
    let (mut out, mut table) = (vec![0; 0x120 + 164 * 4], Vec::new());
    put(&mut out, 0, b"T98FDDIMAGE.R1\0");
    put(&mut out, 0x110, &(header as u32).to_le_bytes());
    let mut data = Vec::new();
    for (number, track) in tracks.iter().enumerate() {
        let start = ((out.len() + table.len()) as u32).to_le_bytes();
        put(&mut out, 0x120 + 4 * number, &start);
        let mut head = [0; 16];
        put(&mut head, 0, &(track.sectors.len() as u16).to_le_bytes());
        put(&mut head, 2, &(extra as u16).to_le_bytes());
        table.extend_from_slice(&head);
        for (sector, body) in &track.sectors {
            let mut entry = [0; 16];
            put(&mut entry, 0, &[(number / 2) as u8, (number % 2) as u8, *sector, size_code(body)]);
            entry[4] = u8::from(!track.single);
            entry[10] = extra as u8;
            entry[11] = 0x90;
            table.extend_from_slice(&entry);
            data.extend_from_slice(body);
            if again {
                data.extend(body.iter().map(|byte| !byte));
            }
        }
        if again {
            let mut entry = [0; 16];
            entry[9] = 1; // read twice
            put(&mut entry, 10, &600u32.to_le_bytes());
            table.extend_from_slice(&entry);
            data.extend_from_slice(&[0xAA; 1200]);
        }
    }
    out.extend_from_slice(&table);
    assert_eq!(out.len(), header);
    out.extend_from_slice(&data);
    out
}

/// Sectors that hold only one value are not stored.
pub fn vfdd(tracks: &[Track], label: &[u8]) -> Vec<u8> {
    let mut out = vec![0; 0xDC + 160 * 26 * 12];
    put(&mut out, 0, b"VFD1.00\0");
    put(&mut out, 8, label);
    out[0xDC..].fill(0xFF);
    for (number, track) in tracks.iter().enumerate() {
        for (index, (sector, body)) in track.sectors.iter().enumerate() {
            let filled = body.iter().all(|byte| *byte == body[0]);
            let place = if filled { u32::MAX } else { out.len() as u32 };
            let mut entry = [0; 12];
            put(&mut entry, 0, &[(number / 2) as u8, (number % 2) as u8, *sector, size_code(body), body[0]]);
            entry[6] = u8::from(!track.single);
            entry[7] = 1;
            put(&mut entry, 8, &place.to_le_bytes());
            put(&mut out, 0xDC + (number * 26 + index) * 12, &entry);
            if !filled {
                out.extend_from_slice(body);
            }
        }
    }
    out
}

/// `marked` tracks are in the list; `stored` tracks are in the file.
pub fn dcp(kind: u8, tracks: &[Track], marked: impl Fn(usize) -> bool, stored: impl Fn(usize) -> bool) -> Vec<u8> {
    let mut out = vec![0; 162];
    out[0] = kind;
    for (number, track) in tracks.iter().enumerate() {
        out[1 + number] = u8::from(marked(number));
        if stored(number) {
            track.sectors.iter().for_each(|(_, body)| out.extend_from_slice(body));
        }
    }
    out[1 + 154] = 1;
    out
}

/// The index and the `.dat` of a 2HD image.
pub fn two_hd(tracks: &[Track], version: &[u8; 4]) -> (Vec<u8>, Vec<u8>) {
    let mut index = [b"ver ", &version[..], b"  "].concat();
    if version == b"1.20" {
        index.push(0);
    }
    index.push(77);
    let mut data = Vec::new();
    for (number, track) in tracks.iter().enumerate() {
        index.extend_from_slice(&[track.sectors.len() as u8, u8::from(!track.single)]);
        for (sector, body) in &track.sectors {
            let filled = body.iter().all(|byte| *byte == body[0]);
            let size = size_code(body);
            let fill = if filled { body[0] } else { 0 };
            let place = [(number / 2) as u8, (number % 2) as u8];
            index.extend_from_slice(&[u8::from(filled), fill, place[0], place[1], *sector, size, size, 0]);
            if !filled {
                data.extend_from_slice(body);
            }
        }
    }
    (index, data)
}

pub fn fim(data: &[u8]) -> Vec<u8> {
    [&[1; 256][..], data].concat()
}

pub fn nhd(data: &[u8], [sector, sectors, heads, cylinders]: [u32; 4]) -> Vec<u8> {
    let mut out = vec![0; 512];
    put(&mut out, 0, b"T98HDDIMAGE.R0\0");
    put(&mut out, 0x110, &512u32.to_le_bytes());
    put(&mut out, 0x114, &cylinders.to_le_bytes());
    for (at, value) in [(0x118, heads), (0x11A, sectors), (0x11C, sector)] {
        put(&mut out, at, &(value as u16).to_le_bytes());
    }
    out.extend_from_slice(data);
    out
}

pub fn thd(data: &[u8], cylinders: u16) -> Vec<u8> {
    let mut out = vec![0; 256];
    put(&mut out, 0, &cylinders.to_le_bytes());
    out.extend_from_slice(data);
    out
}
