// Copyright (C) 2026 by Eugene Flanagin. Licensed under BSD-3-Clause, like the rest of this folder.

//! A sound stream that may belong to any thread.
//!
//! SDL allows its stream functions from every thread. [`AudioSubsystem`](crate::audio::AudioSubsystem) must be started
//! on the main thread and must live longer than every stream.

use std::ffi::{CStr, c_int};

use sdl3_sys::audio as ffi;

use crate::Error;

/// Left and right, one number each.
const CHANNELS: usize = 2;

/// A stream to the default sound device: 32-bit floating-point numbers, left and right in turn. When the user or the
/// desktop chooses another device, SDL moves the stream there.
pub struct Stream(*mut ffi::SDL_AudioStream);

// Safety: SDL documents each function that is used here as safe to call from any thread, and the pointer is not copied.
unsafe impl Send for Stream {}

impl Stream {
    /// Opens the default device. It is paused at first.
    pub fn open(samples_per_second: u32) -> Result<Self, Error> {
        let spec = ffi::SDL_AudioSpec {
            format: ffi::SDL_AUDIO_F32,
            channels: CHANNELS as c_int,
            freq: samples_per_second as c_int,
        };
        // Safety: the description is valid during the call; without a callback the data is pushed.
        let stream = unsafe {
            ffi::SDL_OpenAudioDeviceStream(
                ffi::SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK,
                &raw const spec,
                None,
                std::ptr::null_mut(),
            )
        };
        if stream.is_null() { Err(crate::get_error()) } else { Ok(Self(stream)) }
    }

    fn check(ok: bool) -> Result<(), Error> {
        if ok { Ok(()) } else { Err(crate::get_error()) }
    }

    /// Adds sound to the end of the queue.
    pub fn put(&self, samples: &[f32]) -> Result<(), Error> {
        let bytes = size_of_val(samples) as c_int;
        // Safety: the stream is valid, and SDL copies the samples.
        Self::check(unsafe { ffi::SDL_PutAudioStreamData(self.0, samples.as_ptr().cast(), bytes) })
    }

    /// How many samples for each side wait in the queue.
    pub fn queued(&self) -> Result<usize, Error> {
        // Safety: the stream is valid.
        let bytes = unsafe { ffi::SDL_GetAudioStreamQueued(self.0) };
        usize::try_from(bytes).map(|bytes| bytes / (CHANNELS * size_of::<f32>())).map_err(|_| crate::get_error())
    }

    /// Throws the queue away.
    pub fn clear(&self) -> Result<(), Error> {
        // Safety: the stream is valid.
        Self::check(unsafe { ffi::SDL_ClearAudioStream(self.0) })
    }

    /// Lets the device run, or stops it.
    pub fn play(&self, on: bool) -> Result<(), Error> {
        // Safety: the stream is valid.
        Self::check(unsafe {
            if on { ffi::SDL_ResumeAudioStreamDevice(self.0) } else { ffi::SDL_PauseAudioStreamDevice(self.0) }
        })
    }

    /// Plays faster and higher (above 1) or slower and lower, from 0.01 to 100.
    pub fn set_ratio(&self, ratio: f32) -> Result<(), Error> {
        // Safety: the stream is valid.
        Self::check(unsafe { ffi::SDL_SetAudioStreamFrequencyRatio(self.0, ratio) })
    }

    /// How many samples for each side the device takes at once, and how many it plays in a second.
    pub fn device_format(&self) -> Result<(u32, u32), Error> {
        let mut spec = ffi::SDL_AudioSpec::default();
        let mut frames: c_int = 0;
        // Safety: the stream is valid; both places can be written.
        Self::check(unsafe {
            ffi::SDL_GetAudioDeviceFormat(ffi::SDL_GetAudioStreamDevice(self.0), &raw mut spec, &raw mut frames)
        })?;
        Ok((frames.max(0) as u32, spec.freq.max(0) as u32))
    }
}

impl Drop for Stream {
    fn drop(&mut self) {
        // Safety: the stream is valid and is destroyed once. Its device is closed with it.
        unsafe { ffi::SDL_DestroyAudioStream(self.0) }
    }
}

/// Which sound system SDL uses, for example `pipewire`.
pub fn driver() -> Option<String> {
    // Safety: SDL gives null or a C string that lives as long as the program.
    unsafe {
        let name = ffi::SDL_GetCurrentAudioDriver();
        (!name.is_null()).then(|| CStr::from_ptr(name).to_string_lossy().into_owned())
    }
}
