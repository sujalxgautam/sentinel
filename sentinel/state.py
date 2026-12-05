"""Sentinel presence state machine (Phase 2 + startup grace).

PURE LOGIC. No camera, no lock, no I/O. Testable with pytest.

Inputs per observation:
  - now: monotonic seconds
  - face_present: any face in frame?
  - verdict: "owner" | "stranger" | "uncertain" | "no_face"

Outputs (Action): NONE | REQUEST_LOCK | REQUEST_UNLOCK

States:
  OWNER_PRESENT    owner visible, not locked
  OWNER_ABSENT     no owner while not locked, absence timer running
  LOCKED_EMPTY     locked, no face
  LOCKED_OWNER     locked, owner seen, waiting for confirm window
  LOCKED_STRANGER  locked, stranger seen

Rules:
  - Startup grace: for the first `startup_grace_seconds` after construction,
    the machine reports NONE regardless of face state. Gives the owner time
    to face the camera after a daemon restart.
  - Lock when owner absent for lock_grace_seconds (default 30).
  - Owner returns (continuously recognized for unlock_confirm_seconds) -> unlock.
  - Stranger while locked -> never unlock.
  - Owner + stranger both in frame -> owner wins -> unlock.
  - Uncertain while not locked -> treated as absent (timer continues).
  - Uncertain while locked -> treated as stranger (no unlock).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class State(Enum):
    OWNER_PRESENT = "owner_present"
    OWNER_ABSENT = "owner_absent"
    LOCKED_EMPTY = "locked_empty"
    LOCKED_OWNER = "locked_owner"
    LOCKED_STRANGER = "locked_stranger"


class Action(Enum):
    NONE = "none"
    REQUEST_LOCK = "request_lock"
    REQUEST_UNLOCK = "request_unlock"


@dataclass
class StateMachine:
    lock_grace_seconds: float = 30.0
    unlock_confirm_seconds: float = 1.5
    startup_grace_seconds: float = 30.0
    dry_run: bool = True

    def __post_init__(self) -> None:
        self._state = State.OWNER_PRESENT
        self._absent_started_at: float | None = None
        self._owner_seen_started_at: float | None = None
        self._lock_requested = False
        self._unlock_requested = False
        self._started_at: float | None = None  # set on first observe()

    @property
    def state(self) -> State:
        return self._state

    def observe(
        self,
        now: float,
        *,
        face_present: bool,
        verdict: str = "no_face",
    ) -> Action:
        # Stamp startup time on first observation.
        if self._started_at is None:
            self._started_at = now

        # Startup grace: do nothing until it elapses.
        if (now - self._started_at) < self.startup_grace_seconds:
            if face_present and verdict == "owner":
                self._state = State.OWNER_PRESENT
            return Action.NONE

        # ------------------------------------------------------------------
        # If not locked: owner absent -> lock after grace.
        # ------------------------------------------------------------------
        if self._state in (State.OWNER_PRESENT, State.OWNER_ABSENT):
            if face_present and verdict == "owner":
                self._state = State.OWNER_PRESENT
                self._absent_started_at = None
                self._lock_requested = False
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

        # ------------------------------------------------------------------
        # If locked: only owner (with confirm window) unlocks.
        # ------------------------------------------------------------------
        if self._state in (State.LOCKED_EMPTY, State.LOCKED_OWNER, State.LOCKED_STRANGER):
            if verdict == "owner":
                if self._state is not State.LOCKED_OWNER:
                    self._state = State.LOCKED_OWNER
                    self._owner_seen_started_at = now
                    self._unlock_requested = False
                    return Action.NONE
                if self._owner_seen_started_at is None:
                    self._owner_seen_started_at = now
                    return Action.NONE
                seen_for = now - self._owner_seen_started_at
                if seen_for >= self.unlock_confirm_seconds and not self._unlock_requested:
                    self._unlock_requested = True
                    return Action.REQUEST_UNLOCK
                return Action.NONE

            if verdict == "stranger":
                self._state = State.LOCKED_STRANGER
                self._owner_seen_started_at = None
                return Action.NONE

            self._state = State.LOCKED_EMPTY
            self._owner_seen_started_at = None
            return Action.NONE

        return Action.NONE

    def confirm_lock(self) -> None:
        self._state = State.LOCKED_EMPTY
        self._lock_requested = False
        self._owner_seen_started_at = None

    def confirm_unlock(self) -> None:
        self._state = State.OWNER_PRESENT
        self._unlock_requested = False
        self._absent_started_at = None
        self._owner_seen_started_at = None

    def reset(self) -> None:
        self.__post_init__()
