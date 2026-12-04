"""Errors that stop a run, and the exit code of each (spec section 5.1)."""

from __future__ import annotations

from enum import IntEnum


class Exit(IntEnum):
    """Exit codes of the CLI."""

    OK = 0
    ERROR = 1
    CONFLICTS = 2
    LOCKED = 3
    ZOTERO = 4
    MISSING = 5


class ZotpairError(Exception):
    """An error that stops the run. The message states the cause, the object and the action."""

    exit_code: Exit = Exit.ERROR

    def __init__(self, message: str, exit_code: Exit | None = None) -> None:
        super().__init__(message)
        if exit_code is not None:
            self.exit_code = exit_code


class ConfigError(ZotpairError):
    """The config file, the state file or the conflicts file is not valid."""


class WriteGuardError(ZotpairError):
    """A write targets an object outside the pair (spec section 3.3)."""


class ApiError(ZotpairError):
    """The local API gave an unexpected response."""


class UnresolvedRef(ApiError):
    """A folder or item of the other side has no counterpart yet."""


class PreconditionFailed(ApiError):
    """An object changed between the read and the write (HTTP 412)."""


class KeyRejected(ZotpairError):
    """Zotero rejected the stored local key (HTTP 401)."""

    exit_code = Exit.ZOTERO


class ZoteroUnavailable(ZotpairError):
    """Zotero is not reachable, or it is the wrong database or version."""

    exit_code = Exit.ZOTERO


class WriteOutcomeUnknown(ZoteroUnavailable):
    """The answer to a write was lost: Zotero may have applied it."""


class AuthorizationError(ZotpairError):
    """The user denied the authorization, or zotpair cannot ask for it."""

    exit_code = Exit.ZOTERO


class LockedError(ZotpairError):
    """Another run holds the lock of the pair."""

    exit_code = Exit.LOCKED


class MissingError(ZotpairError):
    """The personal collection or the group does not exist."""

    exit_code = Exit.MISSING


class InternalError(ZotpairError):
    """An unexpected error or an interruption. The message names the log of the run."""


class ConflictsOpen(ZotpairError):
    """The sync stopped on conflicts, or the conflicts file has open choices."""

    exit_code = Exit.CONFLICTS
