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

    fn has(&self, name: &str) -> bool {
        self.0.join(name).exists()
    }

    fn folders(&self, names: &[&str]) {
        names.iter().for_each(|name| fs::create_dir_all(self.0.join(name)).unwrap());
    }

    /// Every file in the place and in the folders `drive` and `history`.
    fn files(&self) -> Vec<String> {
        let mut names = Vec::new();
        for folder in ["", "drive/", "history/"] {
            for entry in fs::read_dir(self.0.join(folder)).into_iter().flatten() {
                let entry = entry.unwrap();
                if entry.file_type().unwrap().is_file() {
                    names.push(format!("{folder}{}", entry.file_name().to_str().unwrap()));
                }
            }
        }
        names.sort();
        names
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

/// A D88 image has room for 82 cylinders. An FDI image can have more, and they must not get lost without a word.
#[test]
fn a_disk_with_too_many_cylinders() {
    let place = Place::new("cylinders");
    for (cylinders, code) in [(82, 0), (83, 1), (86, 1)] {
        let data = content(512 * 9 * 2 * cylinders, 512);
        place.put("disk.fdi", &anex86(0x10, &data, [512, 9, 2, cylinders as u32]));
        let (found, text, error) = place.run(&["convert", "disk.fdi", "new"]);
        assert_eq!(found, code, "{cylinders}: {text}{error}");
        assert_eq!(place.has("new"), code == 0, "{cylinders}");
        if code == 1 {
            assert_eq!(
                error,
                "pc98-media: this disk has more than 82 cylinders, and a D88 image has no room for them\n"
            );
            continue;
        }
        let sum = |file: &str| place.run(&["info", file]).1.split_whitespace().last().unwrap().to_owned();
        assert_eq!(sum("disk.fdi"), sum("new"));
        fs::remove_file(place.0.join("new")).unwrap();
    }
}

/// Without the table nobody can know that README.TXT on the disk is readme.txt in the folder.
#[test]
fn taking_back_needs_the_table() {
    let place = Place::new("table");
    place.folders(&["drive", "history", "changed"]);
    place.put("drive/readme.txt", b"old");
    place.put("drive/save.dat", b"gone soon");
    assert_eq!(place.run(&["pack", "drive", "one.hdi"]).0, 0);
    place.put("changed/README.TXT", b"new");
    assert_eq!(place.run(&["pack", "changed", "two.hdi"]).0, 0);
    let before = place.files();
    let (code, text, error) = place.run(&["take-back", "one.hdi", "two.hdi", "drive", "history"]);
    assert_eq!((code, &*text), (2, ""));
    assert!(error.contains("--names"), "{error}");
    let named = ["take-back", "--names", "names.json", "one.hdi", "two.hdi", "drive", "history"];
    let (code, text, error) = place.run(&named);
    assert_eq!((code, &*text), (1, ""));
    assert_eq!(error, "pc98-media: the table of names cannot be read: it is not there\n");
    assert_eq!(place.files(), before);
    assert_eq!(place.get("drive/readme.txt"), b"old");

    // As long as the folder is the same, the table can still be made.
    assert_eq!(place.run(&["pack", "--names", "names.json", "drive", "again.hdi"]).0, 0);
    let (code, text, _) = place.run(&named);
    assert_eq!((code, &*text), (0, "written: readme.txt\nmoved to the history: save.dat\n"));
    assert_eq!(place.get("drive/readme.txt"), b"new");
    assert_eq!(place.get("history/save.dat"), b"gone soon");
    assert!(!place.has("drive/README.TXT") && !place.has("drive/save.dat"));
}

/// The table is written under another name first. What an earlier run left there is not in the way.
#[test]
fn a_table_that_was_not_finished() {
    let place = Place::new("unfinished");
    place.folders(&["drive"]);
    place.put("drive/a long name.txt", b"one");
    place.put("names.json.part", b"left over");
    assert_eq!(place.run(&["pack", "--names", "names.json", "drive", "one.hdi"]), (0, String::new(), String::new()));
    assert_eq!(place.run(&["pack", "--names", "names.json", "drive", "two.hdi"]).0, 0);
    assert!(String::from_utf8(place.get("names.json")).unwrap().contains("A_LONG_N.TXT"));
    assert_eq!(place.get("names.json.part"), b"left over");
    let all = ["drive/a long name.txt", "names.json", "names.json.part", "one.hdi", "two.hdi"];
    assert_eq!(place.files(), all);

    // A disk without its table would be of no use, so there is none when the table cannot be written.
    let (code, _, error) = place.run(&["pack", "--names", "missing/names.json", "drive", "three.hdi"]);
    assert_eq!(code, 1);
    assert_eq!(error, "pc98-media: the table of names cannot be written: its folder is not there\n");
    assert_eq!(place.files(), all);
}

#[test]
fn plain_words() {
    let place = Place::new("words-for-people");
    place.put("a.zip", b"PK\x03\x04");
    place.put("a.iso", b"CD001");
    place.put("a.hdm", &content(1_261_568, 1024));
    for (words, wanted) in [
        (&["info", "a.zip"][..], "a.zip: this is an archive, which cannot be used here; unpack it first"),
        (&["info", "a.iso"], "a.iso: this is a CD image, which cannot be used here"),
        (&["info", "b.hdm"], "b.hdm: the image cannot be read: it is not there"),
        (&["convert", "a.hdm", "a.zip"], "the new file cannot be written: a file with this name is already there"),
        (&["convert", "a.hdm", "missing/new"], "the new file cannot be written: its folder is not there"),
        (&["patch", "b.hdm", "a.zip", "c"], "the original cannot be read: it is not there"),
        (&["pack", "a.hdm", "c"], "a folder cannot be read: a file is where a folder should be"),
    ] {
        let (code, text, error) = place.run(words);
        assert_eq!(code, 1);
        let answer = text + &error;
        assert_eq!(answer.trim_end().trim_start_matches("pc98-media: "), wanted);
    }
}

/// A file that is too large is refused before it is read: here the program gets only 256 MB.
#[test]
fn large_files_are_not_read() {
    let place = Place::new("large");
    let sparse = |name: &str, head: &[u8], size: u64| {
        place.put(name, head);
        fs::File::options().write(true).open(place.0.join(name)).unwrap().set_len(size).unwrap();
    };
    place.put("patch.ips", b"PATCH\0\0\x01\0\x01XEOF");
    place.put("names.json", br#"{"format": 1, "names": []}"#);
    sparse("old", b"", (513 << 20) + 1);
    sparse("large.ips", b"PATCH", 1 << 40);
    // 7,720 cylinders are a little more than 512 MB.
    let size = 512 * 17 * 8 * 7720;
    let mut head = vec![0; 4096];
    for (number, value) in [4096, size, 512, 17, 8, 7720].into_iter().enumerate() {
        head[8 + 4 * number..][..4].copy_from_slice(&(value as u32).to_le_bytes());
    }
    sparse("large.hdi", &head, 4096 + size);
    for (words, wanted) in [
        (&["patch", "old", "patch.ips", "new"][..], "the original cannot be read: it is too large"),
        (&["patch", "patch.ips", "large.ips", "new"], "the patch cannot be read: it is too large"),
        (
            &["take-back", "--names", "names.json", "old", "old", ".", "."],
            "the old disk cannot be read: it is too large",
        ),
        (&["info", "large.hdi"], "this hard disk is larger than 512 MB"),
    ] {
        let Output { status, stdout, stderr } = Command::new("sh")
            .current_dir(&place.0)
            .args(["-c", "ulimit -v 262144 && exec \"$0\" \"$@\"", env!("CARGO_BIN_EXE_pc98-media")])
            .args(words)
            .output()
            .unwrap();
        let answer = String::from_utf8([stdout, stderr].concat()).unwrap();
        assert_eq!(status.code(), Some(1), "{words:?}: {answer}");
        assert!(answer.trim_end().ends_with(wanted), "{answer}");
    }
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
