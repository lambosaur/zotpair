"""The lock file of a pair: one run at a time (spec section 4.3)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import TracebackType

from zotpair.errors import LockedError
from zotpair.paths import FILE_MODE, ensure_dir, iso


def _running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class PairLock:
    """Hold `state.lock` while a run works on a pair."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.stale: str | None = None  # message about a stale lock that was removed
        self._held = False

    def acquire(self) -> None:
        """Create the lock file, or stop with exit code 3 if another run holds it."""
        ensure_dir(self.path.parent)
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, FILE_MODE)
            except FileExistsError:
                self._handle_existing()
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"pid": os.getpid(), "started": iso()}, handle)
            self._held = True
            return
        raise LockedError(f"Could not take the lock {self.path}. Run again.")

    def _handle_existing(self) -> None:
        try:
            info = json.loads(self.path.read_text(encoding="utf-8"))
            pid = int(info["pid"])
            started = str(info.get("started", "?"))
        except (OSError, ValueError, KeyError, TypeError):
            pid, started = -1, "?"
        if pid > 0 and _running(pid):
            raise LockedError(
                f"Another zotpair run (process {pid}, started {started}) holds {self.path}. "
                "Wait for it to finish."
            )
        self.stale = f"Removed a stale lock {self.path} (process {pid}, started {started})."
        self.path.unlink(missing_ok=True)

    def release(self) -> None:
        """Remove the lock file."""
        if self._held:
            self.path.unlink(missing_ok=True)
            self._held = False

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
