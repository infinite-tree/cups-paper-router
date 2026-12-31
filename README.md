# cups-paper-router

One CUPS printer that passes each job on to the right real printer. Make it
the default printer, and labels go to the label printer while letter pages go
to the office printer, without anyone picking a printer in the print dialog.

Which printer gets what is set in a settings file: a default printer for
everything, and overrides by paper size or by the job's title. Nothing about
your printers is built in.

```ini
# /etc/cups/paper-router.conf
[Auto]
default = Office
4x6in = Labels
```

## How it works

The router is a CUPS queue (`Auto` here) whose backend does not print. For
each job it reads the size of the document's first page, finds the first rule
that matches, and submits the document to that printer's queue with `lp`,
keeping the title, the user, the number of copies and options such as page
ranges and two-sided printing. The router's job then finishes, and the other
queue prints it as if it had been sent there directly: if that printer is out
of paper, the job waits in that printer's queue.

CUPS gives the backend the PDF exactly as the program made it (the router's
PPD asks for no filters on PDF), so the page size is the one the document was
laid out at, not only the paper picked in the dialog. Other formats are turned
into PDF first.

`lpstat -W completed -o` shows each router job next to the job it became. The
system log says where each job went and why
(`journalctl -t cups-paper-router`), for example
`job 41 from sam, 'invoice.pdf': Sent to Office (8.5 x 11 in, no rule matched, so the default printer): Office-42`.

## Printing from Chrome

Chrome lays every page out on the paper selected for the printer: the
printer's default paper size, or the one picked in the dialog. A page whose
CSS asks for a smaller size (`@page { size: 4in 6in }`) is printed at full size
in the middle of that paper. So from Chrome, a 4 x 6 label sent to the router
arrives as a Letter page with the label in its middle, and its paper size
alone can't tell it from an invoice. This is the same with the print dialog
and with `--kiosk-printing`, and when printing a PDF from Chrome's viewer.

What Chrome does send is the page's title as the job's name. Give the pages
you print a title you can match, and add a title rule with `crop`:

```ini
[Auto]
default = Office
title: Shipping label* = Labels crop=4x6in
```

`crop=4x6in` cuts a 4 x 6 in page out of the middle of the sheet before
passing it on, which is exactly the label Chrome centered there (and drops
Chrome's header and footer, which sit at the sheet's edges). A sheet that is
already 4 x 6 in passes unchanged.

Checked with Chromium 159 on Linux, printing to the router with and without
the dialog. Chrome may change this, so after a Chrome update print a label and
check that `lpstat -W completed -o` shows it went to the label printer.

## Install

On Debian or Ubuntu, download the `.deb` from the
[latest release](https://github.com/infinite-tree/cups-paper-router/releases)
and install it:

```bash
sudo apt install ./cups-paper-router_*_all.deb
```

Set up the real printers first, and note their queue names (`lpstat -e`).
Then write the settings and add the router in one step:

```bash
sudo cups-paper-router add Auto --to Office --size 4x6in=Labels --default
```

This writes an `[Auto]` section to `/etc/cups/paper-router.conf`, adds the
`Auto` queue, and makes it the default printer. With the settings file
written by hand, run `sudo cups-paper-router add Auto --default`.

### From a checkout

```bash
git clone https://github.com/infinite-tree/cups-paper-router.git
sudo cups-paper-router/install.sh --to Office --size 4x6in=Labels --default
```

## Settings

`/etc/cups/paper-router.conf` has one section for each router queue, named
like the queue, so one computer can have several routers.

```ini
[Auto]
# Pages no rule matches go here. Required.
default = Office

# paper size = printer. Options for lp can follow the printer's name.
4x6in = Labels
a4 = Office media=A4
legal = Office media=Legal sides=two-sided-long-edge

# title: pattern = printer. Matched against the job's title with * and ?,
# ignoring case.
title: Shipping label* = Labels crop=4x6in

# A page matches a size when each side is within this many mm, either way
# round. Normally 5.
tolerance = 5
```

Rules are tried from the top and the first match wins.

Paper sizes can be written as names (`letter`, `legal`, `a4`, `a5`, `a6`,
`tabloid`, ...), as width x height with a unit (`4x6in`, `102x152mm`,
`10x15cm`), or as the names CUPS and IPP use (`na_letter_8.5x11in`,
`w288h432`). Width x height with no unit is inches when both numbers are 20 or
less, and millimetres otherwise. `cups-paper-router size 62x100` shows how a
size is read.

The router queue offers Letter, Legal, A4, A5, A6, 4 x 4 in and 4 x 6 in in
print dialogs, plus every size in its rules. Run `sudo cups-paper-router add`
again after adding sizes so the dialog offers them; the routing itself reads
the file for every job and needs no restart. `--paper A4` makes the dialog
start on A4 instead of Letter.

Paper size is not passed on: the router's name for a size may not be the
other printer's. Put `media=...` on a rule when a printer needs it.

## Checking

```bash
cups-paper-router show                                   # the settings, as read
cups-paper-router check invoice.pdf                      # where it would go, and why
cups-paper-router check page.pdf --title "Shipping label 12"
```

A misconfigured rule (a printer that does not exist, a missing section) cancels
that job with the reason, and later jobs still print.

## Remove

```bash
sudo lpadmin -x Auto
sudo apt remove cups-paper-router
```

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[test]"
.venv/bin/pytest
```

Only the Python standard library is used at run time, with `pdfinfo` and
`pdftocairo` from poppler-utils. Some tests need poppler-utils and
`cupstestppd`. `packaging/build-deb.sh` builds the package into `dist/`. The
GitHub Action runs the tests, builds the package, installs it, and prints
through a router to two test queues. Pushing a tag such as `v0.1.0` attaches
the package to a release.

## License

MIT. See [LICENSE](LICENSE).
