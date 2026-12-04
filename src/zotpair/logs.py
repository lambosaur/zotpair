"""Session logs: JSON Lines, one event per line (spec section 4.4)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from zotpair.paths import FILE_MODE, ensure_dir, iso

EVENTS = ("run_start", "plan", "write", "conflict", "choice", "warning", "error", "run_end")


class RunLog:
    """Append the events of one run to the log of its session."""

    def __init__(self, logs_dir: Path, session: str, run: int) -> None:
        self.path = logs_dir / f"{session}.jsonl"
        self.session = session
        self.run = run

    def event(self, event: str, **fields: Any) -> None:  # noqa: ANN401 - JSON values
        """Append one event."""
        if event not in EVENTS:
            raise ValueError(f"unknown log event {event!r}")
        record = {"time": iso(), "session": self.session, "run": self.run, "event": event, **fields}
        ensure_dir(self.path.parent)
        fd = os.open(self.path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, FILE_MODE)
        with os.fdopen(fd, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def prune(logs_dir: Path, keep: int, protect: str | None = None) -> list[Path]:
    """Delete the oldest log files beyond `keep`. Never delete the log named `protect`."""
    if not logs_dir.is_dir():
        return []
    files = sorted(logs_dir.glob("*.jsonl"), key=lambda p: p.name, reverse=True)
    removed = []
    for path in files[keep:]:
        if protect is not None and path.stem == protect:
            continue
        path.unlink(missing_ok=True)
        removed.append(path)
    return removed
