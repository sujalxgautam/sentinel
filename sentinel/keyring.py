"""Password storage for Sentinel using GNOME Keyring (libsecret).

Your password is stored in the GNOME Keyring under service "sentinel",
username "owner". It is NEVER written to YAML, logs, or the repo.

CLI:
  python -m sentinel.keyring --set       -> prompt for password, store it
  python -m sentinel.keyring --delete    -> remove stored password
  python -m sentinel.keyring --check     -> verify a password is stored (no reveal)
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


def set_password(password: str) -> None:
    bus, coll = _bus_and_collection()
    # Remove any existing entry first so we don't accumulate duplicates.
    for item in coll.search_items({"service": SERVICE, "username": USERNAME}):
        item.delete()
    attrs = {"service": SERVICE, "username": USERNAME, "application": "sentinel"}
    coll.create_item(LABEL, attrs, password.encode("utf-8"))


def get_password() -> str:
    bus, coll = _bus_and_collection()
    for item in coll.search_items({"service": SERVICE, "username": USERNAME}):
        return item.get_secret().decode("utf-8")
    raise KeyringError("no stored password; run: python -m sentinel.keyring --set")


def has_password() -> bool:
    bus, coll = _bus_and_collection()
    return any(coll.search_items({"service": SERVICE, "username": USERNAME}))


def delete_password() -> bool:
    bus, coll = _bus_and_collection()
    deleted = False
    for item in coll.search_items({"service": SERVICE, "username": USERNAME}):
        item.delete()
        deleted = True
    return deleted


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinel.keyring")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--set", action="store_true", help="store the password (prompts)")
    g.add_argument("--delete", action="store_true", help="remove stored password")
    g.add_argument("--check", action="store_true", help="check if a password is stored")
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
            ok = delete_password()
            print("deleted" if ok else "nothing to delete")
            return 0
    except KeyringError as exc:
        print(f"keyring error: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(_main())
