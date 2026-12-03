# Sentinel — Setup

> **Status:** Phase 0 placeholder. Full instructions arrive in Phase 4.

## Overview (planned)

1. Install dependencies:

sudo dnf install python3.12 python3.12-pip ydotool piper libsecret

2. Clone this repo and `cd` into it.
3. Run `./install.sh` (Phase 4).
4. Run `sentinel enroll` to capture face photos.
5. Run `sentinel on` to start.

## Recovery

If anything goes wrong:
- `Ctrl+Alt+F3` for a TTY.
- `sentinel disable` to hard-off Sentinel (persists across reboot).
- `./install.sh --uninstall` (Phase 4) to remove everything.

See [`SECURITY.md`](SECURITY.md) for the full recovery chain.
EOF

echo "Message C files written."