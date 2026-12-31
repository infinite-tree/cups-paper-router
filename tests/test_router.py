import io
import os
import shutil
import subprocess

import pytest

from cups_paper_router import backend, config, ppd, route, sizes
from pdfs import make_pdf

HERE = os.path.dirname(os.path.abspath(__file__))
needs_poppler = pytest.mark.skipif(not shutil.which("pdfinfo") or not shutil.which("pdftocairo"), reason="needs poppler-utils")

SETTINGS = """
[Auto]
default = Office
title: Packing slip* = Labels crop=4x6in
4x6in = Labels
a4 = Office media=A4 -o sides=two-sided-long-edge
"""


def gray_pixels(path):
    raw = subprocess.run(["pdftoppm", "-r", "10", "-gray", path], capture_output=True, check=True).stdout
    return raw.split(b"\n", 3)[3]  # after the P5 header: magic, size, max value


# --- sizes


@pytest.mark.parametrize(
    "name, short, long_",
    [
        ("letter", 215.9, 279.4),
        ("Letter", 215.9, 279.4),
        ("A4", 210, 297),
        ("4x6", 101.6, 152.4),
        ("4x6in", 101.6, 152.4),
        ("6 x 4 in", 101.6, 152.4),
        ("102x152", 102, 152),
        ("102x152mm", 102, 152),
        ("10x15cm", 100, 150),
        ("w288h432", 101.6, 152.4),
        ("na_letter_8.5x11in", 215.9, 279.4),
        ("iso_a4_210x297mm", 210, 297),
        ("na_index-4x6_4x6in", 101.6, 152.4),
        ("Custom.4x6in", 101.6, 152.4),
        ("Letter.Fullbleed", 215.9, 279.4),
    ],
)
def test_parse_sizes(name, short, long_):
    size = sizes.parse(name)
    assert size == pytest.approx((short, long_), abs=0.05)


def test_unknown_size():
    with pytest.raises(sizes.SizeError):
        sizes.parse("huge")


def test_describe():
    assert sizes.describe(sizes.parse("4x6in")) == "4 x 6 in"
    assert sizes.describe(sizes.parse("letter")) == "8.5 x 11 in"
    assert sizes.describe(sizes.parse("a4")) == "210 x 297 mm"


def test_landscape_matches_portrait():
    assert sizes.matches(sizes.from_points(432, 288), sizes.parse("4x6in"), 1)


# --- settings


def test_parse_settings():
    router = config.parse(SETTINGS)["auto"]
    assert router.default.queue == "Office"
    assert [rule.name for rule in router.rules] == ["title: Packing slip*", "4x6in", "a4"]
    assert router.rules[0].title == "Packing slip*"
    assert router.rules[0].target.crop == pytest.approx(sizes.parse("4x6in"))
    assert router.rules[2].target.options == ["media=A4", "sides=two-sided-long-edge"]
    assert router.tolerance_mm == 5


def test_routes_by_size_title_and_default():
    router = config.parse(SETTINGS)["auto"]
    assert router.route(sizes.parse("4x6in")).target.queue == "Labels"
    assert router.route(sizes.from_points(290, 430)).name == "4x6in"  # within 5 mm
    assert router.route(sizes.parse("a4")).name == "a4"
    assert router.route(sizes.parse("letter")) is None
    assert router.route(sizes.parse("letter"), "packing slip - Main St").name == "title: Packing slip*"
    assert router.route(None, "Invoice 12") is None


@pytest.mark.parametrize(
    "text, message",
    [
        ("[Auto]\n4x6in = Labels\n", "default"),
        ("[Auto]\ndefault = Auto\n", "itself"),
        ("[Auto]\ndefault = Office\nhuge = Labels\n", "Unknown paper size"),
        ("[Auto]\ndefault = Office\n4x6 = Labels oops\n", "not an option"),
        ("[Auto]\ndefault = Office\ntitle: = Labels\n", "give a title"),
        ("[Auto]\ndefault = Office\n4x6 = Labels crop=huge\n", "crop"),
    ],
)
def test_settings_errors(text, message):
    with pytest.raises(config.ConfigError, match=message):
        config.parse(text)


# --- documents


@needs_poppler
def test_document_size_pdf(tmp_path):
    assert route.document_size(make_pdf(tmp_path / "a.pdf", 288, 432)) == pytest.approx(sizes.parse("4x6in"))
    assert route.document_size(make_pdf(tmp_path / "b.pdf", 792, 612)) == pytest.approx(sizes.parse("letter"))


def test_document_size_postscript(tmp_path):
    path = tmp_path / "a.ps"
    path.write_bytes(b"%!PS-Adobe-3.0\n%%BoundingBox: 0 0 288 432\n%%EndComments\nshowpage\n")
    assert route.document_size(str(path)) == pytest.approx(sizes.parse("4x6in"))
    path.write_bytes(b"%!PS-Adobe-3.0\n%%DocumentMedia: Letter 612 792 0 () ()\n")
    assert route.document_size(str(path)) == pytest.approx(sizes.parse("letter"))


def test_document_size_unknown(tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("hello")
    assert route.document_size(str(path)) is None


def test_job_options():
    options = route.parse_options("media=Letter number-up=1 page-ranges=1-2 job-uuid=urn:uuid:x document-name-supplied=a.pdf")
    assert route.option_size(options) == pytest.approx(sizes.parse("letter"))
    assert route.forwarded_options(options) == ["number-up=1", "page-ranges=1-2"]


@needs_poppler
def test_crop_cuts_the_middle(tmp_path):
    # A 4 x 6 in label printed centered on Letter, as Chrome does.
    sheet = make_pdf(tmp_path / "sheet.pdf", 612, 792, mark=(162, 180, 288, 432))
    out = str(tmp_path / "out.pdf")
    assert route.crop(sheet, sizes.parse("4x6in"), out)
    assert route.sheet_points(out) == pytest.approx((288, 432), abs=0.5)
    # Every pixel of the cut page is black: it is exactly the box.
    assert max(gray_pixels(out)) < 40


@needs_poppler
def test_crop_skips_a_sheet_already_that_size(tmp_path):
    sheet = make_pdf(tmp_path / "label.pdf", 288, 432)
    assert not route.crop(sheet, sizes.parse("4x6in"), str(tmp_path / "out.pdf"))
    assert not os.path.exists(tmp_path / "out.pdf")


@needs_poppler
def test_crop_landscape_sheet(tmp_path):
    sheet = make_pdf(tmp_path / "sheet.pdf", 792, 612, mark=(180, 162, 432, 288))
    out = str(tmp_path / "out.pdf")
    assert route.crop(sheet, sizes.parse("4x6in"), out)
    assert route.sheet_points(out) == pytest.approx((432, 288), abs=0.5)
    assert max(gray_pixels(out)) < 40


# --- PPD


def test_ppd_offers_settings_sizes():
    router = config.parse("[Auto]\ndefault = Office\n62x100mm = Labels\n")["auto"]
    text = ppd.ppd("Auto", router)
    assert "*DefaultPageSize: Letter" in text
    assert "*PageSize w288h432/4 x 6 in:" in text
    assert "*PageSize w176h283/62 x 100 mm:" in text
    assert '*cupsFilter2: "application/pdf application/pdf 0 -"' in text


@pytest.mark.skipif(not shutil.which("cupstestppd"), reason="needs CUPS")
def test_ppd_passes_cupstestppd(tmp_path):
    path = tmp_path / "auto.ppd"
    path.write_text(ppd.ppd("Auto", config.parse(SETTINGS)["auto"], "A4"), encoding="latin-1")
    result = subprocess.run(["cupstestppd", "-W", "none", str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout


# --- backend


REAL_RUN = subprocess.run


class FakeRun:
    def __init__(self):
        self.commands = []

    def __call__(self, command, **kwargs):
        self.commands.append(command)
        if command[0] == "lp":
            return subprocess.CompletedProcess(command, 0, "request id is %s-7 (1 file(s))\n" % command[2], "")
        return REAL_RUN(command, **kwargs)


@pytest.fixture
def settings(tmp_path, monkeypatch):
    path = tmp_path / "paper-router.conf"
    path.write_text(SETTINGS)
    monkeypatch.setenv("CUPS_PAPER_ROUTER_CONF", str(path))
    fake = FakeRun()
    monkeypatch.setattr(backend.subprocess, "run", fake)
    return fake


def run_backend(args, stdin=b"", env=None):
    err = io.StringIO()
    env = dict(env or {"DEVICE_URI": "paper-router:/Auto", "PRINTER": "Auto"})
    code = backend.backend_main(["paper-router"] + args, env, io.BytesIO(stdin), err)
    return code, err.getvalue()


@needs_poppler
def test_backend_sends_a_label_to_the_label_printer(tmp_path, settings):
    doc = make_pdf(tmp_path / "d1", 288, 432)
    code, err = run_backend(["1", "sam", "label.pdf", "2", "media=Letter page-ranges=1", doc])
    assert code == 0, err
    lp = settings.commands[-1]
    assert lp[:9] == ["lp", "-d", "Labels", "-t", "label.pdf", "-n", "2", "-U", "sam"]
    assert "page-ranges=1" in lp and "media=Letter" not in lp
    assert lp[-1] == doc
    assert "INFO: Sent to Labels (4 x 6 in, matches 4x6in): Labels-7" in err


@needs_poppler
def test_backend_sends_letter_to_the_default(tmp_path, settings):
    doc = make_pdf(tmp_path / "d1", 612, 792)
    code, err = run_backend(["2", "sam", "Invoice 12", "1", "", doc])
    assert code == 0, err
    assert settings.commands[-1][:3] == ["lp", "-d", "Office"]


@needs_poppler
def test_backend_adds_rule_options(tmp_path, settings):
    doc = make_pdf(tmp_path / "d1", 595.3, 841.9)
    run_backend(["3", "sam", "a4", "1", "", doc])
    lp = settings.commands[-1]
    assert lp[2] == "Office"
    assert lp[lp.index("media=A4") - 1] == "-o"
    assert "sides=two-sided-long-edge" in lp


@needs_poppler
def test_backend_crops_a_titled_slip_on_letter(tmp_path, settings):
    doc = make_pdf(tmp_path / "d1", 612, 792, mark=(162, 180, 288, 432))
    code, err = run_backend(["4", "sam", "Packing slip - Main St", "1", "", doc])
    assert code == 0, err
    lp = settings.commands[-1]
    assert lp[2] == "Labels"
    assert lp[-1] != doc
    assert "cropped to 4 x 6 in" in err
    assert not os.path.exists(lp[-1])  # the cut copy is cleaned up


@needs_poppler
def test_backend_reads_the_document_from_stdin(tmp_path, settings):
    doc = make_pdf(tmp_path / "d1", 288, 432)
    with open(doc, "rb") as handle:
        data = handle.read()
    code, err = run_backend(["5", "sam", "t", "1", ""], stdin=data, env={"DEVICE_URI": "paper-router:/", "PRINTER": "Auto", "TMPDIR": str(tmp_path)})
    assert code == 0, err
    assert settings.commands[-1][2] == "Labels"
    assert not [name for name in os.listdir(tmp_path) if name.startswith("paper-router-")]


def test_backend_falls_back_to_the_job_paper_size(tmp_path, settings):
    doc = tmp_path / "d1"
    doc.write_bytes(b"not a pdf")
    code, err = run_backend(["6", "sam", "t", "1", "media=na_index-4x6_4x6in", str(doc)])
    assert code == 0, err
    assert settings.commands[-1][2] == "Labels"


def test_backend_fails_on_missing_section(tmp_path, settings):
    doc = tmp_path / "d1"
    doc.write_bytes(b"x")
    code, err = run_backend(["7", "sam", "t", "1", "", str(doc)], env={"DEVICE_URI": "paper-router:/Nope"})
    assert code == backend.FAILED
    assert "has no [Nope] section" in err


def test_backend_reports_lp_failure(tmp_path, settings, monkeypatch):
    doc = tmp_path / "d1"
    doc.write_bytes(b"x")
    monkeypatch.setattr(backend.subprocess, "run", lambda command, **kwargs: subprocess.CompletedProcess(command, 1, "", "lp: The printer or class does not exist."))
    code, err = run_backend(["8", "sam", "t", "1", "", str(doc)])
    assert code == backend.FAILED
    assert "Could not pass job 8 to Office" in err and "does not exist" in err


def test_backend_lists_no_devices():
    assert run_backend([])[0] == 0


def test_cli_check(tmp_path, monkeypatch, capsys):
    path = tmp_path / "paper-router.conf"
    path.write_text(SETTINGS)
    monkeypatch.setenv("CUPS_PAPER_ROUTER_CONF", str(path))
    from cups_paper_router.__main__ import main

    doc = tmp_path / "x.txt"
    doc.write_text("hi")
    assert main(["cups-paper-router", "check", str(doc), "--title", "Packing slip 1"]) == 0
    assert "-> Labels crop=4x6in (title 'Packing slip 1' matches" in capsys.readouterr().out
    assert main(["cups-paper-router", "show"]) == 0
    assert "anything else -> Office" in capsys.readouterr().out
