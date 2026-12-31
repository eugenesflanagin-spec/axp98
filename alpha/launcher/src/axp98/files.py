# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Reading and writing the small files that belong to axp98 itself.

Somebody may have put a pipe or a link in the place of such a file.

Reading takes only ordinary files. A pipe would make axp98 wait for ever.

Writing makes a new file under a name that nobody else uses, and gives it the
right name at the end. So a full disk leaves the old file as it was, two starts
at the same moment do not disturb each other, and a link is replaced: the file
that it leads to stays as it is.
"""

import contextlib
import errno
import fcntl
import os
import secrets
import shutil
import stat


def _ordinary(path, flags):
    # O_NONBLOCK: opening a pipe would wait for somebody at its other end.
    number = os.open(path, flags | os.O_NONBLOCK | os.O_CLOEXEC, 0o666)
    try:
        if not stat.S_ISREG(os.fstat(number).st_mode):
            raise OSError(errno.EINVAL, "It is not an ordinary file.", path)
    except OSError:
        os.close(number)
        raise
    return number


def read(path, errors="strict"):
    """The text of an ordinary file. Raises OSError for everything else."""
    with open(_ordinary(path, os.O_RDONLY), encoding="utf-8",
              errors=errors) as handle:
        return handle.read()


@contextlib.contextmanager
def _replacing(path, mode, **options):
    new = os.path.join(os.path.dirname(path),
                       "axp98-%s.new" % secrets.token_hex(8))
    try:
        # "x": never open a file or link that is there already
        with open(new, mode, **options) as handle:
            yield handle
        os.replace(new, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(new)
        raise


def write(path, text, errors="strict"):
    """Give a file a new content, all of it or nothing."""
    with _replacing(path, "x", encoding="utf-8", errors=errors) as handle:
        handle.write(text)


def copy(source, target):
    """Copy a file over another one, all of it or nothing."""
    with open(source, "rb") as old, _replacing(target, "xb") as handle:
        shutil.copyfileobj(old, handle)


def open_lock(path):
    """An empty file that is only there to be locked. No link is followed."""
    return open(_ordinary(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW), "rb")


@contextlib.contextmanager
def lock(path):
    """Only one axp98 at a time may do what follows."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open_lock(path) as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
