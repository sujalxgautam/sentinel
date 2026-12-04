"""Text-to-speech for Sentinel, using piper (offline neural TTS).

Reads voice model path from config (tts.voice + tts.voices_dir), synthesises
to a temp WAV, plays it through paplay/aplay, and cleans up.

No network. No cloud. Fully offline after the voice model is downloaded.

CLI:
  python -m sentinel.voice --say "hello"
  python -m sentinel.voice --stranger   # speaks the configured stranger message
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from sentinel.config import load_config


class VoiceError(RuntimeError):
    pass


def _piper_bin() -> str:
    p = shutil.which("piper")
    if not p:
        raise VoiceError("piper not found on PATH (dnf install python3-piper-tts)")
    return p


def _player_bin() -> str:
    for name in ("paplay", "pw-play", "aplay"):
        p = shutil.which(name)
        if p:
            return p
    raise VoiceError("no audio player found (tried paplay, pw-play, aplay)")


def _model_paths(config: dict) -> tuple[Path, Path]:
    tts = config.get("tts", {})
    voice = tts.get("voice", "en_GB-jenny_dioco-medium")
    voices_dir = Path(tts.get("voices_dir", "~/.local/share/sentinel/voices/")).expanduser()
    model = voices_dir / f"{voice}.onnx"
    cfg = voices_dir / f"{voice}.onnx.json"
    if not model.is_file():
        raise VoiceError(f"voice model not found: {model}")
    return model, cfg


def speak(text: str, config: dict | None = None) -> None:
    """Synthesise `text` with piper and play it. Blocks until playback finishes."""
    if config is None:
        config = load_config()
    model, cfg_path = _model_paths(config)
    piper = _piper_bin()
    player = _player_bin()

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav_path = Path(tmp.name)

    try:
        # piper reads text from stdin, writes WAV to --output_file
        synth = subprocess.run(
            [piper, "--model", str(model), "--output_file", str(wav_path)],
            input=text.encode("utf-8"),
            capture_output=True,
        )
        if synth.returncode != 0:
            raise VoiceError(
                f"piper exited {synth.returncode}: {synth.stderr.decode(errors='replace').strip()}"
            )
        if not wav_path.is_file() or wav_path.stat().st_size == 0:
            raise VoiceError("piper produced no audio")

        play = subprocess.run([player, str(wav_path)], capture_output=True)
        if play.returncode != 0:
            raise VoiceError(
                f"{player} exited {play.returncode}: {play.stderr.decode(errors='replace').strip()}"
            )
    finally:
        wav_path.unlink(missing_ok=True)


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinel.voice")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--say", help="speak this literal text")
    g.add_argument("--stranger", action="store_true",
                   help="speak the configured stranger message")
    args = parser.parse_args(argv)

    try:
        config = load_config()
        if args.stranger:
            text = config["tts"].get("stranger_message",
                                     "You are not authorized.")
            print(f"speaking stranger message: {text!r}")
            speak(text, config)
        else:
            print(f"speaking: {args.say!r}")
            speak(args.say, config)
        return 0
    except VoiceError as exc:
        print(f"voice error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(_main())
