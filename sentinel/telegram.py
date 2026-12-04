"""Telegram notifications for Sentinel (opt-in, text-only).

Reads token + chat_id from GNOME Keyring. Sends a single HTTPS POST per event.
No persistent connection, no polling, no snapshot uploads.

Disabled by default. Enable by setting `telegram.enabled: true` in config AND
storing credentials via `python -m sentinel.keyring --set-telegram`.

CLI:
  python -m sentinel.telegram --test
  python -m sentinel.telegram --send "message text"
"""

from __future__ import annotations

import argparse
import sys
import urllib.error
import urllib.parse
import urllib.request

from sentinel.keyring import (
    KeyringError,
    get_telegram_chat_id,
    get_telegram_token,
    has_telegram,
)


class TelegramError(RuntimeError):
    pass


def is_enabled(config: dict) -> bool:
    return bool(config.get("telegram", {}).get("enabled", False))


def send_message(text: str) -> None:
    """POST a single message to Telegram. Raises TelegramError on failure."""
    if not has_telegram():
        raise TelegramError(
            "telegram credentials missing; run: python -m sentinel.keyring --set-telegram"
        )
    token = get_telegram_token()
    chat_id = get_telegram_chat_id()
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "true",
    }).encode("utf-8")

    req = urllib.request.Request(url, data=body, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status != 200:
                raise TelegramError(f"telegram returned HTTP {resp.status}")
    except urllib.error.HTTPError as exc:
        raise TelegramError(f"telegram HTTP {exc.code}: {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise TelegramError(f"network error: {exc.reason}") from exc
    except OSError as exc:
        raise TelegramError(f"network error: {exc}") from exc


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinel.telegram")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--test", action="store_true", help="send a test message")
    g.add_argument("--send", help="send this literal text")
    args = parser.parse_args(argv)

    try:
        if args.test:
            send_message("Sentinel test — Telegram integration works.")
            print("test message sent.")
            return 0
        send_message(args.send)
        print(f"message sent ({len(args.send)} chars).")
        return 0
    except (TelegramError, KeyringError) as exc:
        print(f"telegram error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(_main())
