"""The lock file of a pair: one run at a time (spec section 4.3).

The operating system holds the lock (`fcntl.flock`, Linux and macOS, local file systems):
a run that ends or crashes frees it, so a stale lock never blocks and two runs never race.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
from pathlib import Path
from types import TracebackType

from zotpair.errors import LockedError
from zotpair.paths import FILE_MODE, ensure_dir, iso

_ATTEMPTS = 5


def _describe(fd: int) -> str:
    """Return "process <pid>, started <time>" from the content of a lock file, or ""."""
    os.lseek(fd, 0, os.SEEK_SET)
    raw = os.read(fd, 4096)
    if not raw.strip():
        return ""
    try:
        info = json.loads(raw)
        return f"process {int(info['pid'])}, started {info.get('started', '?')}"
    except (ValueError, KeyError, TypeError):
        return "unreadable content"


class PairLock:
    """Hold `state.lock` while a run works on a pair."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.stale: str | None = None  # the earlier run that did not finish, if any
        self._fd: int | None = None

    def acquire(self) -> None:
        """Take the lock, or stop with exit code 3 if another run holds it."""
        ensure_dir(self.path.parent)
        for _ in range(_ATTEMPTS):
            fd = os.open(self.path, os.O_CREAT | os.O_RDWR, FILE_MODE)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                holder = _describe(fd) or "content not written yet"
                os.close(fd)
                raise LockedError(
                    f"Another zotpair run ({holder}) holds {self.path}. Wait for it to finish."
                ) from None
            # Another run may have removed the file between open and flock: lock the current file.
            try:
                current = os.stat(self.path).st_ino == os.fstat(fd).st_ino
            except FileNotFoundError:
                current = False
            if not current:
                os.close(fd)
                continue
            earlier = _describe(fd)
            if earlier:
                self.stale = (
                    f"The previous run ({earlier}) did not finish; "
                    f"zotpair took over its lock {self.path}."
                )
            os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, json.dumps({"pid": os.getpid(), "started": iso()}).encode())
            os.fsync(fd)
            self._fd = fd
            return
        raise LockedError(f"Could not take the lock {self.path}. Run again.")

    def release(self) -> None:
        """Remove the lock file if it is still this run's file, then free the lock."""
        if self._fd is None:
            return
        try:
            with contextlib.suppress(FileNotFoundError):
                if os.stat(self.path).st_ino == os.fstat(self._fd).st_ino:
                    self.path.unlink()
        finally:
            os.close(self._fd)
            self._fd = None

    def __enter__(self) -> PairLock:
        self.acquire()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()
