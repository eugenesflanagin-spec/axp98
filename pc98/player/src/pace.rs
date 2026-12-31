// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The speed of the machine: by the clock of this computer, and in step with the sound device.

use std::time::{Duration, Instant};

/// A machine that is later than this does not hurry to catch up.
const TOO_LATE: Duration = Duration::from_millis(100);

/// Tells when the machine has to wait.
#[derive(Debug)]
pub struct Pace {
    due: Instant,
}

impl Pace {
    /// Begins now.
    pub fn new(now: Instant) -> Self {
        Self { due: now }
    }

    /// The machine has run for so many seconds of its own time, at this speed (1: the real one). Returns the moment
    /// when it may go on.
    pub fn after(&mut self, now: Instant, seconds: f64, speed: f64) -> Instant {
        self.due += Duration::from_secs_f64((seconds / speed.max(0.01)).max(0.0));
        if now > self.due + TOO_LATE {
            self.due = now;
        }
        self.due
    }
}

/// Keeps the queue of the sound device at the same length.
///
/// No sound device has exactly the clock of the computer. So after a while the queue would run empty or grow. The
/// machine therefore runs up to 0.3 % faster or slower, which nobody hears.
#[derive(Debug, Default)]
pub struct Steering {
    /// The usual length of the queue in seconds. A device takes its samples in pieces, so one look is not enough.
    level: Option<f64>,
}

impl Steering {
    /// The most that the speed is changed.
    pub const MOST: f64 = 0.003;
    /// Over so many seconds the length is averaged.
    const CALM: f64 = 0.5;

    /// Forgets what was seen, for example after a pause.
    pub fn reset(&mut self) {
        self.level = None;
    }

    /// The factor for the speed, when `queued` seconds of sound wait and `wanted` should. `passed` seconds are over
    /// since the last call.
    pub fn factor(&mut self, queued: f64, wanted: f64, passed: f64) -> f64 {
        let level = self.level.get_or_insert(wanted);
        *level += (queued - *level) * (passed / Self::CALM).clamp(0.0, 1.0);
        1.0 - ((*level - wanted) / wanted.max(0.001) * 0.02).clamp(-Self::MOST, Self::MOST)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_time_adds_up() {
        let start = Instant::now();
        let mut pace = Pace::new(start);
        let mut due = start;
        for _ in 0..1000 {
            due = pace.after(due, 0.004, 1.0);
        }
        assert!((due - start).as_secs_f64() - 4.0 < 1e-6);
        // Twice the speed: half the time.
        let due = pace.after(due, 1.0, 2.0);
        assert!((due - start).as_secs_f64() - 4.5 < 1e-6);
    }

    #[test]
    fn a_late_machine_does_not_race() {
        let start = Instant::now();
        let mut pace = Pace::new(start);
        // The computer slept for a minute.
        let now = start + Duration::from_secs(60);
        assert_eq!(pace.after(now, 0.004, 1.0), now);
        // A little too late is made good.
        let late = now + Duration::from_millis(50);
        assert!(pace.after(late, 0.004, 1.0) < late);
    }

    /// A device whose clock is wrong by this factor, and that takes 1,024 samples at once.
    fn play(clock: f64, seconds: f64) -> (f64, f64) {
        const RATE: f64 = 48_000.0;
        const PIECE: f64 = 1024.0;
        let (wanted, turn) = (0.040, 0.004);
        let (mut steering, mut queued, mut time, mut taken) = (Steering::default(), wanted * RATE, 0.0, 0.0);
        let (mut lowest, mut highest) = (f64::MAX, 0.0_f64);
        while time < seconds {
            let factor = steering.factor(queued / RATE, wanted, turn);
            assert!((factor - 1.0).abs() <= Steering::MOST + 1e-12);
            queued += turn * RATE * factor;
            time += turn;
            while time * RATE * clock > taken + PIECE {
                taken += PIECE;
                queued -= PIECE;
                assert!(queued > 0.0, "the sound stopped after {time:.1} seconds with a clock of {clock}");
            }
            if time > seconds / 2.0 {
                (lowest, highest) = (lowest.min(queued), highest.max(queued));
            }
        }
        (lowest / RATE, highest / RATE)
    }

    #[test]
    fn wrong_clocks_do_not_empty_the_queue() {
        for clock in [1.0, 1.0005, 0.9995, 1.002, 0.998] {
            let (lowest, highest) = play(clock, 300.0);
            assert!(lowest > 0.005 && highest < 0.080, "{clock}: {lowest} to {highest}");
        }
    }
}
