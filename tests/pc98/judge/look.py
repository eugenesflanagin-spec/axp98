# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Pictures as numbers: how much is drawn, and are two screens the same.

Two limits must hold before two pictures count as the same screen.

LIMIT   the mean difference of the colours over the chosen area, point by
        point, 0 to 1. It is the first limit of the design. Alone it is too
        weak: many title screens are nearly black, so a black picture is only
        0.01 away.
PART    the difference measured against the drawing itself: how far the
        approved picture is from an empty screen in its own background colour.
        A black picture has 1.0 here, whatever the title looks like. It is
        taken from the mean colours of cells of 8 x 16 points, the size of a
        character: two emulators draw the same text with different fonts, and
        then the cells are alike and the points are not.

PART was set with the pictures of Stop 0 and of our own disks. The same screen
in two emulators had at most 0.21, a title whose menu had opened 0.25, a wrong
or half faded screen at least 0.35, another title at least 0.55.

Only the brightness of the cells counts, not the shapes in them. So one line
that is missing, new, or has other words can have 0.07 to 0.2 on a whole screen,
and mirrored characters have 0. Where words decide, the area has to be chosen
around them; other words then have 0.5 and more.
"""

from dataclasses import dataclass

import numpy as np
from PIL import Image

LIMIT = 0.05
PART = 0.25
CELL = 16, 8            # height and width
COLOURS = 3             # level L1: at least so many colours
SHARE = 0.02            # and so much that is not background


class PictureError(ValueError):
    """Two pictures cannot be compared. The text says why."""


@dataclass
class Difference:
    mean: float
    part: float

    @property
    def same(self):
        return self.mean <= LIMIT and self.part <= PART


def load(path, area=None):
    """The points as height x width x 3. `area` is (left, top, right, bottom)
    of the machine's picture inside a picture of a whole screen."""
    with Image.open(path) as picture:
        if area:
            left, top, right, bottom = area
            if not (0 <= left < right <= picture.width and
                    0 <= top < bottom <= picture.height):
                raise PictureError("the area %s is not inside %s, which has "
                                   "%d x %d points" % (
                                       tuple(area), path, *picture.size))
            picture = picture.crop(area)
        return np.asarray(picture.convert("RGB"), dtype=np.int16)


def _colours(points):
    """(colours, how often each occurs)"""
    flat = points.reshape(-1, 3).astype(np.uint32)
    return np.unique(flat[:, 0] << 16 | flat[:, 1] << 8 | flat[:, 2],
                     return_counts=True)


def _background(points):
    values, counts = _colours(points)
    value = int(values[counts.argmax()])
    return np.array([value >> 16, value >> 8 & 255, value & 255],
                    dtype=np.int16)


def measure(points):
    """Colours, share of the points that is drawn, and is this a picture?"""
    values, counts = _colours(points)
    share = 1 - counts.max() / counts.sum()
    return {"colours": len(values), "share": round(float(share), 4),
            "draws": bool(len(values) >= COLOURS and share >= SHARE)}


def _chosen(shape, area, leave_out):
    """True for every point that counts."""
    height, width = shape[:2]
    left, top, right, bottom = area or (0, 0, width, height)
    keep = np.zeros((height, width), dtype=bool)
    keep[max(top, 0):bottom, max(left, 0):right] = True
    for left, top, right, bottom in leave_out:
        keep[max(top, 0):bottom, max(left, 0):right] = False
    if not keep.any():
        raise PictureError("nothing is left to compare")
    return keep


def _cells(points, keep, colour):
    """The mean colour of each cell. What does not count gets `colour`."""
    points = np.where(keep[:, :, None], points, colour)
    height, width = points.shape[:2]
    down, right = -height % CELL[0], -width % CELL[1]
    if down or right:
        larger = np.empty((height + down, width + right, 3), points.dtype)
        larger[:] = colour
        larger[:height, :width] = points
        points = larger
    rows, columns = points.shape[0] // CELL[0], points.shape[1] // CELL[1]
    return points.reshape(rows, CELL[0], columns, CELL[1], 3).mean((1, 3))


def contrast(reference, area=None, leave_out=()):
    """How far the chosen part is from an empty screen. 0: it is empty."""
    keep = _chosen(reference.shape, area, leave_out)
    colour = _background(reference[keep])
    return float(np.abs(_cells(reference, keep, colour) - colour).sum())


def compare(picture, reference, area=None, leave_out=()):
    """The difference between two pictures of the same size."""
    if picture.shape != reference.shape:
        raise PictureError("the pictures have different sizes: %d x %d and "
                           "%d x %d" % (*picture.shape[1::-1],
                                        *reference.shape[1::-1]))
    empty = contrast(reference, area, leave_out)
    if not empty:
        raise PictureError("the chosen area of the approved picture is empty")
    keep = _chosen(reference.shape, area, leave_out)
    colour = _background(reference[keep])
    return Difference(
        float(np.abs(picture[keep] - reference[keep]).mean() / 255),
        float(np.abs(_cells(picture, keep, colour) -
                     _cells(reference, keep, colour)).sum() / empty))


def find_area(screen, reference):
    """Where the machine's picture lies in a picture of the whole screen. Both
    must show the same moment, more or less. Returns (left, top, right,
    bottom); compare() then tells whether the place is good."""
    high, wide = screen.shape[:2]
    height, width = reference.shape[:2]
    if height > high or width > wide:
        raise PictureError("the reference is larger than the screen")
    # Sum of (screen - reference)^2 for every place, by way of a Fourier
    # transform. The part with the reference alone is the same everywhere.
    total = np.zeros((high - height + 1, wide - width + 1))
    for colour in range(3):
        big = screen[:, :, colour].astype(float)
        small = np.zeros((high, wide))
        small[:height, :width] = reference[:, :, colour]
        both = np.fft.irfft2(np.fft.rfft2(big) * np.conj(np.fft.rfft2(small)),
                             s=(high, wide))
        total -= 2 * both[:total.shape[0], :total.shape[1]]
        table = np.zeros((high + 1, wide + 1))
        table[1:, 1:] = (big * big).cumsum(0).cumsum(1)
        total += (table[height:, width:] - table[:-height, width:] -
                  table[height:, :-width] + table[:-height, :-width])
    top, left = np.unravel_index(int(total.argmin()), total.shape)
    return int(left), int(top), int(left) + width, int(top) + height
