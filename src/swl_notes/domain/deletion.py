# SPDX-License-Identifier: GPL-3.0-or-later
"""Deleting from the tree (IDEA.md §5.4).

``plan_*`` computes exactly what would go (to list it in the confirmation dialog);
``execute`` deletes the rows and then moves the media files to the system trash.
A session left without listenings by a deletion is deleted too.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from swl_notes.db.store import Store


@dataclass
class DeletionPlan:
    session_ids: list[int] = field(default_factory=list)  # sessions that disappear entirely
    listening_ids: list[int] = field(default_factory=list)
    attachment_ids: list[int] = field(default_factory=list)
    recordings: list[str] = field(default_factory=list)  # relative paths
    images: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)  # other attached documents

    @property
    def empty(self) -> bool:
        return not (self.session_ids or self.listening_ids or self.attachment_ids)

    def summary(self) -> dict[str, int]:
        return {
            "sessions": len(self.session_ids),
            "listenings": len(self.listening_ids),
            "recordings": len(self.recordings),
            "images": len(self.images),
            "files": len(self.files),
        }


@dataclass
class DeletionResult:
    summary: dict[str, int]
    not_trashed: list[str]  # files that could not be moved to the trash (left in place)


def qt_move_to_trash(path: Path) -> bool:
    """Move a file to the desktop trash with Qt (freedesktop.org trash on Linux, Recycle Bin on Windows)."""
    from PySide6.QtCore import QFile

    return bool(QFile.moveToTrash(str(path)))


class DeletionService:
    def __init__(self, store: Store, data_dir: Path, trash: Callable[[Path], bool] = qt_move_to_trash) -> None:
        self.store = store
        self.data_dir = Path(data_dir)
        self.trash = trash

    # -- planning ---------------------------------------------------------------
    def _plan(self, listening_where: str, params: tuple, session_where: str | None = None,
              session_params: tuple = ()) -> DeletionPlan:
        conn = self.store.conn
        plan = DeletionPlan()
        rows = conn.execute(f"SELECT id, session_id FROM listening WHERE {listening_where}", params).fetchall()
        plan.listening_ids = [r["id"] for r in rows]
        touched = {r["session_id"] for r in rows}
        if session_where:
            touched |= {r["id"] for r in conn.execute(f"SELECT id FROM session WHERE {session_where}", session_params)}
        doomed = set(plan.listening_ids)
        for sid in sorted(touched):
            remaining = conn.execute("SELECT id FROM listening WHERE session_id = ?", (sid,)).fetchall()
            if all(r["id"] in doomed for r in remaining):
                plan.session_ids.append(sid)
        if plan.listening_ids:
            marks = ",".join("?" * len(plan.listening_ids))
            for r in conn.execute(
                f"SELECT id, kind, rel_path FROM attachment WHERE listening_id IN ({marks}) ORDER BY id",
                plan.listening_ids,
            ):
                self._add_attachment(plan, r)
        return plan

    @staticmethod
    def _add_attachment(plan: DeletionPlan, row) -> None:
        plan.attachment_ids.append(row["id"])
        target = {"audio": plan.recordings, "image": plan.images}.get(row["kind"], plan.files)
        target.append(row["rel_path"])

    def plan_year(self, year: int) -> DeletionPlan:
        return self._plan(
            "session_id IN (SELECT id FROM session WHERE substr(started_utc, 1, 4) = ?)", (f"{year:04d}",),
            "substr(started_utc, 1, 4) = ?", (f"{year:04d}",),
        )

    def plan_month(self, year: int, month: int) -> DeletionPlan:
        key = f"{year:04d}-{month:02d}"
        return self._plan(
            "session_id IN (SELECT id FROM session WHERE substr(started_utc, 1, 7) = ?)", (key,),
            "substr(started_utc, 1, 7) = ?", (key,),
        )

    def plan_session(self, session_id: int) -> DeletionPlan:
        return self._plan("session_id = ?", (session_id,), "id = ?", (session_id,))

    def plan_band(self, session_id: int, band_code: str) -> DeletionPlan:
        return self._plan("session_id = ? AND band = ?", (session_id, band_code))

    def plan_listening(self, listening_id: int) -> DeletionPlan:
        return self._plan("id = ?", (listening_id,))

    def plan_attachment(self, attachment_id: int) -> DeletionPlan:
        plan = DeletionPlan()
        row = self.store.conn.execute("SELECT id, kind, rel_path FROM attachment WHERE id = ?", (attachment_id,)).fetchone()
        if row:
            self._add_attachment(plan, row)
        return plan

    # -- execution ----------------------------------------------------------------
    def execute(self, plan: DeletionPlan) -> DeletionResult:
        conn = self.store.conn
        with self.store.transaction():
            for table, ids in (("attachment", plan.attachment_ids), ("listening", plan.listening_ids),
                               ("session", plan.session_ids)):
                if ids:
                    marks = ",".join("?" * len(ids))
                    conn.execute(f"DELETE FROM {table} WHERE id IN ({marks})", ids)
        # Files go after the commit: a failed trash never leaves rows pointing at missing files.
        not_trashed = []
        for rel in plan.recordings + plan.images + plan.files:
            path = self.data_dir / rel
            if not path.exists():
                continue
            try:
                ok = self.trash(path)
            except OSError:
                ok = False
            if not ok:
                not_trashed.append(rel)
        return DeletionResult(plan.summary(), not_trashed)
