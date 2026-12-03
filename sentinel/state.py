"""Sentinel presence state machine.

PURE LOGIC. No camera, no lock, no I/O. Testable with pytest.

Phase 1 semantics:
  - "face_present" means ANY face in frame (Phase 2 adds owner-vs-stranger).
  - The machine requests a lock when NO face has been visible for
    `lock_grace_seconds` continuously.
  - It never requests unlock (Phase 2).

States: OWNER_PRESENT, OWNER_ABSENT, LOCKED_EMPTY, LOCKED_STRANGER.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class State(Enum):
    OWNER_PRESENT = "owner_present"
    OWNER_ABSENT = "owner_absent"
    LOCKED_EMPTY = "locked_empty"
    LOCKED_STRANGER = "locked_stranger"


class Action(Enum):
    NONE = "none"
    REQUEST_LOCK = "request_lock"


@dataclass
class StateMachine:
    """Presence state machine. Feed observations, receive actions."""

    lock_grace_seconds: float = 5.0
    lock_grace_stranger_seconds: float = 0.0
    lock_grace_max_seconds: float = 10.0
    dry_run: bool = True

    def __post_init__(self) -> None:
        self._state = State.OWNER_PRESENT
        self._absent_started_at: float | None = None
        self._lock_requested = False

    @property
    def state(self) -> State:
        return self._state

    def observe(self, now: float, *, face_present: bool) -> Action:
        """Feed one observation at monotonic time `now` (seconds)."""
        if face_present:
            self._absent_started_at = None
            self._lock_requested = False
            if self._state is State.OWNER_ABSENT:
                self._state = State.OWNER_PRESENT
            return Action.NONE

        if self._state in (State.LOCKED_EMPTY, State.LOCKED_STRANGER):
            return Action.NONE

        if self._state is State.OWNER_PRESENT:
            self._state = State.OWNER_ABSENT
            self._absent_started_at = now
            return Action.NONE

        if self._absent_started_at is None:
            self._absent_started_at = now
            return Action.NONE

        elapsed = now - self._absent_started_at
        if elapsed >= self.lock_grace_seconds and not self._lock_requested:
            self._lock_requested = True
            return Action.REQUEST_LOCK
        return Action.NONE

    def confirm_lock(self) -> None:
        self._state = State.LOCKED_EMPTY
        self._lock_requested = False

    def reset(self) -> None:
        self._state = State.OWNER_PRESENT
        self._absent_started_at = None
        self._lock_requested = False
