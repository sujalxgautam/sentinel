# Sentinel — Design Document

> Presence-aware session guardian for Fedora Workstation / GNOME / Wayland.
> **Sentinel is a convenience layer, not a security boundary.** Read `SECURITY.md`.

---

## 1. Purpose

Sentinel watches the webcam and makes the GNOME session "alive":

- Locks the screen when the owner leaves the desk.
- Unlocks it when the owner returns — without typing a password.
- Warns strangers who sit down at a locked screen (overlay + voice).
- Pauses on demand (demos, letting someone use the laptop).
- Can be hard-disabled as a last-resort escape hatch.

It runs entirely locally. No network, no telemetry, no cloud models.

---

## 2. Non-negotiable design philosophy

1. **Convenience, not security.** The password at GDM and the lock screen is the real authority.
2. **Never lock the owner out.** Every failure mode resolves to *vanilla GNOME*.
3. **Local only.** No network calls. Face embeddings and events stay on disk.
4. **Host stays clean.** User-level `systemd --user` service. No GDM/PAM/SELinux changes.
5. **Config over code.** All timings and thresholds live in YAML.
6. **Every phase is reversible.** A stop/kill command exists for every feature.

---

## 3. Modes

| Mode | Trigger | Purpose | Lifetime | Camera |
|---|---|---|---|---|
| **ENABLED** | `sentinel on` / `resume` / boot default | Normal guardian behavior | until paused/disabled | active |
| **PAUSED** | `sentinel pause` / top-bar toggle / manual password unlock | Temporary demo / lend the laptop | **until reboot** (volatile tmpfs flag) | released (LED off) |
| **DISABLED** | `sentinel disable` | Sentinel malfunction protection (last resort) | **persistent until `sentinel enable`** | released (LED off) |

- **Pause is everyday.** Reboot restores ENABLED automatically.
- **Disable is the emergency brake.** Unit is masked; only `sentinel enable` restores.

---

## 4. Behavior rules (locked contract)

| # | Rule |
|---|---|
| 1 | First login = GDM password; Sentinel idle until first login |
| 2 | Owner absent, frame empty → lock after **5s** |
| 3 | Stranger appears while owner absent → lock **immediately (0s)** |
| 4 | Uncertain read → wait up to **10s** for confident read, then lock |
| 5 | Owner returns alone → **1.5s** continuous match → inject password → unlock |
| 6 | Owner returns + stranger in frame → owner wins, unlock, no alarm, log silently |
| 7 | Stranger at locked screen → overlay + `piper` voice, never inject |
| 8 | Anyone types correct password at lock screen → GNOME unlocks → Sentinel **PAUSED** |
| 9 | Camera fails/covered → lock + stay locked, notify, never fail-open |
| 10 | `sentinel pause` → soft off, camera released, auto-resumes on reboot |
| 11 | `sentinel disable` → hard off, persistent, unit masked, only `sentinel enable` restores |
| 12 | Crash/restart never changes current mode |
| 13 | Password → GNOME Keyring only |
| 14 | Snapshot on unauthorized → opt-in, default off |
| 15 | Event log → `~/.local/share/sentinel/events/*.jsonl`, local only |
| 16 | Recovery chain → GDM password → TTY → `sentinel disable` → reboot |
| 17 | Repo `sentinel`, MIT |
| 18 | Python 3, OpenCV/MediaPipe, dlib/InsightFace, `piper`, `ydotool`, systemd `--user` |

---

## 5. Architecture

### 5.1 Components

┌──────────────────────────────────────────────────────────────┐
│ systemd --user │
│ ┌────────────────────┐ ┌───────────────────────────┐ │
│ │ sentinel.service │ │ ydotoold.service │ │
│ │ (Python daemon) │─────▶│ (virtual input) │ │
│ └─────────┬──────────┘ └───────────────────────────┘ │
│ │ │
│ ┌────────┼─────────┬──────────────┬──────────────┐ │
│ ▼ ▼ ▼ ▼ ▼ │
│ Camera Detector Recognizer StateMachine TTS(piper) │
│ (V4L2) (cheap) (on-demand) (core logic) + Overlay │
│ │ │ │ │
│ └────┬────┘ ▼ │
│ ▼ ┌──────────────┐ │
│ Face Engine │ GNOME Shell │◀── lock/unlock │
│ │ (lock screen)│ via ydotool │
│ └──────────────┘ │
│ │ │
│ ┌──────▼───────┐ │
│ │ Keyring │ (password) │
│ └──────────────┘ │
│ │
│ Event log: ~/.local/share/sentinel/events/*.jsonl │
└──────────────────────────────────────────────────────────────┘
▲ ▲
│ CLI: sentinel on/pause/disable/... │ Top-bar indicator


### 5.2 State machine

┌──────────────┐
first login → │ DISABLED │◀── sentinel disable / manual unlock / crash
└──────┬───────┘
│ sentinel on
▼
┌──────────────┐
│ OWNER_PRESENT│◀──────────────┐
└──────┬───────┘ │
face absent 5s │ │ owner recognized
▼ │ (1.5s confirm)
┌──────────────┐ ┌──────┴───────┐
│ LOCKED_EMPTY │───────▶│ UNLOCKING │
└──────┬───────┘ owner └──────────────┘
stranger face │ face
▼
┌──────────────┐
│LOCKED_STRANGER│── stranger leaves ──▶ LOCKED_EMPTY
└──────────────┘

Uncertain reads are a timer overlay on `LOCKED_EMPTY` / `OWNER_ABSENT`, not a separate state.

### 5.3 Data flow (happy paths)

**A. Owner leaves**

camera → detector: no face
→ OWNER_PRESENT → OWNER_ABSENT (start 5s timer)
→ timer expires, frame empty → LOCK → LOCKED_EMPTY
→ log event

**B. Owner returns**

LOCKED_EMPTY → detector: face present
→ recognizer: match(owner) ≥ threshold, continuous 1.5s
→ confirm lock screen active → ydotool types password
→ GNOME unlocks → OWNER_PRESENT
→ log event

**C. Stranger at locked screen**

LOCKED_EMPTY → detector: face present → recognizer: NOT owner (confident)
→ overlay: "You are not authorized"
→ piper TTS: "Access denied. This workstation is locked."
→ do NOT inject → LOCKED_STRANGER
→ stranger leaves → LOCKED_EMPTY
→ log event (+ optional snapshot, default off)

**D. Uncertain read**

face present, confidence below match AND below stranger
→ hold up to lock_grace_max_seconds (10s)
→ becomes confident owner → treat as B
→ becomes confident stranger → treat as C
→ stays uncertain past 10s → LOCK

**E. Manual password override**

anyone types correct password at lock screen
→ GNOME unlocks (normal)
→ watcher detects unlock event
→ Sentinel → PAUSED (configurable: on_manual_unlock: pause|disable)
→ log event; sentinel resume or reboot restores ENABLED

---

## 6. Technology stack

| Layer | Choice | Why |
|---|---|---|
| Language | Python 3.12 | Fast to build, rich CV/TTS libs |
| Detection | OpenCV / MediaPipe | Cheap, runs many fps on CPU |
| Recognition | dlib / InsightFace (on-demand) | Local embeddings, fires near state changes only |
| TTS | piper (offline neural) | Natural, no network |
| Password store | libsecret (GNOME Keyring) | Never plaintext |
| Injection | ydotool / wtype | Wayland-compatible virtual input |
| Config | YAML (PyYAML) | Human-tunable |
| Service | systemd --user | No root, no system policy |
| UI | CLI + GNOME Shell extension | Minimal, native feel |
| Logging | JSONL in ~/.local/share/sentinel/events/ | Grep-able, local |
| Repo | MIT, pyproject.toml, install.sh, systemd unit | Standard |

---

## 7. Configuration surface

See `config.example.yaml` at repo root. All timings, thresholds, and toggles are tunable without touching code.

Key keys:
- `presence.lock_grace_seconds` (5)
- `presence.lock_grace_stranger_seconds` (0)
- `presence.lock_grace_max_seconds` (10)
- `recognition.unlock_confirm_seconds` (1.5)
- `unlock.enable_auto_unlock` (true)
- `privacy.snapshot_on_unauthorized` (false)
- `on_manual_unlock` (pause)

---

## 8. Implementation phases

| Phase | Deliverable | Verification | Rollback |
|---|---|---|---|
| 0 | Design + security docs, repo skeleton, config | Review | n/a |
| 1 | Camera + detection + presence state machine + lock-on-leave | Leave desk → locks in ~5s | `sentinel pause` |
| 2 | Recognition + enrollment + auto-unlock behind flag | Return → unlocks; stranger → no unlock | flip flag false |
| 3 | Stranger overlay + piper TTS + event log | Stranger sits → voice + overlay | disable in YAML |
| 4 | CLI, top-bar toggle, manual-override detection, watchdog, GitHub polish | Full end-to-end + demo GIF | stop service |

Each phase ends with a verification command and a rollback command. No phase touches the next until the current one is proven.

---

## 9. Out of scope (v1)

- Liveness / anti-spoof (photo-of-owner attack)
- GDM-level face unlock
- Multi-user / multi-face profiles
- Mobile companion app
- Remote/network control
- Cloud sync, analytics
- Custom lock screen

---

## 10. Success criteria

- Owner leaves → screen locks within ~5s.
- Owner returns → unlocks without typing, in under ~3s of face visible.
- Stranger at locked screen → voice + overlay, no unlock.
- `sentinel pause` → camera LED off, vanilla GNOME, instantly.
- `sentinel disable` → persists across reboot; only `sentinel enable` restores.
- Owner cannot be permanently locked out under any single-component failure.
- Clean, documented, MIT-licensed GitHub repo.