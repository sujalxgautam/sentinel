"""Unit tests for the pure presence state machine."""

from __future__ import annotations

from sentinel.state import Action, State, StateMachine


def make(**kwargs) -> StateMachine:
    defaults = dict(
        lock_grace_seconds=5.0,
        lock_grace_stranger_seconds=0.0,
        lock_grace_max_seconds=10.0,
        dry_run=True,
    )
    defaults.update(kwargs)
    return StateMachine(**defaults)


def test_starts_present():
    assert make().state is State.OWNER_PRESENT


def test_present_stays_present():
    sm = make()
    for t in (0.0, 0.5, 1.0, 2.0):
        assert sm.observe(t, face_present=True) is Action.NONE
    assert sm.state is State.OWNER_PRESENT


def test_absent_starts_timer():
    sm = make(lock_grace_seconds=5.0)
    assert sm.observe(0.0, face_present=False) is Action.NONE
    assert sm.state is State.OWNER_ABSENT


def test_no_lock_before_grace():
    sm = make(lock_grace_seconds=5.0)
    sm.observe(0.0, face_present=False)
    assert sm.observe(4.9, face_present=False) is Action.NONE
    assert sm.state is State.OWNER_ABSENT


def test_lock_at_grace():
    sm = make(lock_grace_seconds=5.0)
    sm.observe(0.0, face_present=False)
    assert sm.observe(5.0, face_present=False) is Action.REQUEST_LOCK


def test_lock_requests_only_once():
    sm = make(lock_grace_seconds=5.0)
    sm.observe(0.0, face_present=False)
    assert sm.observe(5.0, face_present=False) is Action.REQUEST_LOCK
    assert sm.observe(5.1, face_present=False) is Action.NONE
    assert sm.observe(6.0, face_present=False) is Action.NONE


def test_face_resets_timer_before_lock():
    sm = make(lock_grace_seconds=5.0)
    sm.observe(0.0, face_present=False)
    sm.observe(3.0, face_present=False)
    sm.observe(3.5, face_present=True)
    assert sm.state is State.OWNER_PRESENT
    sm.observe(4.0, face_present=False)
    assert sm.observe(8.9, face_present=False) is Action.NONE
    assert sm.observe(9.0, face_present=False) is Action.REQUEST_LOCK


def test_confirm_lock_transitions_to_locked_empty():
    sm = make(lock_grace_seconds=5.0)
    sm.observe(0.0, face_present=False)
    sm.observe(5.0, face_present=False)
    sm.confirm_lock()
    assert sm.state is State.LOCKED_EMPTY


def test_locked_does_not_request_again():
    sm = make(lock_grace_seconds=5.0)
    sm.observe(0.0, face_present=False)
    sm.observe(5.0, face_present=False)
    sm.confirm_lock()
    for t in (6.0, 10.0, 100.0):
        assert sm.observe(t, face_present=False) is Action.NONE


def test_face_while_locked_stays_locked_phase1():
    sm = make(lock_grace_seconds=5.0)
    sm.observe(0.0, face_present=False)
    sm.observe(5.0, face_present=False)
    sm.confirm_lock()
    assert sm.observe(6.0, face_present=True) is Action.NONE
    assert sm.state is State.LOCKED_EMPTY


def test_reset_returns_to_initial():
    sm = make()
    sm.observe(0.0, face_present=False)
    sm.observe(5.0, face_present=False)
    sm.confirm_lock()
    sm.reset()
    assert sm.state is State.OWNER_PRESENT
