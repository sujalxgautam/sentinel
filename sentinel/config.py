"""Sentinel configuration loading, merging, and validation.

Priority (highest wins):
  1. explicit path passed to load_config()
  2. ~/.config/sentinel/config.yaml  (user's live config)
  3. <repo>/config.example.yaml       (shipped defaults)
  4. built-in DEFAULTS                 (guarantees every key exists)

No camera, no lock, no daemon. Pure functions only.
"""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

import yaml

# ---------------------------------------------------------------------------
# Built-in defaults. Every key the daemon reads MUST exist here so a missing
# user config never crashes anything.
# ---------------------------------------------------------------------------
DEFAULTS: dict[str, Any] = {
    "camera": {
        "device": "/dev/video0",
        "fps": 10,
    },
    "detection": {
        "model": "yunet",
        "model_path": None,  # resolved relative to package if None
        "score_threshold": 0.6,
        "nms_threshold": 0.3,
        "top_k": 5000,
    },
    "presence": {
        "lock_grace_seconds": 5,
        "lock_grace_stranger_seconds": 0,
        "lock_grace_max_seconds": 10,
        "dry_run": True,  # Phase 1 safety: log "would lock" instead of locking
    },
    "unlock": {
        "enable_auto_unlock": False,  # Phase 2
        "method": "ydotool",
    },
    "privacy": {
        "snapshot_on_unauthorized": False,
        "release_camera_on_off": True,
    },
    "on_manual_unlock": "pause",
    "logging": {
        "dir": "~/.local/share/sentinel/events/",
        "level": "info",
    },
}

# Keys whose values must be non-negative numbers (seconds / counts).
_NONNEG_KEYS = {
    ("presence", "lock_grace_seconds"),
    ("presence", "lock_grace_stranger_seconds"),
    ("presence", "lock_grace_max_seconds"),
}

# Keys whose values must be in [0, 1].
_UNIT_INTERVAL_KEYS = {
    ("detection", "score_threshold"),
    ("detection", "nms_threshold"),
}

# Keys whose values must be strictly positive numbers.
_POSITIVE_KEYS = {
    ("camera", "fps"),
}


class ConfigError(ValueError):
    """Raised when configuration is invalid."""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def repo_root() -> Path:
    """Return the repository root (parent of the `sentinel` package dir)."""
    return Path(__file__).resolve().parent.parent


def default_example_path() -> Path:
    """Path to the shipped example config."""
    return repo_root() / "config.example.yaml"


def user_config_path() -> Path:
    """Path to the user's live config (may not exist)."""
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "sentinel" / "config.yaml"


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge `override` into a copy of `base`."""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if (
            key in result
            and isinstance(result[key], dict)
            and isinstance(value, dict)
        ):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: top-level YAML must be a mapping, got {type(data).__name__}")
    return data


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise ConfigError(message)


def _validate(config: dict[str, Any]) -> None:
    """Validate the merged config. Raises ConfigError on bad values."""
    for section, key in _NONNEG_KEYS:
        value = config[section][key]
        _check(
            isinstance(value, (int, float)) and value >= 0,
            f"{section}.{key} must be a non-negative number, got {value!r}",
        )

    for section, key in _POSITIVE_KEYS:
        value = config[section][key]
        _check(
            isinstance(value, (int, float)) and value > 0,
            f"{section}.{key} must be a positive number, got {value!r}",
        )

    for section, key in _UNIT_INTERVAL_KEYS:
        value = config[section][key]
        _check(
            isinstance(value, (int, float)) and 0.0 <= value <= 1.0,
            f"{section}.{key} must be between 0 and 1, got {value!r}",
        )

    model = config["detection"]["model"]
    _check(
        model in {"yunet"},
        f"detection.model must be 'yunet' (only supported detector), got {model!r}",
    )

    action = config["on_manual_unlock"]
    _check(
        action in {"pause", "disable"},
        f"on_manual_unlock must be 'pause' or 'disable', got {action!r}",
    )

    level = config["logging"]["level"]
    _check(
        level in {"debug", "info", "warning", "error"},
        f"logging.level must be one of debug/info/warning/error, got {level!r}",
    )

    # Soft sanity: stranger grace must not exceed the max cap.
    _check(
        config["presence"]["lock_grace_stranger_seconds"]
        <= config["presence"]["lock_grace_max_seconds"],
        "presence.lock_grace_stranger_seconds must be <= presence.lock_grace_max_seconds",
    )


def resolve_model_path(config: dict[str, Any]) -> Path:
    """Return the absolute path to the YuNet model file."""
    configured = config["detection"].get("model_path")
    if configured:
        return Path(os.path.expanduser(configured))
    return repo_root() / "sentinel" / "models" / "face_detection_yunet_2023mar.onnx"


def load_config(path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Load, merge, validate, and return the configuration dict.

    Order of precedence (later wins): DEFAULTS < example < user < explicit path.
    """
    merged = copy.deepcopy(DEFAULTS)

    example = default_example_path()
    if example.is_file():
        merged = _deep_merge(merged, _load_yaml(example))

    user = user_config_path()
    if user.is_file():
        merged = _deep_merge(merged, _load_yaml(user))

    if path is not None:
        explicit = Path(path).expanduser()
        if not explicit.is_file():
            raise ConfigError(f"explicit config path does not exist: {explicit}")
        merged = _deep_merge(merged, _load_yaml(explicit))

    _validate(merged)
    return merged


# ---------------------------------------------------------------------------
# Allow `python -m sentinel.config` to print the merged config for verification.
# ---------------------------------------------------------------------------
def _main() -> int:
    try:
        cfg = load_config()
    except ConfigError as exc:
        print(f"config error: {exc}")
        return 1
    print("# merged Sentinel configuration")
    print(yaml.safe_dump(cfg, sort_keys=False))
    print(f"# model: {resolve_model_path(cfg)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())