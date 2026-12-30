// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The rules of the trait `Engine`, tried on the test-pattern engine.
//!
//! The functions in `rules` use only the trait. The adapter of the real engine can take them over with its own
//! `build` and a free start disk.

use std::{
    collections::BTreeMap,
    hash::{DefaultHasher, Hasher},
};

use pc98_contract::{
    engine::{
        Build, Disk, Drive, Engine, EngineEvent, ErrorKind, ImageKind, MAX_EVENTS, MOUSE_LEFT, MachineJob, PadState,
        Picture,
    },
    job::{Bios, BootDevice, DosVersion, Model, SoundBoard},
    keys::{self, RELEASED},
    pattern::{self, TONE_HZ},
    roms::RomSet,
    sha256,
    text::{Cell, FONT_SIZE, Glyph},
};

fn floppy(drive: Drive, protect: bool) -> Disk {
    Disk { drive, image: vec![0; 1_261_568], kind: ImageKind::Hdm, protect }
}

fn job() -> MachineJob {
    MachineJob {
        model: Model::Pc9801Ra,
        mhz: None,
        dos: DosVersion::Dos620,
        bios: Bios::Hle,
        boot: BootDevice::Fdd1,
        date: None,
        board: SoundBoard::Board86,
        adpcm_ram: false,
        sample_rate: 48_000,
        disks: vec![floppy(Drive::Fdd1, false)],
        cd: None,
    }
}

/// A font in which every glyph but the space is a full block, so that text can be seen in a picture.
fn blocks() -> RomSet {
    let mut font = vec![0xFF; FONT_SIZE];
    font[0x800 + 0x20 * 16..][..16].fill(0);
    RomSet { font, ..RomSet::blank() }
}

fn start(job: &MachineJob) -> Box<dyn Engine> {
    pattern::build(job, &blocks()).unwrap()
}

fn press(engine: &mut dyn Engine, name: &str) {
    let code = keys::code(name).unwrap();
    engine.key(code);
    engine.key(code | RELEASED);
}

fn run(engine: &mut dyn Engine, seconds: f64) {
    engine.run((engine.cpu_hz() * seconds) as u64);
}

/// A short number for the points of a picture.
fn sum(picture: &Picture) -> u64 {
    assert_eq!(picture.rgba.len(), picture.width * picture.height * 4);
    let mut sum = DefaultHasher::new();
    sum.write(&picture.rgba);
    sum.finish()
}

fn row(engine: &dyn Engine, row: usize) -> String {
    let text = engine.text().unwrap();
    let cells = text.rows().nth(row).unwrap();
    let letters = cells.iter().map(|cell| match cell.glyph() {
        Glyph::Half(code) => char::from(code),
        _ => '#',
    });
    letters.collect::<String>().trim().to_owned()
}

#[test]
fn it_has_the_shape_that_the_contract_asks_for() {
    let build: Build = pattern::build;
    let mut engine = build(&job(), &RomSet::blank()).unwrap();
    assert!(engine.name().starts_with("test pattern"));
    assert_eq!(engine.run(1000), 1000);
    assert!(!engine.wants_to_end());
}

#[test]
fn pictures_come_at_the_computed_rate_and_move() {
    let mut engine = start(&job());
    // 21.0526 MHz, 848 points on a line and 440 lines, both with blanking.
    assert!((engine.picture_hz() - 56.423).abs() < 0.001);
    let before = sum(&engine.picture());
    run(&mut *engine, 10.0);
    let picture = engine.picture();
    assert_eq!((picture.width, picture.height, picture.number), (640, 400, 564));
    assert!(picture.rgba.iter().skip(3).step_by(4).all(|alpha| *alpha == 255));
    assert_ne!(sum(&picture), before);
    // Between two pictures nothing changes, not even after an input.
    let shown = sum(&picture);
    engine.key(0x1D);
    engine.run(10);
    assert_eq!((engine.picture().number, sum(&engine.picture())), (564, shown));
}

#[test]
fn equal_runs_are_equal_however_they_are_cut() {
    let result = |cut: u64| {
        let mut engine = start(&job());
        let (mut left, mut samples) = (18_000_000, Vec::new());
        while left > 0 {
            left -= engine.run(cut.min(left));
            let mut part = vec![0.0; 100_000];
            let count = engine.sound(&mut part);
            samples.extend(part[..count].iter().flat_map(|sample| sample.to_le_bytes()));
        }
        (sum(&engine.picture()), sha256::hex(&samples), samples.len(), engine.events())
    };
    let whole = result(18_000_000);
    assert_eq!(whole.2, 43_200 * 2 * 4, "nine tenths of a second, two channels, four bytes");
    for cut in [1_000_000, 354_321, 77_777] {
        assert_eq!(result(cut), whole, "{cut}");
    }
}

#[test]
fn the_tone_has_440_waves_in_a_second() {
    for rate in [44_100, 48_000] {
        let mut engine = start(&MachineJob { sample_rate: rate, ..job() });
        run(&mut *engine, 1.0);
        let mut sound = vec![0.0; 200_000];
        let count = engine.sound(&mut sound);
        assert_eq!(count, rate as usize * 2);
        let left: Vec<f32> = sound[..count].iter().copied().step_by(2).collect();
        assert!(sound[..count].chunks(2).all(|both| both[0] == both[1]));
        let up = left.windows(2).filter(|two| two[0] <= 0.0 && two[1] > 0.0).count() as u64;
        assert_eq!(up, TONE_HZ, "{rate}");
        let loudest = left.iter().fold(0.0f32, |most, sample| most.max(sample.abs()));
        assert!((0.2..=0.25).contains(&loudest));
        assert_eq!(engine.sound(&mut sound), 0, "everything was taken");
        press(&mut *engine, "f7");
        run(&mut *engine, 0.1);
        let count = engine.sound(&mut sound);
        assert!(count > 0 && sound[..count].iter().all(|sample| *sample == 0.0));
    }
}

#[test]
fn sound_that_does_not_fit_comes_later() {
    let mut engine = start(&job());
    run(&mut *engine, 0.01);
    let mut small = [0.0; 101];
    assert_eq!(engine.sound(&mut small), 100, "always both sides");
    let mut rest = vec![0.0; 5000];
    assert_eq!(engine.sound(&mut rest), 480 * 2 - 100);
    run(&mut *engine, 60.0);
    let mut rest = vec![0.0; 200_000];
    assert_eq!(engine.sound(&mut rest), 48_000 * 2, "not more than a second is kept");
}

#[test]
fn inputs_are_seen_in_the_text() {
    let mut engine = start(&job());
    engine.key(keys::code("return").unwrap());
    engine.mouse(-20, 300, MOUSE_LEFT);
    engine.pad(2, PadState { up: true, trigger1: true, ..PadState::default() });
    engine.pad(3, PadState { down: true, ..PadState::default() });
    assert_eq!(row(&*engine, 3), "Key     1C return down");
    assert_eq!(row(&*engine, 4), "Mouse   300, 399 left");
    assert_eq!(row(&*engine, 5), "Pads    1: -   2: up 1");
    engine.key(keys::code("return").unwrap() | RELEASED);
    assert_eq!(row(&*engine, 3), "Key     1C return up");
}

#[test]
fn text_and_graphics_can_be_told_apart() {
    let mut engine = start(&job());
    run(&mut *engine, 0.5);
    let (whole, graphics) = (engine.picture(), engine.graphics().unwrap());
    assert_eq!((whole.width, whole.height, whole.number), (graphics.width, graphics.height, graphics.number));
    assert_ne!(whole.rgba, graphics.rgba);
    let mut plain = pattern::build(&job(), &RomSet::blank()).unwrap();
    run(&mut *plain, 0.5);
    assert_eq!(plain.picture().rgba, graphics.rgba, "with an empty font there is no text in the picture");
    assert_eq!(plain.text(), engine.text());
}

#[test]
fn all_picture_sizes() {
    let mut engine = start(&job());
    let mut number = 0;
    for (height, hz) in [(400, 56.42), (200, 56.42), (480, 59.94), (400, 56.42)] {
        run(&mut *engine, 0.1);
        let picture = engine.picture();
        assert_eq!((picture.width, picture.height), (640, height));
        assert!((engine.picture_hz() - hz).abs() < 0.01);
        assert!(picture.number > number, "the number only grows");
        number = picture.number;
        // The white line of one point at all four edges.
        let point = |x: usize, y: usize| &picture.rgba[(y * 640 + x) * 4..][..4];
        for x in 0..640 {
            assert_eq!((point(x, 0), point(x, height - 1)), (&[255; 4][..], &[255; 4][..]));
        }
        for y in 0..height {
            assert_eq!((point(0, y), point(639, y)), (&[255; 4][..], &[255; 4][..]));
        }
        press(&mut *engine, "f6");
    }
}

/// The same number means the same picture. So only `run` and `restore` may change it, and the picture without text
/// belongs to the same moment.
#[test]
fn between_two_pictures_nothing_moves() {
    for f6 in 0..3 {
        let mut engine = start(&MachineJob { model: Model::Pc9821As, ..job() });
        for _ in 0..f6 {
            press(&mut *engine, "f6");
            run(&mut *engine, 0.1);
        }
        run(&mut *engine, 0.1);
        let look = |engine: &dyn Engine| {
            let (whole, graphics) = (engine.picture(), engine.graphics().unwrap());
            assert_eq!((whole.width, whole.height, whole.number), (graphics.width, graphics.height, graphics.number));
            assert_eq!(engine.text().unwrap().rows().count(), if whole.height == 480 { 30 } else { 25 });
            (whole.number, whole.height, sum(&whole), sum(&graphics), engine.picture_hz().to_bits())
        };
        let before = look(&*engine);
        for (name, _) in keys::KEYS {
            press(&mut *engine, name);
        }
        assert_eq!(look(&*engine), before, "a key");
        engine.mouse(50, 50, MOUSE_LEFT);
        engine.pad(1, PadState { up: true, ..PadState::default() });
        engine.paste(b"abc");
        engine.eject(Drive::Fdd1).unwrap();
        engine.insert(floppy(Drive::Fdd1, true)).unwrap();
        engine.insert_cd(concat!(env!("CARGO_MANIFEST_DIR"), "/Cargo.toml").as_ref()).unwrap();
        assert_eq!(look(&*engine), before, "an input");
        let state = engine.snapshot().unwrap();
        assert_eq!(look(&*engine), before, "a snapshot");
        engine.restore(&state).unwrap();
        let after = look(&*engine);
        assert_eq!((after.1, after.2, after.3), (before.1, before.2, before.3), "the picture of the state");
        run(&mut *engine, 0.1);
        let next = look(&*engine);
        assert!(next.0 > after.0 && next.1 != before.1 && next.2 != before.2, "now everything is seen");
    }
}

#[test]
fn a_number_never_means_two_pictures() {
    let mut engine = start(&job());
    let mut seen = BTreeMap::new();
    let mut look = |engine: &dyn Engine| {
        let picture = engine.picture();
        let sum = sum(&picture);
        assert_eq!(*seen.entry(picture.number).or_insert(sum), sum, "number {}", picture.number);
    };
    run(&mut *engine, 0.1);
    look(&*engine);
    let state = engine.snapshot().unwrap();
    for step in 1..5 {
        engine.mouse(step, 0, 0);
        run(&mut *engine, 0.1);
        look(&*engine);
        engine.restore(&state).unwrap();
        look(&*engine);
    }
}

/// What is on a picture depends on the moment of the vertical blank and not on the end of the turn.
#[test]
fn pictures_are_equal_however_the_run_is_cut() {
    let result = |cut: u64| {
        let mut engine = start(&job());
        let mut sums = Vec::new();
        engine.run(3_000_000);
        press(&mut *engine, "f6");
        engine.eject(Drive::Fdd1).unwrap();
        engine.insert(floppy(Drive::Fdd1, false)).unwrap();
        // The disk is ready half a second later. Look at every picture around that moment and after it.
        for _ in 0..80 {
            let mut left = 150_000;
            while left > 0 {
                left -= engine.run(cut.min(left));
            }
            sums.push((engine.picture().number, engine.picture().height, sum(&engine.picture())));
        }
        press(&mut *engine, "f6");
        press(&mut *engine, "f6");
        let mut left = 5_000_000;
        while left > 0 {
            left -= engine.run(cut.min(left));
        }
        sums.push((engine.picture().number, engine.picture().height, sum(&engine.picture())));
        sums
    };
    let whole = result(u64::MAX);
    for cut in [150_000, 50_000, 7_777] {
        for (one, other) in result(cut).iter().zip(&whole) {
            assert_eq!(one, other, "in turns of {cut} cycles");
        }
    }
}

#[test]
fn paste_takes_what_fits_and_never_half_a_character() {
    let mut engine = start(&job());
    // こ ん に ち は, then letters.
    let text = b"\x82\xB1\x82\xF1\x82\xC9\x82\xBF\x82\xCDabcdefghijklmnopqrst";
    let mut taken = engine.paste(text);
    assert_eq!(taken, 5 * 2 + 11, "16 characters");
    assert_eq!(engine.paste(&text[taken..]), 0);
    while taken < text.len() {
        run(&mut *engine, 0.05);
        taken += engine.paste(&text[taken..]);
    }
    run(&mut *engine, 1.0);
    assert_eq!(row(&*engine, 20), "##########abcdefghijklmnopqrst");
    let layer = engine.text().unwrap();
    let typed: Vec<_> = layer.cells[20 * 80 + 2..][..4].iter().map(|cell| cell.glyph()).collect();
    assert_eq!(typed, [Glyph::Left(0x2433), Glyph::Right(0x2433), Glyph::Left(0x2473), Glyph::Right(0x2473)]);
    assert_eq!(engine.paste(b"\x82"), 0);
    assert_eq!(engine.paste(b"\r"), 1);
    run(&mut *engine, 0.1);
    assert_eq!(row(&*engine, 20), "");
    assert_eq!(Cell::default().glyph(), Glyph::Half(b' '));
}

#[test]
fn a_disk_change() {
    let mut engine = start(&job());
    run(&mut *engine, 0.1);
    assert_eq!(engine.insert(floppy(Drive::Fdd1, false)).unwrap_err().kind, ErrorKind::DriveNotEmpty);
    press(&mut *engine, "f2");
    let activity = engine.drive_activity();
    assert!(activity.of(Drive::Fdd1).written && !activity.of(Drive::Fdd1).read && !activity.of(Drive::Fdd2).written);
    assert_eq!(engine.drive_activity(), Default::default(), "asking clears it");
    let saved = engine.image_bytes(Drive::Fdd1).unwrap();
    assert_eq!(saved[..saved.len() - 4], vec![0; saved.len() - 4]);
    assert_eq!(saved.last_chunk(), Some(&[1, 0, 0, 0]));

    engine.eject(Drive::Fdd1).unwrap();
    engine.eject(Drive::Fdd1).unwrap();
    assert_eq!(engine.image_bytes(Drive::Fdd1), None);
    press(&mut *engine, "f1");
    assert!(!engine.drive_activity().of(Drive::Fdd1).read, "an empty drive");

    engine.insert(Disk { image: saved, ..floppy(Drive::Fdd1, false) }).unwrap();
    assert!(row(&*engine, 14).ends_with("not ready"));
    press(&mut *engine, "f2");
    assert!(!engine.drive_activity().of(Drive::Fdd1).written, "not ready");
    run(&mut *engine, 0.6);
    press(&mut *engine, "f2");
    assert_eq!(engine.image_bytes(Drive::Fdd1).unwrap().last_chunk(), Some(&[2, 0, 0, 0]));
}

#[test]
fn a_protected_disk_is_never_changed() {
    let mut engine = start(&MachineJob { disks: vec![floppy(Drive::Fdd1, true)], ..job() });
    press(&mut *engine, "f2");
    press(&mut *engine, "f1");
    let activity = engine.drive_activity().of(Drive::Fdd1);
    assert!(activity.read && !activity.written);
    assert_eq!(engine.image_bytes(Drive::Fdd1).unwrap(), floppy(Drive::Fdd1, true).image);
}

#[test]
fn disks_in_the_wrong_place() {
    let hard_disk = Disk { drive: Drive::Hdd1, image: vec![7; 4096], kind: ImageKind::Hdi, protect: false };
    let refused = |disks: Vec<Disk>| pattern::build(&MachineJob { disks, ..job() }, &blocks()).err().map(|e| e.kind);
    assert_eq!(refused(vec![hard_disk.clone()]), None);
    assert_eq!(refused(vec![hard_disk.clone(), hard_disk.clone()]), Some(ErrorKind::DriveNotEmpty));
    assert_eq!(refused(vec![Disk { drive: Drive::Fdd2, ..hard_disk.clone() }]), Some(ErrorKind::BadImage));
    assert_eq!(refused(vec![Disk { drive: Drive::Cd, ..hard_disk.clone() }]), Some(ErrorKind::NoSuchDrive));
    assert_eq!(refused(vec![Disk { image: vec![], ..hard_disk.clone() }]), Some(ErrorKind::BadImage));

    let mut engine = start(&MachineJob { disks: vec![hard_disk.clone()], boot: BootDevice::Hdd1, ..job() });
    assert_eq!(
        engine.insert(Disk { drive: Drive::Hdd2, ..hard_disk.clone() }).unwrap_err().kind,
        ErrorKind::NoSuchDrive
    );
    assert_eq!(engine.eject(Drive::Hdd1).unwrap_err().kind, ErrorKind::NoSuchDrive);
    assert_eq!(engine.image_bytes(Drive::Hdd1), Some(hard_disk.image), "unchanged, byte for byte");
    assert_eq!(engine.image_bytes(Drive::Cd), None);
    press(&mut *engine, "f5");
    assert!(engine.drive_activity().of(Drive::Hdd1).written);
}

#[test]
fn the_cd_drive() {
    let cd = concat!(env!("CARGO_MANIFEST_DIR"), "/examples/job-cd.json").as_ref();
    let mut engine = start(&job());
    assert_eq!(engine.insert_cd(cd).unwrap_err().kind, ErrorKind::WrongModel);
    let mut engine = start(&MachineJob { model: Model::Pc9821As, ..job() });
    let error = engine.insert_cd("/no/such/file.cue".as_ref()).unwrap_err();
    assert_eq!(error.kind, ErrorKind::File);
    assert!(!error.reason.contains("/no/"), "no path in a message: {error}");
    engine.insert_cd(cd).unwrap();
    assert_eq!(engine.insert_cd(cd).unwrap_err().kind, ErrorKind::DriveNotEmpty);
    engine.eject_cd();
    engine.eject_cd();
    engine.insert_cd(cd).unwrap();
}

#[test]
fn events_in_their_order() {
    let mut engine = start(&job());
    assert!(engine.events().is_empty(), "nothing happens before the first cycle");
    run(&mut *engine, 0.5);
    assert_eq!(engine.events(), [EngineEvent::Booted { device: BootDevice::Fdd1 }, EngineEvent::KeyOn]);
    run(&mut *engine, 2.0);
    assert_eq!(engine.events(), [EngineEvent::KeyOn, EngineEvent::KeyOn]);
    ["f8", "f9", "help", "f10"].iter().for_each(|key| press(&mut *engine, key));
    run(&mut *engine, 0.1);
    let events = engine.events();
    assert!(matches!(
        events[..],
        [
            EngineEvent::UnknownBios { interrupt: 0x18, function: 0x1E, .. },
            EngineEvent::UnknownPort { port: 0x7FFF, value: Some(0x5A), .. },
            EngineEvent::MissingGlyph { code: 0x7921 },
            EngineEvent::ProgramEnded,
            EngineEvent::Halted { .. },
            EngineEvent::Reset,
            EngineEvent::Booted { .. },
        ]
    ));
    (0..MAX_EVENTS * 2).for_each(|_| press(&mut *engine, "f9"));
    assert_eq!(engine.events().len(), MAX_EVENTS);
    press(&mut *engine, "stop");
    assert!(engine.wants_to_end());
}

#[test]
fn an_empty_boot_drive_is_reported() {
    let mut engine = start(&MachineJob { disks: vec![], ..job() });
    run(&mut *engine, 0.1);
    assert!(matches!(engine.events()[0], EngineEvent::NotBootable { .. }));
    let mut engine = start(&MachineJob { disks: vec![], boot: BootDevice::Dos, ..job() });
    run(&mut *engine, 0.1);
    assert_eq!(engine.events()[0], EngineEvent::Booted { device: BootDevice::Dos });
}

#[test]
fn the_nearest_clock_is_taken() {
    let hz = |model, mhz| start(&MachineJob { model, mhz, ..job() }).cpu_hz();
    assert_eq!(hz(Model::Pc9801Vx, None), 9_830_400.0);
    assert_eq!(hz(Model::Pc9801Vx, Some(8.0)), 7_987_200.0);
    assert_eq!(hz(Model::Pc9801Vx, Some(12.0)), 9_830_400.0);
    assert_eq!(hz(Model::Pc9821As, Some(20.0)), 33_000_000.0);
}

#[test]
fn a_state_brings_everything_back() {
    let job = MachineJob { disks: vec![floppy(Drive::Fdd1, false), floppy(Drive::Fdd2, true)], ..job() };
    let mut engine = start(&job);
    engine.paste(b"abc\x82\xB1");
    engine.pad(1, PadState { left: true, ..PadState::default() });
    engine.mouse(5, 6, MOUSE_LEFT);
    press(&mut *engine, "f2");
    press(&mut *engine, "f6");
    run(&mut *engine, 1.234);
    let state = engine.snapshot().unwrap();
    let after = |engine: &mut dyn Engine| {
        run(engine, 0.777);
        let mut sound = vec![0.0; 200_000];
        let count = engine.sound(&mut sound);
        (sum(&engine.picture()), engine.text(), sound[..count].to_vec(), engine.image_bytes(Drive::Fdd1))
    };
    let first = after(&mut *engine);
    press(&mut *engine, "f2");
    engine.eject(Drive::Fdd2).unwrap();
    engine.drive_activity();
    engine.restore(&state).unwrap();
    assert!(engine.drive_activity().of(Drive::Fdd1).written, "the disk may differ from what was saved last");
    assert!(engine.image_bytes(Drive::Fdd2).is_some());
    assert!(after(&mut *engine) == first);

    // Damaged states change nothing.
    let before = (sum(&engine.picture()), engine.text());
    for bad in [&state[..state.len() - 1], &state[1..], &[], &[&state[..], &[0]].concat()] {
        assert_eq!(engine.restore(bad).unwrap_err().kind, ErrorKind::BadState);
    }
    assert!((sum(&engine.picture()), engine.text()) == before);
    let mut other = start(&MachineJob { model: Model::Pc9801Vx, ..job });
    assert_eq!(other.restore(&state).unwrap_err().kind, ErrorKind::BadState);
}

/// Random calls and random states: nothing may end the program.
#[test]
fn nothing_makes_it_fall_over() {
    let mut seed = 1u64;
    let mut dice = |sides: u64| {
        seed = seed.wrapping_mul(6_364_136_223_846_793_005).wrapping_add(1_442_695_040_888_963_407);
        (seed >> 33) % sides
    };
    let small = Disk { image: vec![1; 64], ..floppy(Drive::Fdd1, false) };
    let mut engine = start(&MachineJob { disks: vec![small.clone()], model: Model::Pc9821Ap, ..job() });
    let mut taken = 0;
    for _ in 0..3000 {
        match dice(10) {
            0 => _ = engine.run(dice(3_000_000)),
            1 | 2 => engine.key(dice(256) as u8),
            3 => engine.mouse(dice(65536) as u16 as i16, dice(65536) as u16 as i16, dice(256) as u8),
            4 => _ = engine.paste(&[dice(256) as u8, dice(256) as u8, dice(256) as u8]),
            5 => _ = engine.insert(Disk { drive: Drive::ALL[dice(5) as usize], ..small.clone() }),
            6 => _ = engine.eject(Drive::ALL[dice(5) as usize]),
            7 => _ = engine.sound(&mut vec![0.0; dice(5000) as usize]),
            8 => engine.pad(dice(256) as u8, PadState::default()),
            _ => {
                let mut state = engine.snapshot().unwrap();
                let at = dice(state.len() as u64) as usize;
                if dice(2) == 0 {
                    state[at] = dice(256) as u8;
                } else {
                    // The largest numbers.
                    let end = state.len().min(at + 1 + dice(8) as usize);
                    state[at..end].fill(0xFF);
                }
                taken += u32::from(engine.restore(&state).is_ok());
            }
        }
        let picture = engine.picture();
        assert_eq!(picture.rgba.len(), picture.width * picture.height * 4);
    }
    assert!(taken > 10, "many damaged states are still good ones, for example with another picture on a disk: {taken}");
}

/// A counter that stands at its end does not end the program.
#[test]
fn counters_at_their_end() {
    let mut engine = start(&job());
    press(&mut *engine, "f1");
    press(&mut *engine, "f2");
    let mut state = engine.snapshot().unwrap();
    // The state ends with the counters of the first disk, eight bytes each, and three empty drives.
    let counters = state.len() - 3 * 8 - 2 * 8;
    assert_eq!(state[counters..counters + 16], [1, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0]);
    for at in [counters, counters + 8] {
        state[at..at + 4].fill(0xFF);
    }
    engine.restore(&state).unwrap();
    press(&mut *engine, "f1");
    press(&mut *engine, "f2");
    assert!(row(&*engine, 14).contains("read 4294967295, written 4294967295"));
}
