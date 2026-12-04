"""Credential storage for Sentinel using GNOME Keyring (libsecret).

Stores under service "sentinel":
  - password        (username "owner")             — lock-screen password
  - telegram token  (username "telegram-token")    — bot token
  - telegram chat   (username "telegram-chat-id")  — chat id

Nothing is written to YAML, logs, or the repo.

CLI:
  python -m sentinel.keyring --set              # store password
  python -m sentinel.keyring --delete           # remove password
  python -m sentinel.keyring --check            # password stored?
  python -m sentinel.keyring --set-telegram     # store token + chat id
  python -m sentinel.keyring --check-telegram   # telegram creds stored?
  python -m sentinel.keyring --delete-telegram  # remove telegram creds
"""

from __future__ import annotations

import argparse
import getpass
import sys

import secretstorage

SERVICE = "sentinel"
USERNAME = "owner"
LABEL = "Sentinel — owner lock-screen password"


class KeyringError(RuntimeError):
    pass


def _bus_and_collection():
    try:
        bus = secretstorage.dbus_init()
        coll = secretstorage.get_default_collection(bus)
    except Exception as exc:
        raise KeyringError(f"cannot reach GNOME Keyring: {exc}") from exc
    if coll.is_locked():
        try:
            coll.unlock()
        except Exception as exc:
            raise KeyringError(f"keyring is locked and unlock failed: {exc}") from exc
    return bus, coll


def _set_item(username: str, label: str, value: str) -> None:
    bus, coll = _bus_and_collection()
    for item in coll.search_items({"service": SERVICE, "username": username}):
        item.delete()
    attrs = {"service": SERVICE, "username": username, "application": "sentinel"}
    coll.create_item(label, attrs, value.encode("utf-8"))


def _get_item(username: str) -> str:
    bus, coll = _bus_and_collection()
    for item in coll.search_items({"service": SERVICE, "username": username}):
        return item.get_secret().decode("utf-8")
    raise KeyringError(f"no stored value for {username!r}")


def _has_item(username: str) -> bool:
    bus, coll = _bus_and_collection()
    return any(coll.search_items({"service": SERVICE, "username": username}))


def _delete_item(username: str) -> int:
    bus, coll = _bus_and_collection()
    n = 0
    for item in coll.search_items({"service": SERVICE, "username": username}):
        item.delete()
        n += 1
    return n


# -- password --------------------------------------------------------------
def set_password(password: str) -> None:
    _set_item(USERNAME, LABEL, password)


def get_password() -> str:
    return _get_item(USERNAME)


def has_password() -> bool:
    return _has_item(USERNAME)


def delete_password() -> bool:
    return _delete_item(USERNAME) > 0


# -- telegram --------------------------------------------------------------
def set_telegram_token(token: str) -> None:
    _set_item("telegram-token", "Sentinel — Telegram bot token", token)


def get_telegram_token() -> str:
    return _get_item("telegram-token")


def set_telegram_chat_id(chat_id: str) -> None:
    _set_item("telegram-chat-id", "Sentinel — Telegram chat ID", chat_id)


def get_telegram_chat_id() -> str:
    return _get_item("telegram-chat-id")


def has_telegram() -> bool:
    return _has_item("telegram-token") and _has_item("telegram-chat-id")


def delete_telegram() -> int:
    return _delete_item("telegram-token") + _delete_item("telegram-chat-id")


# -- CLI -------------------------------------------------------------------
def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinel.keyring")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--set", action="store_true", help="store lock-screen password")
    g.add_argument("--delete", action="store_true", help="remove lock-screen password")
    g.add_argument("--check", action="store_true", help="password stored?")
    g.add_argument("--set-telegram", action="store_true", help="store telegram token + chat id")
    g.add_argument("--check-telegram", action="store_true", help="telegram creds stored?")
    g.add_argument("--delete-telegram", action="store_true", help="remove telegram creds")
    args = parser.parse_args(argv)

    try:
        if args.set:
            pw1 = getpass.getpass("password: ")
            if not pw1:
                print("error: empty password", file=sys.stderr)
                return 2
            pw2 = getpass.getpass("confirm : ")
            if pw1 != pw2:
                print("error: passwords do not match", file=sys.stderr)
                return 2
            set_password(pw1)
            print("password stored in GNOME Keyring.")
            return 0
        if args.check:
            print("stored" if has_password() else "not stored")
            return 0
        if args.delete:
            print("deleted" if delete_password() else "nothing to delete")
            return 0
        if args.set_telegram:
            tok = getpass.getpass("telegram bot token: ").strip()
            chat = getpass.getpass("telegram chat id : ").strip()
            if not tok or not chat:
                print("error: both fields required", file=sys.stderr)
                return 2
            set_telegram_token(tok)
            set_telegram_chat_id(chat)
            print("telegram credentials stored in GNOME Keyring.")
            return 0
        if args.check_telegram:
            print("stored" if has_telegram() else "not stored")
            return 0
        if args.delete_telegram:
            print(f"deleted {delete_telegram()} telegram credential(s)")
            return 0
    except KeyringError as exc:
        print(f"keyring error: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(_main())
