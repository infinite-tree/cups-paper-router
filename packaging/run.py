"""Starts cups-paper-router from the Debian package."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cups_paper_router.__main__ import main  # noqa: E402

sys.exit(main())
