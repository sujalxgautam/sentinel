"""Sentinel daemon (Phase 2): camera -> detect -> recognize -> state -> lock/unlock.

Phase 2 behavior:
  - classifies the largest face in each frame as owner/stranger/uncertain
  - on REQUEST_LOCK   -> lock_now()  (unless dry_run)
  - on REQUEST_UNLOCK -> get_password() + type_text() + confirm_unlock() (unless dry_run)
  - logs all events (including stranger sightings) to JSONL

CLI:
  python -m sentinel.daemon --foreground
"""

from __future__ import annotations

import argparse
import json
import signal
import sys
import time
from pathlib import Path

from sentinel.camera import Camera, CameraError
from sentinel.config import load_config
from sentinel.detect import Detector
from sentinel.inject import InjectError, type_text
from sentinel.keyring import KeyringError, get_password
from sentinel.lock import lock_now
from sentinel.recognize import Recognizer, Verdict
from sentinel.state import Action, StateMachine


class Daemon:
    def __init__(self, config: dict) -> None:
        self.config = config
        self.sm = StateMachine(
            lock_grace_seconds=float(config["presence"]["lock_grace_seconds"]),
            unlock_confirm_seconds=1.5,  # Phase 3: move to config
            dry_run=bool(config["presence"]["dry_run"]),
        )
        self.dry_run = bool(config["presence"]["dry_run"])
        self.enable_auto_unlock = bool(config["unlock"]["enable_auto_unlock"])
        self.log_dir = Path(config["logging"]["dir"]).expanduser()
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.log_file = self.log_dir / "daemon.jsonl"
        self._running = True

    def _log(self, event: str, **fields) -> None:
        record = {"ts": time.time(), "event": event, **fields}
        with self.log_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
        print(f"[{event}] " + " ".join(f"{k}={v}" for k, v in fields.items()), flush=True)

    def stop(self, signum=None, frame=None) -> None:
        self._running = False

    def _do_lock(self, absent_seconds: float) -> None:
        if self.dry_run:
            self._log("would_lock", absent_seconds=round(absent_seconds, 2))
            return
        rc = lock_now()
        self._log("lock", rc=rc, absent_seconds=round(absent_seconds, 2))
        self.sm.confirm_lock()

    def _do_unlock(self) -> None:
        if not self.enable_auto_unlock:
            self._log("unlock_skipped", reason="enable_auto_unlock=false")
            return
        if self.dry_run:
            self._log("would_unlock")
            self.sm.confirm_unlock()
            return

        # Exactly ONE unlock attempt per lock cycle. On any failure we PAUSE
        # Sentinel (stop the daemon) so the owner can type the password
        # manually. No retries, no loop.
        try:
            pw = get_password()
        except KeyringError as exc:
            self._log("unlock_failed_paused", reason=f"keyring: {exc}")
            self._running = False
            return
        try:
            type_text(pw)
        except InjectError as exc:
            self._log("unlock_failed_paused", reason=f"inject: {exc}")
            self._running = False
            return
        self._log("unlock", chars=len(pw))
        self.sm.confirm_unlock()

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
                try:
                    recognizer = Recognizer(cfg)
                except FileNotFoundError as exc:
                    self._log("recognizer_missing", error=str(exc))
                    return 1

                self._log("daemon_start",
                          dry_run=self.dry_run,
                          auto_unlock=self.enable_auto_unlock,
                          frame=f"{w}x{h}",
                          grace=cfg["presence"]["lock_grace_seconds"])

                last_verdict: Verdict | None = None
                while self._running:
                    frame = cam.read()
                    verdict, sim, nfaces = recognizer.classify_frame(frame, detector)
                    face_present = nfaces > 0
                    now = time.monotonic()
                    action = self.sm.observe(
                        now, face_present=face_present, verdict=verdict.value
                    )

                    # Log transitions only (not every frame) to keep logs readable.
                    if verdict != last_verdict:
                        self._log("verdict",
                                  verdict=verdict.value,
                                  sim=round(sim, 3),
                                  faces=nfaces,
                                  state=self.sm.state.value)
                        last_verdict = verdict

                    if action is Action.REQUEST_LOCK:
                        absent = now - (self.sm._absent_started_at or now)
                        self._do_lock(absent)
                    elif action is Action.REQUEST_UNLOCK:
                        self._do_unlock()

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
                        help="run in foreground (required in Phase 2)")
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
