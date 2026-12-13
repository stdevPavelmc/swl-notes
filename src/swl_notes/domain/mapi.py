# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a new email with attachments in the Windows mail program (Simple MAPI).

``MAPISendMailW`` (mapi32.dll) hands the draft to the default mail program — Outlook, Thunderbird,
eM Client… — which shows it to the user. Nothing is sent by SWL Notes (IDEA.md §4.14). Without a
MAPI mail program the call fails and the caller falls back to a ``mailto:`` link.
"""

from __future__ import annotations

import ctypes
import threading
from collections.abc import Callable
from pathlib import Path

MAPI_TO = 1
MAPI_LOGON_UI = 0x1
MAPI_DIALOG = 0x8
SUCCESS_SUCCESS = 0
MAPI_USER_ABORT = 1  # the user closed the draft: it did open
NO_POSITION = 0xFFFFFFFF  # attachments are not placed inside the text
# Outlook keeps the call open until its draft window closes; Thunderbird returns at once. After
# this long without an error the draft is taken as open.
OPEN_WAIT_S = 3.0


class MapiRecipDescW(ctypes.Structure):
    _fields_ = [("ulReserved", ctypes.c_ulong), ("ulRecipClass", ctypes.c_ulong),
                ("lpszName", ctypes.c_wchar_p), ("lpszAddress", ctypes.c_wchar_p),
                ("ulEIDSize", ctypes.c_ulong), ("lpEntryID", ctypes.c_void_p)]


class MapiFileDescW(ctypes.Structure):
    _fields_ = [("ulReserved", ctypes.c_ulong), ("flFlags", ctypes.c_ulong), ("nPosition", ctypes.c_ulong),
                ("lpszPathName", ctypes.c_wchar_p), ("lpszFileName", ctypes.c_wchar_p),
                ("lpFileType", ctypes.c_void_p)]


class MapiMessageW(ctypes.Structure):
    _fields_ = [("ulReserved", ctypes.c_ulong), ("lpszSubject", ctypes.c_wchar_p),
                ("lpszNoteText", ctypes.c_wchar_p), ("lpszMessageType", ctypes.c_wchar_p),
                ("lpszDateReceived", ctypes.c_wchar_p), ("lpszConversationID", ctypes.c_wchar_p),
                ("flFlags", ctypes.c_ulong), ("lpOriginator", ctypes.POINTER(MapiRecipDescW)),
                ("nRecipCount", ctypes.c_ulong), ("lpRecips", ctypes.POINTER(MapiRecipDescW)),
                ("nFileCount", ctypes.c_ulong), ("lpFiles", ctypes.POINTER(MapiFileDescW))]


def build_message(to: list[str], subject: str, body: str, files: list[Path]) -> tuple[MapiMessageW, list]:
    """The MAPI message, plus the arrays it points to (keep them alive while it is used)."""
    recips = (MapiRecipDescW * max(len(to), 1))()
    for i, address in enumerate(to):
        recips[i] = MapiRecipDescW(0, MAPI_TO, address, f"SMTP:{address}", 0, None)
    attach = (MapiFileDescW * max(len(files), 1))()
    for i, f in enumerate(files):
        path = Path(f).resolve()
        attach[i] = MapiFileDescW(0, 0, NO_POSITION, str(path), path.name, None)
    message = MapiMessageW(0, subject, body, None, None, None, 0, None,
                           len(to), recips if to else None, len(files), attach if files else None)
    return message, [recips, attach]


def _mapi_send_mail() -> Callable[..., int]:
    function = ctypes.WinDLL("mapi32.dll").MAPISendMailW  # type: ignore[attr-defined]
    function.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(MapiMessageW), ctypes.c_ulong,
                         ctypes.c_ulong]
    function.restype = ctypes.c_ulong
    return function


def send_mail(to: list[str], subject: str, body: str, files: list[Path],
              call: Callable[..., int] | None = None, wait_s: float = OPEN_WAIT_S) -> bool:
    """Show the draft in the mail program. True when it opened (or is still opening)."""
    try:
        call = call or _mapi_send_mail()
    except (AttributeError, OSError):  # not Windows, or no Simple MAPI
        return False
    message, keep = build_message(to, subject, body, files)
    result: list[int] = []

    def worker() -> None:
        try:
            result.append(int(call(None, None, ctypes.byref(message), MAPI_LOGON_UI | MAPI_DIALOG, 0)))
        except OSError:
            result.append(-1)
        finally:
            keep.clear()  # the arrays may go once the mail program has the message

    keep.append(message)
    thread = threading.Thread(target=worker, name="mapi-send-mail", daemon=True)
    thread.start()
    thread.join(wait_s)
    if not result:
        return True  # still open: Outlook's draft window is showing
    return result[0] in (SUCCESS_SUCCESS, MAPI_USER_ABORT)
