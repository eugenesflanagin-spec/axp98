// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Damaged and hostile files: cut, with changed bytes, with gigantic numbers, put together from pieces. Whatever comes,
//! the answer is a value or an error, it comes soon, and it does not take much memory.
//!
//! The files are different in every round, but the same in every run. More rounds:
//! `PC98_MEDIA_ROUNDS=100000 cargo test --release -p pc98-media --test damage`. Another beginning: `PC98_MEDIA_SEED=5`.

// The memory can only be measured by an allocator, and Rust knows no allocator without `unsafe`.
#![allow(unsafe_code)]

mod common;

use std::{
    alloc::{GlobalAlloc, Layout, System},
    fs,
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
    time::{Duration, Instant},
};

use common::*;
use pc98_media::{
    Form, Image, Kind,
    fat::Volume,
    floppy::MAX_TRACKS,
    names::Table,
    patch,
    volume::{Folder, Options, build},
};

/// Counts the bytes in use and remembers the most.
struct Meter;

static NOW: AtomicUsize = AtomicUsize::new(0);
static MOST: AtomicUsize = AtomicUsize::new(0);

impl Meter {
    fn more(bytes: usize) {
        let now = NOW.fetch_add(bytes, Ordering::Relaxed) + bytes;
        MOST.fetch_max(now, Ordering::Relaxed);
    }
}

// SAFETY: every call goes on to the allocator of the system with the same arguments.
unsafe impl GlobalAlloc for Meter {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        Self::more(layout.size());
        unsafe { System.alloc(layout) }
    }

    unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 {
        Self::more(layout.size());
        unsafe { System.alloc_zeroed(layout) }
    }

    unsafe fn dealloc(&self, place: *mut u8, layout: Layout) {
        NOW.fetch_sub(layout.size(), Ordering::Relaxed);
        unsafe { System.dealloc(place, layout) }
    }
}

#[global_allocator]
static METER: Meter = Meter;

/// Runs one step and complains when it needs more than `limit` bytes or ten seconds.
fn measured<T>(what: &str, limit: usize, step: impl FnOnce() -> T) -> T {
    let before = NOW.load(Ordering::Relaxed);
    MOST.store(before, Ordering::Relaxed);
    let start = Instant::now();
    let value = step();
    let used = MOST.load(Ordering::Relaxed) - before;
    assert!(used <= limit, "{what}: {used} bytes of memory");
    assert!(start.elapsed() < Duration::from_secs(10), "{what}: {:?}", start.elapsed());
    value
}

fn setting(name: &str, usual: usize) -> usize {
    std::env::var(name).ok().and_then(|text| text.parse().ok()).unwrap_or(usual)
}

/// Damages a file. The first `head` bytes are hit more often, because the tables are there.
fn damage(dice: &mut Dice, file: &mut Vec<u8>, head: usize) {
    for _ in 0..=dice.below(4) {
        if file.is_empty() {
            return;
        }
        let range = if dice.below(4) > 0 { head.min(file.len()) } else { file.len() };
        let at = dice.below(range);
        let end = file.len();
        match dice.below(9) {
            0 => file.truncate(at),
            1 => file[at] = dice.next() as u8,
            2 => file[at] ^= 1 << dice.below(8),
            3 => file[at..end.min(at + 4)].fill(0xFF),
            4 => file[at..end.min(at + 4)].fill(0),
            5 => {
                // A number near the size of the file.
                let value = ((end + dice.below(64)).wrapping_sub(32) as u32).to_le_bytes();
                let length = 4.min(end - at);
                file[at..at + length].copy_from_slice(&value[..length]);
            }
            6 => {
                // The same piece at another place.
                let (from, length) = (dice.below(range), 1 + dice.below(64));
                let piece = file[from..end.min(from + length)].to_vec();
                let length = piece.len().min(end - at);
                file[at..at + length].copy_from_slice(&piece[..length]);
            }
            7 => file.truncate(end - dice.below(40).min(end)),
            _ => {
                let more = dice.below(40);
                file.extend((0..more).map(|n| n as u8));
            }
        }
    }
}

/// A hard disk that is too large is refused before its sectors are read.
fn large_disks() {
    let place = temporary("large");
    let shape = [512, 17, 8, 7720];
    let size = 512 * 17 * 8 * 7720;
    let mut hdi = anex86(0, &[], shape);
    hdi[12..16].copy_from_slice(&(size as u32).to_le_bytes());
    for (ending, head, start) in [("hdi", hdi, 4096), ("nhd", nhd(&[], shape), 512)] {
        let path = place.join("large").with_extension(ending);
        fs::write(&path, head).unwrap();
        fs::File::options().write(true).open(&path).unwrap().set_len(start + size).unwrap();
        let error = measured(ending, 1 << 16, || Image::open(&path).unwrap_err());
        assert_eq!((error.kind, &*error.reason), (Kind::TooLarge, "this hard disk is larger than 512 MB"));
    }
    fs::remove_dir_all(&place).unwrap();
}

/// Uses everything that an image offers.
fn use_image(file: Vec<u8>, ending: &str, companion: Option<Vec<u8>>) -> bool {
    let Ok(image) = Image::from_bytes(file, ending, companion) else { return false };
    if let Some(disk) = image.hard_disk() {
        _ = image.for_engine(0).unwrap();
        if let Ok((volume, _)) = Volume::on_hard_disk(disk.shape, image.hard_disk_sectors()) {
            _ = volume.free();
            _ = volume.read_all(|_, _| Ok(()));
        }
        return true;
    }
    for number in 0..image.disks() {
        // An image that was opened can be used, always.
        let floppy = image.floppy(number).unwrap();
        let flat = floppy.flat();
        _ = image.for_engine(number).unwrap();
        // Only an FDI image can have more tracks than a D88 image has room for.
        match floppy.to_d88() {
            Ok(d88) => {
                let again = Image::from_bytes(d88, "d88", None).unwrap();
                assert_eq!(again.floppy(0).unwrap().tracks.concat(), floppy.tracks.concat());
            }
            Err(error) => assert!(image.form() == Form::Fdi && floppy.tracks.len() > MAX_TRACKS, "{error}"),
        }
        if let Ok(volume) = Volume::on_floppy(&flat) {
            for entry in volume.entries().unwrap_or_default() {
                _ = volume.read(&entry);
            }
        }
    }
    true
}

fn images(rounds: usize, dice: &mut Dice) {
    // Small disks, so that many rounds are possible.
    let (sectors, plain) = (content(12 * 8 * 1024, 1024), content(1_261_568, 1024));
    let small = tracks(&sectors, 1024, 8);
    let basic = basic_tracks(&content(26 * 128 + 5 * 26 * 256, 128));
    let first = |track: usize| track < 12;
    let (index, data) = two_hd(&small, b"1.10");
    let several = [d88(&small, b"A", false, 0x20), d88(&basic, b"B", true, 0x20)].concat();
    let hard = content(153 * 4 * 33 * 256, 256);
    let shape = [256, 33, 4, 153];
    let files = [
        ("d88", d88(&small, b"NAME", false, 0x20), 0x2B0, None),
        ("d88", several, 0x2B0, None),
        ("nfd", nfd0(&small), 0x2000, None),
        ("nfd", nfd1(&small, true), 0x1000, None),
        ("nfd", nfd1(&basic, false), 0x1000, None),
        ("fdd", vfdd(&small, b"NAME"), 0x1000, None),
        ("dcp", dcp(1, &small, first, first), 162, None),
        ("dcp", dcp(0x11, &basic, |track| track < 6, |track| track < 6), 162, None),
        ("2hd", index, 1024, Some(data)),
        ("fdi", anex86(0x90, &sectors, [1024, 8, 2, 6]), 32, None),
        ("fim", fim(&plain), 300, None),
        ("hdm", plain, 2048, None),
        ("hdi", anex86(0, &hard, shape), 32, None),
        ("nhd", nhd(&hard, shape), 0x120, None),
        ("thd", thd(&content(8 * 33 * 256 * 5, 256), 5), 4, None),
    ];
    for (ending, file, head, companion) in &files {
        assert!(use_image(file.clone(), ending, companion.clone()), "{ending}: the undamaged file");
        let mut taken = 0;
        for round in 0..rounds {
            let mut bad = file.clone();
            damage(dice, &mut bad, *head);
            // Sometimes with a wrong name.
            let ending = if dice.below(8) == 0 { files[dice.below(files.len())].0 } else { ending };
            let limit = 48 << 20;
            let what = format!("{ending}, round {round}");
            taken += usize::from(measured(&what, limit, || use_image(bad, ending, companion.clone())));
        }
        println!("{ending}: {taken} of {rounds} damaged files were still images");
    }
    // Every length near the borders of the tables.
    for (ending, file, head, companion) in &files[..11] {
        for length in (0..head + 40).step_by(if *head > 1024 { 37 } else { 1 }).filter(|length| *length < file.len()) {
            _ = use_image(file[..length].to_vec(), ending, companion.clone());
        }
    }
}

fn temporary(name: &str) -> PathBuf {
    let path = std::env::temp_dir().join(format!("pc98-media-damage-{}-{name}", std::process::id()));
    fs::create_dir_all(&path).unwrap();
    path
}

fn volumes(rounds: usize, dice: &mut Dice) {
    let place = temporary("volume");
    let folder = place.join("drive_c");
    for (path, data) in [("A/B/C.DAT", 5000), ("A/D.DAT", 3000), ("E.DAT", 100), ("F/G.DAT", 0), ("long name", 9)] {
        let path = folder.join(path);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(path, content(data, 512)).unwrap();
    }
    let built = build(&folder, &Table::default(), &Options { free: 0, ..Options::default() }).unwrap();
    // The table of parts, the boot record, the FAT, the first folder and the first files.
    let start = 4096 + built.shape.cylinder();
    let mut taken = 0;
    for round in 0..rounds {
        let mut bad = built.image.clone();
        for _ in 0..=dice.below(6) {
            let (from, length) = [
                (4096 + 256, 32),
                (start, 64),
                (start + 1024, 40),
                (start + 9 * 1024, 256),
                (start + 25 * 1024, 20_000),
            ][dice.below(5)];
            let at = from + dice.below(length);
            match dice.below(4) {
                0 => bad[at] = dice.next() as u8,
                1 => bad[at..at + 2].copy_from_slice(&(dice.below(20) as u16).to_le_bytes()),
                2 => bad[at] = b"/.\\\0\xE5\x05"[dice.below(6)],
                _ => {
                    let from = from + dice.below(length / 32) * 32;
                    let piece = bad[from..from + 32].to_vec();
                    let at = at / 32 * 32;
                    bad[at..at + 32].copy_from_slice(&piece);
                }
            }
        }
        measured(&format!("volume, round {round}"), 48 << 20, || {
            _ = use_image(bad.clone(), "hdi", None);
            if let Ok(changes) = built.state.changes(&bad) {
                taken += 1;
                for change in changes {
                    let inside = change.path.components().all(|part| matches!(part, std::path::Component::Normal(_)));
                    assert!(inside && change.path.components().count() > 0, "{:?}", change.path);
                }
            }
        });
        // Carried out, now and then.
        if round % 20 == 0 {
            let work = temporary("work");
            for part in ["drive_c", "history"] {
                fs::create_dir_all(work.join(part)).unwrap();
            }
            let folder = Folder { folder: &work.join("drive_c"), history: &work.join("history") };
            _ = folder.take(&mut built.state.clone(), &bad);
            assert_eq!(names(&work), ["drive_c", "history"]);
            fs::remove_dir_all(&work).unwrap();
        }
    }
    println!("volume: {taken} of {rounds} damaged disks could be compared");
    assert_eq!(names(&place), ["drive_c"]);
    fs::remove_dir_all(&place).unwrap();
}

fn names(folder: &Path) -> Vec<String> {
    let mut names: Vec<_> =
        fs::read_dir(folder).unwrap().map(|entry| entry.unwrap().file_name().into_string().unwrap()).collect();
    names.sort();
    names
}

fn patches(rounds: usize, dice: &mut Dice) {
    let original = content(5000, 512);
    let ips = b"PATCH\0\0\x10\0\x04ABCD\0\x01\0\0\0\x01\0Z\0\x10\0\0\x02xyEOF".to_vec();
    assert!(patch::apply(&original, &ips).unwrap().changed);
    for round in 0..rounds * 10 {
        let mut bad = ips.clone();
        damage(dice, &mut bad, 64);
        // The result can have 16.8 MB, and three times as much is in use while it grows.
        measured(&format!("IPS, round {round}"), 56 << 20, || _ = patch::apply(&original, &bad));
        // A BPS patch with correct sums and random actions.
        let mut bps = b"BPS1".to_vec();
        packed(&mut bps, original.len());
        packed(&mut bps, dice.below(20_000));
        packed(&mut bps, 0);
        for _ in 0..dice.below(12) {
            let bits = dice.below(18);
            packed(&mut bps, dice.below(1 << bits));
        }
        bps.extend_from_slice(&sum(&original).to_le_bytes());
        bps.extend_from_slice(&[0; 4]);
        let last = sum(&bps).to_le_bytes();
        bps.extend_from_slice(&last);
        // The sum of the new file is 0 here, which only the empty file has. A patch that makes this one is a good patch.
        measured(&format!("BPS, round {round}"), 4 << 20, || {
            assert!(patch::apply(&original, &bps).map_or(true, |new| new.data.is_empty()));
        });
    }
}

fn packed(out: &mut Vec<u8>, mut number: usize) {
    while number > 0x7F {
        out.push((number & 0x7F) as u8);
        number = (number >> 7) - 1;
    }
    out.push(number as u8 | 0x80);
}

fn sum(data: &[u8]) -> u32 {
    !data.iter().fold(!0u32, |sum, byte| {
        (0..8).fold(sum ^ u32::from(*byte), |sum, _| if sum & 1 == 1 { sum >> 1 ^ 0xEDB8_8320 } else { sum >> 1 })
    })
}

fn tables(rounds: usize, dice: &mut Dice) {
    let good =
        r#"{"format": 1, "names": [{"file": "a/long name", "dos": "LONG_NAM"}, {"file": "ゲ", "dos": "<EB9F>"}]}"#;
    assert_eq!(Table::read(good.as_bytes()).unwrap().len(), 2);
    for _ in 0..rounds * 10 {
        let mut bad = good.as_bytes().to_vec();
        damage(dice, &mut bad, good.len());
        if let Ok(table) = Table::read(&bad) {
            assert_eq!(Table::read(table.write().as_bytes()).unwrap(), table);
        }
    }
}

/// One test, because the memory of all threads is counted together.
#[test]
fn damaged_files() {
    let rounds = setting("PC98_MEDIA_ROUNDS", 150);
    let mut dice = Dice(setting("PC98_MEDIA_SEED", 98).max(1) as u64);
    large_disks();
    images(rounds, &mut dice);
    volumes(rounds, &mut dice);
    patches(rounds, &mut dice);
    tables(rounds, &mut dice);
}
