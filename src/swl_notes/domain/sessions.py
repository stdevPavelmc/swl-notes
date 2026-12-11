# SPDX-License-Identifier: GPL-3.0-or-later
"""Automatic sessions (IDEA.md §5.1).

A session groups consecutive listenings with no gap longer than ``gap`` (30 min by default)
and may span several bands. It belongs to the UTC day and month in which it **started**, even
if it continues past midnight.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from swl_notes.db.store import Session, Store
from swl_notes.domain.formats import utc_now

DEFAULT_GAP = timedelta(minutes=30)
MERGE_GAP = timedelta(hours=1)  # an interrupted session can be joined back up to 1 h later
PREVIOUS, NEXT = "previous", "next"
NO_NEIGHBOUR, TOO_FAR, OTHER_LOCATION = "none", "gap", "location"
WARNING_BEFORE_CLOSE = timedelta(minutes=5)


@dataclass(frozen=True)
class SessionStatus:
    session: Session
    last_activity: datetime
    active: bool
    closes_at: datetime  # after this moment, the next listening opens a new session

    def closing_soon(self, now: datetime) -> bool:
        """True in the last 5 minutes before the session closes (mode strip turns amber)."""
        return self.active and self.closes_at - now <= WARNING_BEFORE_CLOSE


@dataclass(frozen=True)
class SaveResult:
    listening_id: int
    session_id: int
    new_session: bool


@dataclass(frozen=True)
class Equipment:
    """What is selected in the panel; a new session is created with it."""

    location_id: int | None = None
    radio_id: int | None = None
    antenna_id: int | None = None
    audio_input: str | None = None


def is_active(last_activity: datetime, now: datetime, gap: timedelta = DEFAULT_GAP) -> bool:
    return now - last_activity <= gap


class SessionService:
    def __init__(self, store: Store, clock=utc_now) -> None:
        self.store = store
        self.clock = clock

    @property
    def gap(self) -> timedelta:
        return timedelta(minutes=self.store.get_int_setting("session_gap_minutes", 30))

    def status(self, now: datetime | None = None) -> SessionStatus | None:
        """State of the most recent session (active or not); None if there are no sessions."""
        now = now or self.clock()
        latest = self.store.latest_session_with_activity()
        if latest is None:
            return None
        session, activity = latest
        return SessionStatus(session, activity, is_active(activity, now, self.gap), activity + self.gap)

    def active_session(self, now: datetime | None = None) -> Session | None:
        st = self.status(now)
        return st.session if st and st.active else None

    def force_new_session(self, equipment: Equipment, now: datetime | None = None) -> int:
        """＋ / Ctrl+N: start a session now even if another one is still active."""
        return self.store.create_session(
            now or self.clock(), equipment.location_id, equipment.radio_id, equipment.antenna_id,
            equipment.audio_input, forced=True,
        )

    def save_new_listening(
        self, freq_hz: int, equipment: Equipment, now: datetime | None = None, **values
    ) -> SaveResult:
        """Save from *New listening* or *Viewing*: join the active session or open a new one."""
        now = now or self.clock()
        values.setdefault("radio_id", equipment.radio_id)
        values.setdefault("antenna_id", equipment.antenna_id)
        with self.store.transaction():
            session = self.active_session(now)
            created = session is None
            session_id = (
                self.store.create_session(now, equipment.location_id, equipment.radio_id,
                                          equipment.antenna_id, equipment.audio_input)
                if created else session.id
            )
            listening_id = self.store.add_listening(session_id, now, freq_hz, **values)
        return SaveResult(listening_id, session_id, created)

    def edit_listening(self, listening_id: int, now: datetime | None = None, **values) -> None:
        """Save from *Editing*: the listening keeps its session and does not reactivate it."""
        self.store.update_listening(listening_id, now or self.clock(), **values)

    def cleanup_on_exit(self) -> int:
        """Forced sessions left without listenings are removed when the app closes."""
        return self.store.delete_empty_forced_sessions()


@dataclass(frozen=True)
class MergeOption:
    """Whether a session can be merged with its previous or next session, and why not."""

    session_id: int
    direction: str  # PREVIOUS / NEXT
    other: Session | None
    gap: timedelta | None  # from the end (last listening) of the earlier to the start of the later
    problem: str | None  # None = possible; NO_NEIGHBOUR, TOO_FAR or OTHER_LOCATION

    @property
    def possible(self) -> bool:
        return self.problem is None

    @property
    def earlier_id(self) -> int:
        return self.other.id if self.direction == PREVIOUS else self.session_id

    @property
    def later_id(self) -> int:
        return self.session_id if self.direction == PREVIOUS else self.other.id


def merge_option(store: Store, session_id: int, direction: str) -> MergeOption:
    sessions = store.sessions()  # by start time
    index = next(i for i, s in enumerate(sessions) if s.id == session_id)
    other_index = index - 1 if direction == PREVIOUS else index + 1
    if not 0 <= other_index < len(sessions):
        return MergeOption(session_id, direction, None, None, NO_NEIGHBOUR)
    me, other = sessions[index], sessions[other_index]
    earlier, later = (other, me) if direction == PREVIOUS else (me, other)
    _, end, _ = store.session_span(earlier.id)
    gap = max(later.started_utc - end, timedelta(0))
    if gap > MERGE_GAP:
        problem = TOO_FAR
    elif earlier.location_id != later.location_id:
        problem = OTHER_LOCATION
    else:
        problem = None
    return MergeOption(session_id, direction, other, gap, problem)


def merge_sessions(store: Store, option: MergeOption) -> int:
    """The later session's listenings go to the earlier one, which keeps its start; returns the kept id."""
    if not option.possible:
        raise ValueError(f"these sessions cannot be merged: {option.problem}")
    store.merge_sessions(option.earlier_id, option.later_id)
    return option.earlier_id
