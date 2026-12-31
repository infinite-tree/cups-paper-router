#!/bin/sh
# Build the Debian package: dist/cups-paper-router_VERSION_all.deb
# Needs python3 and dpkg-deb.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(dirname "$HERE")
VERSION=${VERSION:-$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$REPO/cups_paper_router/__init__.py")}
OUT=${OUT:-$REPO/dist}
ROOT=$(mktemp -d)
trap 'rm -rf "$ROOT"' EXIT

LIB=$ROOT/usr/lib/cups-paper-router
DOC=$ROOT/usr/share/doc/cups-paper-router
mkdir -p "$LIB" "$ROOT/usr/bin" "$ROOT/usr/lib/cups/backend" "$DOC" "$ROOT/DEBIAN"

cp -r "$REPO/cups_paper_router" "$LIB/"
find "$LIB" -name __pycache__ -prune -exec rm -rf {} +
cp "$HERE/run.py" "$LIB/run.py"

write_wrapper() {
  cat > "$1" <<SCRIPT
#!/bin/sh
exec /usr/bin/python3 -I /usr/lib/cups-paper-router/run.py $2 "\$@"
SCRIPT
  chmod 0755 "$1"
}
write_wrapper "$ROOT/usr/bin/cups-paper-router" ""
# 0755, not 0700: CUPS runs it as the lp user, which is all it needs to submit jobs.
write_wrapper "$ROOT/usr/lib/cups/backend/paper-router" backend

cp "$HERE/paper-router.conf.example" "$REPO/README.md" "$DOC/"
cat > "$DOC/copyright" <<COPYRIGHT
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: cups-paper-router
Source: https://github.com/infinite-tree/cups-paper-router

Files: *
Copyright: Infinite Tree
License: MIT
COPYRIGHT
sed 's/^$/./; s/^/ /' "$REPO/LICENSE" >> "$DOC/copyright"

cp "$HERE/postinst" "$HERE/postrm" "$ROOT/DEBIAN/"
chmod 0755 "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/postrm"
SIZE=$(du -sk "$ROOT/usr" | cut -f1)
cat > "$ROOT/DEBIAN/control" <<CONTROL
Package: cups-paper-router
Version: $VERSION
Architecture: all
Maintainer: Infinite Tree <https://github.com/infinite-tree/cups-paper-router>
Installed-Size: $SIZE
Depends: python3 (>= 3.7), cups, cups-client, poppler-utils
Recommends: cups-filters
Section: misc
Priority: optional
Homepage: https://github.com/infinite-tree/cups-paper-router
Description: CUPS queue that picks the printer by paper size
 Adds a CUPS backend for a router queue: print everything to one queue, and
 each job is passed to a printer chosen by the size of its first page, such
 as labels to a label printer and letter pages to an office printer. Which
 printer gets which size is set in /etc/cups/paper-router.conf, with a default
 printer for every other size.
CONTROL

mkdir -p "$OUT"
dpkg-deb --root-owner-group --build "$ROOT" "$OUT/cups-paper-router_${VERSION}_all.deb"
