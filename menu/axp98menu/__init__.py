# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Entries in the menu of the desktop, for programs that axp98 and pc98run
start. See menu/README.md."""

from .menu import Menu
from .safe import Entries
from .watch import Watch

__all__ = ["Entries", "Menu", "Watch"]
