"""Unit tests for the presence state machine (with startup grace)."""

from __future__ import annotations

from sentinel.state import Action, State, StateMachine


def make(**kw) -> StateMachine:
    defaults = dict(
        lock_grace_seconds=30.0,
        unlock_confirm_seconds=1.5,
        startup_grace_seconds=30.0,
        dry_run=True,
    )
    defaults.update(kw)
    return StateMachine(**defaults)


# ---------------------------------------------------------------------------
# Startup grace
# ---------------------------------------------------------------------------
def test_startup_grace_prevents_lock_immediately():
    sm = make(lock_grace_seconds=30.0, startup_grace_seconds=30.0)
    # For the first 30s after start, no lock even with no face at all.
    for t in (0.0, 5.0, 15.0, 29.9):
        assert sm.observe(t, face_present=False) is Action.NONE


def test_startup_grace_elapses_then_absence_timer_starts():
    sm = make(lock_grace_seconds=30.0, startup_grace_seconds=10.0)
    # In grace window: nothing.
    assert sm.observe(0.0, face_present=False) is Action.NONE
    assert sm.observe(9.9, face_present=False) is Action.NONE
    # Grace elapses at t=10; absence timer starts.
    assert sm.observe(10.0, face_present=False) is Action.NONE
    assert sm.state is State.OWNER_ABSENT
    # 30s absence -> lock at t=40.
    assert sm.observe(39.9, face_present=False) is Action.NONE
    assert sm.observe(40.0, face_present=False) is Action.REQUEST_LOCK


def test_owner_during_startup_grace_keeps_present():
    sm = make(startup_grace_seconds=10.0)
    assert sm.observe(0.0, face_present=True, verdict="owner") is Action.NONE
    assert sm.state is State.OWNER_PRESENT


# ---------------------------------------------------------------------------
# Absence lock
# ---------------------------------------------------------------------------
def test_starts_present():
    assert make().state is State.OWNER_PRESENT


def test_owner_present_stays_present():
    sm = make(startup_grace_seconds=0.0)
    for t in (0.0, 0.5, 1.0):
        assert sm.observe(t, face_present=True, verdict="owner") is Action.NONE
    assert sm.state is State.OWNER_PRESENT


def test_no_face_starts_absence_timer():
    sm = make(lock_grace_seconds=30.0, startup_grace_seconds=0.0)
    assert sm.observe(0.0, face_present=False) is Action.NONE
    assert sm.state is State.OWNER_ABSENT


def test_lock_at_grace():
    sm = make(lock_grace_seconds=30.0, startup_grace_seconds=0.0)
    sm.observe(0.0, face_present=False)
    assert sm.observe(29.9, face_present=False) is Action.NONE
    assert sm.observe(30.0, face_present=False) is Action.REQUEST_LOCK


def test_stranger_while_unlocked_does_not_prevent_lock():
    sm = make(lock_grace_seconds=30.0, startup_grace_seconds=0.0)
    sm.observe(0.0, face_present=False)
    assert sm.observe(15.0, face_present=True, verdict="stranger") is Action.NONE
    assert sm.observe(30.0, face_present=True, verdict="stranger") is Action.REQUEST_LOCK


# ---------------------------------------------------------------------------
# Unlock
# ---------------------------------------------------------------------------
def _locked_sm(**kw) -> StateMachine:
    sm = make(startup_grace_seconds=0.0, **kw)
    sm.observe(0.0, face_present=False)
    sm.observe(sm.lock_grace_seconds, face_present=False)
    sm.confirm_lock()
    return sm


def test_owner_return_triggers_unlock_after_confirm():
    sm = _locked_sm()
    assert sm.state is State.LOCKED_EMPTY
    assert sm.observe(31.0, face_present=True, verdict="owner") is Action.NONE
    assert sm.state is State.LOCKED_OWNER
    assert sm.observe(32.0, face_present=True, verdict="owner") is Action.NONE
    assert sm.observe(32.5, face_present=True, verdict="owner") is Action.REQUEST_UNLOCK


def test_owner_flicker_resets_unlock_confirm():
    sm = _locked_sm()
    sm.observe(31.0, face_present=True, verdict="owner")
    sm.observe(31.5, face_present=False, verdict="no_face")
    assert sm.state is State.LOCKED_EMPTY
    sm.observe(32.0, face_present=True, verdict="owner")
    assert sm.observe(32.5, face_present=True, verdict="owner") is Action.NONE


def test_stranger_never_unlocks():
    sm = _locked_sm()
    for t in (31.0, 40.0, 100.0):
        assert sm.observe(t, face_present=True, verdict="stranger") is Action.NONE
    assert sm.state is State.LOCKED_STRANGER


def test_owner_wins_over_stranger_in_frame():
    sm = _locked_sm()
    sm.observe(31.0, face_present=True, verdict="stranger")
    assert sm.state is State.LOCKED_STRANGER
    assert sm.observe(32.0, face_present=True, verdict="owner") is Action.NONE
    assert sm.state is State.LOCKED_OWNER
    assert sm.observe(33.5, face_present=True, verdict="owner") is Action.REQUEST_UNLOCK


def test_uncertain_while_locked_does_not_unlock():
    sm = _locked_sm()
    for t in (31.0, 32.0, 33.0):
        assert sm.observe(t, face_present=True, verdict="uncertain") is Action.NONE


def test_unlock_requested_only_once():
    sm = _locked_sm()
    sm.observe(31.0, face_present=True, verdict="owner")
    assert sm.observe(32.5, face_present=True, verdict="owner") is Action.REQUEST_UNLOCK
    assert sm.observe(33.0, face_present=True, verdict="owner") is Action.NONE


def test_confirm_unlock_returns_to_present():
    sm = _locked_sm()
    sm.observe(31.0, face_present=True, verdict="owner")
    sm.observe(32.5, face_present=True, verdict="owner")
    sm.confirm_unlock()
    assert sm.state is State.OWNER_PRESENT


def test_reset_returns_to_initial():
    sm = make()
    sm.observe(0.0, face_present=False)
    sm.observe(60.0, face_present=False)
    sm.confirm_lock()
    sm.reset()
    assert sm.state is State.OWNER_PRESENT
