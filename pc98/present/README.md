# Parts of the window that come from Neetan

<!-- Changes are Copyright (C) 2026 by Eugene Flanagin. Licensed under BSD-3-Clause, see LICENSE. -->

[Neetan](https://github.com/neetandev/neetan) is an emulator for the PC-98 and other computers by the neetan developer
team. Two parts of its window are used for `pc98play`. Everything in this folder has the licence of Neetan, the
3-clause BSD licence ([`LICENSE`](LICENSE)), our changes too.

| Folder | What it is |
|---|---|
| `crates/sdl3` | The layer of Neetan between SDL 3 and safe Rust, with our changes. `import.sh` makes it from the original and `patches/0001-sdl3.patch` |
| `crates/present` | Shows pictures in a window: with the graphics card (Vulkan), with OpenGL, or with the processor. Made after Neetan's `crates/sdl3_backend` |

**What is new in `crates/sdl3`:** the files `dialog.rs`, `hint.rs`, `stream.rs` and `text.rs`; events for closing a
window, files dropped on it, a pointer that leaves it and changes of the sound devices; the number of a key's place,
and what the user's keyboard has there; the names of controllers; the names of the graphics
drivers; reading pictures back. The files that were changed say so in their first line, and `import.sh --check` looks
for it. Two files that are not needed
were left out.

**What is different in `crates/present`:** the menu of Neetan and its filters that imitate a monitor are not there, and
neither are the parts for other systems than Linux. A picture can have any size and any place. Several pictures can lie
on each other. The shaders are new; the filter that keeps the points sharp follows Neetan's `filter.slang`, which
follows the "Pixel Art AA" technique of t3ssel8r. `wayland.rs` is new: with SDL 3.4 a Wayland window cannot get a
picture without OpenGL or Vulkan, so a PC without a working graphics driver would have no window. `lost.rs` is new
too: it lets the program save when the desktop crashes or ends first.

## Checks

    pc98/present/import.sh --check CLONE            # CLONE: a clone of Neetan
    pc98/present/crates/present/shaders/build.sh --check
    cd pc98/present && cargo test                   # draws with the processor, without a window
    AXP98_TEST_DRAWING=opengl,gpu cargo test        # opens a window, and also draws with OpenGL and Vulkan
