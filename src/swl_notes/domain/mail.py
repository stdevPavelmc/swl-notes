"""Open a new email in the user's mail program (IDEA.md §4.14). Nothing is sent by SWL Notes.

``xdg-email`` (xdg-utils) opens the default mail program with the attachments (Thunderbird,
Evolution, KMail…). Without it, a ``mailto:`` link opens a draft with the text only.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote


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
    """Open the draft; returns how: ``"xdg-email"``, ``"mailto"`` or ``""`` (nothing worked)."""
    which = which or shutil.which
    if which("xdg-email") and start(xdg_email_argv(to, subject, body, files)):
        return "xdg-email"
    if open_url(mailto_url(to, subject, body)):
        return "mailto"
    return ""
