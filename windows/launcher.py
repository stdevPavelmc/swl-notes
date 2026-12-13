# SPDX-License-Identifier: GPL-3.0-or-later
"""Entry point of the frozen Windows build (PyInstaller)."""

import sys

from swl_notes.app import main

if __name__ == "__main__":
    sys.exit(main())
