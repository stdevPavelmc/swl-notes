# SPDX-License-Identifier: GPL-3.0-or-later
"""Email drafts with attachments on Windows (Simple MAPI), with a fake MAPISendMailW."""

import ctypes
import sys
import threading

import pytest

from swl_notes.domain import mail, mapi


def _read(message_ptr):
    msg = ctypes.cast(message_ptr, ctypes.POINTER(mapi.MapiMessageW)).contents
    recips = [(msg.lpRecips[i].ulRecipClass, msg.lpRecips[i].lpszName, msg.lpRecips[i].lpszAddress)
              for i in range(msg.nRecipCount)]
    files = [(msg.lpFiles[i].lpszPathName, msg.lpFiles[i].lpszFileName, msg.lpFiles[i].nPosition)
             for i in range(msg.nFileCount)]
    return msg.lpszSubject, msg.lpszNoteText, recips, files


def test_the_draft_carries_recipients_text_and_attachments(tmp_path):
    seen = {}

    def fake(session, ui, message, flags, reserved):
        seen["message"] = _read(message)
        seen["flags"] = flags
        return mapi.SUCCESS_SUCCESS

    rec = tmp_path / "L000001_rec1.flac"
    assert mapi.send_mail(["eng@rri.ro"], "Reception report", "Señal 9 — 73", [rec], call=fake)
    subject, body, recips, files = seen["message"]
    assert (subject, body) == ("Reception report", "Señal 9 — 73")
    assert recips == [(mapi.MAPI_TO, "eng@rri.ro", "SMTP:eng@rri.ro")]
    assert files == [(str(rec.resolve()), "L000001_rec1.flac", mapi.NO_POSITION)]
    assert seen["flags"] == mapi.MAPI_LOGON_UI | mapi.MAPI_DIALOG  # the user sees and sends it


def test_no_recipient_and_no_files():
    seen = {}

    def fake(session, ui, message, flags, reserved):
        seen["message"] = _read(message)
        return mapi.SUCCESS_SUCCESS

    assert mapi.send_mail([], "S", "B", [], call=fake)
    assert seen["message"] == ("S", "B", [], [])


@pytest.mark.parametrize(("code", "opened"), [(mapi.SUCCESS_SUCCESS, True), (mapi.MAPI_USER_ABORT, True),
                                              (2, False), (3, False)])
def test_result_codes(code, opened):
    assert mapi.send_mail([], "S", "B", [], call=lambda *a: code) is opened


def test_a_draft_still_open_counts_as_opened():
    release = threading.Event()
    assert mapi.send_mail([], "S", "B", [], call=lambda *a: release.wait(5) and 0, wait_s=0.1)  # Outlook
    release.set()


@pytest.mark.skipif(sys.platform == "win32", reason="Simple MAPI exists on Windows")
def test_no_mapi_outside_windows():
    assert mapi.send_mail(["a@x.org"], "S", "B", []) is False


def test_compose_uses_mapi_first(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(mail, "SEND_MAPI", lambda *a: calls.append(a) or True)
    how = mail.compose(["a@x.org"], "S", "B", [tmp_path / "r.flac"], start=lambda argv: True,
                       open_url=lambda url: True, which=lambda _: "/usr/bin/xdg-email")
    assert how == "mapi" and calls[0][0] == ["a@x.org"]
    monkeypatch.setattr(mail, "SEND_MAPI", lambda *a: False)  # no MAPI mail program: mailto
    assert mail.compose([], "S", "B", [], start=lambda argv: True, open_url=lambda url: True,
                        which=lambda _: None) == "mailto"
