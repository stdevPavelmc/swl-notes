# SPDX-License-Identifier: GPL-3.0-or-later
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def qapp():
    from swl_notes.app import create_application

    return create_application(["swl-notes-tests"])
