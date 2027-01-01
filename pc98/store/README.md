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
    lock                 the lock of pc98run; every program but the player needs it, see below
    writer.lock          the lock of the store
    media/               the private copies
    history/
        0007 2026-12-30 21.05.12/
            session.json             when the session began, and why
            media/Disk 01 - A.hdm    its state before this session
            original/home/.../b.hdi  the same for a disk outside the folder (saves = original)
            media/.axp98-<16 digits>.part   an empty mark: the copy beside it is not complete yet
        0002 2026-12-24 18.30.00 last copies/
            media/User disk.hdm      the last state of a disk that is gone from media
        going-back                   only there while a way back is under way
```

- A session is made when its first disk is saved, so starting a title without saving leaves nothing.
- **The number gives the order**, not the date: a PC with an empty battery can have any date.
- A file that is missing in a session was not changed in it. Its state is in the next session that has it, or it is the
  file of today.
- Five sessions and 500 MB are kept. The oldest go first. The newest session always stays.
- **The last copy of a disk that is gone stays too**, for example when a user has removed a disk from `media`. When its
  session goes, only this copy is left of it, and the name of the session gets ` last copies` at the end. Going back to
  it brings back this disk and changes no other. Such a rest does not count for the five sessions and the 500 MB; there
  is at most one copy for each disk that is gone. When the disk is there again, the rest goes.
- Whatever a user puts into a session folder beside `media`, `drive_c` and `original` is never removed. The folder is
  then called `own files of ...`. Links are not removed either, wherever they are.
- **No link inside `history` is followed**, and `history` itself has to be a real folder. A link there can lead to the
  disks themselves, and tidying up would then remove them. For the same reason a file in the history that is the disk
  itself, for example through a mounted folder, is never taken for a copy.
- If a way back is interrupted, each disk is whole, but some can have the earlier state and some the later one. The
  store reports it (`unfinished`) and does nothing without the user.

Without a window: `pc98-store list FOLDER`, `pc98-store go-back FOLDER SESSION`, `pc98-store save FOLDER FILE`. For a
title that saves into the user's own images, put `--originals` first. It ends with 4 and changes nothing while the title
runs, also when it runs in an emulator that pc98run has started. In a folder that is no title it writes nothing.

## Where saves may go

Only into `media` and `drive_c`, and with `saves = original` also into the user's own images. What counts is the place
to which the links in a path lead:

- A folder below `media` or `drive_c`, or one of these two, can be a link that leads out of the title. With private
  copies nothing is loaded or saved there, because the files could be originals. With `saves = original` they are
  treated as such.
- A link that is a file in `media` or `drive_c` is replaced by a real file. What it leads to is only read.
- To have titles on another disk, move the whole folder of the title, or the folder of all titles, and put a link in its
  place. That works.
- Names such as `.axp98-....part` are refused, because files with these names are removed at the next start.

## For the window (pc98play)

```rust
ending::watch();                                    // SIGTERM, SIGHUP, SIGINT: then ending::asked() is true
let options = Options { is_player: true, saves, utc_offset, ..Options::default() };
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

- **Before a disk is taken out**, before the window closes, and when the panel opens: `wrote` for the last activity,
  then `due(now, Moment::Pause)`, `give`, `wait`. Only after `Outcome::Done` may the disk go. After `Outcome::Failed`
  the user chooses: try again, save elsewhere (`save_elsewhere`), or give up (`give_up`).
- **`Options::is_player`** is for `pc98play` alone. `pc98run` holds its lock while it waits for `pc98play`, and only the
  player may work all the same. Any other program leaves it out and is refused while that lock is held: an engine of
  pc98run 0.1.1 may be writing into the disks themselves then.
- `Options::utc_offset` comes from the desktop. The standard library of Rust does not know the local time. Without it,
  the names of the sessions have UTC and say so.
- `Saved::not_kept` and `Saved::changed_outside` are worth a short notice.
- `SaveError::kind` has a fixed word for each reason (`disk-full`, `no-permission`, ...), for translated messages.
  `SaveError::reason` is one English sentence.
- Images above 64 MiB are only saved at a pause, because reading one out of the machine takes time. The writer knows the
  size of every disk that was loaded or added, through the store or through the writer. Writing 40 MiB took about 0.1 s
  on an NVMe drive, and 400 MiB 1.4 s.
- One second after the last write a save begins, and 30 seconds after the first one at the latest. A failed save is
  tried again after 10 seconds. These times were chosen, not measured with real titles.

## Limits

- **FAT and exFAT** (memory sticks) have no journal. The disk images themselves held in every test. But Linux can find
  the lists of a FAT stick damaged after a power failure, and then allows no writing until `fsck.vfat` has run. A save
  is refused until then, not lost. Keep the folder of the titles on a Linux file system: on FAT, a history folder that
  was being made at that moment can stay damaged. If there is a file `.axp98-twin-1.part` on such a stick, it may share
  its content with a disk image, so do not remove it. Copy the images to another place, format the stick, and copy them
  back.
- After an input/output error on FAT, the end of the program and then a power failure, a disk can be lost. The drive is
  failing in that case.
- Drives that say "written" before it is true cannot be helped by any program.
- Some network and FUSE file systems cannot make sure that a name is on the disk. There the promise about power failures
  does not hold.
- A program that knows no locks and writes to a disk in the very moment between the last look and the new name (one
  system call) is overlooked.
- If pc98run itself was ended by force while one of its emulators goes on, nobody holds the lock any more, and nothing
  here can know that the emulator still writes into the disks.
- A new file has the rights and, where allowed, the owner of the old one. Access control lists, extended attributes and
  other hard links of an original are not carried over.
- `drive_c` is only covered for files that are saved through the store, not for files that a program removes there.

## Tests

`tests/check.sh FOLDER` runs the quick ones, `tests/check.sh FOLDER --long` all.

| Test | What it does |
|---|---|
| `src/proof.rs` | Plays five starts of a title on a model of a file system. It stops before every step, fails at every step, and looks at every disk that a power failure can leave, once and a second time during the repair. The model can also be FAT. |
| `src/tests.rs` | Behaviour in single cases. |
| `tests/processes.rs` | Real processes: ended by force at random moments, asked to end just after a write, two at once, a title that pc98run is running, missing rights, originals, links and mounted folders in every place. |
| `tests/launcher.py` | In turn with the pc98run of this folder on the same titles, with floppies, with hard disks of 4 heads and 17 sectors, and with every key of `manifest.json`. |
| `tests/full_disk.sh` | A disk with less and less room. |
| `tests/every_call.py` | Ends the program before every single system call, and lets each of them fail. Needs strace. |
| `tests/power_cut.py` | Real power failures in a virtual machine on ext4, btrfs, XFS, FAT and exFAT. Needs QEMU. |
| `tests/test_power_cut.py` | The part of it that judges: whether it finds what is wrong, and only that. |

`pc98-practice` belongs to the tests and is not for users.

## Credits

No code and no data of another project is in here. Two published descriptions were used, both for the tests only:

- **Xorshift random numbers** with the shifts 13, 7 and 17, for the contents of the test disks: George Marsaglia,
  "Xorshift RNGs", Journal of Statistical Software 8 (2003), number 14,
  <https://www.jstatsoft.org/article/view/v008i14>. The method is from the paper, the code is our own.
- **The log format of `dm-log-writes`**, which `power_cut.py` reads: a target of the Linux kernel (GPL-2.0), described
  at <https://docs.kernel.org/admin-guide/device-mapper/log-writes.html> and written here by the driver `blklogwrites`
  of QEMU (GPL-2.0-or-later), <https://www.qemu.org/>. Only the format was used, no code.

The tests call QEMU, BusyBox, strace, cpio, zstd, e2fsprogs, btrfs-progs, xfsprogs, dosfstools and exfatprogs when they
are installed. None of them is part of axp98.
