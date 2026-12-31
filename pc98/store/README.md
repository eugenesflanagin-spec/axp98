# pc98-store: saves that are not lost

When a PC-98 program writes to a disk, the machine changes an image in memory. This part of axp98 writes that image back
to the file of the title. It keeps earlier states, and it tells in plain words when something cannot be saved.

What it promises:

- **A disk image is whole at every moment.** It has the state from before a save or the state after it, never a part of
  one. This holds when the program is ended by force, when the computer loses its power, when the disk is full, and
  after an input/output error.
- **A save that was called good is on the disk itself**, not only in the memory of the computer.
- **A save that failed is still in memory.** It is tried again, and the window can offer to write it to another place.
- **The user can go back** to the start of each of the last five sessions, and back again from there.
- **Nothing is replaced unseen.** When another program has changed a disk, its version goes into the history first.

It is licensed under LGPL-2.1-or-later and uses no crate from outside this repository.

## How a disk is saved

1. The new image is written to `media/.axp98-<16 digits>.part` and reaches the disk (`fsync`).
2. At the first save of a disk in a session, the present file gets a second name in the history. That costs neither time
   nor room. Where a file cannot have two names, it is copied.
3. The new file takes the name of the disk. This is one step for the file system.
4. The new name reaches the disk. Only now is the save called good.
5. The history is brought back within its limits.

If the file has exactly this content already, nothing is written.

## The history

```
<folder of the title>/
    manifest.json        belongs to pc98run; never written here
    lock                 the lock of pc98run; taken over when pc98run is gone
    writer.lock          the lock of the store
    media/               the private copies
    history/
        0007 2026-12-30 21.05.12/
            session.json             when the session began, and why
            media/Disk 01 - A.hdm    its state before this session
            original/home/.../b.hdi  the same for a disk outside the folder (saves = original)
        going-back                   only there while a way back is under way
```

- A session is made when its first disk is saved, so starting a title without saving leaves nothing.
- **The number gives the order**, not the date: a PC with an empty battery can have any date.
- A file that is missing in a session was not changed in it. Its state is in the next session that has it, or it is the
  file of today.
- Five sessions and 500 MB are kept. The oldest go first. The newest session always stays, and so does the last copy of a
  disk that is gone from `media`.
- Files that a user puts into a session folder are never removed. The folder is then called `own files of ...`.
- If a way back is interrupted, each disk is whole, but some can have the earlier state and some the later one. The store
  reports it (`unfinished`) and does nothing without the user.

Without a window: `pc98-store list FOLDER`, `pc98-store go-back FOLDER SESSION`, `pc98-store save FOLDER FILE`. For a
title that saves into the user's own images, put `--originals` first.

## For the window (pc98play)

```rust
ending::watch();                                    // SIGTERM, SIGHUP, SIGINT: then ending::asked() is true
let mut store = Store::open(&folder, options)?;     // Kind::InUse: the title is running already
if let Some(session) = store.unfinished() { /* ask: go back again, or play on as it is? */ }
let bytes = store.load(&file)?;                     // for each disk
store.check(&file)?;                                // tells at the start that saving will not work
let writer = Writer::new(store, Timing::default())?;

// in every turn of the machine thread:
writer.wrote(&file, now);                           // for each disk with drive_activity
for file in writer.due(now, Moment::Running) { writer.give(&file, image_of(&file)); }
for news in writer.news() { /* Failed: show the message and keep it on the screen */ }
```

- **Before a disk is taken out**, before the window closes, and when the panel opens: `wrote` for the last activity, then
  `due(now, Moment::Pause)`, `give`, `wait`. Only after `Outcome::Done` may the disk go. After `Outcome::Failed` the user
  chooses: try again, save elsewhere (`save_elsewhere`), or give up (`give_up`).
- `Options::utc_offset` comes from the desktop. The standard library of Rust does not know the local time. Without it, the
  names of the sessions have UTC and say so.
- `Saved::not_kept` and `Saved::changed_outside` are worth a short notice.
- `SaveError::kind` has a fixed word for each reason (`disk-full`, `no-permission`, ...), for translated messages.
  `SaveError::reason` is one English sentence.
- Images above 64 MiB are only saved at a pause, because reading one out of the machine takes time. Writing 40 MiB took
  about 0.1 s on an NVMe drive, and 400 MiB 1.4 s.
- One second after the last write a save begins, and 30 seconds after the first one at the latest. A failed save is tried
  again after 10 seconds. These times were chosen, not measured with real titles.

## Limits

- **FAT and exFAT** (memory sticks) have no journal. The disk images themselves held in every test. But Linux can find the
  lists of a FAT stick damaged after a power failure, and then allows no writing until `fsck.vfat` has run. A save is
  refused until then, not lost. Keep the folder of the titles on a Linux file system: on FAT, a history folder that was
  being made at that moment can stay damaged. If there is a file `.axp98-twin-1.part` on such a stick, it may share its
  content with a disk image, so do not remove it. Copy the images to another place, format the stick, and copy them back.
- After an input/output error on FAT, the end of the program and then a power failure, a disk can be lost. The drive is
  failing in that case.
- Drives that say "written" before it is true cannot be helped by any program.
- Some network and FUSE file systems cannot make sure that a name is on the disk. There the promise about power failures
  does not hold.
- A program that knows no locks and writes to a disk in the very moment between the last look and the new name (one system
  call) is overlooked.
- A new file has the rights and, where allowed, the owner of the old one. Access control lists, extended attributes and
  other hard links of an original are not carried over.
- `drive_c` is only covered for files that are saved through the store, not for files that a program removes there.

## Tests

`tests/check.sh FOLDER` runs the quick ones, `tests/check.sh FOLDER --long` all.

| Test | What it does |
|---|---|
| `src/proof.rs` | Plays five starts of a title on a model of a file system. It stops before every step, fails at every step, and looks at every disk that a power failure can leave, once and a second time during the repair. The model can also be FAT. |
| `src/tests.rs` | Behaviour in single cases. |
| `tests/processes.rs` | Real processes: ended by force at random moments, asked to end just after a write, two at once, missing rights, originals. |
| `tests/launcher.py` | In turn with pc98run 0.1.1 on the same titles, with floppies, with hard disks of 4 heads and 17 sectors, and with every key of `manifest.json`. |
| `tests/full_disk.sh` | A disk with less and less room. |
| `tests/every_call.py` | Ends the program before every single system call, and lets each of them fail. Needs strace. |
| `tests/power_cut.py` | Real power failures in a virtual machine on ext4, btrfs, XFS, FAT and exFAT. Needs QEMU. |

`pc98-practice` belongs to the tests and is not for users. Its random numbers come from an xorshift generator with the
shifts 13, 7 and 17, which George Marsaglia published in "Xorshift RNGs", Journal of Statistical Software 8 (2003).
The log that `power_cut.py` reads has the format of the `dm-log-writes` target of the Linux kernel, as QEMU writes it.
