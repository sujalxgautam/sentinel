"""Notifications and local snapshots for Sentinel.

Two responsibilities:
  1. notify()   — send a GNOME desktop notification via notify-send
  2. snapshot() — save a JPEG of a frame to ~/.local/share/sentinel/events/

Snapshots NEVER leave the machine. They are stored locally for the owner to
review. They are NOT sent anywhere (Telegram is text-only by design).

CLI:
  python -m sentinel.notify --test "title" "body"
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np


class NotifyError(RuntimeError):
    pass


def events_dir() -> Path:
    return Path.home() / ".local" / "share" / "sentinel" / "events"


def notify(title: str, body: str, urgency: str = "normal") -> None:
    """Send a GNOME desktop notification. urgency: low|normal|critical."""
    ns = shutil.which("notify-send")
    if not ns:
        raise NotifyError("notify-send not found (install libnotify)")
    result = subprocess.run(
        [ns, "-a", "Sentinel", "-u", urgency, title, body],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise NotifyError(
            f"notify-send exited {result.returncode}: {result.stderr.strip()}"
        )


def snapshot(frame: np.ndarray, event: str = "stranger") -> Path:
    """Save `frame` as JPEG under events/, return the path. Never uploads."""
    out = events_dir()
    out.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d-%H%M%S")
    path = out / f"{event}-{ts}.jpg"
    if not cv2.imwrite(str(path), frame):
        raise NotifyError(f"cv2.imwrite failed for {path}")
    return path


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinel.notify")
    parser.add_argument("--test", nargs=2, metavar=("TITLE", "BODY"),
                        help="send a test notification")
    parser.add_argument("--urgency", default="normal",
                        choices=["low", "normal", "critical"])
    args = parser.parse_args(argv)

    if not args.test:
        parser.print_help()
        return 2

    try:
        title, body = args.test
        notify(title, body, urgency=args.urgency)
        print(f"notification sent: {title!r} / {body!r}")
        return 0
    except NotifyError as exc:
        print(f"notify error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(_main())
