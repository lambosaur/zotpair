"""The `state.json` of a pair: matches, snapshot and session."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from zotpair.errors import ConfigError
from zotpair.model import SIDES, Side, other
from zotpair.paths import write_private

SCHEMA = 1


@dataclass
class ItemMatch:
    """A personal item key and the group item key(s) of the same document."""

    personal: str
    group: list[str]


@dataclass
class KeyPair:
    """A personal key and a group key: a folder match or a note match."""

    personal: str
    group: str


def match_with(items: list[ItemMatch], side: Side, key: str) -> ItemMatch | None:
    """Return the match that holds `key` on `side`, or None."""
    for match in items:
        if (key == match.personal) if side == "personal" else (key in match.group):
            return match
    return None


def counterpart(pairs: list[KeyPair], side: Side, key: str) -> str | None:
    """Return the key paired with `key` of `side`, or None."""
    for pair in pairs:
        if getattr(pair, side) == key:
            return str(getattr(pair, other(side)))
    return None


def record_copy(
    items: list[ItemMatch], side: Side, source: str, key: str, replaces: str | None
) -> None:
    """Record a new copy `key` on `side` of `source`; a create again replaces the gone copy."""
    match = match_with(items, other(side), source)
    if match is None:
        items.append(ItemMatch(source, [key]) if side == "group" else ItemMatch(key, [source]))
    elif side == "group":
        match.group = [key, *(k for k in match.group if k != replaces)]
    else:
        match.personal = key


@dataclass
class ItemSnap:
    """The state of one item on one side at the end of the last clean `--execute` run."""

    in_tree: bool
    folders: list[str]
    fields: dict[str, Any]
    tags: list[str]  # prefixed tags only
    notes: dict[str, str]  # shared child note key -> content hash


@dataclass
class FolderSnap:
    """The state of one folder on one side at the end of the last clean `--execute` run."""

    name: str
    parent: str


@dataclass
class SideSnap:
    """The snapshot of one side."""

    items: dict[str, ItemSnap] = field(default_factory=dict)
    folders: dict[str, FolderSnap] = field(default_factory=dict)


@dataclass
class ConflictRecord:
    """A conflict of the open session: its id in the conflicts file and what it is about."""

    id: int
    type: str
    fingerprint: str
    options: list[str]


@dataclass
class PendingCreate:
    """A create that zotpair sent and for which Zotero's answer may be lost."""

    side: Side  # side where the copy is created
    kind: Literal["item", "note"]
    source: str  # key of the source object on the other side
    parent: str | None  # key of the source parent item, for a note
    content_hash: str  # hash of the content sent
    sent_at: str  # UTC time, YYYY-MM-DDTHH:MM:SSZ, comparable with Zotero's dateAdded
    replaces: str | None = None  # key of the gone copy that the new copy replaces in its match
    title: str = ""  # title of the source, for the warning when the copy is not found


@dataclass
class Session:
    """All runs from the first stop on a conflict to the next clean finish."""

    id: str
    conflicts_file: str | None
    conflicts: list[ConflictRecord] = field(default_factory=list)
    runs: int = 0


@dataclass
class State:
    """Everything that zotpair keeps between runs."""

    zotero_server_id: str | None = None
    items: list[ItemMatch] = field(default_factory=list)
    folders: list[KeyPair] = field(default_factory=list)
    notes: list[KeyPair] = field(default_factory=list)
    snapshot: dict[Side, SideSnap] = field(
        default_factory=lambda: {side: SideSnap() for side in SIDES}
    )
    session: Session | None = None
    last_run: dict[str, Any] | None = None
    pending_creates: list[PendingCreate] = field(default_factory=list)

    def to_json(self) -> str:
        """Return the JSON text of the state."""
        data = asdict(self)
        return json.dumps(
            {
                "schema": SCHEMA,
                "zotero_server_id": data["zotero_server_id"],
                "matches": {
                    "items": data["items"],
                    "folders": data["folders"],
                    "notes": data["notes"],
                },
                "snapshot": data["snapshot"],
                "session": data["session"],
                "last_run": data["last_run"],
                "pending_creates": data["pending_creates"],
            },
            indent=1,
            ensure_ascii=False,
            sort_keys=False,
        )

    def save(self, path: Path) -> None:
        """Check the state, then write it atomically: zotpair never writes a state it refuses."""
        self.validate()
        write_private(path, self.to_json() + "\n")

    @classmethod
    def load(cls, path: Path) -> State:
        """Read the state, or return an empty state if the file does not exist."""
        if not path.exists():
            return cls()
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ConfigError(f"Cannot read {path}: {exc}") from exc
        try:
            return cls.from_dict(json.loads(text))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ConfigError(
                f"State file {path} is not valid ({exc}). zotpair writes this file: "
                "restore it from a backup, or move it away to start the pair again."
            ) from exc

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> State:
        """Build the state from the content of `state.json`."""
        if data.get("schema") != SCHEMA:
            raise ValueError(f"schema {data.get('schema')!r}, expected {SCHEMA}")
        matches = data["matches"]
        snapshot: dict[Side, SideSnap] = {
            side: SideSnap(
                items={k: ItemSnap(**v) for k, v in data["snapshot"][side]["items"].items()},
                folders={k: FolderSnap(**v) for k, v in data["snapshot"][side]["folders"].items()},
            )
            for side in SIDES
        }
        session = None
        if data.get("session"):
            raw = data["session"]
            session = Session(
                id=raw["id"],
                conflicts_file=raw.get("conflicts_file"),
                conflicts=[ConflictRecord(**c) for c in raw.get("conflicts", [])],
                runs=raw.get("runs", 0),
            )
        state = cls(
            zotero_server_id=data.get("zotero_server_id"),
            items=[
                ItemMatch(personal=m["personal"], group=list(m["group"])) for m in matches["items"]
            ],
            folders=[KeyPair(**m) for m in matches["folders"]],
            notes=[KeyPair(**m) for m in matches.get("notes", [])],
            snapshot=snapshot,
            session=session,
            last_run=data.get("last_run"),
            pending_creates=[PendingCreate(**p) for p in data.get("pending_creates", [])],
        )
        state.validate()
        return state

    def validate(self) -> None:
        """Check that each key appears in one match only, so writes reach the right counterpart.

        Raises:
            ValueError: a duplicate key, an empty group list, a key that is not a string,
                or a journal entry with an unknown side or kind.
        """

        def unique(keys: list[object], what: str) -> None:
            seen: set[object] = set()
            for key in keys:
                if not isinstance(key, str) or not key:
                    raise ValueError(f"{what} key {key!r} is not a key")
                if key in seen:
                    raise ValueError(f"{what} key {key} appears in two matches")
                seen.add(key)

        for match in self.items:
            if not match.group:
                raise ValueError(f"personal item {match.personal} has an empty group list")
        unique([m.personal for m in self.items], "personal item")
        unique([k for m in self.items for k in m.group], "group item")
        for what, pairs in (("folder", self.folders), ("note", self.notes)):
            unique([p.personal for p in pairs], f"personal {what}")
            unique([p.group for p in pairs], f"group {what}")
        for entry in self.pending_creates:
            if entry.side not in SIDES or entry.kind not in ("item", "note"):
                raise ValueError(
                    f"journal entry {entry.source}: side {entry.side!r}, kind {entry.kind!r}"
                )
