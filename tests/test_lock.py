"""The pair lock: one run at a time, also across processes and after a crash."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from zotpair.errors import LockedError
from zotpair.lock import PairLock

HOLD_WITH_PAIRLOCK = (
    "import sys, time\n"
    "from pathlib import Path\n"
    "from zotpair.lock import PairLock\n"
    "PairLock(Path(sys.argv[1])).acquire()\n"
    "print('held', flush=True)\n"
    "time.sleep(60)\n"
)
HOLD_EMPTY_FILE = (
    "import fcntl, os, sys, time\n"
    "fd = os.open(sys.argv[1], os.O_CREAT | os.O_RDWR, 0o600)\n"
    "fcntl.flock(fd, fcntl.LOCK_EX)\n"
    "print('held', flush=True)\n"
    "time.sleep(60)\n"
)


def holder(script: str, path: Path) -> Iterator[subprocess.Popen[str]]:
    process = subprocess.Popen(  # noqa: S603 - this Python, a fixed test script
        [sys.executable, "-c", script, str(path)], stdout=subprocess.PIPE, text=True
    )
    try:
        assert process.stdout is not None
        assert process.stdout.readline().strip() == "held"
        yield process
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()
        if process.stdout is not None:
            process.stdout.close()


@pytest.fixture
def lock_path(tmp_path: Path) -> Path:
    return tmp_path / "pair" / "state.lock"


def test_second_process_gets_locked(lock_path: Path) -> None:
    lock_path.parent.mkdir()
    for _ in holder(HOLD_WITH_PAIRLOCK, lock_path):
        with pytest.raises(LockedError):
            PairLock(lock_path).acquire()


def test_killed_holder_frees_lock(lock_path: Path) -> None:
    lock_path.parent.mkdir()
    for process in holder(HOLD_WITH_PAIRLOCK, lock_path):
        os.kill(process.pid, signal.SIGKILL)
        process.wait()
        lock = PairLock(lock_path)
        lock.acquire()
        assert lock.stale is not None and str(process.pid) in lock.stale
        lock.release()
        assert not lock_path.exists()


def test_empty_lock_file_is_not_a_race(lock_path: Path) -> None:
    lock_path.parent.mkdir()
    for _ in holder(HOLD_EMPTY_FILE, lock_path):
        with pytest.raises(LockedError):
            PairLock(lock_path).acquire()


def test_release_only_removes_own_lock(lock_path: Path) -> None:
    lock = PairLock(lock_path)
    lock.acquire()
    lock_path.unlink()
    lock_path.write_text('{"pid": 1, "started": "other run"}')
    lock.release()
    assert lock_path.read_text() == '{"pid": 1, "started": "other run"}'
