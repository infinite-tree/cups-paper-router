"""The CUPS backend: a router queue's device URI is paper-router:/NAME.

CUPS hands the backend the job's document unchanged (the router's PPD asks for
no filters on PDF), so the backend sees the page size the program laid out,
not only the paper size picked in the dialog. Chrome, for one, sends the
dialog's paper size even when the page's CSS sets another. The backend reads
the first page's size, picks the printer from the settings file, and submits
the document to that queue with lp. The router's own job then finishes; the
other queue prints it and keeps it waiting if that printer is not ready.
"""

import os
import shutil
import subprocess
import syslog
import tempfile

from . import config, route, sizes

OK = 0
FAILED = 1  # CUPS_BACKEND_FAILED: with printer-error-policy=abort-job the job is dropped, the queue keeps going


def router_name(env):
    uri = env.get("DEVICE_URI", "")
    name = uri.partition(":")[2].strip("/")
    return name or env.get("PRINTER", "")


def submit_command(target, job_options, title, copies, user, path):
    command = ["lp", "-d", target.queue, "-t", title or "Untitled", "-n", str(copies)]
    if user:
        command += ["-U", user]
    for option in route.forwarded_options(job_options) + target.options:
        command += ["-o", option]
    return command + ["--", path]


def backend_main(argv, env, stdin, stderr):
    if len(argv) == 1:
        # CUPS asks every backend for printers it can find: this one finds none.
        return OK
    if len(argv) not in (6, 7):
        print("Usage: %s job-id user title copies options [file]" % argv[0], file=stderr)
        return FAILED
    _, job, user, title, copies, options_text = argv[:6]
    name = router_name(env)
    try:
        router = config.router(name)
    except config.ConfigError as error:
        print("ERROR: %s" % error, file=stderr)
        return FAILED
    job_options = route.parse_options(options_text)

    spool = cropped = None
    try:
        if len(argv) == 7:
            path = argv[6]
        else:
            handle, spool = tempfile.mkstemp(prefix="paper-router-", dir=env.get("TMPDIR"))
            with os.fdopen(handle, "wb") as out:
                shutil.copyfileobj(stdin, out)
            path = spool
        page = route.document_size(path)
        if page is None:
            page = route.option_size(job_options)
        target, how = route.choose(router, page, title)
        if target.crop:
            handle, cropped = tempfile.mkstemp(prefix="paper-router-", suffix=".pdf", dir=env.get("TMPDIR"))
            os.close(handle)
            try:
                if route.crop(path, target.crop, cropped):
                    path = cropped
                    how += ", cropped to %s" % sizes.describe(target.crop)
            except (OSError, subprocess.SubprocessError) as error:
                print("WARNING: Could not crop to %s, sending the whole sheet: %s" % (sizes.describe(target.crop), error), file=stderr)
        command = submit_command(target, job_options, title, copies, user, path)
        result = subprocess.run(command, capture_output=True, text=True, env=_lp_env(env))
        if result.returncode != 0:
            _log("job %s from %s, %r: could not pass it to %s (%s): %s" % (job, user, title, target.queue, how, (result.stderr or result.stdout).strip()))
            print("ERROR: Could not pass job %s to %s (%s): %s" % (job, target.queue, how, (result.stderr or result.stdout).strip()), file=stderr)
            return FAILED
        sent = result.stdout.strip().replace("request id is ", "")
        message = "Sent to %s (%s): %s" % (target.queue, how, sent)
        print("INFO: %s" % message, file=stderr)
        _log("job %s from %s, %r: %s" % (job, user, title, message))
        return OK
    finally:
        for temporary in (spool, cropped):
            if temporary:
                os.unlink(temporary)


def _log(message):
    # CUPS clears a finished job's status message, so where each job went is also kept in the
    # system log: journalctl -t cups-paper-router
    try:
        syslog.openlog("cups-paper-router", 0, syslog.LOG_LPR)
        syslog.syslog(syslog.LOG_INFO, message)
    except OSError:
        pass


def _lp_env(env):
    # lp talks to the local scheduler; keep the backend's own CUPS settings out of its way.
    keep = {key: value for key, value in env.items() if key in ("PATH", "LANG", "LC_ALL", "TMPDIR", "CUPS_SERVER", "CUPS_SERVERROOT", "HOME")}
    keep.setdefault("PATH", "/usr/bin:/bin")
    return keep
