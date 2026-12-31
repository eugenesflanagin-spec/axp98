// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The program `pc98-media`: its answers, and that it never replaces a file.

mod common;

use std::{
    ffi::OsStr,
    fs,
    path::PathBuf,
    process::{Command, Output},
};

use common::*;

struct Place(PathBuf);

impl Place {
    fn new(name: &str) -> Self {
        let path = std::env::temp_dir().join(format!("pc98-media-program-{}-{name}", std::process::id()));
        fs::create_dir_all(&path).unwrap();
        Self(path)
    }

    fn run(&self, words: &[impl AsRef<OsStr>]) -> (i32, String, String) {
        let Output { status, stdout, stderr } =
            Command::new(env!("CARGO_BIN_EXE_pc98-media")).current_dir(&self.0).args(words).output().unwrap();
        (status.code().unwrap(), String::from_utf8(stdout).unwrap(), String::from_utf8(stderr).unwrap())
    }

    fn put(&self, name: &str, data: &[u8]) {
        fs::write(self.0.join(name), data).unwrap();
    }

    fn get(&self, name: &str) -> Vec<u8> {
        fs::read(self.0.join(name)).unwrap()
    }
}

impl Drop for Place {
    fn drop(&mut self) {
        _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn images() {
    let place = Place::new("images");
    let data = content(1_261_568, 1024);
    let disk = tracks(&data, 1024, 8);
    place.put("one.nfd", &nfd0(&disk));
    place.put("two.d88", &[d88(&disk, b"\x83\x51", false, 0x20), d88(&disk[..3], b"B", true, 0x20)].concat());
    place.put("bad.d88", b"nothing");
    let (code, text, _) = place.run(&["info", "one.nfd", "two.d88"]);
    assert_eq!(code, 0);
    assert!(text.starts_with("one.nfd: NFD, 1 disk\n  disk 1 \"\", 154 tracks, 8 sectors of 1024 bytes, "), "{text}");
    assert!(text.contains("two.d88: D88, 2 disks\n  disk 1 \"ゲ\", 154 tracks"), "{text}");
    assert!(text.contains("disk 2 \"B\", write-protected, 3 tracks"), "{text}");
    let (code, text, _) = place.run(&["info", "bad.d88"]);
    assert_eq!((code, &*text), (1, "bad.d88: this is no D88 image, or its beginning is damaged\n"));

    assert_eq!(place.run(&["convert", "one.nfd", "one.hdm"]), (0, "hdm\n".into(), String::new()));
    assert_eq!(place.get("one.hdm"), data);
    assert_eq!(place.run(&["convert", "two.d88", "b.d88", "2"]).0, 0);
    assert_eq!(place.get("b.d88"), d88(&disk[..3], b"B", true, 0x20));
    assert_eq!(place.run(&["convert", "two.d88", "c.d88", "3"]).0, 1);
    let (code, _, text) = place.run(&["convert", "two.d88", "one.hdm"]);
    assert_eq!(code, 1);
    assert!(text.contains("the new file cannot be written"), "{text}");
    assert_eq!(place.get("one.hdm"), data);
}

#[test]
fn a_folder() {
    let place = Place::new("folder");
    fs::create_dir_all(place.0.join("drive")).unwrap();
    fs::create_dir_all(place.0.join("history")).unwrap();
    place.put("drive/a long name.txt", b"one");
    place.put("drive/GONE.TXT", b"two");
    assert_eq!(place.run(&["pack", "--names", "names.json", "drive", "one.hdi"]).0, 0);
    assert!(String::from_utf8(place.get("names.json")).unwrap().contains("A_LONG_N.TXT"));
    let (_, text, _) = place.run(&["list", "one.hdi"]);
    assert_eq!(text, "         3  GONE.TXT\n         3  A_LONG_N.TXT\n");
    let (_, text, _) = place.run(&["info", "one.hdi"]);
    assert!(text.contains("part \"axp98\"") && text.contains(", on\n"), "{text}");
    // The same disk with a changed and a missing file.
    fs::create_dir_all(place.0.join("changed")).unwrap();
    place.put("changed/A_LONG_N.TXT", b"three");
    assert_eq!(place.run(&["pack", "--free", "2", "changed", "two.hdi"]).0, 0);
    let words = ["take-back", "--names", "names.json", "one.hdi", "two.hdi", "drive", "history"];
    let (code, text, _) = place.run(&words);
    assert_eq!((code, &*text), (0, "written: a long name.txt\nmoved to the history: GONE.TXT\n"));
    assert_eq!(place.get("drive/a long name.txt"), b"three");
    assert_eq!(place.get("history/GONE.TXT"), b"two");
}

#[test]
fn patches() {
    let place = Place::new("patches");
    place.put("old", b"abc");
    place.put("patch.ips", b"PATCH\0\0\x01\0\x01XEOF");
    let (code, text, _) = place.run(&["patch", "old", "patch.ips", "new"]);
    assert_eq!(code, 0);
    assert!(text.starts_with("patched; an IPS patch cannot say"), "{text}");
    assert_eq!(place.get("new"), b"aXc");
    assert_eq!(place.run(&["patch", "old", "patch.ips", "old"]).0, 1);
    assert_eq!(place.get("old"), b"abc");
}

#[test]
fn wrong_words() {
    let place = Place::new("words");
    for words in [
        &[][..],
        &["dance"],
        &["info"],
        &["list", "a", "0"],
        &["list", "a", "b", "c"],
        &["convert", "a"],
        &["pack", "--free", "9999", "a", "b"],
        &["pack", "a", "b", "--names"],
        &["info", "--fast", "a"],
    ] {
        let (code, text, error) = place.run(words);
        assert_eq!((code, &*text), (2, ""), "{words:?}");
        assert!(error.contains("pc98-media help"), "{error}");
    }
    assert_eq!(place.run(&["help"]).0, 0);
}
