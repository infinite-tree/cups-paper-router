#!/bin/sh
# Install from a checkout: build the Debian package and install it.
#
#   sudo ./install.sh
#   sudo ./install.sh --to Office --size 4x6in=Labels --default
#
# With arguments, it also runs `cups-paper-router add` with them, which writes
# the settings and adds the router queue (named Auto unless you give a name).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)

if [ "$(id -u)" -ne 0 ]; then
  echo "Run as root: sudo $0 $*" >&2
  exit 1
fi

apt-get install -y dpkg-dev
OUT=$(mktemp -d)
OUT=$OUT "$HERE/packaging/build-deb.sh"
apt-get install -y "$OUT"/cups-paper-router_*_all.deb
rm -rf "$OUT"

if [ $# -gt 0 ]; then
  cups-paper-router add "$@"
fi
