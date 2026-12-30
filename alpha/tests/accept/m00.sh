#!/bin/bash
# milestone M0, see README.md. Exit code: 0 passed, 1 failed, 77 skipped (not shown completely)
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
exec python3 -B "$(dirname "$0")/accept.py" m00 "$@"
