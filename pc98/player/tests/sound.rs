// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Sound without a sound device: SDL's disk driver writes to a file what the device would get.

mod common;

use std::{
    fs,
    time::{Duration, Instant},
};

use common::{Folder, Player, job, program};
use pc98_contract::{
    control::{Command, Event, Setting},
    job::Pace,
};

const RATE: f64 = 48_000.0;

/// The left side of what was played.
fn left(bytes: &[u8]) -> Vec<f32> {
    let (samples, _) = bytes.as_chunks::<4>();
    samples.iter().step_by(2).map(|sample| f32::from_le_bytes(*sample)).collect()
}

/// How often the sound goes from below to above in a second.
fn pitch(samples: &[f32]) -> f64 {
    let ups: Vec<_> = samples.windows(2).enumerate().filter(|(_, pair)| pair[0] < 0.0 && pair[1] >= 0.0).collect();
    let (first, last) = (ups.first().unwrap().0, ups.last().unwrap().0);
    (ups.len() - 1) as f64 * RATE / (last - first) as f64
}

fn loudest(samples: &[f32]) -> f32 {
    samples.iter().fold(0.0, |most, sample| most.max(sample.abs()))
}

#[test]
fn a_tone_has_the_right_pitch_and_volume() {
    let folder = Folder::new("sound");
    let mut job = job(&folder);
    job.control.as_mut().unwrap().pace = Pace::Real;
    let (file, out) = (folder.path("job.json"), folder.path("sound.raw"));
    fs::write(&file, job.to_json().unwrap().pretty()).unwrap();
    let mut start = program();
    start.arg("--job").arg(&file).env("SDL_AUDIO_DRIVER", "disk").env("SDL_AUDIO_DISK_OUTPUT_FILE", &out);
    // This driver waits whole milliseconds for each block. With 960 samples, that is exactly the right time.
    start.env("SDL_AUDIO_DEVICE_SAMPLE_FRAMES", "960");
    let mut player = Player { child: start.spawn().unwrap(), socket: folder.path("control") };
    let mut line = player.connect();
    let size = || fs::metadata(&out).map_or(0, |meta| meta.len()) as usize / 8;
    let until = Instant::now() + Duration::from_secs(20);
    while size() == 0 {
        assert!(Instant::now() < until, "no sound is written");
        std::thread::sleep(Duration::from_millis(5));
    }
    line.run_until(4.0);
    let (before, time) = (size(), Instant::now());
    line.run_until(8.0);
    let (after, took) = (size(), time.elapsed().as_secs_f64());
    // The device takes as much as it should, and the machine keeps up with it.
    assert!(((after - before) as f64 / (took * RATE) - 1.0).abs() < 0.03, "{} in {took} s", after - before);
    line.done(Command::Set(Setting::Volume(50)));
    line.run_until(10.0);
    let quiet = size();
    line.done(Command::Panel { open: true });
    std::thread::sleep(Duration::from_millis(400));
    let silent = size();
    std::thread::sleep(Duration::from_millis(300));
    assert!(!line.events().iter().any(|event| matches!(event, Event::Stopped { .. })));
    line.done(Command::Quit { lose_changes: false });
    assert_eq!(player.end().code(), Some(0));

    let bytes = fs::read(&out).unwrap();
    let samples = left(&bytes);
    let tone = &samples[before..after];
    let (pitch, loud) = (pitch(tone), loudest(tone));
    println!("{pitch:.3} Hz, {loud}");
    assert!((pitch / 440.0 - 1.0).abs() < 0.005, "{pitch}");
    assert!((0.2..=0.3).contains(&loud), "{loud}");
    // No holes: a tone is never silent for longer than a part of its wave.
    assert!(tone.chunks(200).all(|part| loudest(part) > 0.1), "there are holes in the sound");
    // No jumps: from one sample to the next, a tone of 440 Hz with this volume moves by 0.015.
    let jump = tone.windows(2).fold(0.0_f32, |most, pair| most.max((pair[1] - pair[0]).abs()));
    assert!(jump < 0.02, "{jump}");
    let half = loudest(&samples[quiet - 24_000..quiet]);
    assert!(half < loud * 0.8 && half > 0.01, "{half}");
    // While the panel is open, there is silence.
    assert_eq!(loudest(&samples[silent..]), 0.0);
}
