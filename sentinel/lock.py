"""Lock integration for Sentinel.

Shells out to loginctl. Does NOT use ydotool (that's Phase 2, for unlock).

CLI:
  python -m sentinel.lock --status    -> prints "locked" or "unlocked"
  python -m sentinel.lock --now       -> locks the current session
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys


def _session_id() -> str:
    sid = os.environ.get("XDG_SESSION_ID")
    if sid:
        return sid
    try:
        out = subprocess.check_output(
            ["loginctl", "session-status", "--no-legend"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.split()[0]
    except (subprocess.CalledProcessError, IndexError) as exc:
        raise RuntimeError("cannot determine current session ID") from exc


def is_locked() -> bool:
    sid = _session_id()
    try:
        out = subprocess.check_output(
            ["loginctl", "show-session", sid, "-p", "LockedHint", "--value"],
            text=True,
        )
        return out.strip().lower() == "yes"
    except subprocess.CalledProcessError:
        return False


def lock_now() -> int:
    sid = _session_id()
    result = subprocess.run(["loginctl", "lock-session", sid], check=False)
    return result.returncode


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinel.lock")
    parser.add_argument("--now", action="store_true", help="lock the session immediately")
    parser.add_argument("--status", action="store_true", help="print locked/unlocked and exit")
    args = parser.parse_args(argv)

    if args.status:
        print("locked" if is_locked() else "unlocked")
        return 0

    if args.now:
        print("locking session... (you will need your password to return)")
        rc = lock_now()
        if rc == 0:
            print("lock requested OK")
        else:
            print(f"loginctl returned {rc}", file=sys.stderr)
        return rc

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(_main())
