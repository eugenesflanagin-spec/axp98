// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Draws every page in both languages, for looking at them.
//!
//! `cargo run --example pages -- FOLDER FONT [WIDTH HEIGHT]` writes one PNG file for each page, as it looks in a window
//! of this size (640 x 400 without a size) over the picture of the test-pattern engine, and `index.html` with all of
//! them. FONT is a font file in V98 order (`contract/assets.md`). It also says which letters of the messages the font
//! does not have.

use std::{collections::BTreeSet, error::Error, fmt::Write as _, fs, path::Path};

use pc98_contract::{
    engine::{Engine, MachineJob},
    job::{Bios, BootDevice, DosVersion, Model, SoundBoard},
    pattern,
    roms::RomSet,
    text::Font,
};
use pc98_panel::{
    Fit, Image, Lang, Table,
    letters::{Place, place},
};

#[path = "../tests/common/mod.rs"]
mod common;

fn main() -> Result<(), Box<dyn Error>> {
    let arguments: Vec<_> = std::env::args().skip(1).collect();
    let [folder, font, size @ ..] = &arguments[..] else {
        return Err("usage: pages FOLDER FONT [WIDTH HEIGHT]".into());
    };
    let window = match size {
        [] => (640, 400),
        [width, height] => (width.parse()?, height.parse()?),
        _ => return Err("a size is a width and a height".into()),
    };
    let (folder, font) = (Path::new(folder), fs::read(font)?);
    let missing = missing(Font::new(&font).ok_or("a font file in V98 order has 288,768 bytes")?);
    println!("letters that the font does not have: {}", if missing.is_empty() { "none" } else { &missing });

    let engine = engine(&font)?;
    fs::create_dir_all(folder)?;
    let mut index = String::from("<!DOCTYPE html><meta charset=utf-8><title>Pages of the panel</title>\n");
    for lang in Lang::ALL {
        for (name, image, least) in common::pictures(lang, window, &font) {
            let fit = Fit::new(window.0, window.1, least);
            let below = in_window(&Image::from(&engine.picture()), window);
            let file = format!("{name}-{}.png", if lang == Lang::En { "en" } else { "ja" });
            fs::write(folder.join(&file), png(&over(&image, below, fit)))?;
            writeln!(index, "<figure><img src=\"{file}\"><figcaption>{file}</figcaption></figure>")?;
        }
    }
    fs::write(folder.join("index.html"), index)?;
    Ok(())
}

/// The letters of all messages that the font shows as a box.
fn missing(font: Font) -> String {
    let empty = |letter: &char| match place(*letter) {
        Place::Half(code) => font.half_16(code).iter().all(|row| *row == 0),
        Place::Full(jis) => {
            let half = |right| font.full_16(jis, right).is_none_or(|rows| rows.iter().all(|row| *row == 0));
            half(false) && half(true)
        }
        Place::Nowhere => true,
    };
    let letters: BTreeSet<char> = Table::built_in().everything().flat_map(str::chars).collect();
    letters.into_iter().filter(|letter| !letter.is_whitespace()).filter(empty).collect()
}

fn engine(font: &[u8]) -> Result<Box<dyn Engine>, Box<dyn Error>> {
    let job = MachineJob {
        model: Model::Pc9801Ra,
        mhz: None,
        dos: DosVersion::Dos620,
        bios: Bios::Hle,
        boot: BootDevice::Fdd1,
        date: None,
        board: SoundBoard::Board86,
        adpcm_ram: false,
        sample_rate: 48_000,
        disks: Vec::new(),
        cd: None,
    };
    let mut roms = RomSet::blank();
    roms.font = font.to_vec();
    let mut engine = pattern::build(&job, &roms)?;
    engine.run(engine.cpu_hz() as u64);
    Ok(engine)
}

/// The picture of the program in the middle of the window, at the largest whole size.
fn in_window(picture: &Image, window: (i32, i32)) -> Image {
    let mut out = Image { width: window.0 as usize, height: window.1 as usize, rgba: Vec::new() };
    out.rgba = [0, 0, 0, 255].repeat(out.width * out.height);
    let scale = (out.width / picture.width).min(out.height / picture.height).max(1);
    let left = |outer: usize, inner: usize| (outer as i32 - (inner * scale) as i32) / 2;
    let (x, y) = (left(out.width, picture.width), left(out.height, picture.height));
    picture.lay_over(&mut out, x, y, scale);
    out
}

/// The panel over it. In a window that is too small, the window program would make the panel smaller; here it is cut.
fn over(panel: &Image, mut below: Image, fit: Fit) -> Image {
    panel.lay_over(&mut below, 0, 0, (fit.drawn().0 / fit.width).max(1) as usize);
    below
}

/// A PNG file without compression.
fn png(image: &Image) -> Vec<u8> {
    let mut rows = Vec::new();
    for row in image.rgba.chunks(image.width * 4) {
        rows.push(0);
        rows.extend(row.as_chunks::<4>().0.iter().flat_map(|[red, green, blue, _]| [*red, *green, *blue]));
    }
    let mut data = vec![0x78, 0x01];
    let mut blocks = rows.chunks(0xFFFF).peekable();
    while let Some(block) = blocks.next() {
        data.push(u8::from(blocks.peek().is_none()));
        let size = block.len() as u16;
        data.extend(size.to_le_bytes());
        data.extend((!size).to_le_bytes());
        data.extend(block);
    }
    let (a, b) = rows.iter().fold((1u32, 0u32), |(a, b), byte| {
        let a = (a + u32::from(*byte)) % 65_521;
        (a, (b + a) % 65_521)
    });
    data.extend((b << 16 | a).to_be_bytes());

    let mut out = b"\x89PNG\r\n\x1a\n".to_vec();
    let mut chunk = |name: &[u8], data: &[u8]| {
        let body = [name, data].concat();
        let crc = body.iter().fold(!0u32, |crc, byte| {
            (0..8).fold(crc ^ u32::from(*byte), |crc, _| crc >> 1 ^ if crc & 1 != 0 { 0xEDB8_8320 } else { 0 })
        });
        out.extend((data.len() as u32).to_be_bytes());
        out.extend(body);
        out.extend((!crc).to_be_bytes());
    };
    let mut head = (image.width as u32).to_be_bytes().to_vec();
    head.extend((image.height as u32).to_be_bytes());
    head.extend([8, 2, 0, 0, 0]);
    chunk(b"IHDR", &head);
    chunk(b"IDAT", &data);
    chunk(b"IEND", &[]);
    out
}
