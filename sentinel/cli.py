"""Unified CLI for Sentinel.

Commands:
  on        enable + start (full on)
  pause     soft off — volatile, auto-resumes on reboot
  resume    un-pause (back to enabled)
  disable   HARD off — persistent across reboots, requires `enable`
  enable    undo `disable`
  status    show ENABLED / PAUSED / DISABLED + daemon state
  enroll    capture face photos
  forget-password
  forget-face

No sudo. Everything user-level. Flags:
  PAUSED   -> $XDG_RUNTIME_DIR/sentinel/paused       (volatile, gone on reboot)
  DISABLED -> ~/.local/state/sentinel/disabled       (persistent)
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


def _runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return Path(base) / "sentinel"


def _state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local" / "state"))
    return Path(base) / "sentinel"


def paused_flag() -> Path:
    return _runtime_dir() / "paused"


def disabled_flag() -> Path:
    return _state_dir() / "disabled"


def _systemctl_user(*args: str) -> int:
    return subprocess.run(
        ["systemctl", "--user", *args],
        check=False,
    ).returncode


def _clear_pause() -> None:
    f = paused_flag()
    if f.exists():
        f.unlink()


def _set_pause() -> None:
    f = paused_flag()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("paused\n")


def _set_disabled() -> None:
    f = disabled_flag()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("disabled\n")


def _clear_disabled() -> None:
    f = disabled_flag()
    if f.exists():
        f.unlink()


def status_text() -> str:
    if disabled_flag().exists():
        mode = "DISABLED (persistent)"
    elif paused_flag().exists():
        mode = "PAUSED (until reboot)"
    else:
        mode = "ENABLED"
    active = subprocess.run(
        ["systemctl", "--user", "is-active", "sentinel.service"],
        capture_output=True, text=True
    ).stdout.strip() or "unknown"
    return f"mode: {mode}\ndaemon: {active}"


# -- commands --------------------------------------------------------------
def cmd_on() -> int:
    if disabled_flag().exists():
        print("error: Sentinel is DISABLED. Run `sentinel enable` first.", file=sys.stderr)
        return 1
    _clear_pause()
    _systemctl_user("start", "sentinel.service")
    print("Sentinel ON.")
    return 0


def cmd_pause() -> int:
    _set_pause()
    _systemctl_user("stop", "sentinel.service")
    print("Sentinel PAUSED (will resume on next reboot, or `sentinel resume`).")
    return 0


def cmd_resume() -> int:
    if disabled_flag().exists():
        print("error: Sentinel is DISABLED. Run `sentinel enable` first.", file=sys.stderr)
        return 1
    _clear_pause()
    _systemctl_user("start", "sentinel.service")
    print("Sentinel RESUMED.")
    return 0


def cmd_disable() -> int:
    _set_disabled()
    _systemctl_user("stop", "sentinel.service")
    # No mask: the unit lives in ~/.config/systemd/user/, and mask refuses to
    # overwrite a local file. The ExecCondition in the unit is the real gate —
    # it skips ExecStart when the disabled flag exists.
    print("Sentinel DISABLED (persistent). Only `sentinel enable` restores it.")
    return 0


def cmd_enable() -> int:
    _clear_disabled()
    print("Sentinel ENABLED. Run `sentinel on` to start now.")
    return 0


def cmd_status() -> int:
    print(status_text())
    return 0


def cmd_enroll() -> int:
    from sentinel.enroll import _main as enroll_main
    return enroll_main([])


def cmd_forget_password() -> int:
    from sentinel.keyring import delete_password
    print("deleted" if delete_password() else "nothing to delete")
    return 0


def cmd_forget_face() -> int:
    from sentinel.enroll import enroll_dir
    d = enroll_dir()
    n = 0
    if d.exists():
        for f in d.glob("*.npy"):
            f.unlink()
            n += 1
    print(f"deleted {n} face file(s)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinel")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("on", "pause", "resume", "disable", "enable", "status",
                 "enroll", "forget-password", "forget-face"):
        sub.add_parser(name)
    args = parser.parse_args(argv)

    handlers = {
        "on": cmd_on,
        "pause": cmd_pause,
        "resume": cmd_resume,
        "disable": cmd_disable,
        "enable": cmd_enable,
        "status": cmd_status,
        "enroll": cmd_enroll,
        "forget-password": cmd_forget_password,
        "forget-face": cmd_forget_face,
    }
    return handlers[args.cmd]()


if __name__ == "__main__":
    raise SystemExit(main())
