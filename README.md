# Sentinel

> **Presence-aware session guardian for Fedora Workstation / GNOME / Wayland.**
> Sentinel is a convenience layer, not a security boundary. Read [`docs/SECURITY.md`](docs/SECURITY.md).

Sentinel watches the webcam and makes your GNOME session "alive":

- **Locks** the screen when you leave the desk (~5s).
- **Unlocks** it when *you* return — no password needed.
- **Warns strangers** who sit down at a locked screen (on-screen overlay + voice).
- **Pauses** on demand (demos, letting someone use the laptop) — auto-resumes on reboot.
- **Disables** as a last-resort escape hatch — persists across reboots until you re-enable.

Everything runs **locally**. No network calls. No telemetry. No cloud face models.

---

## Status

**Phase 0 — design & skeleton.** No runtime code yet. See the roadmap below.

| Phase | Deliverable | Status |
|---|---|---|
| 0 | Design + security docs, repo skeleton, config | ✅ in progress |
| 1 | Camera + detection + presence state machine + lock-on-leave | ✅ |
| 2 | Recognition + enrollment + auto-unlock (behind flag) | ⬜ |
| 3 | Stranger overlay + piper TTS + event log | ⬜ |
| 4 | CLI, top-bar toggle, manual-override detection, watchdog, GitHub polish | ⬜ |

---

## Requirements

- **Fedora Workstation** (tested target: 41+) with **GNOME on Wayland**
- Python **3.12+**
- A V4L2 webcam (`/dev/video0`)
- `ydotool` (virtual input for Wayland)
- `piper` (offline neural TTS)
- `libsecret` / GNOME Keyring (for password storage)

> **Wayland only.** Sentinel relies on `ydotool` to inject the password at the GNOME lock screen. On X11 this would work differently and is not a v1 target.

---

## Install (Phase 4 — placeholder)

Not yet. `install.sh` will be provided in Phase 4 once the daemon exists. Until then, this repo is **design-only**.

---

## Usage (planned CLI)

sentinel on # enable + resume (full on)
sentinel pause # soft off — releases camera, auto-resumes on reboot
sentinel resume # un-pause (back to enabled)
sentinel disable # HARD off — persistent, masks unit, last resort
sentinel enable # undo disable (unmask + clear flag)
sentinel status # show ENABLED / PAUSED / DISABLED + camera state
sentinel enroll # capture face photos
sentinel forget-password
sentinel forget-face

**Top-bar toggle** = pause/resume only. Hard `disable` is CLI-only on purpose.

### Modes at a glance

| Mode | Camera | Persists across reboot? | How to restore |
|---|---|---|---|
| **ENABLED** | active | — | default |
| **PAUSED** | released (LED off) | **no** — auto-resumes | `sentinel resume` or reboot |
| **DISABLED** | released (LED off) | **yes** — forever | `sentinel enable` (manual, deliberate) |

---

## Recovery — "I can always get back in"

1. **GDM password** — at boot, GDM is untouched. Your password always works.
2. **Lock-screen password** — GNOME's lock screen always accepts your password.
3. **TTY escape** — `Ctrl+Alt+F3`, log in normally.
4. **`sentinel disable`** — stops Sentinel, masks the user unit, persists across reboot.
5. **Reboot** — if the disable flag is set, Sentinel stays off.
6. **Uninstall** — `install.sh --uninstall` (Phase 4).

**Camera fails / covered / daemon crash** → Sentinel locks and stays locked, notifies you, and **never fails open**. Your password always works.

---

## Privacy

- No network calls. Ever.
- Camera LED is **off** whenever Sentinel is paused or disabled.
- Face embeddings and events stay on disk, locally.
- Snapshots on unauthorized access are **opt-in** and default `false`.
- `sentinel forget-face` and `sentinel forget-password` wipe local data.

See [`docs/SECURITY.md`](docs/SECURITY.md) for the full threat model and honest limits.

---

## Documentation

- [`docs/DESIGN.md`](docs/DESIGN.md) — architecture, state machine, data flow, config surface.
- [`docs/SECURITY.md`](docs/SECURITY.md) — threat model, password handling, recovery chain.
- [`docs/SETUP.md`](docs/SETUP.md) — install and enroll walkthrough (Phase 4).
- [`config.example.yaml`](config.example.yaml) — all tunable settings.

---

## Out of scope (v1)

- Liveness / anti-spoof (photo-of-owner attack)
- GDM-level face unlock
- Multi-user / multi-face profiles
- Mobile companion app
- Remote / network control
- Custom lock screen

These are tracked as backlog for v2.

---

## License

MIT. See [`LICENSE`](LICENSE).

---

## Disclaimer

Sentinel makes your session *feel* alive and protects against casual snooping. It will **not** stop a determined attacker. It is designed so you can **always** get back in, and so it never makes your machine less usable than vanilla GNOME.