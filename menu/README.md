# Programs in your menu

This part puts the programs that `axp98` and `pc98run` start into the menu of your desktop, like any other program, with name and icon. The entries follow the rules of freedesktop.org, which KDE Plasma, GNOME, Xfce, LXQt and other desktops use. What was tried so far is under "State".

You do not have to do anything. Install an Alpha program with `axp98`, or open a PC-98 disk image once with `pc98run`, and its entry is there.

> **State: a trial.** It is tested, but only with private test folders and in closed test boxes, not on a real desktop. In such boxes the application launcher of KDE Plasma, the application finder of Xfce and rofi showed the entries. A complete desktop was not tried, and GNOME, LXQt, Cinnamon and MATE were not run at all.
>
> `pc98run` makes entries since version 0.2.0. They were tried with free test disks in three emulators, not with titles that you can buy. Nothing installs `pc98run` yet, so its entries name the place of the source folder. Leave the folder where it is, or open any title once after you have moved it. The signs that the name of this folder must not hold are under "If something is wrong".

## What gets an entry

| You do this | The entry comes |
|---|---|
| install a Windows program with its setup program | while the setup is still running, or at its end. Each program that the setup puts into the Start Menu or on the Desktop of Windows gets one |
| install a program whose setup makes no shortcut to it | when the setup has ended. If it is not clear which program is the right one, the first click asks once |
| open a PC-98 disk image, a set of disks or a DOS folder | when it has run for 10 seconds, or has ended earlier without an error |
| start a single Alpha program that needs no setup, or one on drive C: that has no shortcut | when it has ended without an error, or after it has run for 10 seconds |

Help files, manuals, web links and uninstallers get no entry, whatever program shows them. Neither do installation disks, text programs, and programs without a setup in a temporary folder, in the Trash or on a CD. A PC-98 disk image or a DOS folder gets one wherever it lies, because its entry starts the private copy.

"Remove Quest" can be an uninstaller or a game. It counts as an uninstaller when something else agrees: there is also a program, a group or a folder with the name "Quest", its file is called so, or Windows has it in its list of installed programs.

When a program is uninstalled, its entry goes away. When you delete the file of a single program, its entry goes away at the next start of axp98. If the file lies on a drive that is not connected, the entry stays.

A single program keeps its entry when you put a new version in its place. It also keeps it when you move or rename the file and start it once at its new place.

## Changing entries

Right-click an entry in the menu for **Remove from Menu** and **Uninstall**. When a PC-98 title is uninstalled, its saves are kept in another folder, and a message names it first. In a terminal there is one command. If it is not found, type `menu/bin/axp98-menu` in the source folder:

| Command | What it does |
|---|---|
| `axp98-menu` | lists all entries, also hidden ones and those whose file is missing |
| `axp98-menu add FILE` | puts a program into the menu without starting it. FILE can also be a disk image or a folder for PC-98 |
| `axp98-menu hide NAME` | takes an entry out of the menu. The program stays |
| `axp98-menu show NAME` | puts it back. `axp98-menu show all` puts all of them back |
| `axp98-menu rename NAME NEW` | gives it another name. This name stays, also when you install the program again |
| `axp98-menu remove NAME` | uninstalls the program. If axp98 is not sure which uninstaller belongs to it, the list of installed programs opens instead |
| `axp98-menu off` | no entries any more. Those that are there are taken out |
| `axp98-menu on` | entries again. This is the default |
| `axp98-menu ask` | asks before a title or program **without** a setup gets an entry |

`NAME` is the name in the menu or the ID in the list. Icon and category can be changed in the menu editor of your desktop. Such changes are kept.

The setting is stored in `~/.config/axp98/menu.ini`. For a single start there is the variable `AXP98_MENU`, with the value `on`, `off` or `ask`.

## Where the files are

| File | What it is |
|---|---|
| `~/.local/share/applications/axp98-….desktop` | the entries |
| `~/.local/share/icons/hicolor/*/apps/axp98-….png` | their icons |
| `~/.local/share/axp98/menu/` | what axp98 remembers about them, one small file for each entry |

If you set `XDG_DATA_HOME` or `XDG_CONFIG_HOME`, those folders are used.

## If something is wrong

| What you see | What it means |
|---|---|
| a program has no entry | Start it once more with `axp98`. Entries that are missing are made at each start. If it is a document or a tool of Windows itself, it gets none on purpose |
| a single program has no entry although it works | Some programs report an error at their end although nothing is wrong. If such a program ran for less than 10 seconds, it gets no entry by itself. Use `axp98-menu add FILE` |
| a program that its setup put on another drive than C: has no entry | axp98 has to watch the setup, because only then is it sure what the drive letter means. Use `axp98-menu add FILE`, or install the program again |
| an entry is gone after you deleted or hid it | That is meant to be so. `axp98-menu show NAME` brings it back. It also comes back when you install the program again |
| "This version of pc98run does not make entries in the menu yet" | You used `axp98-menu add` with something for PC-98, and the `pc98run` that was found is older than 0.2.0. Nothing was changed |
| "needs its original files" | The entry of a PC-98 title has no complete private copy. Connect the drive with the files, or open the title once at its new place |
| "saves into its own disks" | The PC-98 title was opened with `--saves original`, and one of these disks is not at its place. Connect the drive, or do what the message says |
| "cannot put programs into the menu from the folder in which it lies" | An entry holds the path of axp98, and the rules for entries do not allow every sign there. Move axp98 to a folder without the signs `=`, `%`, `"`, `$`, `` ` `` and `\`, and without a line break, a tab or a letter that is not in UTF-8 in its name. Names of programs and titles may hold any sign |
| "could not ask you" | You chose `axp98-menu ask`, but there was no terminal, and neither `kdialog` nor `zenity` is installed. The message names the command that makes the entry |
| "has no entry in your menu yet. Another program ran at the same time" | While two programs ran, something was installed, and axp98 cannot know by which of them. Start the program once more, or use the command in the message |
| "programs have a shortcut but no entry in your menu" | axp98 reads the newest 1,000 shortcuts of a Windows folder. The message says how many programs are left over. `axp98-menu add FILE` makes an entry for one of them; FILE is its program file |
| a PC-98 title has the short name of its disks | The name of the folder is used only when the folder seems to belong to this title alone, and never when it is a name such as "Downloads" or "Games". `axp98-menu rename NAME NEW` gives it a better name |
| a PC-98 title is called "Star Saga (Patched)" | The folder "Patched" lies in the folder "Star Saga". So two versions of a title have two names |
| a program has a drawing instead of its own icon | It has no icon, or axp98 was ended twice while it read the icon. In the second case axp98 tries again once a day, in a way that cannot end it |
| "This program is no longer installed" | The program is gone but the entry was not. Choose **Remove from Menu** |
| `(Alpha)` or `(PC-98)` behind a name | Another program in your menu has the same name |
| "is there already and is not ours" | Another program made a file with the name that axp98 needs. axp98 never changes such a file |

---

# For programmers

Python 3, standard library only. The folder is installed beside the launchers. If it is missing, they work without entries.

`axp98` uses it in `alpha/launcher/src/axp98/menu.py`, and `pc98run` in `pc98run/src/pc98run/menu.py`.

## Rules that the code keeps

1. Text from a program or a disk never becomes part of a command. `Exec` holds the path of our launcher and an ID, nothing else.
2. A file is changed or removed only when a record names it, it is an ordinary file and no link, and it carries our ID. Entries have the key `X-axp98-Id`, icons a `tEXt` chunk `axp98-entry`.
3. "Cannot look" is not "gone". An entry is removed only when the last process has ended, the Windows folder can be read and two looks agree. The entry of a single program goes only while its own drive is there.
4. A fault in this part never stops a program and never changes its exit code. A launcher uses only `safe.py`, which lets no error out.
5. No icon file is copied out of a program. Only pixels are read, and a new PNG file is written.
6. A program file can be damaged or made to do harm. It is not mapped into memory, only the parts that are needed are read, and each part has a limit. A record counts the starts that end while the icon is being read, and only those. After two of them the icon is read by a process of its own with limits for time and memory. If that fails, the entry gets a drawing of ours, and the next try is a day later, again in a process of its own.
7. A drive letter other than C: means another folder at each start. It is trusted only while a setup writes the shortcut. Later the entry keeps its file.
8. Nothing is guessed about uninstallers. The one that is used lies in the folder of the program, names that folder or names the program, or is the only one in a group with one product.
9. The small files of this part can be replaced by a link, a pipe or a folder. A lock is never opened through a link, and no pipe makes a program wait. A folder in the place of a record is put aside, and the record is made again.
10. Something that was installed while two programs ran says nothing about the other one of them. Runs at the same time know of each other through small locked files. When one of them is a setup by its name or its description, the other one gets its entry. When nobody knows, the user is told.

## Parts

| File | Task |
|---|---|
| `axp98menu/safe.py` | what a launcher calls |
| `axp98menu/menu.py` | the rules: what gets an entry, when it changes, when it goes |
| `axp98menu/watch.py` | looks into a Windows folder while a program runs in it |
| `axp98menu/runs.py` | which programs run at the same time |
| `axp98menu/winfolder.py` | reads the shortcuts of a Windows folder, and finds new programs without a shortcut |
| `axp98menu/lnk.py` | reads shortcut files and finds their targets, also through Wine's short names |
| `axp98menu/programs.py` | what kind of program a file is, and its description |
| `axp98menu/icons.py` | icons from programs and `.ico` files, enlarged without smoothing |
| `axp98menu/names.py` | names for people, and IDs |
| `axp98menu/entry.py` | the text of an entry |
| `axp98menu/records.py` | records, lock, writing in an order that survives a crash |
| `axp98menu/dialog.py` | questions and messages |
| `axp98menu/command.py`, `bin/axp98-menu` | the command |
| `icons/` | four drawings for programs without an icon |

## How a launcher uses it

```python
from axp98menu.safe import Entries

entries = Entries("alpha", "/path/to/axp98", test=False)
entries.begin("alpha", drive_c, {"d": "/folder/of/drive/D"}, program,
              is_good=lambda: True)
while something_runs:
    entries.tick()                      # cheap; looks every 3 seconds
entries.finish(single=entries.single(program, sha256))
for line in entries.news():             # at most one line about new entries
    show(line)
```

- `Entries` catches every error. The last one is written to `~/.local/share/axp98/menu/last-error.txt`.
- `Entries(half, launcher, test, look_only)`: `half` is `alpha` or `pc98`. `test` means that a test build is in use. It makes no entries unless `AXP98_MENU=on`. An earlier start that was cut off is made good here. With `look_only` nothing at all is written, for options such as `--dry-run`.
- `begin(...)`: `is_good()` tells whether the Windows folder is there and is ours. Nothing is removed when it is not.
- `finish(single)`: `None` when the program must not get an entry itself, for example after an error.
- `add(facts, force)`: one title of pc98run or one program. `force` is for `axp98-menu add`.
- `find(ID)`: the record that belongs to `--entry ID`. When its program lies on another drive than C:, `base` is the folder that the drive letter meant during the setup. Give the program the same drive again, with the letter that `program` begins with, because it may need files beside its own folder. A link can lie at the place of `base` now. `app_id(path, sha256)`: the class for the window of a program. `shown_name(facts)`: the name that the entry has in the menu, or will have.
- `set_aside("alpha")`: the Windows folder was replaced by a new one.
- A launcher must know `--entry ID`, `--entry ID --uninstall` and `--add FILE`.
- **The window must carry the ID of the entry** as its class (X11) or `app_id` (Wayland). Otherwise the task bar shows it apart from the entry.

## Tests

```
python3 -B -m unittest discover menu/tests
```

Each test has its own home folder. The menu of the user is not read and not changed. Wine is not needed. If `desktop-file-validate` is installed, it checks the entries. The tests use made-up programs, icons and shortcuts from `tests/builders.py`.
