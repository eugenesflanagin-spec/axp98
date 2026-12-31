# pc98/panel

The panel of the PC-98 window: change disks, change settings, answer questions, read messages. Every text is there in
English and in Japanese. It is a library without a window: it takes keys, mouse and controller, gives back the
commands of the contract (I3), and draws into memory with the font of the machine. It uses no other crate than
`pc98-contract`.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

## Using it in a window program

```rust
use pc98_contract::{
    control::Command,
    engine::EngineError,
    job::{BootDevice, Job, Model, Title},
};
use pc98_panel::{Facts, Fit, Image, Input, Key, Outcome, Panel};

# fn carry_out(command: &Command) -> Result<(), EngineError> { let _ = command; Ok(()) }
# let title = Title { id: "example-0123456789ab".into(), name: "Example".into(), app_id: "pc98run".into() };
# let job = Job::new(title, "/path/of/title".into(), Model::Pc9801Ra, BootDevice::Fdd1);
# let font = [0; 288_768];
# let (window_width, window_height) = (1280, 800);
# let mut window = Image::clear(1280, 800);
let mut panel = Panel::new(Facts::from_job(&job));
let fit = Fit::new(window_width, window_height, 400);
panel.resize(fit.width, fit.height);

// An input can bring a command. Its answer can bring the next one.
let mut command = panel.input(Input::Toggle);
while let Some(now) = command {
    let outcome = match carry_out(&now) {
        Ok(()) => Outcome::Done,
        Err(error) => Outcome::Refused(error.into()),
    };
    command = panel.answer(outcome);
}
assert!(panel.is_open());

// The panel is a picture with transparent places. It lies over the picture of the program.
if let Some(picture) = panel.draw(&font) {
    picture.lay_over(&mut window, 0, 0, (window_width / fit.width) as usize);
}
```

`tests/window.rs` is a small window program without a window. It shows the rest.

**What the window program has to do**

| When | What |
|---|---|
| always | **Run the machine only while `is_open()` is false.** |
| a key arrives | Give it to the panel while `takes_keys()` is true, otherwise to the program. The key for the panel (`facts.settings.panel_key`, a name of SDL) always goes to the panel, as `Input::PanelKey`, down and up. When the panel closes, let all keys of the program go up |
| Ctrl+Alt+Enter, the pointer at the upper edge, the Guide button | `Input::Toggle` |
| the window loses the keyboard | `let_go()` |
| the pointer moves or a button is pressed | Turn its place into a point of the panel with `Fit::point` |
| before the panel opens | Fill in `facts.screen` (the text screen), `facts.clipboard`, `facts.sessions` and `facts.report_file` |
| a command comes out | Carry it out as one that came through the socket, then call `answer`. A file dialog can take its time: until the answer the panel says "One moment" and takes no input. When the user closes the dialog, the answer is `Outcome::Cancelled` |
| a command was refused | Answer with the reason; nothing may have changed. The panel shows it. When a disk was on its way from one drive to the other, the panel then gives one more `insert`, which puts it back |
| the command was `insert`, `eject`, `set`, `key`, `quick-save` or `panel` | Nothing more: the panel changes its facts itself |
| it was `new-disk`, `add-disk`, `save`, `go-back` or `quick-load` | Change `facts` **before** the answer: disks, drives, `unsaved`, `failed`, `sessions` |
| a disk could not be saved | Set `facts.failed`. If a command failed through it, answer with `Trouble::new("save-failed").with("disk", name).because(words of the system)` |
| the user closes the window and a disk could not be saved | `cannot_close(trouble)`. The answer comes as the command `quit` |
| a drive works | `drive(drive, state)`. It makes the lights in the corner, and the panel knows which drive was read last |
| ten times in a second | `tick(seconds)`. Draw again when it says so, and after every input |
| something has to be said | `note_code("start-hint", ...)` for a note that goes away by itself, `tell(trouble)` for a stop |

`Dialog` is the window for `pc98play --ask` and `--message`. It takes the same inputs and ends with the number of the
answer. The window opens 640 points wide and `wanted_height()` points high, times a whole number.

`screen::lines` turns the text screen into Unicode text, for `copy` and for the event `text`.

**Scaling.** Draw the panel with the nearest point at the size that `Fit::drawn` tells. Its picture has straight, not
premultiplied, alpha.

**The font** is any file in V98 order (`contract/assets.md`), so another one can be used at any time. A letter that
the font does not have is a box. With a file of another size, every letter is one.

## Inputs

| | Keyboard | Mouse | Controller |
|---|---|---|---|
| open and close | tap the panel key, or Ctrl+Alt+Enter | upper edge | Guide |
| move | arrows, Tab, Home, End, Page Up, Page Down | point at it, wheel | directions |
| choose | Enter, or the yellow letter | left button | A |
| the same for the other drive | Shift+Enter | right button | X |
| put in disk 3 | `3`; with Shift into the other drive | click on it | |
| the same without the panel | panel key + `3` | | |
| the other drive from now on | choose it | click on it | shoulder buttons |
| back | Esc | Back | B |
| answer a question | its digit, or arrows and Enter | click on it | directions and A |

With more than nine disks, a digit can be the beginning of a longer number. Then Enter ends the number, or letting go
of the panel key, whether the panel is open or not.

**One digit never loses anything.** When an answer throws changes away ("Close and lose the changes"), a digit only
goes to its answer, and Enter chooses it. While the panel key is held, a digit always means a disk and never an answer.

## messages.json

The one table of everything that the window says. `pc98run` uses its messages too. Form 1:

```text
{
  "format": 1,
  "about": "...",
  "texts": {"NAME": {"en": "...", "ja": "..."}},
  "messages": [
    {
      "code": "NAME",                          never changes; programs and tests know the message by it
      "kind": "stop" | "question" | "note",
      "by": ["pc98play", "pc98run"],           who says it
      "en": "...", "ja": "...",                one sentence: what is the matter
      "do": {"en": "...", "ja": "..."},        one thing to do; a note has none
      "choices": [{"en": "...", "ja": "..."}]  for a question with fixed answers
    }
  ]
}
```

- A name in braces is filled in: `{disk}`. Both languages must have the same names. A value is never filled in twice,
  so a brace in a file name does no harm.
- `texts` are the words of the panel. `src/messages.rs` lists their names; a name that is missing or not known there is
  a failing test.
- A question without `choices` gets its answers from the program that asks, for example a list of programs.
- The contract writes a question as one text (`question.json`). It is the sentence and the advice, with a line end
  between them: `Message::question` does it.
- The kinds of errors of the engine (`bad-image`, `file`, ...) are codes too. The reason of the engine or of the
  system stands below the sentence, in its own language.
- Plain words, one sentence, one thing to do. Every letter must be in JIS X 0208 or be half-width; a test looks for
  both.

## Tests

| Where | What |
|---|---|
| `src/tests.rs` | On every page, in both languages, five sizes and with too long names: nothing is cut off and nothing covers something else. Keyboard, arrows with Enter, mouse and controller reach the same commands, and all of them. No single key loses changes. 120,000 random steps |
| `src/overlay.rs` | The lights of the drives stay free whatever notes are shown |
| `tests/approved.rs` | The words and the picture of every page are those of `tests/approved` |
| `tests/window.rs` | With the test-pattern engine: disk changes, a full disk, a new disk, keys, copying |
| `tools/test_stand_in_font.py` | The stand-in font has every point of the font it was made from. Needs Pillow and fontTools |

**The files in `tests/approved` are a proposal of 2026-12-30. No person has approved them yet.**

They are made with a made-up font, so a change of the real font breaks no test. After a change that is
meant:

```sh
AXP98_PROPOSE=1 tools/private-rust.sh run cargo test -p pc98-panel --test approved
tools/private-rust.sh run cargo run -p pc98-panel --example pages -- FOLDER FONT [WIDTH HEIGHT]
```

The first writes `tests/approved` again. The second draws every page for a person to look at, who then approves the
difference. Any font in V98 order will do; `tools/stand_in_font.py` makes one from GNU Unifont JP.

`src/jis.txt` is the table between JIS and Unicode. `tools/make_jis_table.py --check` compares it with Python's.

## Credits

No code of another project is in this folder, and the crate uses no crate from outside. What was taken is knowledge:

- **Python**, Python Software Foundation, PSF License 2, <https://www.python.org/>: the assignment of JIS X 0208 codes
  to Unicode in `src/jis.txt` is that of code page 932, read from the codec `cp932` with `tools/make_jis_table.py`.
  Python generates that codec from the mapping tables of the **Unicode Consortium**, Unicode License,
  <https://www.unicode.org/Public/MAPPINGS/>.
- **Web Content Accessibility Guidelines 2.2**, W3C, W3C Document License, <https://www.w3.org/TR/WCAG22/>: the rule
  that text must have a contrast of at least 4.5 to 1 to its ground, and the formula for it. A test uses them.
- **SDL 3**, Sam Lantinga and others, zlib licence, <https://libsdl.org/>: the names of keys and controller buttons.

These are used only by the optional tools for looking at the panel, and nothing of them is in the repository:

- **GNU Unifont JP**, Paul Hardy, Roman Czyborra and others, SIL OFL 1.1 or GPL 2+ with the font exception,
  <https://unifoundry.com/unifont/>: the font from which `tools/stand_in_font.py` makes a stand-in.
- **Pillow**, Jeffrey A. Clark and contributors, MIT-CMU licence, <https://python-pillow.org/>: draws it.
- **fontTools**, Just van Rossum and contributors, MIT licence, <https://github.com/fonttools/fonttools>: makes the
  font for `tools/test_stand_in_font.py`.
