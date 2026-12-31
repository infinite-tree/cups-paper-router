"""Working out a job's paper size, and where it goes."""

import re
import shlex
import subprocess

from . import sizes

_PDFINFO_SIZE = re.compile(r"^Page size:\s+([\d.]+)\s+x\s+([\d.]+)\s+pts", re.MULTILINE)
_PS_MEDIA = re.compile(rb"^%%DocumentMedia:\s*\S+\s+([\d.]+)\s+([\d.]+)", re.MULTILINE)
_PS_BOX = re.compile(rb"^%%(?:Page)?BoundingBox:\s*(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)", re.MULTILINE)

# Job options that still make sense on the printer the job is passed to. Paper
# size is left out: it names the router's size, which the other printer may
# call something else. Set it on the rule instead if a printer needs it.
FORWARDED = {
    "collate",
    "fit-to-page",
    "multiple-document-handling",
    "number-up",
    "number-up-layout",
    "orientation-requested",
    "output-order",
    "outputorder",
    "page-border",
    "page-ranges",
    "page-set",
    "print-color-mode",
    "print-quality",
    "print-scaling",
    "sides",
}


def document_size(path):
    """The first page's size in mm (short side first), or None when it can't be read."""
    with open(path, "rb") as handle:
        head = handle.read(1024 * 1024)
    if head.lstrip()[:5] == b"%PDF-":
        sheet = sheet_points(path)
        return sizes.from_points(*sheet) if sheet else None
    if head.startswith(b"%!PS") or head.startswith(b"\x04%!PS"):
        match = _PS_MEDIA.search(head)
        if match:
            return sizes.from_points(float(match.group(1)), float(match.group(2)))
        match = _PS_BOX.search(head)
        if match:
            x0, y0, x1, y1 = (float(value) for value in match.groups())
            if x1 > x0 and y1 > y0:
                return sizes.from_points(x1 - x0, y1 - y0)
    return None


def parse_options(text):
    """CUPS's job options string (argv[5]) as a dict."""
    options = {}
    for word in shlex.split(text or ""):
        name, _, value = word.partition("=")
        options[name] = value
    return options


def option_size(options):
    """The paper size the job asked for, from its media or PageSize option."""
    for name in ("PageSize", "media", "PageRegion"):
        for part in options.get(name, "").split(","):
            try:
                return sizes.parse(part)
            except sizes.SizeError:
                continue
    return None


def forwarded_options(options):
    return ["%s=%s" % (name, value) if value else name for name, value in options.items() if name in FORWARDED]


def choose(router, page, title=""):
    """(target, how) for a page size in mm (None when unknown) and a job title."""
    page_text = sizes.describe(page) if page else "page size unknown"
    rule = router.route(page, title)
    if rule is None:
        return router.default, "%s, no rule matched, so the default printer" % page_text
    if rule.title is not None:
        return rule.target, "title %r matches %s" % (title, rule.name)
    return rule.target, "%s, matches %s" % (page_text, rule.name)


def sheet_points(path):
    """The first page's (width, height) in points as the PDF has it, or None."""
    try:
        out = subprocess.run(["pdfinfo", path], capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    match = _PDFINFO_SIZE.search(out)
    return (float(match.group(1)), float(match.group(2))) if match else None


def crop(path, size, out):
    """Write to `out` a page of `size` (mm) cut from the middle of each sheet of `path`.

    Browsers print a page whose CSS sets a small size, such as a 4 x 6 in
    label, in the middle of the paper picked in the dialog, at full size. This
    cuts it back out. Returns False, writing nothing, when the sheet is not
    larger than the size (nothing to cut) or can't be read.
    """
    sheet = sheet_points(path)
    if sheet is None:
        return False
    sheet_w, sheet_h = sheet
    short, long_ = sizes.points(size)
    # Keep the sheet's orientation: a portrait label from a portrait sheet.
    want_w, want_h = (short, long_) if sheet_h >= sheet_w else (long_, short)
    if want_w > sheet_w + 1 or want_h > sheet_h + 1:
        return False
    if want_w >= sheet_w - 1 and want_h >= sheet_h - 1:
        return False
    x, y = (sheet_w - want_w) / 2, (sheet_h - want_h) / 2
    command = [
        "pdftocairo", "-pdf",
        "-x", "%g" % x, "-y", "%g" % y, "-W", "%g" % want_w, "-H", "%g" % want_h,
        # pdftocairo turns the paper to match a landscape page itself, so it is given portrait.
        "-paperw", "%g" % short, "-paperh", "%g" % long_,
        path, out,
    ]
    subprocess.run(command, check=True, capture_output=True, timeout=300)
    return True
