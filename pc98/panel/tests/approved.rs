// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Compares every page in both languages with the approved ones in `tests/approved`: the words in `en.txt` and
//! `ja.txt`, and the checksums of the pictures in `pictures.txt`.
//!
//! After a change that is meant, `AXP98_PROPOSE=1 cargo test -p pc98-panel --test approved` writes these files again.
//! That is only a proposal: a person looks at the pictures of `cargo run --example pages` and at the difference, and
//! approves it with the commit.

use std::{fmt::Write as _, fs, path::PathBuf};

use pc98_contract::sha256;
use pc98_panel::Lang;

mod common;

use common::{WAYS, dialogs, facts, full, made_up_font, open, pictures};

fn compare(file: &str, now: &str) {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/approved").join(file);
    if std::env::var_os("AXP98_PROPOSE").is_some() {
        fs::write(&path, now).unwrap();
        return;
    }
    let approved = fs::read_to_string(&path).unwrap_or_default();
    for (number, (now, approved)) in now.lines().zip(approved.lines()).enumerate() {
        assert_eq!(now, approved, "{file}, line {}: another page than the approved one", number + 1);
    }
    assert_eq!(now.lines().count(), approved.lines().count(), "{file} has another number of lines");
}

fn words(lang: Lang) -> String {
    let mut all = String::new();
    let mut add = |name: &str, page: String| write!(all, "==== {name}\n{page}\n").unwrap();
    for (name, way) in WAYS {
        add(name, open(facts(lang), (640, 400), way).dump());
    }
    for (name, way) in WAYS {
        add(&format!("full-{name}"), open(full(lang), (640, 400), way).dump());
    }
    for (name, dialog) in dialogs(lang) {
        add(name, dialog.dump());
    }
    all
}

#[test]
fn the_words_of_every_page_in_english() {
    compare("en.txt", &words(Lang::En));
}

#[test]
fn the_words_of_every_page_in_japanese() {
    compare("ja.txt", &words(Lang::Ja));
}

#[test]
fn the_picture_of_every_page() {
    let font = made_up_font();
    let mut all = String::new();
    for window in [(640, 400), (1920, 1080)] {
        for lang in Lang::ALL {
            for (name, image, _) in pictures(lang, window, &font) {
                let (width, height) = (image.width, image.height);
                let sum = sha256::hex(&image.rgba);
                writeln!(all, "{sum} {width}x{height} {name} {lang:?}").unwrap();
            }
        }
    }
    compare("pictures.txt", &all);
}
