#!/bin/sh
# Prints through an installed router to two capture queues and checks where each job went.
# Needs root, CUPS running, cups-paper-router installed, and poppler-utils. Used by CI.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
install -m 0755 "$HERE/capture-backend" /usr/lib/cups/backend/capture
rm -rf /tmp/capture
lpadmin -p Office -E -v capture:/office 2>/dev/null
lpadmin -p Labels -E -v capture:/labels 2>/dev/null
rm -f /etc/cups/paper-router.conf
cups-paper-router add Auto --to Office --size 4x6in=Labels --default
printf 'title: Shipping label* = Labels crop=4x6in\n' >> /etc/cups/paper-router.conf
cups-paper-router show

python3 - "$HERE" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from pdfs import make_pdf
make_pdf("/tmp/label.pdf", 288, 432)
make_pdf("/tmp/letter.pdf", 612, 792)
make_pdf("/tmp/centered.pdf", 612, 792, mark=(162, 180, 288, 432))
PY

lp -n 2 /tmp/label.pdf
lp /tmp/letter.pdf
lp -t "Shipping label 7" /tmp/centered.pdf
echo "plain text" | lp

for i in $(seq 30); do [ "$(ls /tmp/capture 2>/dev/null | grep -vc copies)" -ge 4 ] && break; sleep 1; done
lpstat -W completed -o
ls -l /tmp/capture

size() { pdfinfo "$1" | sed -n 's/^Page size: *\([0-9.]*\) x \([0-9.]*\).*/\1x\2/p'; }
labels=$(ls /tmp/capture/Labels-* | grep -v copies)
office=$(ls /tmp/capture/Office-* | grep -v copies)
[ "$(echo "$labels" | wc -l)" -eq 2 ] || { echo "expected 2 jobs on Labels"; exit 1; }
[ "$(echo "$office" | wc -l)" -eq 2 ] || { echo "expected 2 jobs on Office"; exit 1; }
for f in $labels; do [ "$(size "$f")" = 288x432 ] || { echo "$f is not 4x6"; exit 1; }; done
grep -qx 2 $(echo "$labels" | head -1).copies || { echo "copies were not passed on"; exit 1; }
echo "OK: labels went to Labels (one cut from a Letter sheet), the rest to Office"
