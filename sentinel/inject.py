"""Keystroke injection for Sentinel, via ydotool.

Types text into the currently focused window (Wayland-compatible), optionally
followed by a key press (Enter), used to submit the password at the GNOME
lock screen.

Safety:
  - `--dry-run` (DEFAULT) prints what *would* be typed, does NOT inject.
  - `--real` actually injects.
  - `--enter` presses Enter after the text.

CLI:
  python -m sentinel.inject --text "hello"                       # dry-run
  python -m sentinel.inject --text "hello" --real                # types
  python -m sentinel.inject --password --real --enter            # types pw + Enter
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


# Linux input event code for Enter (KEY_ENTER). ydotool key syntax: "<code>:1"
# for press, "<code>:0" for release.
ENTER_KEYCODE = 28


class InjectError(RuntimeError):
    pass


def _ydotool_socket() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return Path(runtime) / ".ydotool_socket"


def _ydotool_bin() -> str:
    p = shutil.which("ydotool")
    if not p:
        raise InjectError("ydotool binary not found on PATH")
    return p


def _run_ydotool(args: list[str]) -> None:
    env = dict(os.environ)
    env["YDOTOOL_SOCKET"] = str(_ydotool_socket())
    if not _ydotool_socket().exists():
        raise InjectError(
            f"ydotoold socket missing at {_ydotool_socket()}. Run: ydotoold &"
        )
    result = subprocess.run(
        [_ydotool_bin(), *args], env=env, capture_output=True, text=True
    )
    if result.returncode != 0:
        raise InjectError(
            f"ydotool exited {result.returncode}: {result.stderr.strip()}"
        )


def type_text(text: str, *, delay_ms: int = 0) -> None:
    args = ["type"]
    if delay_ms > 0:
        args += ["-d", str(delay_ms)]
    args.append(text)
    _run_ydotool(args)


def press_enter() -> None:
    """Press and release Enter."""
    _run_ydotool(["key", f"{ENTER_KEYCODE}:1", f"{ENTER_KEYCODE}:0"])


def type_and_enter(text: str, *, delay_ms: int = 0, settle_ms: int = 80) -> None:
    """Type text then press Enter. settle_ms waits between typing and Enter."""
    type_text(text, delay_ms=delay_ms)
    if settle_ms > 0:
        time.sleep(settle_ms / 1000.0)
    press_enter()


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinel.inject")
    parser.add_argument("--text", help="literal text to type")
    parser.add_argument("--password", action="store_true",
                        help="type the stored password from GNOME Keyring")
    parser.add_argument("--real", action="store_true",
                        help="actually inject (default: dry-run)")
    parser.add_argument("--enter", action="store_true",
                        help="press Enter after typing")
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

    suffix = " + Enter" if args.enter else ""
    if not args.real:
        print(f"[dry-run] would inject after {args.settle:.1f}s: {display}{suffix}")
        print("[dry-run] re-run with --real to actually type it")
        return 0

    if args.settle > 0:
        print(f"waiting {args.settle:.1f}s — switch to your target window now...")
        time.sleep(args.settle)

    try:
        if args.enter:
            type_and_enter(payload, delay_ms=args.delay)
        else:
            type_text(payload, delay_ms=args.delay)
    except InjectError as exc:
        print(f"inject error: {exc}", file=sys.stderr)
        return 1
    print(f"injected {len(payload)} chars{' + Enter' if args.enter else ''}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
