// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Sound output, and how the length of its queue steers the speed of the machine.
//!
//! The machine puts its samples into a stream of SDL. The thread of the sound device takes them out and converts them,
//! so neither waits for the other.

use pc98_present::sdl3::stream::Stream;

use crate::pace::Steering;

/// Samples in a second, for each side.
pub const RATE: u32 = 48_000;
/// So much sound waits usually, in seconds.
const QUEUE: f64 = 0.040;
/// More than this above the usual is thrown away, for example after the device was asleep.
const TOO_MUCH: f64 = 0.100;

/// The way to the sound device. Without a device everything is silent and the machine runs by the clock.
pub struct Output {
    stream: Option<Stream>,
    steering: Steering,
    /// The usual length of the queue for this device.
    wanted: f64,
    gain: f32,
    /// How much faster than usual the title runs, in the option "smooth".
    ratio: f64,
    playing: bool,
    /// How often the queue ran empty.
    pub gaps: u32,
    scaled: Vec<f32>,
}

impl Output {
    /// Takes an opened stream, or none.
    pub fn new(stream: Option<Stream>, volume: u8) -> Self {
        let mut output = Self {
            stream: None,
            steering: Steering::default(),
            wanted: QUEUE,
            gain: 1.0,
            ratio: 1.0,
            playing: false,
            gaps: 0,
            scaled: Vec::new(),
        };
        output.set_volume(volume);
        output.change(stream);
        output
    }

    /// False when everything is silent because there is no device.
    pub fn has_device(&self) -> bool {
        self.stream.is_some()
    }

    /// Takes another stream, or none when the device is gone.
    pub fn change(&mut self, stream: Option<Stream>) {
        self.stream = stream;
        self.playing = false;
        self.steering.reset();
        self.wanted = QUEUE;
        if let Some(stream) = &self.stream {
            // A device that takes much at once needs a longer queue.
            if let Ok((frames, rate)) = stream.device_format()
                && rate > 0
            {
                self.wanted = QUEUE.max(f64::from(frames) / f64::from(rate) * 2.5).min(0.5);
            }
            _ = stream.set_ratio(self.ratio as f32);
        }
    }

    /// 0 to 100. The steps sound even, because the ear hears the square of it.
    pub fn set_volume(&mut self, volume: u8) {
        self.gain = (f32::from(volume.min(100)) / 100.0).powi(2);
    }

    /// The title runs so much faster than usual, and so does its sound.
    pub fn set_ratio(&mut self, ratio: f64) {
        self.ratio = ratio;
        if let Some(stream) = &self.stream {
            _ = stream.set_ratio(ratio as f32);
        }
    }

    /// Stops the sound at once, for a pause.
    pub fn stop(&mut self) {
        self.playing = false;
        if let Some(stream) = &self.stream {
            _ = stream.play(false);
            _ = stream.clear();
        }
    }

    /// Adds the sound of `seconds` inside the machine. Returns the factor for the speed of the machine. An error means
    /// that the device is gone.
    pub fn put(&mut self, samples: &[f32], seconds: f64) -> Result<f64, ()> {
        let Some(stream) = &self.stream else { return Ok(1.0) };
        let queued = stream.queued().map_err(|_| ())? as f64 / f64::from(RATE);
        if self.playing && queued == 0.0 {
            self.gaps += 1;
        }
        if !self.playing || queued == 0.0 || queued > self.wanted + TOO_MUCH {
            // Begin anew with silence in front, so that the queue has its usual length at once.
            if queued > 0.0 {
                stream.clear().map_err(|_| ())?;
            }
            let silence = vec![0.0; (self.wanted * f64::from(RATE)) as usize * 2];
            stream.put(&silence).map_err(|_| ())?;
            self.steering.reset();
        }
        self.scaled.clear();
        self.scaled.extend(samples.iter().map(|sample| sample * self.gain));
        stream.put(&self.scaled).map_err(|_| ())?;
        if !self.playing {
            stream.play(true).map_err(|_| ())?;
            self.playing = true;
        }
        let queued = stream.queued().map_err(|_| ())? as f64 / f64::from(RATE);
        Ok(self.steering.factor(queued, self.wanted, seconds))
    }
}
