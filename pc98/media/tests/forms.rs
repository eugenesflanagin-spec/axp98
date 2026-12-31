// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Every form of an image: the same disk has the same sum in all of them, and an engine gets a form that it reads.

mod common;

use common::*;
use pc98_contract::{engine::ImageKind, sha256};
use pc98_media::{
    Form, Image, Kind, MediaError, NewFloppy,
    floppy::{Floppy, HDM_SIZE, Sector},
};

const BASIC_SIZE: usize = 26 * 128 + 153 * 26 * 256;

fn open(file: &[u8], ending: &str) -> Image {
    Image::from_bytes(file.to_vec(), ending, None).unwrap_or_else(|error| panic!("{ending}: {error}"))
}

fn fault(file: &[u8], ending: &str) -> MediaError {
    Image::from_bytes(file.to_vec(), ending, None).err().unwrap_or_else(|| panic!("{ending}: this was taken"))
}

/// A 1.2 MB disk whose sector 100 is filled with one byte and whose last tracks are empty.
fn large() -> Vec<u8> {
    let mut data = content(HDM_SIZE, 1024);
    data[100 * 1024..101 * 1024].fill(0x42);
    data[150 * 8192..].fill(0xE5);
    data
}

fn sum(data: &[u8]) -> String {
    let end = data.iter().rposition(|byte| ![0, 0xE5, 0xF6].contains(byte)).map_or(0, |last| last + 1);
    sha256::hex(&data[..end])
}

#[test]
fn one_disk_in_every_form() {
    let data = large();
    let disk = tracks(&data, 1024, 8);
    let all = |_| true;
    let used = |track| track < 150;
    let files = [
        (Form::Plain, "hdm", data.clone()),
        (Form::Plain, "dcu", data.clone()),
        (Form::D88, "d88", d88(&disk, b"LABEL", true, 0x20)),
        (Form::Fdi, "fdi", anex86(0x90, &data, [1024, 8, 2, 77])),
        (Form::Nfd, "nfd", nfd0(&disk)),
        (Form::Nfd, "nfd", nfd1(&disk, false)),
        (Form::Nfd, "nfd", nfd1(&disk, true)),
        (Form::Vfdd, "fdd", vfdd(&disk, b"\x83\x89\x83\x78")),
        (Form::Dcp, "dcp", dcp(1, &disk, all, all)),
        (Form::Dcp, "dcp", dcp(1, &disk, used, used)),
        (Form::Dcp, "dcu", dcp(1, &disk, used, all)),
        (Form::Fim, "fim", fim(&data)),
        (Form::Fim, "dip", fim(&data)),
    ];
    for (form, ending, file) in files {
        let image = open(&file, ending);
        assert_eq!((image.form(), image.disks()), (form, 1), "{ending}");
        assert!(image.hard_disk().is_none());
        assert_eq!(image.sector_sum(0).unwrap(), sum(&data), "{ending}");
        assert!(image.floppy(1).is_err() && image.for_engine(1).is_err() && image.sector_sum(1).is_err());
        let (kind, given) = image.for_engine(0).unwrap();
        match form {
            Form::D88 | Form::Fdi | Form::Nfd => assert_eq!(given, file, "{ending}"),
            _ => {
                assert_eq!(kind, ImageKind::Hdm, "{ending}");
                assert_eq!(given, data, "{ending}");
            }
        }
        // Through a D88 and back.
        let again = open(&image.floppy(0).unwrap().to_d88().unwrap(), "");
        assert_eq!(again.sector_sum(0).unwrap(), sum(&data), "{ending}");
        assert_eq!(again.floppy(0).unwrap().to_hdm().unwrap(), data, "{ending}");
        assert_eq!(again.floppy(0).unwrap().tracks, image.floppy(0).unwrap().tracks, "{ending}");
    }
}

#[test]
fn a_disk_with_an_index() {
    let data = large();
    for version in [b"1.10", b"1.20"] {
        let (index, sectors) = two_hd(&tracks(&data, 1024, 8), version);
        assert_eq!(sectors.len(), 149 * 8192 + 7 * 1024);
        let image = Image::from_bytes(index.clone(), "2hd", Some(sectors.clone())).unwrap();
        assert_eq!(image.form(), Form::TwoHd);
        assert_eq!(image.sector_sum(0).unwrap(), sum(&data));
        assert_eq!(image.for_engine(0).unwrap(), (ImageKind::Hdm, data.as_slice().into()));
        assert_eq!(fault(&index, "2hd").kind, Kind::File);
        for wrong in [sectors[1..].to_vec(), [&sectors[..], b"1"].concat(), Vec::new()] {
            assert_eq!(Image::from_bytes(index.clone(), "2hd", Some(wrong)).unwrap_err().kind, Kind::Damaged);
        }
    }
}

#[test]
fn a_basic_disk_in_every_form() {
    let data = content(BASIC_SIZE, 128);
    let disk = basic_tracks(&data);
    let all = |_| true;
    // The first track is shorter than the others, so its place in the row is filled with zeros.
    let mut flat = data[..26 * 128].to_vec();
    flat.resize(26 * 256, 0);
    flat.extend_from_slice(&data[26 * 128..]);
    let mut with_gap = flat.clone();
    with_gap[26 * 128..26 * 256].fill(0x40);
    let (index, sectors) = two_hd(&disk, b"1.10");
    let files = [
        ("d88", d88(&disk, b"", false, 0x20)),
        ("nfd", nfd0(&disk)),
        ("nfd", nfd1(&disk, true)),
        ("fdd", vfdd(&disk, b"")),
        ("dcp", dcp(0x11, &disk, all, all)),
        ("hdb", data.clone()),
        ("fim", fim(&flat)),
        ("fim", fim(&with_gap)),
        ("2hd", index),
    ];
    for (ending, file) in files {
        let image = Image::from_bytes(file, ending, Some(sectors.clone())).unwrap();
        assert_eq!(image.sector_sum(0).unwrap(), sum(&flat), "{ending}");
        let floppy = image.floppy(0).unwrap();
        assert_eq!(floppy.tracks.iter().filter(|track| track[0].single).count(), 1, "{ending}");
        assert!(floppy.tracks[0][0].single && floppy.to_hdm().is_none(), "{ending}");
        let (kind, given) = image.for_engine(0).unwrap();
        assert_eq!(kind, if ending == "nfd" { ImageKind::Nfd } else { ImageKind::D88 });
        assert_eq!(open(&given, "").floppy(0).unwrap().tracks, floppy.tracks, "{ending}");
    }
}

#[test]
fn the_other_standard_sizes() {
    for (size, sector, sectors, kind) in
        [(1_228_800, 512, 15, 2), (1_474_560, 512, 18, 3), (737_280, 512, 9, 5), (655_360, 512, 8, 4)]
    {
        let data = content(size, sector);
        let disk = tracks(&data, sector, sectors);
        for (ending, file) in [
            ("img", data.clone()),
            ("fim", fim(&data)),
            ("dcp", dcp(kind, &disk, |_| true, |_| true)),
            ("dcp", dcp(kind, &disk, |track| track != 3, |_| true)),
            ("fdi", anex86(0x30, &data, [sector as u32, sectors as u32, 2, 80])),
            ("d88", d88(&disk, b"", false, 0x10)),
        ] {
            let image = open(&file, ending);
            assert_eq!(image.sector_sum(0).unwrap(), sum(&data), "{size} {ending}");
            if !matches!(ending, "fdi" | "d88") {
                assert_eq!(image.for_engine(0).unwrap().0, ImageKind::D88, "{size} {ending}");
            }
        }
    }
}

#[test]
fn tracks_that_a_copying_program_left_out() {
    let mut data = content(HDM_SIZE, 1024);
    data[5 * 8192..6 * 8192].fill(0);
    data[140 * 8192..].fill(0xE5);
    let stored = |track| track != 5 && track < 140;
    let image = open(&dcp(1, &tracks(&data, 1024, 8), stored, stored), "dcp");
    assert_eq!(image.for_engine(0).unwrap(), (ImageKind::Hdm, data.as_slice().into()));
    assert_eq!(image.sector_sum(0).unwrap(), sum(&data));
    assert_eq!(fault(&dcp(0xFF, &tracks(&data, 1024, 8), stored, stored), "dcp").kind, Kind::Unsupported);
}

#[test]
fn details_of_a_d88_disk() {
    let data = content(HDM_SIZE, 1024);
    let mut file = d88(&tracks(&data, 1024, 8), "ディスク".as_bytes(), true, 0x20);
    put_label(&mut file, &[0x83, 0x66, 0x83, 0x42]);
    let first = 0x2B0;
    file[first] = 9; // another cylinder than the place says
    file[first + 7] = 0x10;
    file[first + 8] = 0xB0;
    let second = first + 16 + 1024;
    file[second + 2] = 1; // the same number as the first
    let image = open(&file, "d88");
    let floppy = image.floppy(0).unwrap();
    assert!(floppy.protect);
    assert_eq!(pc98_media::sjis::decode(&floppy.label), "ディ");
    let [one, two] = &floppy.tracks[0][..2] else { panic!() };
    assert_eq!((one.id, one.deleted, one.status), ([9, 0, 1, 3], true, 0xB0));
    assert_eq!((two.id, two.deleted, two.status), ([0, 0, 1, 3], false, 0));
    assert!(floppy.to_hdm().is_none());
    assert_eq!(floppy.to_d88().unwrap(), file);
    // The first of two sectors with the same number counts.
    let flat = floppy.flat();
    assert_eq!(flat.data[..1024], data[..1024]);
    assert_eq!(flat.data[1024..2048], data[2048..3072]);
}

fn put_label(file: &mut [u8], label: &[u8]) {
    file[..17].fill(0);
    file[..label.len()].copy_from_slice(label);
}

#[test]
fn unusual_d88_disks() {
    let data = content(3 * 8 * 1024, 1024);
    let disk = tracks(&data, 1024, 8);
    let good = d88(&disk, b"", false, 0x20);
    let read = |file: &[u8]| open(file, "d88").floppy(0).unwrap().tracks.iter().map(Vec::len).collect::<Vec<_>>();
    assert_eq!(read(&good), [8, 8, 8]);
    let head = |track: usize, sector: usize| 0x2B0 + (track * 8 + sector) * 1040;
    // Sectors that could not be read: size 0, but their room is there.
    let mut room = good.clone();
    for (track, sector) in [(1, 2), (1, 3), (2, 0)] {
        room[head(track, sector) + 14..][..2].fill(0);
    }
    assert_eq!(read(&room), [8, 8, 8]);
    assert_eq!(open(&room, "d88").sector_sum(0).unwrap(), sum(&data));
    // The same without the room.
    let mut empty = disk;
    empty[1].sectors[2].1.clear();
    let mut short = d88(&empty, b"", false, 0x20);
    short[head(1, 2) + 3] = 3;
    let image = open(&short, "d88");
    assert_eq!(image.floppy(0).unwrap().tracks[1].iter().map(|sector| sector.data.len()).sum::<usize>(), 7 * 1024);
    // More sectors than the track says it has are not read; more than there can be neither.
    let mut many = good.clone();
    many[head(2, 0) + 4..][..2].fill(0xFF);
    assert_eq!(read(&many), [8, 8, 8]);
    // The last sector is cut.
    let mut cut = good[..good.len() - 1].to_vec();
    let size = (cut.len() as u32).to_le_bytes();
    cut[0x1C..0x20].copy_from_slice(&size);
    assert_eq!(fault(&cut, "d88").to_string(), "track 2 of this D88 disk goes past the end of the disk");
    assert_eq!(fault(&good[..good.len() - 1], "d88").to_string(), "this D88 image is cut short");
}

#[test]
fn several_disks_in_one_file() {
    let one = content(HDM_SIZE, 1024);
    let two = content(655_360, 512);
    let first = d88(&tracks(&one, 1024, 8), b"ONE", false, 0x20);
    let second = d88(&tracks(&two, 512, 8), b"TWO", true, 0x10);
    let blank = d88(&[], b"BLANK", false, 0x20);
    let mut file = [&first[..], &second, &blank].concat();
    file.extend_from_slice(b"some words of a proud owner");
    let image = open(&file, "d88");
    assert_eq!(image.disks(), 3);
    assert_eq!(image.for_engine(0).unwrap(), (ImageKind::D88, first.as_slice().into()));
    assert_eq!(image.for_engine(1).unwrap(), (ImageKind::D88, second.as_slice().into()));
    assert_eq!(image.sector_sum(1).unwrap(), sum(&two));
    assert_eq!(image.floppy(2).unwrap().tracks.len(), 0);
    assert_eq!(image.sector_sum(2).unwrap(), sum(&[]));
    assert_eq!(image.for_engine(3).unwrap_err().to_string(), "the image has no disk 4");
}

/// The engine gets an FDI image as it is, but a D88 image has room for 82 cylinders only.
#[test]
fn an_fdi_with_more_cylinders_than_a_d88_can_hold() {
    for (cylinders, fits) in [(82, true), (83, false), (86, false)] {
        let data = content(512 * 9 * 2 * cylinders, 512);
        let file = anex86(0x10, &data, [512, 9, 2, cylinders as u32]);
        let image = open(&file, "fdi");
        assert_eq!(image.for_engine(0).unwrap(), (ImageKind::Fdi, file.as_slice().into()));
        match image.floppy(0).unwrap().to_d88() {
            Ok(d88) => assert!(fits && open(&d88, "d88").sector_sum(0).unwrap() == sum(&data), "{cylinders}"),
            Err(error) => assert!(!fits && error.kind == Kind::TooLarge, "{cylinders}: {error}"),
        }
    }
    // Room without sectors needs no place in the table.
    let mut floppy = Floppy { tracks: vec![Vec::new(); 200], ..open(&large(), "hdm").floppy(0).unwrap() };
    assert!(floppy.to_d88().is_ok());
    floppy.tracks[199] = open(&large(), "hdm").floppy(0).unwrap().tracks[0].iter().map(owned).collect();
    assert!(floppy.to_d88().is_err());
}

fn owned(sector: &Sector<'_>) -> Sector<'static> {
    let Sector { id, single, deleted, status, data } = sector.clone();
    Sector { id, single, deleted, status, data: data.into_owned().into() }
}

/// Nobody is told that a disk is missing, so a file with too many of them is refused.
#[test]
fn too_many_disks_in_one_file() {
    let blank = d88(&[], b"BLANK", false, 0x20);
    assert_eq!(open(&blank.repeat(64), "d88").disks(), 64);
    let error = fault(&blank.repeat(65), "d88");
    assert_eq!((error.kind, &*error.reason), (Kind::TooLarge, "this file holds more than 64 disks"));
}

#[test]
fn bytes_behind_an_fdi() {
    let data = large();
    let good = anex86(0x90, &data, [1024, 8, 2, 77]);
    let longer = [&good[..], &[1, 2, 3]].concat();
    let image = open(&longer, "fdi");
    assert_eq!(image.for_engine(0).unwrap(), (ImageKind::Fdi, good.as_slice().into()));
    assert_eq!(fault(&good[..good.len() - 1], "fdi").to_string(), "this FDI image is cut short");
}

#[test]
fn hard_disks_in_every_form() {
    let shape = [256, 33, 4, 153];
    let data = content(153 * 4 * 33 * 256, 256);
    let mut counted = anex86(0, &data, shape);
    counted[12..16].copy_from_slice(&(153 * 4 * 33u32).to_le_bytes());
    for (form, ending, file) in [
        (Form::Hdi, "hdi", anex86(0, &data, shape)),
        (Form::Hdi, "hdi", counted),
        (Form::Nhd, "nhd", nhd(&data, shape)),
    ] {
        let mut longer = file.clone();
        longer.extend_from_slice(&[7; 100]);
        let image = open(&longer, ending);
        assert_eq!((image.form(), image.disks()), (form, 0));
        let disk = image.hard_disk().unwrap();
        assert!(disk.shape.is_standard() && !disk.shape.needs_pc9821());
        assert_eq!(image.hard_disk_sectors(), data);
        assert_eq!(image.sector_sum(0).unwrap(), sha256::hex(&data));
        assert_eq!(image.for_engine(0).unwrap().1, file);
        assert!(image.for_engine(1).is_err() && image.floppy(0).is_err());
        assert_eq!(fault(&file[..file.len() - 1], ending).to_string(), "this hard-disk image is cut short");
    }
    let data = content(615 * 8 * 33 * 256, 256);
    let image = open(&thd(&data, 615), "thd");
    assert_eq!(image.form(), Form::Thd);
    let (kind, given) = image.for_engine(0).unwrap();
    assert_eq!((kind, &*given), (ImageKind::Hdi, &*anex86(0, &data, [256, 33, 8, 615])));
}

#[test]
fn impossible_hard_disks() {
    let head = |shape| nhd(&[], shape);
    assert_eq!(fault(&head([256, 0, 4, 153]), "nhd").kind, Kind::Damaged);
    assert_eq!(fault(&head([256, 33, 0, 153]), "nhd").kind, Kind::Damaged);
    assert_eq!(fault(&head([100, 33, 4, 153]), "nhd").kind, Kind::Damaged);
    assert_eq!(fault(&head([256, 33, 4, u32::MAX]), "nhd").kind, Kind::Damaged);
    assert_eq!(fault(&head([2048, 255, 255, 65535]), "nhd").kind, Kind::TooLarge);
    assert_eq!(fault(&head([256, 33, 4, 153])[..200], "nhd").kind, Kind::Damaged);
    let mut far = head([256, 33, 4, 153]);
    far[0x110..0x114].fill(0xFF);
    assert_eq!(fault(&far, "nhd").kind, Kind::Damaged);
}

#[test]
fn files_that_are_something_else() {
    for (file, ending, kind) in [
        (&b""[..], "hdm", Kind::Damaged),
        (b"", "", Kind::Unknown),
        (b"hello", "txt", Kind::Unknown),
        (b"hello", "d88", Kind::Damaged),
        (b"hello", "nfd", Kind::Damaged),
        (b"T98FDDIMAGE.R0", "nfd", Kind::Damaged),
        (b"T98HDDIMAGE.R0", "nhd", Kind::Damaged),
        (b"VFD1.00", "fdd", Kind::Damaged),
        (b"ver 1.30  ", "2hd", Kind::Unsupported),
        (b"\x01", "dcp", Kind::Damaged),
        (b"", "fim", Kind::Damaged),
        (b"FDI2", "fdi", Kind::Unsupported),
        (b"PK\x03\x04", "zip", Kind::Unsupported),
        (b"CD001", "iso", Kind::Unsupported),
    ] {
        let companion = Some(Vec::new());
        let error = Image::from_bytes(file.to_vec(), ending, companion).unwrap_err();
        assert_eq!(error.kind, kind, "{ending}: {error}");
        assert!(!error.reason.contains('\n') && error.reason.len() > 10);
    }
    // Plain sectors without a name that says so need a DOS file system.
    let mut data = content(HDM_SIZE, 1024);
    assert_eq!(fault(&data, "").kind, Kind::Unknown);
    data[0] = 0xEB;
    data[1024..1027].copy_from_slice(&[0xFE, 0xFF, 0xFF]);
    assert_eq!(open(&data, "").form(), Form::Plain);
}

#[test]
fn new_floppies() {
    for (floppy, kind, sectors) in [(NewFloppy::Large, ImageKind::Hdm, 1232), (NewFloppy::Small, ImageKind::D88, 1280)]
    {
        let (made, file) = floppy.image();
        assert_eq!(made, kind);
        let image = open(&file, "hdm");
        let disk = image.floppy(0).unwrap();
        assert_eq!(disk.tracks.iter().map(Vec::len).sum::<usize>(), sectors);
        assert_eq!(image.sector_sum(0).unwrap(), sum(&[]));
    }
}

#[test]
fn files_on_the_disk() {
    let folder = std::env::temp_dir().join(format!("pc98-media-forms-{}", std::process::id()));
    std::fs::create_dir_all(&folder).unwrap();
    let data = large();
    let (index, sectors) = two_hd(&tracks(&data, 1024, 8), b"1.10");
    std::fs::write(folder.join("a.2HD"), index).unwrap();
    assert_eq!(Image::open(&folder.join("a.2HD")).unwrap_err().kind, Kind::File);
    std::fs::write(folder.join("a.DAT"), sectors).unwrap();
    let image = Image::open(&folder.join("a.2HD")).unwrap();
    assert_eq!(image.sector_sum(0).unwrap(), sum(&data));
    let error = Image::open(&folder).unwrap_err();
    assert_eq!((error.kind, &*error.reason), (Kind::File, "the image is no ordinary file"));
    let error = Image::open(&folder.join("missing.hdm")).unwrap_err();
    assert_eq!(error.kind, Kind::File);
    assert!(!error.reason.contains("missing"), "no path in a message");
    // A file that claims a gigantic size is refused before it is read.
    let huge = std::fs::File::create(folder.join("huge.hdm")).unwrap();
    huge.set_len(1 << 40).unwrap();
    assert_eq!(Image::open(&folder.join("huge.hdm")).unwrap_err().kind, Kind::Unknown);
    let mut head = nhd(&[], [512, 17, 8, 15000]);
    head.resize(4096, 0);
    std::fs::write(folder.join("huge.nhd"), head).unwrap();
    std::fs::File::options().write(true).open(folder.join("huge.nhd")).unwrap().set_len(1 << 40).unwrap();
    assert_eq!(Image::open(&folder.join("huge.nhd")).unwrap_err().kind, Kind::TooLarge);
    std::fs::remove_dir_all(&folder).unwrap();
}
