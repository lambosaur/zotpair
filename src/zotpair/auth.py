"""The local key: authorization, storage and use: the key is asked for once and stored.

The key is never printed, logged or sent anywhere other than localhost.
"""

from __future__ import annotations

import os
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


KEY_STORE_ENV = "ZOTPAIR_KEY_STORE"  # keyring (default) | file
_FILE_HINT = "or run with ZOTPAIR_KEY_STORE=file (see README.md, Scheduling)"


def keyring_usable() -> bool:
    """Return True if an OS keyring backend is available."""
    backend = keyring.get_keyring()
    if isinstance(backend, fail.Keyring):
        return False
    return not (hasattr(backend, "backends") and not getattr(backend, "backends", None))


class KeyStore:
    """Store the local key of one Zotero database (one `Zotero-Server-ID`).

    The key goes to the OS keyring, or to the file `local_key` when `ZOTPAIR_KEY_STORE=file`
    or when no keyring backend exists. The file holds one line `<server id> <key>` per database.
    """

    def __init__(self, home: Path, server_id: str) -> None:
        self.file = home / "local_key"
        self.server_id = server_id
        mode = os.environ.get(KEY_STORE_ENV, "keyring")
        if mode not in ("keyring", "file"):
            raise AuthorizationError(f'{KEY_STORE_ENV} is "{mode}". Use keyring or file.')
        self.reason: str | None = None  # why the file is used, if it is
        if mode == "file":
            self.reason = f"{KEY_STORE_ENV}=file"
        elif not keyring_usable():
            self.reason = "no keyring backend is available"

    @property
    def uses_file(self) -> bool:
        """Return True if the key is stored in the file."""
        return self.reason is not None

    def _file_keys(self) -> dict[str, str]:
        if not self.file.is_file():
            return {}
        keys: dict[str, str] = {}
        for line in self.file.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) == 2:
                keys[parts[0]] = parts[1]
        return keys

    def _write_file(self, keys: dict[str, str]) -> None:
        if keys:
            write_private(self.file, "".join(f"{s} {k}\n" for s, k in keys.items()))
        else:
            self.file.unlink(missing_ok=True)

    def get(self) -> str | None:
        """Return the stored key, or None if no key is stored.

        Raises:
            AuthorizationError: the OS keyring cannot be read (locked, no session bus).
        """
        if self.uses_file:
            return self._file_keys().get(self.server_id)
        try:
            return keyring.get_password(SERVICE, self.server_id) or None
        except keyring.errors.KeyringError as exc:
            raise AuthorizationError(
                f"The OS keyring cannot be read ({exc.__class__.__name__}: {exc}). "
                f"Unlock it, {_FILE_HINT}."
            ) from exc

    def set(self, key: str) -> str | None:
        """Store the key. Return a warning if it went to the file."""
        if self.uses_file:
            keys = self._file_keys()
            keys[self.server_id] = key
            self._write_file(keys)
            return self.file_warning()
        try:
            keyring.set_password(SERVICE, self.server_id, key)
        except keyring.errors.KeyringError as exc:
            raise AuthorizationError(
                f"The OS keyring refused the key ({exc.__class__.__name__}: {exc}). "
                f"Unlock it, {_FILE_HINT}."
            ) from exc
        return None

    def delete(self) -> None:
        """Delete the stored key. Deleting a key that is not stored is not an error.

        Raises:
            AuthorizationError: the OS keyring refused to delete the key.
        """
        if self.uses_file:
            keys = self._file_keys()
            keys.pop(self.server_id, None)
            self._write_file(keys)
            return
        message = (
            "The rejected key could not be removed from the OS keyring ({exc}). "
            f'Remove the entry service "{SERVICE}", user "{self.server_id}" by hand, then run again.'
        )
        try:
            keyring.delete_password(SERVICE, self.server_id)
        except keyring.errors.PasswordDeleteError as exc:
            # Some backends (macOS) raise this for a refusal too, not only for a missing key.
            if self.get() is None:
                return
            raise AuthorizationError(message.format(exc=exc)) from exc
        except keyring.errors.KeyringError as exc:
            raise AuthorizationError(message.format(exc=exc)) from exc

    def location(self) -> str:
        """Describe where the key is stored."""
        if self.uses_file:
            return f"file {self.file} (mode 0600; {self.reason})"
        backend = keyring.get_keyring()
        return f'OS keyring "{backend.name}", service "{SERVICE}", user "{self.server_id}"'

    def file_warning(self) -> str | None:
        """Return the warning that each run prints when the key is in the file, else None."""
        if not self.uses_file:
            return None
        advice = (
            " Install a keyring backend to keep it out of the file system."
            if self.reason == "no keyring backend is available"
            else ""
        )
        return f"The local key is in {self.file} (mode 0600): {self.reason}.{advice}"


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
    command: str,
) -> str:
    """Run the authorization flow and store the key. Return the key; `api.key` stays unset.

    `command` is what the user repeats in a terminal when this run has none.

    Raises:
        AuthorizationError: no terminal, the dialog was denied, or a one-write key was given.
    """
    if not interactive:
        # The terminal run must store the key where this run reads it, else the user loops.
        env = f"{KEY_STORE_ENV}=file " if store.uses_file else ""
        raise AuthorizationError(
            "zotpair needs a write key from Zotero, and Zotero asks for it with a dialog that "
            f"this run cannot answer (no terminal). Open a terminal and run `{env}{command}` "
            "there once; after that, scheduled runs work."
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
    command: str,
) -> str:
    """Return the stored key, or run the authorization flow if there is none."""
    key = store.get()
    if key is None:
        key = authorize(api, store, interactive, say, wait, command)
    else:
        warning = store.file_warning()
        if warning:
            say(f"Warning: {warning}")
    api.key = key
    return key
