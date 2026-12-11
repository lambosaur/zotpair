"""The conflicts file: write it, read the choices, validate them (spec sections 8.2 and 8.3)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from zotpair import yamlio
from zotpair.errors import ConfigError
from zotpair.paths import iso, write_private
from zotpair.plan import Conflict
from zotpair.state import ConflictRecord, Session

HEADER = """\
# zotpair conflicts — pair: {pair} — session: {session}
#
# The sync stopped. Nothing was written to either library.
# What to do:
#   1. For each entry below, set "choice" to one value from its "options" list.
#   2. Save this file.
#   3. Run: zotpair sync {pair} --execute
# The sync stops again if a "choice" is null or is not in "options".
# Do not change the other fields.
#
# Conflict types and options:
#   location          Item moved to a different folder on each side since the previous sync.
#                       personal = use the personal folder on both sides
#                       group    = use the group folder on both sides
#   delete_vs_change  Item or shared note removed on one side and changed on the other side.
#                       personal = apply the personal state on both sides
#                       group    = apply the group state on both sides
#   folder            Folder changed differently on each side, or a folder to delete is not empty.
#                       personal = apply the personal state on both sides
#                       group    = apply the group state on both sides
#                     A folder deleted on one side but not empty on the other:
#                     the choice of the side that deleted it deletes it on both sides;
#                     its items stay in their other folders (else at the top of the synced tree),
#                     and its subfolders move up. The other choice creates it again.
#   content           Shared note, or metadata field with metadata_update: overwrite,
#                     changed on both sides (fill_empty never makes a conflict).
#                       personal = keep the personal text on both sides
#                       group    = keep the group text on both sides
#   identity          Two items are possibly the same document
#                     (same title, year and first author; no shared identifier).
#                       same      = match the two items; no new copy is created
#                       different = keep both items; each one is synced as a separate item
#
"""


@dataclass
class Entry:
    """One conflict of the file, with its choice (None while open)."""

    id: int
    conflict: Conflict
    choice: str | None = None


def write(path: Path, pair: str, session: str, entries: list[Entry]) -> None:
    """Write a conflicts file: the header as text, the entries as YAML."""
    body = {
        "session": session,
        "created": iso().replace(":", ""),
        "conflicts": [
            {
                "id": e.id,
                "type": e.conflict.type,
                "personal": yamlio.FlowMap(e.conflict.personal),
                "group": yamlio.FlowMap(e.conflict.group),
                "options": yamlio.FlowList(e.conflict.options),
                "choice": e.choice,
            }
            for e in entries
        ],
    }
    write_private(path, HEADER.format(pair=pair, session=session) + yamlio.dump(body))


@dataclass
class Choices:
    """The result of reading the conflicts file of an open session."""

    by_fingerprint: dict[str, str]  # valid choices
    open_entries: list[dict[str, Any]]  # entries with a null or invalid choice


def read(path: Path, session: Session) -> Choices:
    """Read and validate the conflicts file of the open session.

    Raises:
        ConfigError: the file cannot be read, a YAML syntax error, no conflicts list,
            an entry without id, an unknown or missing entry, or a changed type (exit code 1).
    """
    if not path.is_file():
        raise ConfigError(
            f"Conflicts file {path} not found, but session {session.id} is open. "
            "Restore the file, or run `zotpair status` to see the session."
        )
    try:
        data = yamlio.load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"YAML syntax error in {path}: {exc}. The file is unchanged.") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"Cannot read {path}: {exc}") from exc
    entries = data.get("conflicts") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ConfigError(
            f'{path} has no "conflicts" list. Do not change fields other than "choice".'
        )
    records: dict[int, ConflictRecord] = {r.id: r for r in session.conflicts}
    seen: set[int] = set()
    result = Choices(by_fingerprint={}, open_entries=[])
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), int):
            raise ConfigError(
                f'{path}: an entry has no "id". Do not change fields other than "choice".'
            )
        entry_id = entry["id"]
        if entry_id not in records:
            raise ConfigError(f"{path}: entry {entry_id} is not a conflict of session {session.id}.")
        seen.add(entry_id)
        record = records[entry_id]
        if entry.get("type") != record.type:
            raise ConfigError(
                f'{path}: entry {entry_id} has type "{entry.get("type")}", '
                f'expected "{record.type}". Change only the choice fields.'
            )
        options = record.options or entry.get("options") or []
        choice = entry.get("choice")
        if choice is None or choice not in options:
            result.open_entries.append(entry)
            continue
        result.by_fingerprint[records[entry_id].fingerprint] = str(choice)
    missing = sorted(set(records) - seen)
    if missing:
        raise ConfigError(
            f"{path}: entries {', '.join(map(str, missing))} are missing. "
            "Restore them; change only the choice fields."
        )
    return result


def count_open(path: Path, session: Session) -> tuple[int, int]:
    """Return (open choices, conflicts) of the conflicts file, with the rules of `read`."""
    return len(read(path, session).open_entries), len(session.conflicts)
