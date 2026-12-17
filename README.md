# Sentinel

> Presence-aware session guardian for Fedora Workstation / GNOME / Wayland.
> Sentinel is a convenience layer, not a security boundary. Read docs/SECURITY.md.

Sentinel watches the webcam and makes your GNOME session "alive":

- Locks the screen when you leave the desk (~5s).
- Unlocks it when you return — no password needed.
- Warns strangers at the locked screen: voice, desktop notification, local snapshot.
- Pauses on demand (demos, lending the laptop) — auto-resumes on reboot.
- Disables as a last-resort escape hatch — persists across reboots until re-enabled.
- Optional Telegram push on stranger events — text only, opt-in, default OFF.

Everything runs locally. No network calls unless you explicitly enable Telegram.

---

## Status

All four phases complete and verified on Fedora Workstation (GNOME/Wayland).

| Phase | Deliverable | Status |
|---|---|---|
| 0 | Design + security docs, repo skeleton, config | done |
| 1 | Camera + detection + state machine + lock-on-leave | done |
| 2 | Recognition + enrollment + auto-unlock via ydotool | done |
| 3 | Stranger voice + notification + local snapshot (+ opt-in Telegram) | done |
| 4 | CLI, systemd services, install script, pause/disable persistence | done |

---

## Requirements

- Linux desktop with GNOME on Wayland (developed and tested on Fedora Workstation; other distros/DEs untested)
- Python 3.12+ (system Python, used via a project-local venv)
- A V4L2 webcam (/dev/video0)
- System dependencies: OpenCV, SecretStorage (keyring), Piper TTS, ydotool, libnotify
     On Fedora: sudo dnf install python3-opencv python3-secretstorage python3-piper-tts ydotool libnotify

---

## Install

    git clone https://github.com/sujalxgautam/sentinel.git
    cd sentinel
    ./install.sh

install.sh checks packages, creates a project-local venv, installs the udev rule (asks for sudo), installs and enables the systemd user units, and downloads the voice model.

After install, log out and back in (for the ydotool group), then:

    .venv/bin/python -m sentinel.enroll
    .venv/bin/python -m sentinel.keyring --set

Edit ~/.config/sentinel/config.yaml as needed.

---

## Usage

    sentinel on             # enable + start
    sentinel pause          # soft off — volatile; auto-resumes on reboot
    sentinel resume         # un-pause
    sentinel disable        # HARD off — persists across reboot
    sentinel enable         # undo disable
    sentinel status         # show mode + daemon state
    sentinel enroll         # capture face photos
    sentinel forget-password
    sentinel forget-face

### Modes

| Mode | Camera | Survives reboot? | Restore |
|---|---|---|---|
| ENABLED | active | — | default |
| PAUSED | released (LED off) | no — auto-resumes | sentinel resume or reboot |
| DISABLED | released (LED off) | yes — forever | sentinel enable |

### Optional: Telegram

Off by default. To enable:

    python -m sentinel.keyring --set-telegram
    # set telegram.enabled: true in ~/.config/sentinel/config.yaml

Messages are text-only. Snapshots never leave the machine; they are saved under ~/.local/share/sentinel/events/ for local review.

---

## Recovery — always able to get back in

1. GDM password — at boot, GDM is untouched.
2. Lock-screen password — GNOME always accepts your password.
3. TTY escape — Ctrl+Alt+F3.
4. sentinel disable — stops the daemon, sets the persistent flag, releases the camera.
5. Reboot — the disabled flag persists; Sentinel stays off.

If the camera fails or the daemon crashes, Sentinel locks and stays locked, notifies you, and never fails open.

---

## Privacy

- No network calls unless Telegram is explicitly enabled.
- Camera LED is off whenever paused or disabled.
- Face embeddings stay local (~/.local/share/sentinel/enroll/).
- Snapshots stay local (~/.local/share/sentinel/events/), opt-in.
- Password and Telegram creds live in GNOME Keyring, never in YAML.
- forget-face and forget-password wipe local data.

See docs/SECURITY.md for the full threat model.

---

## Documentation

- docs/DESIGN.md — architecture, state machine, data flow, config.
- docs/SECURITY.md — threat model, password handling, recovery.
- docs/SETUP.md — install and enroll walkthrough.
- config.example.yaml — all tunable settings.

---

## Known limitations (v1)

- No liveness detection. A printed photo of the owner could fool the recognizer.
- Not a security boundary. Your password is the real authority.
- GNOME/Wayland-focused; other desktop environments are untested.
- Single-user.
- Laptop suspend with the daemon running is not explicitly handled in v1.

Backlog for v2.

---

## License

MIT. See LICENSE.

---

## Disclaimer

Sentinel protects against casual snooping. It will not stop a determined attacker. It is designed so you can always get back in, and so it never makes your machine less usable than vanilla GNOME.
