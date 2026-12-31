// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! A hard disk made from a folder, and the way back.
//!
//! The changes of a program are imitated: a second folder gets them, and a disk is made from it.
//! `tools/compare_tools.sh` does the same with mtools, which knows nothing about this crate.

mod common;

use std::{
    collections::BTreeMap,
    ffi::OsString,
    fs,
    os::unix::ffi::OsStringExt,
    path::{Path, PathBuf},
    sync::atomic::{AtomicU32, Ordering},
};

use common::{Dice, content};
use pc98_media::{
    Image, Kind,
    fat::Volume,
    names::Table,
    sjis,
    volume::{Built, Extra, Folder, Options, Outcome, State, What, build},
};

/// A folder for one test, gone when the test ends.
struct Place(PathBuf);

impl Place {
    fn new() -> Self {
        static NUMBER: AtomicU32 = AtomicU32::new(0);
        let number = NUMBER.fetch_add(1, Ordering::Relaxed);
        let path = std::env::temp_dir().join(format!("pc98-media-volume-{}-{number}", std::process::id()));
        for part in ["drive_c", "history"] {
            fs::create_dir_all(path.join(part)).unwrap();
        }
        Self(path)
    }

    fn drive(&self) -> PathBuf {
        self.0.join("drive_c")
    }

    fn history(&self) -> PathBuf {
        self.0.join("history")
    }

    fn put(&self, path: impl AsRef<Path>, data: &[u8]) {
        let path = self.drive().join(path);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(path, data).unwrap();
    }

    fn build(&self) -> Built {
        build(&self.drive(), &Table::default(), &Options::default()).unwrap()
    }

    /// The disk after a program has done to it what `act` does to a copy of the folder. The copy has the names of DOS.
    fn play(&self, state: &State, act: impl FnOnce(&Place)) -> Vec<u8> {
        let copy = Place::new();
        for (path, data) in tree(&self.drive()) {
            let Some(dos) = state.dos(&path) else { continue };
            // Names of DOS as raw Shift-JIS.
            let target = copy.drive().join(OsString::from_vec(dos.to_vec()));
            match data {
                None => fs::create_dir_all(target).unwrap(),
                Some(data) => copy.put(target, &data),
            }
        }
        act(&copy);
        build(&copy.drive(), &Table::default(), &Options::default()).unwrap().image
    }

    fn take(&self, state: &mut State, image: &[u8]) -> Outcome {
        Folder { folder: &self.drive(), history: &self.history() }.take(state, image).unwrap()
    }
}

impl Drop for Place {
    fn drop(&mut self) {
        _ = fs::remove_dir_all(&self.0);
    }
}

/// Everything in a folder except links: files with their contents, folders with nothing.
fn tree(folder: &Path) -> BTreeMap<PathBuf, Option<Vec<u8>>> {
    fn walk(base: &Path, inside: &Path, found: &mut BTreeMap<PathBuf, Option<Vec<u8>>>) {
        for entry in fs::read_dir(base.join(inside)).unwrap() {
            let entry = entry.unwrap();
            let path = inside.join(entry.file_name());
            let kind = entry.file_type().unwrap();
            if kind.is_symlink() {
                continue;
            }
            if kind.is_dir() {
                found.insert(path.clone(), None);
                walk(base, &path, found);
            } else {
                found.insert(path, Some(fs::read(entry.path()).unwrap()));
            }
        }
    }
    let mut found = BTreeMap::new();
    walk(folder, Path::new(""), &mut found);
    found
}

/// What is on the disk, by the names of DOS.
fn on_disk(image: &[u8]) -> BTreeMap<String, Option<Vec<u8>>> {
    let image = Image::from_bytes(image.to_vec(), "hdi", None).unwrap();
    let shape = image.hard_disk().unwrap().shape;
    let (volume, _) = Volume::on_hard_disk(shape, image.hard_disk_sectors()).unwrap();
    let mut found = BTreeMap::new();
    volume
        .read_all(|entry, data| {
            found.insert(entry.text(), (!entry.folder).then_some(data));
            Ok(())
        })
        .unwrap();
    found
}

/// Where the first folder of a disk that we made begins in its HDI image.
fn first_folder(built: &Built) -> usize {
    let image = Image::from_bytes(built.image.clone(), "hdi", None).unwrap();
    let (_, part) = Volume::on_hard_disk(built.shape, image.hard_disk_sectors()).unwrap();
    let start = 4096 + part.start;
    let word = |at: usize| usize::from(u16::from_le_bytes([built.image[start + at], built.image[start + at + 1]]));
    start + (word(14) + 2 * word(22)) * word(11)
}

/// The names in the first folder as the eleven bytes that DOS writes.
fn raw_names(built: &Built, image: &[u8]) -> Vec<[u8; 11]> {
    let entries = image[first_folder(built)..].chunks(32).take_while(|entry| entry[0] != 0);
    let mut names: Vec<_> = entries.map(|entry| entry[..11].try_into().unwrap()).collect();
    names.sort();
    names
}

/// Puts empty files with these names into the first folder, as a program does it.
fn put_raw_names(built: &Built, names: &[[u8; 11]]) -> Vec<u8> {
    let mut image = built.image.clone();
    let free = first_folder(built) + 32 * raw_names(built, &image).len();
    for (number, name) in names.iter().enumerate() {
        image[free + 32 * number..][..11].copy_from_slice(name);
        image[free + 32 * number + 11] = 0x20;
    }
    image
}

/// The disk of the next start, when only the folder and the file with the table are kept.
fn next_start(place: &Place, state: &State) -> Built {
    let table = Table::read(state.table().write().as_bytes()).unwrap();
    build(&place.drive(), &table, &Options::default()).unwrap()
}

fn example() -> Place {
    let place = Place::new();
    place.put("GAME.EXE", &content(70_000, 512));
    place.put("readme.txt", b"small letters");
    place.put("ゲーム/セーブデータ1.dat", &content(2048, 512));
    place.put("ゲーム/セーブデータ2.dat", &content(2049, 512));
    place.put("long file name.text", b"one");
    place.put("long file nose.text", b"two");
    place.put("DATA/EMPTY.DAT", b"");
    place.put("DATA/DEEP/DEEPER/X", b"x");
    fs::create_dir(place.drive().join("NOTHING")).unwrap();
    place
}

#[test]
fn a_folder_goes_in_and_out() {
    let place = example();
    let before = tree(&place.drive());
    let mut built = place.build();
    assert!(built.left_out.is_empty());
    assert!(built.shape.is_standard());
    let disk = on_disk(&built.image);
    assert_eq!(
        disk.keys().map(String::as_str).collect::<Vec<_>>(),
        [
            "DATA",
            "DATA/DEEP",
            "DATA/DEEP/DEEPER",
            "DATA/DEEP/DEEPER/X",
            "DATA/EMPTY.DAT",
            "GAME.EXE",
            "LONG_F~1.TEX",
            "LONG_F~2.TEX",
            "NOTHING",
            "README.TXT",
            "ゲーム",
            "ゲーム/セーブ~1.DAT",
            "ゲーム/セーブ~2.DAT",
        ]
    );
    for (path, data) in &before {
        let dos = built.state.dos(path).unwrap();
        assert_eq!(disk[&sjis::decode(dos)], *data, "{path:?}");
        assert_eq!(built.state.host(dos).unwrap(), path);
    }
    // Out into an empty folder: everything is new, and the table gives the names back.
    let table = Table::read(built.state.table().write().as_bytes()).unwrap();
    assert_eq!(table.len(), 5);
    let known = State::of_image(&built.image, &table).unwrap();
    assert_eq!(known, built.state);
    fs::remove_dir_all(place.drive()).unwrap();
    fs::create_dir(place.drive()).unwrap();
    let mut empty = place.build().state;
    let outcome = place.take(&mut empty, &built.image);
    assert_eq!((outcome.written.len(), outcome.faults.len()), (8, 0));
    let by_dos: BTreeMap<String, _> =
        tree(&place.drive()).into_iter().map(|(path, data)| (path.to_str().unwrap().to_owned(), data)).collect();
    assert_eq!(by_dos, disk);
    // And with nothing changed there is nothing to do.
    fs::remove_dir_all(place.drive()).unwrap();
    for (path, data) in &before {
        match data {
            Some(data) => place.put(path, data),
            None => fs::create_dir_all(place.drive().join(path)).unwrap(),
        }
    }
    assert_eq!(place.take(&mut built.state, &built.image), Outcome::default());
    assert_eq!(tree(&place.drive()), before);
}

#[test]
fn what_a_program_changes() {
    let place = example();
    let mut built = place.build();
    let table = built.state.table();
    let image = place.play(&built.state, |disk| {
        disk.put("README.TXT", b"changed");
        disk.put("NEW.DAT", b"new");
        disk.put("SAVES/ONE.DAT", b"first");
        disk.put(OsString::from_vec(b"\x83Q\x81[\x83\x80/\x90V.DAT".to_vec()), b"save");
        fs::remove_file(disk.drive().join("LONG_F~1.TEX")).unwrap();
        fs::remove_dir_all(disk.drive().join("DATA/DEEP")).unwrap();
    });
    let mut wanted = tree(&place.drive());
    for (path, data) in [
        ("readme.txt", Some(&b"changed"[..])),
        ("NEW.DAT", Some(b"new")),
        ("SAVES", None),
        ("SAVES/ONE.DAT", Some(b"first")),
        ("ゲーム/新.DAT", Some(b"save")),
    ] {
        wanted.insert(path.into(), data.map(<[u8]>::to_vec));
    }
    for path in ["long file name.text", "DATA/DEEP/DEEPER/X", "DATA/DEEP/DEEPER", "DATA/DEEP"] {
        wanted.remove(Path::new(path)).unwrap();
    }
    let outcome = place.take(&mut built.state, &image);
    assert_eq!(outcome.faults, []);
    assert_eq!(tree(&place.drive()), wanted);
    assert_eq!(outcome.written.len(), 4);
    let history = tree(&place.history());
    assert_eq!(history[Path::new("long file name.text")].as_deref(), Some(&b"one"[..]));
    assert_eq!(history[Path::new("DATA/DEEP/DEEPER/X")].as_deref(), Some(&b"x"[..]));
    assert_eq!(outcome.moved.len(), 2);
    assert!(place.take(&mut built.state, &image).written.is_empty());

    // The next disk has the same names, although one of two similar files is gone.
    let again = build(&place.drive(), &built.state.table(), &Options::default()).unwrap();
    assert_eq!(again.state.dos(Path::new("long file nose.text")), Some(&b"LONG_F~2.TEX"[..]));
    assert_eq!(table.dos_name(Path::new("long file nose.text")), Some(&b"LONG_F~2.TEX"[..]));

    // A file that comes back gets its old name.
    let image = place.play(&built.state, |disk| disk.put("LONG_F~1.TEX", b"back"));
    place.take(&mut built.state, &image);
    assert_eq!(fs::read(place.drive().join("long file name.text")).unwrap(), b"back");
    // Deleted once more, it does not replace the first one in the history.
    let image = place.play(&built.state, |disk| fs::remove_file(disk.drive().join("LONG_F~1.TEX")).unwrap());
    place.take(&mut built.state, &image);
    assert_eq!(fs::read(place.history().join("long file name.text")).unwrap(), b"one");
    assert_eq!(fs::read(place.history().join("long file name (2).text")).unwrap(), b"back");
}

#[test]
fn files_that_somebody_else_changes() {
    let place = example();
    let mut built = place.build();
    let image = place.play(&built.state, |disk| {
        disk.put("README.TXT", b"from the program");
        disk.put("NEW.DAT", b"from the program");
        disk.put("GAME.EXE", b"");
        fs::create_dir(disk.drive().join("PLACE")).unwrap();
        fs::remove_file(disk.drive().join("LONG_F~1.TEX")).unwrap();
    });
    place.put("readme.txt", b"from the user");
    place.put("NEW.DAT", b"from the user");
    place.put("PLACE", b"from the user");
    fs::remove_file(place.drive().join("long file name.text")).unwrap();
    let outcome = place.take(&mut built.state, &image);
    assert_eq!(outcome.faults, []);
    for path in ["readme.txt", "NEW.DAT"] {
        assert_eq!(fs::read(place.drive().join(path)).unwrap(), b"from the program");
        assert_eq!(fs::read(place.history().join(path)).unwrap(), b"from the user");
    }
    assert!(place.drive().join("PLACE").is_dir());
    assert_eq!(fs::read(place.history().join("PLACE")).unwrap(), b"from the user");
    // A file that suddenly is empty may be one that the program is about to write.
    assert_eq!(fs::read(place.drive().join("GAME.EXE")).unwrap(), b"");
    assert_eq!(fs::read(place.history().join("GAME.EXE")).unwrap(), content(70_000, 512));
}

#[test]
fn links_lead_nowhere() {
    let place = example();
    let outside = Place::new();
    outside.put("SECRET.TXT", b"secret");
    let link = |from: &Path, to: &str| std::os::unix::fs::symlink(from, place.drive().join(to)).unwrap();
    link(&outside.drive().join("SECRET.TXT"), "LINK.TXT");
    link(&outside.drive(), "FOLDER");
    let mut built = place.build();
    let left: Vec<_> = built.left_out.iter().map(|left| left.path.to_str().unwrap()).collect();
    assert_eq!(left.iter().collect::<std::collections::BTreeSet<_>>().len(), 2, "{left:?}");
    assert!(!on_disk(&built.image).contains_key("LINK.TXT"));
    let image = place.play(&built.state, |disk| {
        disk.put("LINK.TXT", b"new");
        disk.put("DATA/Y", b"new");
    });
    // A folder that becomes a link while the program runs is not followed.
    fs::rename(place.drive().join("DATA"), place.drive().join("DATA.OLD")).unwrap();
    link(&outside.drive(), "DATA");
    let outcome = place.take(&mut built.state, &image);
    assert_eq!(outcome.faults.len(), 1);
    assert_eq!(outcome.faults[0].0, Path::new("DATA/Y"));
    assert_eq!(fs::read(place.drive().join("LINK.TXT")).unwrap(), b"new");
    let there: Vec<_> = tree(&outside.drive()).into_iter().collect();
    assert_eq!(there, [("SECRET.TXT".into(), Some(b"secret".to_vec()))]);
    // What did not work is found again.
    fs::remove_file(place.drive().join("DATA")).unwrap();
    fs::rename(place.drive().join("DATA.OLD"), place.drive().join("DATA")).unwrap();
    assert_eq!(place.take(&mut built.state, &image).written, [Path::new("DATA/Y")]);
}

#[test]
fn files_of_our_own() {
    let place = example();
    place.put("AUTOEXEC.BAT", b"the user's");
    let extras = [
        Extra { path: b"AUTOEXEC.BAT".to_vec(), data: b"ours".to_vec() },
        Extra { path: b"AXP98/OFF.COM".to_vec(), data: b"off".to_vec() },
        Extra { path: b"DATA/OURS.DAT".to_vec(), data: b"data".to_vec() },
    ];
    let options = Options { extras: &extras, ..Options::default() };
    let mut built = build(&place.drive(), &Table::default(), &options).unwrap();
    assert_eq!(built.left_out.len(), 1);
    assert_eq!(built.left_out[0].path, Path::new("AUTOEXEC.BAT"));
    let disk = on_disk(&built.image);
    assert_eq!(disk["AUTOEXEC.BAT"].as_deref(), Some(&b"ours"[..]));
    assert_eq!(disk["AXP98/OFF.COM"].as_deref(), Some(&b"off"[..]));
    let before = tree(&place.drive());
    assert_eq!(place.take(&mut built.state, &built.image), Outcome::default());
    // Changed or deleted, they stay out of the folder. A file of the program in our folder does not.
    let image = place.play(&built.state, |disk| {
        disk.put("AUTOEXEC.BAT", b"changed");
        disk.put("AXP98/SAVE.DAT", b"save");
    });
    place.take(&mut built.state, &image);
    let mut wanted = before;
    wanted.insert("AXP98".into(), None);
    wanted.insert("AXP98/SAVE.DAT".into(), Some(b"save".to_vec()));
    assert_eq!(tree(&place.drive()), wanted);
    let bad = [Extra { path: b"a long name".to_vec(), data: Vec::new() }];
    assert!(build(&place.drive(), &Table::default(), &Options { extras: &bad, ..Options::default() }).is_err());
}

#[test]
fn the_size_of_the_disk() {
    let place = Place::new();
    let shape = |free| {
        let built = build(&place.drive(), &Table::default(), &Options { free, ..Options::default() });
        built.map(|built| (built.shape.sector, built.shape.size() / 1_000_000, on_disk(&built.image).len()))
    };
    assert_eq!(shape(1 << 20).unwrap(), (256, 5, 0));
    assert_eq!(shape(5 << 20).unwrap(), (256, 10, 0));
    assert_eq!(shape(38 << 20).unwrap(), (256, 41, 0));
    assert_eq!(shape(40 << 20).unwrap(), (512, 44, 0));
    let (sector, size, _) = shape(100 << 20).unwrap();
    assert!(sector == 512 && (105..115).contains(&size), "{size}");
    let error = shape(512 << 20).unwrap_err();
    assert_eq!(error.kind, Kind::TooLarge);
    // A file that only claims to be large is refused before anything is read.
    fs::File::create(place.drive().join("HUGE")).unwrap().set_len(1 << 40).unwrap();
    assert_eq!(shape(0).unwrap_err().kind, Kind::TooLarge);
}

#[test]
fn a_large_disk_with_many_files() {
    let place = Place::new();
    let mut dice = Dice(7);
    for number in 0..600 {
        let folder = if number % 3 == 0 { String::new() } else { format!("D{}/", number % 7) };
        place.put(format!("{folder}F{number}.DAT"), &content(dice.below(200_000), 512));
    }
    let mut built = place.build();
    assert_eq!(built.shape.sector, 512);
    let disk = on_disk(&built.image);
    assert_eq!(disk.len(), 607);
    for (path, data) in tree(&place.drive()) {
        assert_eq!(disk[path.to_str().unwrap()], data);
    }
    assert_eq!(place.take(&mut built.state, &built.image), Outcome::default());
}

/// Random folders, changed at random, always arrive as the program left them.
#[test]
fn random_programs() {
    let mut dice = Dice(0x98);
    let letters = ["A", "b", "C1", "ゲ", "ー", "long name ", "é", ".", "~1", "ソ", "x.y", "日本"];
    for _ in 0..12 {
        let place = Place::new();
        for _ in 0..dice.below(25) {
            let mut name = String::new();
            for _ in 0..=dice.below(4) {
                name.push_str(letters[dice.below(letters.len())]);
            }
            let folder = ["", "sub folder", "sub folder/ゲーム"][dice.below(3)];
            if !matches!(&*name, "." | ".." | "...") && !place.drive().join(folder).join(&name).is_dir() {
                place.put(Path::new(folder).join(name), &content(dice.below(9000), 256));
            }
        }
        let mut built = place.build();
        for _ in 0..3 {
            let mut expected = BTreeMap::new();
            let image = place.play(&built.state, |disk| {
                for path in tree(&disk.drive()).into_iter().filter(|(_, data)| data.is_some()).map(|(path, _)| path) {
                    match dice.below(4) {
                        0 => fs::remove_file(disk.drive().join(path)).unwrap(),
                        1 => disk.put(path, &content(dice.below(5000), 256)),
                        _ => {}
                    }
                }
                disk.put(format!("NEW{}.DAT", dice.below(9)), &content(dice.below(5000), 256));
                for (path, data) in tree(&disk.drive()) {
                    expected.insert(path.into_os_string().into_vec(), data);
                }
            });
            assert_eq!(place.take(&mut built.state, &image).faults, []);
            let found: BTreeMap<Vec<u8>, _> = tree(&place.drive())
                .into_iter()
                .map(|(path, data)| (built.state.dos(&path).unwrap().to_vec(), data))
                .collect();
            assert_eq!(found, expected);
            // The next start gives everything the same name again.
            let again = build(&place.drive(), &built.state.table(), &Options::default()).unwrap();
            assert_eq!(again.state.table(), built.state.table());
        }
    }
}

/// A program finds its files again under the names that it gave them, also under those that DOS itself does not allow.
#[test]
fn names_that_only_a_program_makes() {
    let place = example();
    let mut built = place.build();
    let made = [
        *b"MY SAVE DAT",
        *b"SAVE 1     ",
        *b"A+B=C;, [1]",
        *b"small   dat",
        *b"D\xF0\x40F040 DAT", // characters that the user drew
        *b"D\xF0\x41F040 DAT",
        *b"D_F040  DAT",
        *b"\x83\x5A \x83\x75   DAT",
        *b"\x05\x40      <> ",
        *b"NUL        ",
    ];
    let image = put_raw_names(&built, &made);
    let outcome = place.take(&mut built.state, &image);
    assert_eq!((outcome.written.len(), outcome.faults.len()), (made.len(), 0));
    for name in ["MY SAVE.DAT", "SAVE 1", "D_F040.DAT", "D_F040 (2).DAT", "D_F040 (3).DAT", "セ ブ.DAT"] {
        assert!(place.drive().join(name).is_file(), "{name}");
    }
    let next = next_start(&place, &built.state);
    assert_eq!(raw_names(&next, &next.image), raw_names(&built, &image));
    // So it stays, and each file is still the one it was.
    assert_eq!(next.state, built.state);
    assert_eq!(State::of_image(&next.image, &next.state.table()).unwrap(), next.state);
    let third = next_start(&place, &next.state);
    assert_eq!(third.image, next.image);
}

/// The same with names from any bytes.
#[test]
fn random_names_of_a_program() {
    let mut dice = Dice(0x5C);
    for round in 0..40 {
        let place = Place::new();
        place.put("GAME.EXE", b"game");
        place.put("game data.bin", b"data");
        let mut built = place.build();
        let mut made = std::collections::BTreeSet::new();
        for _ in 0..1 + dice.below(40) {
            let mut name = [b' '; 11];
            let (base, ending) = (1 + dice.below(8), dice.below(4));
            for at in (0..base).chain(8..8 + ending) {
                name[at] = match dice.below(3) {
                    0 => b"AB_ ~1"[dice.below(6)],
                    1 => [0x81, 0x83, 0xEB, 0xF0, 0xFA, 0x9F, 0x40, 0x5C][dice.below(8)],
                    _ => (0x21 + dice.below(0xDF)) as u8,
                };
            }
            // Not a deleted file or a folder's own entry, no slash, and no point, which would only move.
            if !matches!(name[0], b' ' | 0xE5) && !name.iter().any(|byte| b"/.".contains(byte)) {
                made.insert(name);
            }
        }
        let known = raw_names(&built, &built.image);
        let made: Vec<_> = made.into_iter().filter(|name| !known.contains(name)).collect();
        let image = put_raw_names(&built, &made);
        assert_eq!(place.take(&mut built.state, &image).written.len(), made.len(), "round {round}");
        let next = next_start(&place, &built.state);
        assert_eq!(raw_names(&next, &next.image), raw_names(&built, &image), "round {round}");
        assert_eq!(next.state, built.state, "round {round}");
    }
}

/// Of two names that differ only in small letters one has a number. It keeps it when the other file is gone, so a
/// program does not take one file for the other.
#[test]
fn a_number_stays_when_the_other_file_is_gone() {
    let place = Place::new();
    place.put("SAVE.DAT", b"first");
    place.put("save.dat", b"second");
    let mut built = place.build();
    assert_eq!(on_disk(&built.image)["SAVE~1.DAT"].as_deref(), Some(&b"second"[..]));
    let image = place.play(&built.state, |disk| fs::remove_file(disk.drive().join("SAVE.DAT")).unwrap());
    place.take(&mut built.state, &image);
    let next = next_start(&place, &built.state);
    assert_eq!(on_disk(&next.image).into_iter().collect::<Vec<_>>(), [("SAVE~1.DAT".into(), Some(b"second".to_vec()))]);
}

#[test]
fn a_disk_in_the_middle_of_a_write() {
    let place = example();
    let built = place.build();
    let root = first_folder(&built);
    let entry = |name: &[u8]| root + 32 * (0..64).find(|n| built.image[root + 32 * n..].starts_with(name)).unwrap();
    // The size is written before the clusters are linked.
    let mut early = built.image.clone();
    early[entry(b"README") + 28..][..4].copy_from_slice(&100_000u32.to_le_bytes());
    assert_eq!(built.state.changes(&early).unwrap_err().kind, Kind::Damaged);
    // Two names for one file.
    let mut twice = built.image.clone();
    let name = entry(b"LONG_F~2");
    twice[name + 7] = b'1';
    assert!(built.state.changes(&twice).unwrap_err().reason.contains("twice"));
    // A file that was made but not written yet is empty.
    let mut fresh = built.image.clone();
    let free = root + 32 * (0..64).find(|n| built.image[root + 32 * n] == 0).unwrap();
    fresh[free..free + 12].copy_from_slice(b"FRESH   DAT ");
    let changes = built.state.changes(&fresh).unwrap();
    assert_eq!(changes.len(), 1);
    assert!(matches!(&changes[0].what, What::Written { data, before: None, .. } if data.is_empty()));
}
