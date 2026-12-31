// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Shows what the test-pattern engine makes, without a window.
//!
//! `cargo run --example pattern -- OUT [FONT] [KEY...]` presses the keys, runs for one second and writes `OUT.ppm`
//! (the picture), `OUT-graphics.ppm` (the same without text) and `OUT.wav` (the sound). FONT is a font file in V98
//! order (`assets.md`), or `-` for none.

use std::{error::Error, fs};

use pc98_contract::{
    engine::{Disk, Drive, ImageKind, MachineJob, Picture},
    job::{Bios, BootDevice, DosVersion, Model, SoundBoard},
    keys, pattern,
    roms::RomSet,
};

const RATE: u32 = 48_000;

fn main() -> Result<(), Box<dyn Error>> {
    let mut arguments = std::env::args().skip(1);
    let out = arguments.next().ok_or("usage: pattern OUT [FONT] [KEY...]")?;
    let mut roms = RomSet::blank();
    if let Some(font) = arguments.next().filter(|font| font != "-") {
        roms.font = fs::read(font)?;
    }
    let job = MachineJob {
        model: Model::Pc9801Ra,
        mhz: None,
        dos: DosVersion::Dos620,
        bios: Bios::Hle,
        boot: BootDevice::Fdd1,
        date: None,
        board: SoundBoard::Board86,
        adpcm_ram: false,
        sample_rate: RATE,
        disks: vec![Disk { drive: Drive::Fdd1, image: vec![0; 1_261_568], kind: ImageKind::Hdm, protect: false }],
        cd: None,
    };
    let mut engine = pattern::build(&job, &roms)?;
    engine.paste(b"\x82\xB1\x82\xF1\x82\xC9\x82\xBF\x82\xCD, PC-98");
    let second = engine.cpu_hz() as u64;
    for key in arguments {
        engine.key(keys::code(&key).ok_or_else(|| format!("there is no key {key}"))?);
    }
    engine.run(second);

    fs::write(format!("{out}.ppm"), ppm(&engine.picture()))?;
    if let Some(graphics) = engine.graphics() {
        fs::write(format!("{out}-graphics.ppm"), ppm(&graphics))?;
    }
    let mut sound = vec![0.0; RATE as usize * 2];
    let count = engine.sound(&mut sound);
    fs::write(format!("{out}.wav"), wav(&sound[..count]))?;
    println!("{}: picture {}, {} events", engine.name(), engine.picture().number, engine.events().len());
    Ok(())
}

fn ppm(picture: &Picture) -> Vec<u8> {
    let mut out = format!("P6\n{} {}\n255\n", picture.width, picture.height).into_bytes();
    out.extend(picture.rgba.as_chunks::<4>().0.iter().flat_map(|[red, green, blue, _]| [*red, *green, *blue]));
    out
}

/// 16-bit samples, two channels.
fn wav(samples: &[f32]) -> Vec<u8> {
    let size = samples.len() as u32 * 2;
    let mut out = Vec::new();
    out.extend(b"RIFF");
    out.extend((size + 36).to_le_bytes());
    out.extend(b"WAVEfmt \x10\0\0\0\x01\0\x02\0");
    out.extend(RATE.to_le_bytes());
    out.extend((RATE * 4).to_le_bytes());
    out.extend(b"\x04\0\x10\0data");
    out.extend(size.to_le_bytes());
    out.extend(samples.iter().flat_map(|sample| ((sample * 32767.0) as i16).to_le_bytes()));
    out
}
