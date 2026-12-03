"""The local key: authorization, storage and use (spec section 3.2).

The key is never printed, logged or sent anywhere other than localhost.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from pathlib import Path

import keyring
import keyring.errors
from keyring.backends import fail

from zotpair.api import LocalApi
from zotpair.errors import AuthorizationError
from zotpair.paths import write_private

SERVICE = "zotpair"
APP_NAME = "zotpair"


def keyring_usable() -> bool:
    """Return True if an OS keyring backend is available."""
    backend = keyring.get_keyring()
    if isinstance(backend, fail.Keyring):
        return False
    return not (hasattr(backend, "backends") and not getattr(backend, "backends", None))


class KeyStore:
    """Store the local key of one Zotero database (one `Zotero-Server-ID`)."""

    def __init__(self, home: Path, server_id: str) -> None:
        self.file = home / "local_key"
        self.server_id = server_id

    def get(self) -> str | None:
        """Return the stored key, or None."""
        if keyring_usable():
            try:
                value = keyring.get_password(SERVICE, self.server_id)
            except keyring.errors.KeyringError:
                value = None
            if value:
                return value
        if self.file.is_file():
            return self.file.read_text(encoding="utf-8").strip() or None
        return None

    def set(self, key: str) -> str | None:
        """Store the key. Return a warning if it went to the fallback file."""
        if keyring_usable():
            try:
                keyring.set_password(SERVICE, self.server_id, key)
                return None
            except keyring.errors.KeyringError:
                pass
        write_private(self.file, key + "\n")
        return self.fallback_warning()

    def delete(self) -> None:
        """Delete the stored key from the keyring and from the fallback file."""
        if keyring_usable():
            with contextlib.suppress(keyring.errors.KeyringError):
                keyring.delete_password(SERVICE, self.server_id)
        self.file.unlink(missing_ok=True)

    def uses_file(self) -> bool:
        """Return True if the key is (or will be) in the fallback file."""
        return self.file.is_file() or not keyring_usable()

    def location(self) -> str:
        """Describe where the key is stored."""
        if self.uses_file():
            return f"file {self.file} (mode 0600; no keyring backend)"
        backend = keyring.get_keyring()
        return f'OS keyring "{backend.name}", service "{SERVICE}", user "{self.server_id}"'

    def fallback_warning(self) -> str:
        """Return the warning that each run prints when the key is in the fallback file."""
        return (
            f"No keyring backend is available: the local key is in {self.file} (mode 0600). "
            "Install a keyring backend to keep it out of the file system."
        )


def notice(store: KeyStore) -> str:
    """Return the text that zotpair shows before it asks Zotero for a key."""
    return (
        "zotpair needs a write key from Zotero.\n"
        "  - The key permits writes and deletions in every library that you can edit,\n"
        "    not only in the pair. zotpair checks each write against the pair before it sends it.\n"
        f"  - zotpair stores the key in: {store.location()}.\n"
        "  - To revoke it: Zotero > Settings > Advanced > Clear Write Authorizations.\n"
        "    This also revokes the keys of other tools.\n"
        'When you press Enter, Zotero shows a dialog. Click "Always Allow".'
    )


def authorize(
    api: LocalApi,
    store: KeyStore,
    interactive: bool,
    say: Callable[[str], None],
    wait: Callable[[], None],
) -> str:
    """Run the authorization flow and store the key. Return the key."""
    if not interactive:
        raise AuthorizationError(
            "No local key is stored, and this run has no terminal to ask for one. "
            "Run `zotpair sync <pair> --execute` once in a terminal."
        )
    say(notice(store))
    wait()
    answer = api.authorize(APP_NAME)
    key = answer.get("key")
    if not key:
        raise AuthorizationError("Zotero gave no key. Run again and click Always Allow.")
    if answer.get("remember") is not True:
        raise AuthorizationError(
            'You clicked "Allow": that key permits one write only, and a sync needs many. '
            'Run again and click "Always Allow".'
        )
    warning = store.set(str(key))
    if warning:
        say(f"Warning: {warning}")
    return str(key)


def ensure_key(
    api: LocalApi,
    store: KeyStore,
    interactive: bool,
    say: Callable[[str], None],
    wait: Callable[[], None],
) -> str:
    """Return the stored key, or run the authorization flow if there is none."""
    key = store.get()
    if key is None:
        key = authorize(api, store, interactive, say, wait)
    elif store.uses_file():
        say(f"Warning: {store.fallback_warning()}")
    api.key = key
    return key
