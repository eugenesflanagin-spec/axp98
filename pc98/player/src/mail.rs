// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! What the threads tell each other.
//!
//! | From | To | What |
//! |---|---|---|
//! | main | machine | [`Ask`] |
//! | machine, control, helpers | main | [`Message`], through an [`Outbox`] that also wakes the main thread |
//! | machine | main | pictures, through [`frame::Exchange`](crate::frame::Exchange) |
//! | all | control socket | events, through [`control::Teller`](crate::control::Teller) |
//!
//! With X11, SDL wakes the main thread through the X server. When that is gone, the call never comes back (see
//! [`goodbye`](crate::goodbye)). So a small thread of its own, the bell, does it for all others. The machine can then
//! still save.

use std::sync::{
    Arc,
    atomic::{AtomicBool, AtomicU64, Ordering},
    mpsc::{Receiver, Sender, channel},
};

use pc98_contract::{
    control::{Command, DriveState, Event, StopReason},
    engine::{Drive, PadState},
    text::TextLayer,
};
use pc98_present::sdl3::event::wake;

use crate::{
    control::Reply,
    hands::Who,
    panel::{DiskFact, Inside, Trouble},
};

/// The time inside the machine in seconds, for everyone.
#[derive(Debug, Default)]
pub struct Clock(AtomicU64);

impl Clock {
    /// Sets it. Only the machine does this.
    pub fn set(&self, seconds: f64) {
        self.0.store(seconds.to_bits(), Ordering::Relaxed);
    }

    /// Reads it.
    pub fn get(&self) -> f64 {
        f64::from_bits(self.0.load(Ordering::Relaxed))
    }
}

/// Who waits for an answer.
#[derive(Debug, Clone)]
pub enum Token {
    /// Nobody.
    None,
    /// The panel.
    Panel,
    /// The control socket.
    Order(Arc<Reply>),
    /// The program wants to end for this reason.
    End(StopReason),
}

/// Something that the machine shall do.
#[derive(Debug)]
pub enum Ask {
    /// A command, and who gave it.
    Do {
        /// The command.
        command: Command,
        /// Whose keys are pressed.
        who: Who,
        /// Who waits for the answer.
        token: Token,
    },
    /// A key goes down or up.
    Key(u8, bool),
    /// The mouse moves, and these buttons are down.
    Mouse(i16, i16, u8),
    /// The state of a joystick.
    Pad(u8, PadState),
    /// Bytes for the keyboard buffer.
    Type(Vec<u8>),
    /// One side lets go of everything except these keys.
    LetGo(Who, Vec<u8>),
    /// Stand still, or go on.
    Pause(bool),
    /// Save everything now. The window has lost the focus.
    SaveSoon,
    /// The window is gone. Save everything, say how that went, and end in any case.
    Leave(Sender<Result<(), Trouble>>),
    /// The title runs in step with a monitor that shows so many pictures in a second, or at its own speed.
    InStepWith(Option<f64>),
    /// Try the sound device again.
    SoundDevices,
    /// The program at the control socket is gone. Nobody waits for `run-until` any more.
    Forget,
}

/// How a command ended.
#[derive(Debug)]
pub enum Answer {
    /// Good.
    Done,
    /// The machine has saved everything and has ended.
    Ended,
    /// The machine stands still for the panel. Its text screen.
    Paused(Option<TextLayer>),
    /// The text screen.
    Text(Option<TextLayer>),
    /// A picture: points in a row, rows, points.
    Picture(u32, u32, Vec<u8>),
    /// Lines for the report.
    Report(Vec<String>),
    /// Nothing has changed.
    Refused(Trouble),
}

/// What the machine tells.
#[derive(Debug)]
pub enum News {
    /// The machine is built.
    Ready {
        /// Name and version of the engine.
        engine: String,
        /// Its real clock.
        mhz: f64,
        /// Pictures in a second.
        picture_hz: f64,
        /// Names of the earlier sessions.
        sessions: Vec<String>,
    },
    /// The machine could not be built. True: this title or this computer cannot do it.
    Failed(Trouble, bool),
    /// The answer to a command.
    Answered(Command, Token, Answer),
    /// A drive works or rests.
    Drive(Drive, DriveState),
    /// Other disks are in the drives, or there are new ones.
    Disks(Vec<DiskFact>, [Option<Inside>; 2], Option<Inside>),
    /// Names of the disks that are not saved.
    Unsaved(Vec<String>),
    /// A disk could not be saved, or it is saved again.
    SaveFailed(Option<Trouble>),
    /// Something about the saves that the user should know.
    Note(String),
    /// The start device has nothing to start.
    NotBootable(String),
    /// The processor stands still for good.
    Halted,
    /// The program that DOS started has ended.
    ProgramEnded,
    /// The program has switched the computer off.
    PowerOff,
    /// There is no sound device, or it is gone.
    NoSound(bool),
}

/// Something for the main thread.
#[derive(Debug)]
pub enum Message {
    /// From the machine.
    News(News),
    /// From the control socket.
    Order(Command, Arc<Reply>),
    /// The control connection is gone.
    ControlGone,
    /// A helper has finished the work for someone who waits.
    Finished(Command, Token, Result<Event, Trouble>),
    /// The user has chosen a file, or none, in the dialog.
    Chosen(Command, Token, Option<std::path::PathBuf>),
}

/// The way to the main thread.
#[derive(Debug, Clone)]
pub struct Outbox {
    to_main: Sender<Message>,
    is_awake: Arc<AtomicBool>,
    bell: Sender<()>,
}

/// The other end of an [`Outbox`].
#[derive(Debug)]
pub struct Inbox {
    messages: Receiver<Message>,
    is_awake: Arc<AtomicBool>,
}

/// Makes both ends.
pub fn mailbox() -> (Outbox, Inbox) {
    let (to_main, messages) = channel();
    let is_awake = Arc::new(AtomicBool::new(false));
    let (bell, rings) = channel();
    // Without this thread, `Outbox::wake` does its work.
    _ = std::thread::Builder::new().name("bell".into()).spawn(move || rings.into_iter().for_each(|()| wake()));
    (Outbox { to_main, is_awake: is_awake.clone(), bell }, Inbox { messages, is_awake })
}

impl Outbox {
    /// Sends a message.
    pub fn send(&self, message: Message) {
        _ = self.to_main.send(message);
        self.wake();
    }

    /// Wakes the main thread, once until it has looked.
    pub fn wake(&self) {
        if !self.is_awake.swap(true, Ordering::AcqRel) && self.bell.send(()).is_err() {
            wake();
        }
    }
}

impl Inbox {
    /// To be called before looking for messages and pictures.
    pub fn look(&self) {
        self.is_awake.store(false, Ordering::Release);
    }

    /// The next message.
    pub fn next(&self) -> Option<Message> {
        self.messages.try_recv().ok()
    }
}
