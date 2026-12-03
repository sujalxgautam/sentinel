"""Sentinel daemon: camera -> detect -> state -> lock.

Phase 1 semantics:
  - "face_present" means ANY face in frame (Phase 2 adds owner-vs-stranger).
  - When no face is visible for `lock_grace_seconds`, the state machine
    requests a lock.
  - If `presence.dry_run` is true (the default), we LOG the request but do
    NOT call loginctl. Set dry_run: false in your config to arm real locking.

CLI:
  python -m sentinel.daemon --foreground
      Run the daemon in the foreground (Ctrl+C to stop).
      This is the ONLY way to run it in Phase 1 — no systemd yet.
"""

from __future__ import annotations

import argparse
import signal
import sys
import time
from pathlib import Path

from sentinel.camera import Camera, CameraError
from sentinel.config import load_config
from sentinel.detect import Detector
from sentinel.lock import is_locked, lock_now
from sentinel.state import Action, State, StateMachine


class Daemon:
    def __init__(self, config: dict) -> None:
        self.config = config
        self.sm = StateMachine(
            lock_grace_seconds=float(config["presence"]["lock_grace_seconds"]),
            lock_grace_stranger_seconds=float(config["presence"]["lock_grace_stranger_seconds"]),
            lock_grace_max_seconds=float(config["presence"]["lock_grace_max_seconds"]),
            dry_run=bool(config["presence"]["dry_run"]),
        )
        self.dry_run = bool(config["presence"]["dry_run"])
        self.log_dir = Path(config["logging"]["dir"]).expanduser()
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.log_file = self.log_dir / "daemon.jsonl"
        self._running = True

    def _log(self, event: str, **fields) -> None:
        import json
        record = {"ts": time.time(), "event": event, **fields}
        line = json.dumps(record)
        with self.log_file.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        print(f"[{event}] " + " ".join(f"{k}={v}" for k, v in fields.items()), flush=True)

    def stop(self, signum=None, frame=None) -> None:
        self._running = False

    def run(self) -> int:
        cfg = self.config
        try:
            with Camera(
                device=cfg["camera"]["device"],
                fps=int(cfg["camera"]["fps"]),
            ) as cam:
                warm = cam.read()
                h, w = warm.shape[:2]
                detector = Detector(cfg, input_size=(w, h))
                self._log("daemon_start", dry_run=self.dry_run, frame=f"{w}x{h}",
                          grace=cfg["presence"]["lock_grace_seconds"])

                while self._running:
                    frame = cam.read()
                    face_present = detector.has_face(frame)
                    now = time.monotonic()
                    action = self.sm.observe(now, face_present=face_present)

                    if action is Action.REQUEST_LOCK:
                        if self.dry_run:
                            self._log("would_lock", absent_seconds=round(
                                now - (self.sm._absent_started_at or now), 2))
                        else:
                            rc = lock_now()
                            self._log("lock", rc=rc,
                                      absent_seconds=round(
                                          now - (self.sm._absent_started_at or now), 2))
                            self.sm.confirm_lock()

                    # small sleep so we don't spin the CPU at 150fps of detection
                    time.sleep(1.0 / max(1, int(cfg["camera"]["fps"])))

        except CameraError as exc:
            self._log("camera_error", error=str(exc))
            return 1
        except KeyboardInterrupt:
            pass
        finally:
            self._log("daemon_stop")
        return 0


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinel.daemon")
    parser.add_argument("--foreground", action="store_true",
                        help="run in foreground (required in Phase 1)")
    args = parser.parse_args(argv)
    if not args.foreground:
        parser.print_help()
        return 2

    config = load_config()
    d = Daemon(config)
    signal.signal(signal.SIGINT, d.stop)
    signal.signal(signal.SIGTERM, d.stop)
    return d.run()


if __name__ == "__main__":
    raise SystemExit(_main())
