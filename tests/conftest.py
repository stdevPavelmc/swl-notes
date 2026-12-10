# SPDX-License-Identifier: GPL-3.0-or-later
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))  # test helpers such as fake_ft991

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def qapp():
    from swl_notes.app import create_application

    return create_application(["swl-notes-tests"])


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests never reach eibispace.de: the default download answers like a machine without network."""
    from swl_notes.eibi import updater

    monkeypatch.setattr(updater, "http_fetch", lambda *a, **k: updater.Response(0, error="no network in tests"))
