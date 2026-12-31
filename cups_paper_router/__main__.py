"""cups-paper-router: one CUPS queue that sends each job to a printer chosen by its paper size.

    cups-paper-router add NAME [--default]   add the router queue NAME to CUPS (run as root)
    cups-paper-router check FILE [NAME] [--title T]  where a document would go, and why
    cups-paper-router show [NAME]            the settings, as the router reads them
    cups-paper-router ppd [NAME]             print the router queue's PPD
    cups-paper-router size TEXT              how a paper size in the settings is read

Settings are in %(path)s. CUPS calls `backend` with its own arguments.
"""

import argparse
import os
import subprocess
import sys

from . import backend, config, ppd, route, sizes

HEADER = """\
# cups-paper-router settings. One section for each router queue, named like
# the queue. Pages go to `default` unless a paper size below matches them.
# Write a printer by its CUPS queue name (lpstat -e lists them), and add lp
# options after it if that printer needs them, e.g.  a4 = Office media=A4
"""
SECTION = "[%(name)s]\ndefault = %(default)s\n%(rules)s"


def _router_or_none(name):
    try:
        return config.router(name)
    except config.ConfigError:
        return None


def add(args):
    path = config.config_path()
    if not os.path.exists(path) and not args.to:
        print("%s is missing. Pass --to PRINTER (and --size SIZE=PRINTER for each override) to write it, or write it first." % path, file=sys.stderr)
        return 1
    if args.to:
        rules = []
        for item in args.size or []:
            size, _, queue = item.partition("=")
            if not queue:
                print("--size takes SIZE=PRINTER, e.g. 4x6in=Labels", file=sys.stderr)
                return 1
            sizes.parse(size)
            rules.append("%s = %s" % (size, queue))
        section = SECTION % {"name": args.name, "default": args.to, "rules": "\n".join(rules) + ("\n" if rules else "")}
        if os.path.exists(path):
            routers = config.load(path)
            if args.name.lower() in routers:
                print("%s already has [%s]. Edit it there, then run add again without --to." % (path, args.name), file=sys.stderr)
                return 1
            with open(path, "a", encoding="utf-8") as handle:
                handle.write("\n" + section)
        else:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(HEADER + section)
        print("Wrote [%s] to %s." % (args.name, path))
    router = config.router(args.name)
    queues = _queues()
    for target in [router.default] + [rule.target for rule in router.rules]:
        if queues is not None and target.queue not in queues:
            print("Warning: there is no printer named %s yet (lpstat -e lists them)." % target.queue, file=sys.stderr)
    ppd_path = os.path.join(args.ppd_dir, "paper-router-%s.ppd" % args.name.lower())
    os.makedirs(args.ppd_dir, exist_ok=True)
    with open(ppd_path, "w", encoding="latin-1") as handle:
        handle.write(ppd.ppd(args.name, router, args.paper))
    subprocess.run([
        "lpadmin", "-p", args.name, "-E", "-v", "paper-router:/" + args.name, "-P", ppd_path,
        "-D", "Picks the printer by paper size",
        "-o", "printer-is-shared=false",
        "-o", "printer-error-policy=abort-job",
    ], check=True, stderr=_quiet_deprecation())
    if args.default:
        subprocess.run(["lpoptions", "-d", args.name], check=True, stdout=subprocess.DEVNULL)
    print("Added %s%s." % (args.name, " as the default printer" if args.default else ""))
    _print_router(router)
    return 0


def _quiet_deprecation():
    # lpadmin warns that PPDs are deprecated on every call; it still works on CUPS 2.x.
    return subprocess.DEVNULL


def _queues():
    try:
        out = subprocess.run(["lpstat", "-e"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return set(out.split())


def _target_text(target):
    crop = " crop=%s" % sizes.describe(target.crop).replace(" ", "") if target.crop else ""
    return target.queue + "".join(" " + option for option in target.options) + crop


def _print_router(router):
    print("[%s]" % router.name)
    for rule in router.rules:
        what = "" if rule.size is None else " (%s)" % sizes.describe(rule.size)
        print("  %s%s -> %s" % (rule.name, what, _target_text(rule.target)))
    print("  anything else -> %s" % _target_text(router.default))
    print("  pages match a size within %g mm" % router.tolerance_mm)


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if len(argv) > 1 and argv[1] == "backend":
        return backend.backend_main([argv[0]] + argv[2:], os.environ, sys.stdin.buffer, sys.stderr)

    parser = argparse.ArgumentParser(prog="cups-paper-router", description=__doc__ % {"path": config.PATH}, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("add", help="add a router queue to CUPS")
    p.add_argument("name", nargs="?", default="Auto", help="queue name and settings section (Auto)")
    p.add_argument("--to", metavar="PRINTER", help="write a new section: the default printer")
    p.add_argument("--size", action="append", metavar="SIZE=PRINTER", help="with --to: a paper size override, e.g. 4x6in=Labels")
    p.add_argument("--paper", default="Letter", help="the paper size the queue offers first in dialogs (Letter)")
    p.add_argument("--default", action="store_true", help="make the router the default printer")
    p.add_argument("--ppd-dir", default="/etc/cups/paper-router")
    p = sub.add_parser("check", help="where a document would go")
    p.add_argument("file")
    p.add_argument("name", nargs="?", default="Auto")
    p.add_argument("--title", default="", help="the job title, as a browser would send it")
    p = sub.add_parser("show", help="the settings as read")
    p.add_argument("name", nargs="?")
    p = sub.add_parser("ppd", help="print the PPD")
    p.add_argument("name", nargs="?", default="Auto")
    p.add_argument("--paper", default="Letter")
    p = sub.add_parser("size", help="how a size is read")
    p.add_argument("text")
    args = parser.parse_args(argv[1:])

    try:
        if args.command == "add":
            return add(args)
        if args.command == "check":
            router = config.router(args.name)
            page = route.document_size(args.file)
            target, how = route.choose(router, page, args.title)
            if target.crop:
                how += ", cropped to %s if the sheet is larger" % sizes.describe(target.crop)
            print("%s -> %s (%s)" % (args.file, _target_text(target), how))
        elif args.command == "show":
            routers = config.load()
            for router in routers.values():
                if args.name is None or router.name.lower() == args.name.lower():
                    _print_router(router)
        elif args.command == "ppd":
            sys.stdout.write(ppd.ppd(args.name, _router_or_none(args.name), args.paper))
        elif args.command == "size":
            size = sizes.parse(args.text)
            print("%s: %s (%.1f x %.1f mm)" % (args.text, sizes.describe(size), size[0], size[1]))
    except (config.ConfigError, sizes.SizeError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
