# Crates of others

<!-- This page is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later. The crates have their own licences. -->

This folder holds crates from [crates.io](https://crates.io) that `pc98play` needs, unchanged. So the program can be
built without the internet, and everybody can read what goes into it.

| Folder | Version | What it is | Author | Licence | Source |
|---|---|---|---|---|---|
| `sdl3-sys` | 0.7.4+SDL-3.4.22 | The functions of SDL 3 for Rust. It contains no part of SDL itself | Maia S Ravn; the comments come from the SDL documentation (Sam Lantinga and others) | Zlib (`sdl3-sys/LICENSE.md`) | <https://codeberg.org/maia/sdl3-sys-rs>, <https://crates.io/crates/sdl3-sys> |

`sdl3-sys` is used without its default features. They would look for SDL with `pkg-config` or `vcpkg` and bring more
crates. Without them the program is linked with `-lSDL3`, so it takes the SDL 3 of the system.

`check.sh` proves that nothing was changed: it takes the crate from crates.io, compares its SHA-256 with the number in
the script, and compares every file with this folder. With a file name it checks a crate that you already have.

    pc98/vendor/check.sh
    pc98/vendor/check.sh sdl3-sys-0.7.4+SDL-3.4.22.crate
