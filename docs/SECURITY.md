# Sentinel — Security & Threat Model

> **Read this first.** Sentinel is a convenience layer. It is **not** a security boundary.

---

## 1. What Sentinel protects against

- Casual shoulder-surfing at an unattended desk.
- A colleague or stranger poking at your unlocked session while you step away.
- The realistic 90% case: you left the laptop open and walked off.

## 2. What Sentinel does NOT protect against

- A determined attacker with physical access to the machine.
- A printed photo or video of your face (no liveness detection in v1).
- Someone who knows your password.
- A compromised operating system or kernel.
- Malware running as your user.
- Network attacks (Sentinel makes no network calls, but your OS might).

If any of the above are in your threat model, **do not rely on Sentinel**. Use full-disk encryption, a strong password, and screen-lock-on-idle (which GNOME already provides).

---

## 3. The "I can always get back in" guarantee

Sentinel is designed so that **no single failure can permanently lock you out.** The recovery chain, in order:

1. **GDM password** — at boot, GDM is untouched. Your password always works.
2. **Lock-screen password** — GNOME's lock screen always accepts your password. Sentinel only *injects* it; it never *blocks* manual entry.
3. **TTY escape** — `Ctrl+Alt+F3` gives you a text console. Log in normally.
4. **`sentinel disable`** — from the TTY or a terminal: stops Sentinel, masks the systemd user unit, releases the camera, persists across reboot.
5. **Reboot** — if all else fails, reboot. On boot, if the disable flag is set, Sentinel stays off.
6. **Uninstall** — `install.sh --uninstall` (documented in `SETUP.md`) removes everything.

**If the camera fails, is covered, or the daemon crashes:** Sentinel locks and stays locked, and notifies you. It never fails open. You can always type your password.

---

## 4. Password handling

- The owner's password is stored in **GNOME Keyring** via `libsecret`.
- It is **never** written to a plaintext file, YAML, log, or environment variable.
- `sentinel forget-password` wipes it.
- The password is only read by the daemon at the moment of auto-unlock, then discarded from memory.
- **Threat:** if your user session is compromised, the attacker can read the keyring entry. This is equivalent to the attacker already having your session, so it does not meaningfully increase risk — but it is a real tradeoff of the password-injection approach. The alternative (a custom lock screen) is out of scope for v1.

---

## 5. Camera privacy

- Camera is **released** (LED off) whenever Sentinel is `PAUSED` or `DISABLED`.
- Camera is only active when Sentinel is `ENABLED`.
- No frames are written to disk unless `privacy.snapshot_on_unauthorized: true` (default `false`).
- Snapshots, if enabled, are stored locally in `~/.local/share/sentinel/events/` and never uploaded.
- No network calls are made by Sentinel. Ever. The README states this; the code will be auditable.

---

## 6. Face data

- Enrollment photos are stored in `~/.local/share/sentinel/enroll/` (local only).
- Face embeddings are computed locally and stored in `~/.local/share/sentinel/embeddings/`.
- No face data leaves the machine.
- `sentinel forget-face` (or manual deletion of those directories) removes all face data.

---

## 7. Modes and their security meaning

| Mode | Camera | Detection | Auto-unlock | Notes |
|---|---|---|---|---|
| ENABLED | active | yes | yes | Normal operation |
| PAUSED | released | no | no | Temporary; auto-resumes on reboot |
| DISABLED | released | no | no | Persistent; unit masked; only `sentinel enable` restores |

**Pause is not a security measure.** Anyone at the keyboard can pause Sentinel (top-bar toggle, `sentinel pause`). Pause is for convenience, not for protecting the machine. If you need to leave the machine unattended and secure, lock it (or let Sentinel lock it).

**Disable is the emergency brake.** It is CLI-only on purpose: no one-click nuclear button in the top bar.

---

## 8. systemd and permissions

- Sentinel runs as a **user-level** systemd service (`systemctl --user`). It has your user's privileges, no more.
- The only privilege escalation is a single **udev rule** granting `uinput` access to the `ydotool` group (or your user), so `ydotool` can inject keystrokes. This is documented in `udev/60-ydotool.rules`.
- No PAM modules, no GDM hooks, no SELinux policy changes, no polkit rules beyond the udev one.

---

## 9. Reporting / disclosure

This is a personal project. If you fork it and find a security issue, open an issue or a PR. There is no bug bounty. Be honest about what Sentinel is and isn't.

---

## 10. Honest summary

Sentinel makes your session *feel* alive and protects against casual snooping. It will not stop a determined attacker. It is designed so that **you can always get back in**, and so that **it never makes your machine less usable than vanilla GNOME**.
---

## 11. Network egress (Telegram — opt-in, default OFF)

Sentinel makes zero network calls by default. The one exception is the optional
Telegram notifier, which is disabled by default (`telegram.enabled: false`).

When enabled, Sentinel sends a text-only message on stranger events to
`api.telegram.org`, authenticated with a bot token stored in GNOME Keyring.

- Snapshots are never uploaded. They stay local under `~/.local/share/sentinel/events/`.
- The Telegram token and chat ID live in GNOME Keyring, not in YAML or the repo.
- Disable at any time: set `telegram.enabled: false` and restart the daemon.

The honest tradeoff: with Telegram off, Sentinel is fully local. With it on,
Sentinel talks to one external service, only when a stranger is detected, and
only sends text — never images, never face data.
