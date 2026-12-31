"""The router queue's PPD.

It offers common paper sizes plus every size in the router's settings, so a
print dialog can pick any of them, and it asks CUPS to pass PDF through with
no filter: the backend gets the document exactly as the program made it.
Anything that is not PDF is turned into PDF by CUPS first.
"""

from . import sizes


def _keyword(size):
    width, height = sizes.points(size)
    return "w%gh%g" % (round(width), round(height))


def paper_sizes(router=None):
    """(keyword, text, size in mm) for the dialog, without repeats."""
    found = []

    def add(keyword, text, size):
        if not any(sizes.matches(size, other, 0.5) for _, _, other in found):
            found.append((keyword, text, size))

    for name, text in sizes.DIALOG_SIZES:
        size = sizes.parse(name)
        add(name if name[0].isalpha() and "x" not in name else _keyword(size), text, size)
    if router is not None:
        for rule in router.rules:
            if rule.size is None:
                continue
            add(_keyword(rule.size), sizes.describe(rule.size), rule.size)
    return found


def ppd(name, router=None, default_size="Letter"):
    papers = paper_sizes(router)
    wanted = sizes.parse(default_size)
    default = next((keyword for keyword, _, size in papers if sizes.matches(size, wanted, 0.5)), papers[0][0])
    lines = [
        '*PPD-Adobe: "4.3"',
        '*FormatVersion: "4.3"',
        '*FileVersion: "1.0"',
        "*LanguageVersion: English",
        "*LanguageEncoding: ISOLatin1",
        '*PCFileName: "PAPROUTE.PPD"',
        '*Manufacturer: "Generic"',
        '*Product: "(Paper size router)"',
        '*ModelName: "Paper size router"',
        '*ShortNickName: "Paper size router"',
        '*NickName: "Paper size router, cups-paper-router"',
        '*PSVersion: "(3010.000) 0"',
        '*LanguageLevel: "3"',
        "*ColorDevice: True",
        "*DefaultColorSpace: RGB",
        "*FileSystem: False",
        '*Throughput: "1"',
        "*LandscapeOrientation: Plus90",
        "*TTRasterizer: Type42",
        '*cupsFilter2: "application/pdf application/pdf 0 -"',
        "*%% Router: %s" % name,
    ]
    for option in ("PageSize", "PageRegion"):
        lines += [
            "*OpenUI *%s/%s: PickOne" % (option, "Paper Size" if option == "PageSize" else "Page Region"),
            "*OrderDependency: 10 AnySetup *%s" % option,
            "*Default%s: %s" % (option, default),
        ]
        for keyword, text, size in papers:
            width, height = sizes.points(size)
            lines.append('*%s %s/%s: "<</PageSize[%g %g]/ImagingBBox null>>setpagedevice"' % (option, keyword, text, width, height))
        lines.append("*CloseUI: *%s" % option)
    lines.append("*DefaultImageableArea: %s" % default)
    for keyword, text, size in papers:
        lines.append('*ImageableArea %s/%s: "0 0 %g %g"' % ((keyword, text) + sizes.points(size)))
    lines.append("*DefaultPaperDimension: %s" % default)
    for keyword, text, size in papers:
        lines.append('*PaperDimension %s/%s: "%g %g"' % ((keyword, text) + sizes.points(size)))
    return "\n".join(lines) + "\n"
