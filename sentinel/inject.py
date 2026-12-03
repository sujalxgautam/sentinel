"""Keystroke injection for Sentinel, via ydotool.

Types text into the currently focused window (Wayland-compatible). Used to
enter the owner's password at the GNOME lock screen for auto-unlock.

Safety:
  - `--dry-run` (DEFAULT) prints what *would* be typed, does NOT inject.
  - `--real` actually injects, only when you explicitly pass it.
  - The daemon passes the password from GNOME Keyring; this module never reads
    the password from a file or the environment.

CLI:
  python -m sentinel.inject --text "hello"             # dry-run (safe, prints)
  python -m sentinel.inject --text "hello" --real      # actually types
  python -m sentinel.inject --password --real          # types the stored password
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from sentinel.keyring import KeyringError, get_password


class InjectError(RuntimeError):
    pass


def _ydotool_socket() -> Path:
    """Return the user-level ydotoold socket path."""
    runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return Path(runtime) / ".ydotool_socket"


def _ensure_ydotoold() -> None:
    sock = _ydotool_socket()
    if not sock.exists():
        raise InjectError(
            f"ydotoold socket not found at {sock}. "
            "Start it with: ydotoold & (Phase 4 will install it as a user service)"
        )
    # Socket may exist but be stale; a quick liveness probe is the type call
    # itself. We don't probe here to avoid injecting stray characters.


def _ydotool_bin() -> str:
    p = shutil.which("ydotool")
    if not p:
        raise InjectError("ydotool binary not found on PATH")
    return p


def type_text(text: str, *, delay_ms: int = 0) -> None:
    """Inject `text` into the focused window via ydotool.

    delay_ms is per-character delay for ydotool (`-d`). 0 = as fast as possible.
    """
    _ensure_ydotoold()
    env = dict(os.environ)
    env["YDOTOOL_SOCKET"] = str(_ydotool_socket())
    cmd = [_ydotool_bin(), "type"]
    if delay_ms > 0:
        cmd += ["-d", str(delay_ms)]
    cmd.append(text)
    result = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        raise InjectError(
            f"ydotool exited {result.returncode}: {result.stderr.strip()}"
        )


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinel.inject")
    parser.add_argument("--text", help="literal text to type (use this for testing)")
    parser.add_argument("--password", action="store_true",
                        help="type the stored password from GNOME Keyring")
    parser.add_argument("--real", action="store_true",
                        help="actually inject (without this, dry-run prints only)")
    parser.add_argument("--delay", type=int, default=0,
                        help="per-character delay in ms (default 0)")
    parser.add_argument("--settle", type=float, default=0.0,
                        help="seconds to wait before injecting (default 0)")
    args = parser.parse_args(argv)

    if args.password and args.text:
        print("error: use --password OR --text, not both", file=sys.stderr)
        return 2
    if not args.password and args.text is None:
        parser.print_help()
        return 2

    if args.password:
        try:
            secret = get_password()
        except KeyringError as exc:
            print(f"keyring error: {exc}", file=sys.stderr)
            return 1
        display = f"<stored password, {len(secret)} chars>"
        payload = secret
    else:
        display = repr(args.text)
        payload = args.text

    if not args.real:
        print(f"[dry-run] would inject after {args.settle:.1f}s: {display}")
        print("[dry-run] re-run with --real to actually type it")
        return 0

    if args.settle > 0:
        print(f"waiting {args.settle:.1f}s — switch to your target window now...")
        time.sleep(args.settle)

    try:
        type_text(payload, delay_ms=args.delay)
    except InjectError as exc:
        print(f"inject error: {exc}", file=sys.stderr)
        return 1
    print(f"injected {len(payload)} chars.")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
