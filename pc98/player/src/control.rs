// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The control socket (I3 of the contract): a test or another program gives the commands that a person can give, and
//! hears what happens.

use std::{
    fs,
    io::{self, BufRead, BufReader, Read, Write},
    os::unix::{
        fs::MetadataExt,
        net::{UnixListener, UnixStream},
    },
    path::{Path, PathBuf},
    sync::{
        Arc, Condvar, Mutex, MutexGuard, PoisonError,
        mpsc::{Receiver, RecvTimeoutError, SyncSender, TrySendError, channel, sync_channel},
    },
    thread::JoinHandle,
    time::Duration,
};

use pc98_contract::control::{Command, Event, LONGEST_LINE, Notice, Order, reason};

use crate::{
    mail::{Clock, Message, Outbox},
    system,
};

/// So many events can wait for a program that does not read. Then the connection ends, so that the title goes on.
const WAITING: usize = 4096;
/// The socket takes nothing for so long: nobody reads.
const PATIENCE: Duration = Duration::from_secs(5);

/// The connection of the moment.
struct Connection {
    stream: UnixStream,
    lines: SyncSender<Vec<u8>>,
}

#[derive(Default)]
struct Shared {
    connection: Mutex<Option<Connection>>,
    /// The first line, and the event `window`. They are told to every connection.
    first: Mutex<(Option<Event>, Option<Event>)>,
    ready: Condvar,
}

fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

/// Tells events to the connection, if there is one. Every thread can have its own.
#[derive(Clone)]
pub struct Teller {
    shared: Arc<Shared>,
    clock: Arc<Clock>,
    /// Wait for a slow reader. Only for `"pace": "steps"`, where nobody sits in front of the window.
    patient: bool,
}

impl Teller {
    /// Without a socket, it tells nobody.
    pub fn new(clock: Arc<Clock>, patient: bool) -> Self {
        Self { shared: Arc::default(), clock, patient }
    }

    /// Tells an event, or answers the order with this number.
    pub fn tell(&self, id: Option<u32>, event: Event) {
        let mut connection = lock(&self.shared.connection);
        if matches!(event, Event::Window { .. }) {
            lock(&self.shared.first).1 = Some(event.clone());
        }
        let Some(Connection { stream, lines }) = &*connection else { return };
        let notice = Notice { time: self.clock.get(), id, event };
        let mut line = match notice.to_line() {
            Ok(line) => line.into_bytes(),
            // An answer must come in any case.
            Err(error) => {
                let event = Event::Refused { reason: reason(format!("The answer cannot be sent: {error}")) };
                match (id, (Notice { time: 0.0, id, event }).to_line()) {
                    (Some(_), Ok(line)) => line.into_bytes(),
                    _ => return,
                }
            }
        };
        line.push(b'\n');
        let sent = if self.patient {
            lines.send(line).is_ok()
        } else {
            !matches!(lines.try_send(line), Err(TrySendError::Full(_) | TrySendError::Disconnected(_)))
        };
        if !sent {
            _ = stream.shutdown(std::net::Shutdown::Both);
            *connection = None;
        }
    }

    /// The engine is there and has this name. From now on connections get their first line.
    pub fn ready(&self, engine: &str) {
        let mut first = lock(&self.shared.first);
        first.0.get_or_insert_with(|| Event::Hello { engine: engine.to_owned() });
        self.shared.ready.notify_all();
    }

    fn connect(&self, stream: &UnixStream) -> io::Result<Option<JoinHandle<()>>> {
        let first = lock(&self.shared.first);
        let first = self
            .shared
            .ready
            .wait_while(first, |first| first.0.is_none())
            .unwrap_or_else(PoisonError::into_inner)
            .clone();
        let mut connection = lock(&self.shared.connection);
        let (lines, waiting) = sync_channel(WAITING);
        *connection = Some(Connection { stream: stream.try_clone()?, lines });
        drop(connection);
        let mut writing = stream.try_clone()?;
        writing.set_write_timeout(Some(PATIENCE))?;
        let writer = std::thread::Builder::new().name("control-out".into()).spawn(move || {
            for line in waiting {
                if writing.write_all(&line).is_err() {
                    _ = writing.shutdown(std::net::Shutdown::Both);
                    break;
                }
            }
        })?;
        for event in [first.0, first.1].into_iter().flatten() {
            self.tell(None, event);
        }
        Ok(Some(writer))
    }

    fn disconnect(&self) {
        *lock(&self.shared.connection) = None;
    }
}

/// The socket. It is removed when the program ends.
pub struct Control {
    path: PathBuf,
    /// Device and number of the file, so that nothing is removed that somebody else has put there.
    file: (u64, u64),
    teller: Teller,
    is_over: Arc<Mutex<Option<JoinHandle<()>>>>,
}

impl Control {
    /// Makes the socket and waits there for connections in a thread of its own.
    pub fn open(path: &Path, teller: &Teller, outbox: &Outbox) -> io::Result<Self> {
        let listener = system::for_this_user_only(|| UnixListener::bind(path))?;
        let meta = fs::symlink_metadata(path)?;
        let is_over = Arc::new(Mutex::new(None));
        let (teller, outbox) = (teller.clone(), outbox.clone());
        let control = Self {
            path: path.to_owned(),
            file: (meta.dev(), meta.ino()),
            teller: teller.clone(),
            is_over: is_over.clone(),
        };
        let (busy, current) = (Arc::new(Mutex::new(())), Arc::new(Mutex::new(None)));
        let mut count = 0_u64;
        std::thread::Builder::new().name("control".into()).spawn(move || {
            for stream in listener.incoming() {
                let Ok(stream) = stream else {
                    // For example too many open files. Nothing gets better by trying at once.
                    std::thread::sleep(Duration::from_millis(100));
                    continue;
                };
                // One connection at a time: a second one is closed at once, because its stream is dropped here.
                let Ok(mine) = stream.try_clone() else { continue };
                if lock(&current).as_ref().is_some_and(|(_, stream)| !system::is_closed(stream)) {
                    continue;
                }
                count += 1;
                *lock(&current) = Some((count, mine));
                let (busy, current) = (busy.clone(), current.clone());
                let (teller, outbox, is_over) = (teller.clone(), outbox.clone(), is_over.clone());
                let work = move || {
                    // The one before has gone, but its last orders may still be under way.
                    let _turn = lock(&busy);
                    if let Ok(writer) = teller.connect(&stream) {
                        *lock(&is_over) = writer;
                        serve(&stream, &teller, &outbox);
                        teller.disconnect();
                        outbox.send(Message::ControlGone);
                        if let Some(writer) = lock(&is_over).take() {
                            _ = writer.join();
                        }
                    }
                    _ = stream.shutdown(std::net::Shutdown::Both);
                    lock(&current).take_if(|(number, _)| *number == count);
                };
                _ = std::thread::Builder::new().name("control-in".into()).spawn(work);
            }
        })?;
        Ok(control)
    }

    /// Sends what is still waiting, ends the connection and removes the socket.
    pub fn close(self) {
        self.teller.disconnect();
        if let Some(writer) = lock(&self.is_over).take() {
            _ = writer.join();
        }
        let ours = fs::symlink_metadata(&self.path).is_ok_and(|meta| (meta.dev(), meta.ino()) == self.file);
        if ours {
            _ = fs::remove_file(&self.path);
        }
    }
}

/// Reads one line without its end. `None` at the end of the connection, or when the line is too long.
fn read_line(input: &mut impl BufRead) -> Option<Vec<u8>> {
    let mut line = Vec::new();
    input.take(LONGEST_LINE as u64).read_until(b'\n', &mut line).ok()?;
    match line.pop()? {
        b'\n' => Some(line),
        _ => None,
    }
}

/// Takes the orders of one connection, one after the other.
fn serve(stream: &UnixStream, teller: &Teller, outbox: &Outbox) {
    let mut input = BufReader::new(stream);
    while let Some(line) = read_line(&mut input) {
        if line.iter().all(u8::is_ascii_whitespace) {
            continue;
        }
        match Order::from_json(&line) {
            Ok(Order { id, command }) => {
                let waits = matches!(command, Command::RunUntil { .. });
                let (answer, answers) = channel();
                outbox.send(Message::Order(command, answer));
                match wait(&answers, stream, waits, outbox) {
                    Some(event @ Event::Refused { .. }) => teller.tell(id, event),
                    Some(event) if id.is_some() => teller.tell(id, event),
                    Some(_) => {}
                    None => return,
                }
            }
            Err(error) => teller.tell(number_of(&line), Event::Refused { reason: reason(error) }),
        }
    }
}

/// The number of an order that is wrong in another place, so that its sender hears about it.
fn number_of(line: &[u8]) -> Option<u32> {
    use pc98_contract::json::{Value, parse};
    let Ok(Value::Object(fields)) = parse(line) else { return None };
    let (_, id) = fields.iter().find(|(name, _)| name == "id")?;
    // The contract crate reads the number: an order that is right except for the id has only this one mistake.
    let probe = Value::Object(vec![("id".into(), id.clone()), ("command".into(), "save".into())]);
    Order::from_json(probe.line().as_bytes()).ok()?.id
}

/// Waits for the answer. `run-until` is given up when nobody can read the answer any more.
fn wait(answers: &Receiver<Event>, stream: &UnixStream, can_be_given_up: bool, outbox: &Outbox) -> Option<Event> {
    loop {
        match answers.recv_timeout(Duration::from_millis(200)) {
            Ok(event) => return Some(event),
            Err(RecvTimeoutError::Disconnected) => return None,
            Err(RecvTimeoutError::Timeout) if can_be_given_up && system::is_closed(stream) => {
                outbox.send(Message::ControlGone);
                return Some(Event::Done);
            }
            Err(RecvTimeoutError::Timeout) => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lines_have_an_end_and_a_limit() {
        let mut input = &b"one\n\ntwo"[..];
        assert_eq!(read_line(&mut input), Some(b"one".to_vec()));
        assert_eq!(read_line(&mut input), Some(Vec::new()));
        assert_eq!(read_line(&mut input), None);
        let line = |length| {
            let mut line = vec![b' '; length];
            line.push(b'\n');
            read_line(&mut &line[..]).map(|line| line.len())
        };
        assert_eq!(line(LONGEST_LINE - 1), Some(LONGEST_LINE - 1));
        assert_eq!(line(LONGEST_LINE), None);
    }

    #[test]
    fn a_wrong_order_keeps_its_number() {
        assert_eq!(number_of(br#"{"id": 7, "command": "dance"}"#), Some(7));
        assert_eq!(number_of(br#"{"id": -7, "command": "dance"}"#), None);
        assert_eq!(number_of(br#"{"command": "dance"}"#), None);
        assert_eq!(number_of(br#"[7]"#), None);
        assert_eq!(number_of(b"nonsense"), None);
    }
}
