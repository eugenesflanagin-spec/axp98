// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Is the picture really drawn by the graphics card? The name of a driver can be wrong, so this test reads the time
//! counters that the kernel keeps for our process.
//!
//! It opens windows on the display of the moment and uses the real graphics card, so it is left out by default:
//!
//!     cargo test -p pc98play --test card -- --ignored --nocapture
//!
//! Run it in a Wayland session and in an X11 session. One line for each way says "passed", "FAILED", or "not judged"
//! when the driver has no counters. Only "passed" is a proof.

mod common;

use std::{collections::BTreeMap, fs, time::Duration};

use common::{Folder, Player, job};
use pc98_contract::{
    control::{Command, Event, PictureOf, Session},
    job::{Drawing, Pace},
};

/// Adds up the nanoseconds of one `fdinfo` file by engine, if it is one of a graphics card.
fn add(info: &str, sum: &mut BTreeMap<String, u64>) {
    let fields: Vec<_> = info.lines().filter_map(|line| line.split_once(':')).collect();
    let Some((_, driver)) = fields.iter().find(|(name, _)| *name == "drm-driver") else { return };
    for (name, value) in &fields {
        // Such as "drm-engine-gfx: 123456 ns". A line "drm-engine-capacity-gfx: 2" is no time.
        let Some(engine) = name.strip_prefix("drm-engine-") else { continue };
        if let Some(time) = value.trim().strip_suffix(" ns").and_then(|time| time.trim().parse::<u64>().ok()) {
            *sum.entry(format!("{} {engine}", driver.trim())).or_default() += time;
        }
    }
}

fn counters(process: u32) -> BTreeMap<String, u64> {
    let mut sum = BTreeMap::new();
    for entry in fs::read_dir(format!("/proc/{process}/fdinfo")).into_iter().flatten().flatten() {
        add(&fs::read_to_string(entry.path()).unwrap_or_default(), &mut sum);
    }
    sum
}

#[test]
fn reading_the_counters() {
    let mut sum = BTreeMap::new();
    let card =
        "pos:\t0\nflags:\t02\ndrm-driver:\tamdgpu\ndrm-client-id:\t7\ndrm-engine-gfx:\t500 ns\ndrm-engine-dec:\t0 ns\n";
    add(card, &mut sum);
    add("drm-driver:\tamdgpu\ndrm-engine-gfx:\t20 ns\ndrm-engine-capacity-gfx:\t2\n", &mut sum);
    add("pos:\t0\nflags:\t02\ndrm-engine-gfx:\t9 ns\n", &mut sum);
    let want = [("amdgpu dec".to_owned(), 0), ("amdgpu gfx".to_owned(), 520)];
    assert_eq!(sum.into_iter().collect::<Vec<_>>(), want);
}

#[test]
#[ignore = "opens windows and uses the real graphics card"]
fn who_draws() {
    let ways = [(1, Drawing::Gpu, "gpu"), (2, Drawing::OpenGl, "opengl"), (3, Drawing::Software, "software")];
    let (mut sums, mut one_grew, mut failed) = (Vec::new(), false, false);
    for (number, wish, path) in ways {
        let folder = Folder::new("card");
        let mut job = job(&folder);
        job.window.drawing = wish;
        // The picture that is compared comes from a run in steps, the time from a run at normal speed.
        let mut player = Player::start(&job, &folder);
        let mut line = player.connect();
        line.run_until(1.5);
        match line.ask(Command::Screenshot { file: folder.path("picture.png"), of: PictureOf::Machine }) {
            Event::Picture { sha256, .. } => sums.push(sha256),
            other => panic!("{other:?}"),
        }
        line.done(Command::Quit { lose_changes: false });
        player.end();

        job.control.as_mut().unwrap().pace = Pace::Real;
        let mut player = Player::start(&job, &folder);
        let mut line = player.connect();
        line.run_until(1.0);
        let before = counters(player.child.id());
        std::thread::sleep(Duration::from_secs(4));
        let after = counters(player.child.id());
        line.done(Command::Save);
        let grown: Vec<_> = after
            .iter()
            .map(|(engine, time)| (engine, time - before.get(engine).copied().unwrap_or(0).min(*time)))
            .filter(|(_, time)| *time > 0)
            .collect();
        let window = line.events().into_iter().find_map(|event| match event {
            Event::Window { session, path, driver } => Some((*session, path.to_string(), driver.clone())),
            _ => None,
        });
        let (session, used, driver) = window.expect("no event about the window");
        let letter = if session == Session::Wayland { 'W' } else { 'X' };
        let result = match number {
            _ if used != path => "FAILED: another way of drawing was used",
            1 | 2 if !grown.is_empty() => {
                one_grew = true;
                "passed"
            }
            1 | 2 if after.is_empty() => "not judged: the driver has no counters",
            1 | 2 => "FAILED: the graphics card did nothing",
            _ if !grown.is_empty() => "FAILED: the graphics card worked",
            _ if one_grew => "passed",
            _ => "not judged: the counters did not grow in the other cases either",
        };
        failed |= result.starts_with("FAILED");
        println!("{letter}{number} {used} with {driver}: {result} {grown:?}");
        line.done(Command::Quit { lose_changes: false });
        player.end();
    }
    assert!(sums.iter().all(|sum| *sum == sums[0]), "the pictures differ: {sums:?}");
    assert!(!failed);
}
