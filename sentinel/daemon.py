"""Sentinel daemon (Phase 3): camera -> detect -> recognize -> state -> lock/unlock/warn.

Phase 3 additions:
  - On LOCKED_STRANGER entry: snapshot + voice warning + desktop notification.
  - Fires ONCE per stranger event (resets when stranger leaves frame).
  - All other Phase 2 behavior preserved.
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
from sentinel.inject import InjectError, type_and_enter
from sentinel.keyring import KeyringError, get_password
from sentinel.lock import is_locked, lock_now
from sentinel.notify import NotifyError, notify, snapshot
from sentinel.recognize import Recognizer, Verdict
from sentinel.state import Action, State, StateMachine
from sentinel.telegram import TelegramError, is_enabled as telegram_enabled, send_message
from sentinel.voice import VoiceError, speak


def on_ac_power() -> bool:
    base = Path("/sys/class/power_supply")
    if not base.is_dir():
        return True
    for entry in base.iterdir():
        type_file = entry / "type"
        online_file = entry / "online"
        if type_file.is_file() and type_file.read_text().strip() == "Mains":
            if online_file.is_file() and online_file.read_text().strip() == "1":
                return True
    return False


class Daemon:
    def __init__(self, config: dict) -> None:
        self.config = config
        self.sm = StateMachine(
            lock_grace_seconds=float(config["presence"]["lock_grace_seconds"]),
            unlock_confirm_seconds=1.5,
            startup_grace_seconds=float(config["presence"].get("startup_grace_seconds", 30.0)),
            dry_run=bool(config["presence"]["dry_run"]),
        )
        self.dry_run = bool(config["presence"]["dry_run"])
        self.enable_auto_unlock = bool(config["unlock"]["enable_auto_unlock"])
        self.enable_voice = bool(config.get("tts", {}).get("engine", "") == "piper")
        self.enable_notify = True
        self.snapshot_on_stranger = bool(
            config.get("privacy", {}).get("snapshot_on_unauthorized", True)
        )
        self.log_dir = Path(config["logging"]["dir"]).expanduser()
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.log_file = self.log_dir / "daemon.jsonl"
        self._running = True
        self._stranger_alerted = False  # fired once per stranger event
        self._just_locked_until = 0.0    # ignore is_locked() until this monotonic time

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
        # Give GNOME ~2.5s to propagate LockedHint before we start checking it,
        # otherwise is_locked() returns False right after locking and we
        # falsely think the owner typed the password manually.
        self._just_locked_until = time.monotonic() + 2.5

    def _do_unlock(self) -> None:
        if not self.enable_auto_unlock:
            self._log("unlock_skipped", reason="enable_auto_unlock=false")
            return
        if self.dry_run:
            self._log("would_unlock")
            self.sm.confirm_unlock()
            return
        try:
            pw = get_password()
        except KeyringError as exc:
            self._log("unlock_failed_paused", reason=f"keyring: {exc}")
            self._running = False
            return
        try:
            type_and_enter(pw)
        except InjectError as exc:
            self._log("unlock_failed_paused", reason=f"inject: {exc}")
            self._running = False
            return
        self._log("unlock", chars=len(pw))
        self.sm.confirm_unlock()

    def _do_stranger_alert(self, frame) -> None:
        """Fire snapshot + voice + notification ONCE per stranger event."""
        if self._stranger_alerted:
            return
        self._stranger_alerted = True

        msg = self.config.get("tts", {}).get(
            "stranger_message", "You are not authorized."
        )

        snap_path = None
        if self.snapshot_on_stranger:
            try:
                snap_path = snapshot(frame, "stranger")
            except Exception as exc:
                self._log("snapshot_failed", reason=str(exc))

        if self.enable_voice:
            try:
                speak(msg, self.config)
            except VoiceError as exc:
                self._log("voice_failed", reason=str(exc))

        if self.enable_notify:
            try:
                body = time.strftime("%H:%M:%S")
                if snap_path:
                    body += f" — snapshot saved locally"
                notify("Sentinel — stranger detected",
                       f"Unauthorized face at {body}",
                       urgency="critical")
            except NotifyError as exc:
                self._log("notify_failed", reason=str(exc))

        tg_sent = False
        if telegram_enabled(self.config):
            try:
                ts = time.strftime("%Y-%m-%d %H:%M:%S")
                tg_body = f"Sentinel: stranger detected at {ts}"
                if snap_path:
                    tg_body += f"\nSnapshot saved locally: {snap_path.name}"
                send_message(tg_body)
                tg_sent = True
            except TelegramError as exc:
                self._log("telegram_failed", reason=str(exc))

        self._log("stranger_alert",
                  snapshot=str(snap_path) if snap_path else None,
                  voice=self.enable_voice,
                  notify=self.enable_notify,
                  telegram=tg_sent)

    def run(self) -> int:
        cfg = self.config

        if not cfg.get("power", {}).get("run_on_battery", True):
            if not on_ac_power():
                self._log("battery_guard", action="refuse_to_start")
                return 0

        cam = None
        try:
            cam = Camera(device=cfg["camera"]["device"], fps=int(cfg["camera"]["fps"]))
            cam.open()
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
                      voice=self.enable_voice,
                      notify=self.enable_notify,
                      frame=f"{w}x{h}",
                      grace=cfg["presence"]["lock_grace_seconds"])

            last_verdict: Verdict | None = None
            last_state: State | None = None
            while self._running:
                if (
                    time.monotonic() > self._just_locked_until
                    and self.sm.state in (
                        State.LOCKED_EMPTY, State.LOCKED_OWNER, State.LOCKED_STRANGER
                    )
                    and not is_locked()
                ):
                    self._log("external_unlock_paused")
                    break

                frame = cam.read()
                verdict, sim, nfaces = recognizer.classify_frame(frame, detector)
                face_present = nfaces > 0
                now = time.monotonic()
                action = self.sm.observe(now, face_present=face_present,
                                         verdict=verdict.value)

                if verdict != last_verdict:
                    self._log("verdict", verdict=verdict.value,
                              sim=round(sim, 3), faces=nfaces,
                              state=self.sm.state.value)
                    last_verdict = verdict

                # Detect entry into LOCKED_STRANGER -> fire alert once
                if self.sm.state is State.LOCKED_STRANGER and last_state is not State.LOCKED_STRANGER:
                    self._do_stranger_alert(frame)
                # Reset alert latch when stranger leaves
                if self.sm.state is not State.LOCKED_STRANGER:
                    self._stranger_alerted = False

                last_state = self.sm.state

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
            if cam is not None:
                cam.release()
            self._log("daemon_stop")
        return 0


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinel.daemon")
    parser.add_argument("--foreground", action="store_true")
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
