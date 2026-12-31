"""The router's settings file.

    # /etc/cups/paper-router.conf
    # One section for each router queue, named like the queue.
    [Auto]
    # Everything goes here unless a size below matches.
    default = Office
    # paper size = printer (its CUPS queue name), then any lp options for it.
    4x6in = Labels
    a4 = Office media=A4
    # title: pattern = printer. The job's title (a web page's title) matched
    # with * and ?, ignoring case. crop=SIZE cuts a page that size out of the
    # middle of the sheet, for browsers that center a small page on the paper
    # picked in the dialog.
    title: Packing slip* = Labels crop=4x6in

A page matches a size when each side is within `tolerance` mm (normally 5),
either way round. Rules are tried from the top; the first match wins.
"""

import configparser
import fnmatch
import os
import shlex
from dataclasses import dataclass, field

from . import sizes

PATH = "/etc/cups/paper-router.conf"
DEFAULT_TOLERANCE_MM = 5.0


class ConfigError(ValueError):
    pass


@dataclass
class Target:
    queue: str
    options: list = field(default_factory=list)  # "name=value" strings, passed to lp as -o
    crop: tuple = None  # mm, short side first: cut a page this size from the middle of each sheet


@dataclass
class Rule:
    name: str  # as written in the file
    size: tuple  # mm, short side first; None for a title rule
    target: Target
    title: str = None  # a pattern with * and ?

    def matches(self, page, title, tolerance_mm):
        if self.title is not None:
            return fnmatch.fnmatchcase((title or "").lower(), self.title.lower())
        return page is not None and sizes.matches(page, self.size, tolerance_mm)


@dataclass
class Router:
    name: str
    default: Target
    rules: list
    tolerance_mm: float = DEFAULT_TOLERANCE_MM

    def route(self, page, title=""):
        """The first rule a page size (mm, or None) or job title matches, or None for the default printer."""
        for rule in self.rules:
            if rule.matches(page, title, self.tolerance_mm):
                return rule
        return None


def config_path():
    return os.environ.get("CUPS_PAPER_ROUTER_CONF", PATH)


def _target(text, where):
    words = shlex.split(text)
    if not words:
        raise ConfigError("%s: name a printer." % where)
    queue, options, crop = words[0], [], None
    rest = words[1:]
    while rest:
        word = rest.pop(0)
        if word == "-o" and rest:
            word = rest.pop(0)
        if "=" not in word:
            raise ConfigError("%s: %r is not an option; write options as name=value." % (where, word))
        name, _, value = word.partition("=")
        if name == "crop":
            try:
                crop = sizes.parse(value)
            except sizes.SizeError as error:
                raise ConfigError("%s: crop: %s" % (where, error)) from None
        else:
            options.append(word)
    return Target(queue, options, crop)


def parse(text, source=PATH):
    parser = configparser.ConfigParser(interpolation=None, delimiters=("=",), comment_prefixes=("#", ";"), inline_comment_prefixes=("#",), default_section="\0none")
    parser.optionxform = str
    try:
        parser.read_string(text, source=source)
    except configparser.Error as error:
        raise ConfigError(str(error)) from None
    routers = {}
    for name in parser.sections():
        section = parser[name]
        default = None
        tolerance = DEFAULT_TOLERANCE_MM
        rules = []
        for key, value in section.items():
            where = "%s [%s] %s" % (source, name, key)
            if key.lower() == "default":
                default = _target(value, where)
            elif key.lower() == "tolerance":
                try:
                    tolerance = float(value.lower().replace("mm", "").strip())
                except ValueError:
                    raise ConfigError("%s: the tolerance is a number of mm, such as 5." % where) from None
            elif key.lower().startswith("title:"):
                pattern = key[len("title:"):].strip()
                if not pattern:
                    raise ConfigError("%s: give a title after title:, e.g. title: Packing slip*" % where)
                rules.append(Rule(key, None, _target(value, where), title=pattern))
            else:
                try:
                    size = sizes.parse(key)
                except sizes.SizeError as error:
                    raise ConfigError("%s: %s" % (where, error)) from None
                rules.append(Rule(key, size, _target(value, where)))
        if default is None:
            raise ConfigError("%s [%s]: add a line `default = PRINTER` for pages no size matches." % (source, name))
        for target in [default] + [rule.target for rule in rules]:
            if target.queue.lower() == name.lower():
                raise ConfigError("%s [%s]: the router can't send jobs to itself (%s)." % (source, name, target.queue))
        routers[name.lower()] = Router(name, default, rules, tolerance)
    return routers


def load(path=None):
    path = path or config_path()
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except FileNotFoundError:
        raise ConfigError("%s is missing. See: cups-paper-router help" % path) from None
    return parse(text, path)


def router(name, path=None):
    routers = load(path)
    found = routers.get(name.lower())
    if found is None:
        raise ConfigError("%s has no [%s] section (it has: %s)." % (path or config_path(), name, ", ".join(r.name for r in routers.values()) or "none"))
    return found
