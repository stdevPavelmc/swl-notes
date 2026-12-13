"""Open a new email in the user's mail program (IDEA.md §4.14). Nothing is sent by SWL Notes.

Windows: Simple MAPI opens the draft with the attachments in the default mail program (Outlook,
Thunderbird…; see mapi.py). Linux: ``xdg-email`` (xdg-utils) does the same (Thunderbird,
Evolution, KMail…). Without either, a ``mailto:`` link opens a draft with the text only.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

from swl_notes import system

# Windows: the Simple MAPI draft (domain/mapi.py); None elsewhere. Tests may replace it.
SEND_MAPI: Callable[[list[str], str, str, list[Path]], bool] | None = None
if system.IS_WINDOWS:
    from swl_notes.domain.mapi import send_mail as SEND_MAPI  # noqa: N811


def xdg_email_argv(to: list[str], subject: str, body: str, files: list[Path]) -> list[str]:
    argv = ["xdg-email", "--utf8", "--subject", subject, "--body", body]
    for f in files:
        argv += ["--attach", str(Path(f).resolve())]
    return argv + list(to)


def mailto_url(to: list[str], subject: str, body: str) -> str:
    query = f"subject={quote(subject)}&body={quote(body)}"
    return f"mailto:{','.join(quote(t, safe='@') for t in to)}?{query}"


def compose(to: list[str], subject: str, body: str, files: list[Path],
            start: Callable[[list[str]], bool], open_url: Callable[[str], bool],
            which: Callable[[str], str | None] | None = None) -> str:
    """Open the draft; returns how: ``"mapi"``, ``"xdg-email"``, ``"mailto"`` or ``""`` (nothing worked)."""
    which = which or shutil.which
    if SEND_MAPI is not None and SEND_MAPI(to, subject, body, files):
        return "mapi"
    if which("xdg-email") and start(xdg_email_argv(to, subject, body, files)):
        return "xdg-email"
    if open_url(mailto_url(to, subject, body)):
        return "mailto"
    return ""
