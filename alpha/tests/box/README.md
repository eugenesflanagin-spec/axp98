# The closed box

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

`box.sh --work DIR COMMAND` runs a command with bubblewrap where nothing private can be seen or changed:

- no home folder, no network, no graphics card, no sound, no session bus, no processes of the PC;
- the computer is called `axp98-test`, the user `axp98`. Wine writes both names into its registry, so they must not be yours;
- `/work` is the only folder that can be written, `/orig` has your own programs and can only be read;
- your home folder, and every folder that has it inside, such as `/home` or `/`, is refused.

`./test_box.sh` checks these promises. The options are explained at the top of `box.sh`.

The box is used by the [milestone checks](../accept/README.md). The [test sessions](../sessions/README.md) and the [tests of Wine](../wine/README.md) have boxes of their own, with private screens.
