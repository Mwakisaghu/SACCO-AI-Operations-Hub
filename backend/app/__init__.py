"""SACCO AI Operations Hub — backend package."""

__version__ = "1.1.0-rc.1"

import sys as _sys

# Supported Python: 3.12 to 3.14 (tested on 3.12 and 3.13). Every pinned package has Windows,
# Linux and macOS wheels for these. Python 3.15 is too new: pandas and others have no builds for it yet.
if not ((3, 12) <= _sys.version_info[:2] <= (3, 14)):
    raise RuntimeError(
        f"Python {_sys.version.split()[0]} is not supported. Use Python 3.12, 3.13 or 3.14 "
        "(recommended: 3.13). On Windows: install it alongside your current version, then recreate the "
        "virtual environment with: py -3.13 -m venv .venv")
