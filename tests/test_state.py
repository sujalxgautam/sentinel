"""Unit tests for the Phase 2 presence state machine."""

from __future__ import annotations

from sentinel.state import Action, State, StateMachine


def make(**kw) -> StateMachine:
    defaults = dict(
        lock_grace_seconds=5.0,
        unlock_confirm_seconds=1.5,
        dry_run=True,
    )
    defaults.update(kw)
    return StateMachine(**defaults)


# ---------------------------------------------------------------------------
# Phase 1 behaviour still holds: lock on absence
# ---------------------------------------------------------------------------
def test_starts_present():
    assert make().state is State.OWNER_PRESENT


def test_owner_present_stays_present():
    sm = make()
    for t in (0.0, 0.5, 1.0):
        assert sm.observe(t, face_present=True, verdict="owner") is Action.NONE
    assert sm.state is State.OWNER_PRESENT


def test_no_face_starts_absence_timer():
    sm = make()
    assert sm.observe(0.0, face_present=False, verdict="no_face") is Action.NONE
    assert sm.state is State.OWNER_ABSENT


def test_lock_at_grace():
    sm = make(lock_grace_seconds=5.0)
    sm.observe(0.0, face_present=False)
    assert sm.observe(4.9, face_present=False) is Action.NONE
    assert sm.observe(5.0, face_present=False) is Action.REQUEST_LOCK


def test_stranger_while_unlocked_does_not_prevent_lock():
    """A stranger when owner is absent is still 'owner absent' -> lock."""
    sm = make(lock_grace_seconds=5.0)
    sm.observe(0.0, face_present=False)
    assert sm.observe(3.0, face_present=True, verdict="stranger") is Action.NONE
    assert sm.observe(5.0, face_present=True, verdict="stranger") is Action.REQUEST_LOCK


# ---------------------------------------------------------------------------
# Phase 2: unlock on owner return
# ---------------------------------------------------------------------------
def test_owner_return_triggers_unlock_after_confirm():
    sm = make(lock_grace_seconds=5.0, unlock_confirm_seconds=1.5)
    sm.observe(0.0, face_present=False)
    sm.observe(5.0, face_present=False)
    sm.confirm_lock()
    assert sm.state is State.LOCKED_EMPTY

    # owner appears — first frame just switches to LOCKED_OWNER
    assert sm.observe(6.0, face_present=True, verdict="owner") is Action.NONE
    assert sm.state is State.LOCKED_OWNER
    # 1.0s of continuous owner -> still waiting
    assert sm.observe(7.0, face_present=True, verdict="owner") is Action.NONE
    # 1.5s continuous -> request unlock
    assert sm.observe(7.5, face_present=True, verdict="owner") is Action.REQUEST_UNLOCK


def test_owner_flicker_resets_unlock_confirm():
    sm = make(lock_grace_seconds=5.0, unlock_confirm_seconds=1.5)
    sm.observe(0.0, face_present=False)
    sm.observe(5.0, face_present=False)
    sm.confirm_lock()

    sm.observe(6.0, face_present=True, verdict="owner")
    # owner disappears briefly -> back to LOCKED_EMPTY
    sm.observe(6.5, face_present=False, verdict="no_face")
    assert sm.state is State.LOCKED_EMPTY
    # owner appears again -> timer restarts, no unlock yet
    sm.observe(7.0, face_present=True, verdict="owner")
    assert sm.observe(7.5, face_present=True, verdict="owner") is Action.NONE


def test_stranger_never_unlocks():
    sm = make(lock_grace_seconds=5.0, unlock_confirm_seconds=1.5)
    sm.observe(0.0, face_present=False)
    sm.observe(5.0, face_present=False)
    sm.confirm_lock()
    for t in (6.0, 10.0, 30.0):
        assert sm.observe(t, face_present=True, verdict="stranger") is Action.NONE
    assert sm.state is State.LOCKED_STRANGER


def test_owner_wins_over_stranger_in_frame():
    """Owner + stranger both in frame while locked -> owner wins -> unlock."""
    sm = make(lock_grace_seconds=5.0, unlock_confirm_seconds=1.5)
    sm.observe(0.0, face_present=False)
    sm.observe(5.0, face_present=False)
    sm.confirm_lock()

    sm.observe(6.0, face_present=True, verdict="stranger")
    assert sm.state is State.LOCKED_STRANGER
    # owner reappears (daemon classifies the largest face as owner)
    assert sm.observe(7.0, face_present=True, verdict="owner") is Action.NONE
    assert sm.state is State.LOCKED_OWNER
    assert sm.observe(8.5, face_present=True, verdict="owner") is Action.REQUEST_UNLOCK


def test_uncertain_while_locked_does_not_unlock():
    sm = make(lock_grace_seconds=5.0, unlock_confirm_seconds=1.5)
    sm.observe(0.0, face_present=False)
    sm.observe(5.0, face_present=False)
    sm.confirm_lock()
    for t in (6.0, 7.0, 8.0):
        assert sm.observe(t, face_present=True, verdict="uncertain") is Action.NONE


def test_unlock_requested_only_once():
    sm = make(lock_grace_seconds=5.0, unlock_confirm_seconds=1.5)
    sm.observe(0.0, face_present=False)
    sm.observe(5.0, face_present=False)
    sm.confirm_lock()
    sm.observe(6.0, face_present=True, verdict="owner")
    assert sm.observe(7.5, face_present=True, verdict="owner") is Action.REQUEST_UNLOCK
    assert sm.observe(8.0, face_present=True, verdict="owner") is Action.NONE


def test_confirm_unlock_returns_to_present():
    sm = make(lock_grace_seconds=5.0, unlock_confirm_seconds=1.5)
    sm.observe(0.0, face_present=False)
    sm.observe(5.0, face_present=False)
    sm.confirm_lock()
    sm.observe(6.0, face_present=True, verdict="owner")
    sm.observe(7.5, face_present=True, verdict="owner")
    sm.confirm_unlock()
    assert sm.state is State.OWNER_PRESENT


def test_reset_returns_to_initial():
    sm = make()
    sm.observe(0.0, face_present=False)
    sm.observe(5.0, face_present=False)
    sm.confirm_lock()
    sm.reset()
    assert sm.state is State.OWNER_PRESENT
