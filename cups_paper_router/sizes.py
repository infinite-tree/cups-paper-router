"""Paper sizes: reading a size from its name, and telling whether a page is that size.

Sizes are kept in millimetres as (short side, long side), so a landscape page
matches the same size as a portrait one.
"""

import re

MM_PER_INCH = 25.4
MM_PER_POINT = MM_PER_INCH / 72

# Names people and programs use. PWG names (na_letter_8.5x11in) and PPD names
# (w288h432) are read from the numbers in them, so they need no entry here.
NAMED = {
    "letter": (215.9, 279.4),
    "legal": (215.9, 355.6),
    "tabloid": (279.4, 431.8),
    "ledger": (279.4, 431.8),
    "executive": (184.15, 266.7),
    "statement": (139.7, 215.9),
    "a3": (297, 420),
    "a4": (210, 297),
    "a5": (148, 210),
    "a6": (105, 148),
    "b5": (176, 250),
    "dl": (110, 220),
    "env10": (104.775, 241.3),
    "postcard": (100, 148),
}

# Offered by the router queue in every program's print dialog.
DIALOG_SIZES = [
    ("Letter", "Letter"),
    ("Legal", "Legal"),
    ("A4", "A4"),
    ("A5", "A5"),
    ("A6", "A6"),
    ("4x6in", "4 x 6 in"),
    ("4x4in", "4 x 4 in"),
]

_NUMBERS = re.compile(r"(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*(mm|in|cm|pt)?$")
_PPD = re.compile(r"^w(\d+(?:\.\d+)?)h(\d+(?:\.\d+)?)$")


class SizeError(ValueError):
    pass


def _ordered(width, height):
    return (min(width, height), max(width, height))


def parse(name):
    """The size a name stands for, in mm, short side first.

    Accepts names (letter, a4), W x H with a unit (4x6in, 102x152mm, 10x15cm),
    PWG names (na_index-4x6_4x6in), PPD names in points (w288h432) and
    Custom.WxH. W x H with no unit is inches when both numbers are 20 or less
    (4x6), and millimetres otherwise (102x152).
    """
    text = name.strip().lower()
    for prefix in ("custom.", "custom_"):
        if text.startswith(prefix):
            text = text[len(prefix):]
    for suffix in (".fullbleed", ".borderless"):
        if text.endswith(suffix):
            text = text[: -len(suffix)]
    text = text.replace(" ", "")
    if text in NAMED:
        return _ordered(*NAMED[text])
    match = _PPD.match(text)
    if match:
        return _ordered(float(match.group(1)) * MM_PER_POINT, float(match.group(2)) * MM_PER_POINT)
    # A PWG name ends in its size: na_letter_8.5x11in, iso_a4_210x297mm.
    tail = text.rsplit("_", 1)[-1]
    match = _NUMBERS.search(tail)
    if match:
        width, height, unit = float(match.group(1)), float(match.group(2)), match.group(3)
        if unit is None:
            unit = "in" if max(width, height) <= 20 else "mm"
        scale = {"mm": 1, "cm": 10, "in": MM_PER_INCH, "pt": MM_PER_POINT}[unit]
        return _ordered(width * scale, height * scale)
    # A PWG name of a named size with no numbers we could read, e.g. "iso_a4".
    for part in text.split("_"):
        if part in NAMED:
            return _ordered(*NAMED[part])
    raise SizeError("Unknown paper size %r. Use a name such as letter or a4, or a size such as 4x6in or 102x152mm." % name)


def from_points(width, height):
    return _ordered(width * MM_PER_POINT, height * MM_PER_POINT)


def matches(page, size, tolerance_mm):
    """Whether a page (mm, short side first) is a size, give or take the tolerance."""
    return abs(page[0] - size[0]) <= tolerance_mm and abs(page[1] - size[1]) <= tolerance_mm


def describe(size):
    """A size for people: inches when it is a whole number of quarter inches, mm otherwise."""
    inches = [side / MM_PER_INCH for side in size]
    if all(abs(value * 4 - round(value * 4)) < 0.02 for value in inches):
        return "%g x %g in" % tuple(round(value * 4) / 4 for value in inches)
    return "%g x %g mm" % tuple(round(side) for side in size)


def points(size):
    return tuple(round(side / MM_PER_POINT, 2) for side in size)
