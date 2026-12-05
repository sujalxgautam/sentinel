#!/usr/bin/env bash
# Sentinel installer for Fedora Workstation / GNOME / Wayland.
# Idempotent. User-level only (except udev rule, which asks for sudo).
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$REPO_DIR/.venv"
VOICES="$HOME/.local/share/sentinel/voices"
VOICE="en_GB-jenny_dioco-medium"

say()  { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[!]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[x]\033[0m %s\n' "$*" >&2; exit 1; }

# --- 1. sanity -------------------------------------------------------------
say "checking environment"
[[ -f /etc/os-release ]] || die "not a Linux system"
. /etc/os-release
[[ "${ID:-}" == "fedora" ]] || die "this installer targets Fedora (got ID=$ID)"
[[ "${XDG_SESSION_TYPE:-}" == "wayland" ]] || warn "session is not Wayland ($XDG_SESSION_TYPE); Sentinel targets Wayland"
command -v python3 >/dev/null || die "python3 not found"

# --- 2. packages -----------------------------------------------------------
say "checking Fedora packages"
PKGS=(python3-opencv python3-secretstorage python3-piper-tts ydotool libnotify)
MISSING=()
for p in "${PKGS[@]}"; do
  rpm -q "$p" >/dev/null 2>&1 || MISSING+=("$p")
done
if (( ${#MISSING[@]} )); then
  warn "missing packages: ${MISSING[*]}"
  read -rp "install them now with sudo dnf? [y/N] " ans
  [[ "$ans" =~ ^[Yy]$ ]] || die "aborted; install missing packages and re-run"
  sudo dnf install -y "${MISSING[@]}"
fi

# --- 3. venv ---------------------------------------------------------------
say "creating project venv at $VENV (with --system-site-packages for the RPM OpenCV)"
if [[ ! -d "$VENV" ]]; then
  /usr/bin/python3 -m venv --system-site-packages "$VENV"
fi
"$VENV/bin/pip" install --upgrade pip >/dev/null

# --- 4. package ------------------------------------------------------------
say "installing Sentinel into the venv"
"$VENV/bin/pip" install -e "$REPO_DIR" >/dev/null

# --- 5. udev rule ----------------------------------------------------------
RULE_DST="/etc/udev/rules.d/60-ydotool.rules"
if ! sudo test -f "$RULE_DST"; then
  say "installing udev rule (needs sudo)"
  sudo groupadd -f ydotool
  sudo usermod -aG ydotool "$USER"
  sudo cp "$REPO_DIR/udev/60-ydotool.rules" "$RULE_DST"
  sudo udevadm control --reload
  sudo udevadm trigger
  warn "log out and back in for the ydotool group membership to take effect"
fi

# --- 6. systemd units (GENERATED with the correct venv path) ---------------
say "installing systemd user units (ExecStart points at this repo's venv)"
mkdir -p "$HOME/.config/systemd/user"

cat > "$HOME/.config/systemd/user/sentinel.service" <<UNIT
[Unit]
Description=Sentinel — presence-aware session guardian
Documentation=https://github.com/sujalxgautam/sentinel
After=graphical-session.target ydotoold.service
PartOf=graphical-session.target
StartLimitIntervalSec=60

[Service]
Type=simple
ExecCondition=/bin/sh -c '! test -f %h/.local/state/sentinel/disabled'
ExecStart=$VENV/bin/python -m sentinel.daemon --foreground
Restart=on-failure
RestartSec=5
StartLimitBurst=3

[Install]
WantedBy=graphical-session.target
UNIT

cat > "$HOME/.config/systemd/user/ydotoold.service" <<UNIT
[Unit]
Description=ydotool virtual input daemon (user)
PartOf=graphical-session.target

[Service]
Type=simple
ExecStart=/usr/bin/ydotoold
Restart=on-failure
RestartSec=2

[Install]
WantedBy=graphical-session.target
UNIT

systemctl --user daemon-reload
systemctl --user enable ydotoold.service sentinel.service

# --- 7. voice model --------------------------------------------------------
if [[ ! -f "$VOICES/$VOICE.onnx" ]]; then
  say "downloading voice model $VOICE (~63MB)"
  mkdir -p "$VOICES"
  base="https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_GB/jenny_dioco/medium/$VOICE"
  curl -L -o "$VOICES/$VOICE.onnx"      "$base.onnx?download=true"
  curl -L -o "$VOICES/$VOICE.onnx.json" "$base.onnx.json?download=true"
fi

# --- done ------------------------------------------------------------------
printf '\033[1;32mSentinel installed.\033[0m\n\n'
cat <<DONE
Next steps (one-time):
  1. Log out and back in (ydotool group).
  2. Enroll your face:
       cd "$REPO_DIR" && .venv/bin/python -m sentinel.enroll
  3. Store your lock-screen password:
       .venv/bin/python -m sentinel.keyring --set
  4. (optional) Telegram:
       .venv/bin/python -m sentinel.keyring --set-telegram
       then set telegram.enabled: true in ~/.config/sentinel/config.yaml
  5. Start:
       $VENV/bin/python -m sentinel.cli on

Contributors: to run tests, .venv/bin/pip install -e ".[dev]"
DONE
