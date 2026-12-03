"""The plan of a run: actions in the order of writes, conflicts, and match changes (spec 6.4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, ClassVar

from zotpair.model import Side
from zotpair.state import ItemMatch, KeyPair


@dataclass(frozen=True)
class Ref:
    """An object on one side. On the other side, it means the matching object."""

    side: Side
    key: str


@dataclass
class Action:
    """One write to one side."""

    side: Side
    phase: ClassVar[int] = 0
    verb: ClassVar[str] = ""

    def describe(self) -> str:
        """Return one line for the printed plan."""
        return self.verb


@dataclass
class CreateFolder(Action):
    """Create a folder (phase 1)."""

    source: Ref | None = None  # the folder on the other side; None for a review folder
    name: str = ""
    parent: Ref | None = None
    path: str = ""
    phase: ClassVar[int] = 1
    verb: ClassVar[str] = "create folder"

    def describe(self) -> str:
        """Return one line for the printed plan."""
        return f'create folder "{self.path}"'


@dataclass
class UpdateFolder(Action):
    """Rename or move a folder (phase 1)."""

    key: str = ""
    version: int = 0
    name: str | None = None
    parent: Ref | None = None
    path: str = ""
    to: str = ""
    phase: ClassVar[int] = 1
    verb: ClassVar[str] = "rename or move folder"

    def describe(self) -> str:
        """Return one line for the printed plan."""
        return f'rename or move folder "{self.path}" to "{self.to}"'


@dataclass
class CreateItem(Action):
    """Create an item from the item of the other side (phase 2)."""

    source: Ref | None = None
    data: dict[str, Any] = field(default_factory=dict)
    folders: list[Ref] = field(default_factory=list)
    replaces: str | None = None  # key of a gone copy, replaced in the match
    title: str = ""
    where: str = ""
    phase: ClassVar[int] = 2
    verb: ClassVar[str] = "create item"

    def describe(self) -> str:
        """Return one line for the printed plan."""
        source = self.source.key if self.source else "?"
        return f'create item from {source} "{self.title}" in {self.where}'


@dataclass
class UpdateItem(Action):
    """Update metadata, folders, prefixed tags of an item, or restore it (phases 3 to 5)."""

    key: str = ""
    version: int = 0
    fields: dict[str, Any] = field(default_factory=dict)
    folders: list[Ref] | None = None
    keep_collections: list[str] = field(default_factory=list)
    tags: list[dict[str, Any]] | None = None
    restore: bool = False
    changes: list[str] = field(default_factory=list)
    title: str = ""
    phase: ClassVar[int] = 3
    verb: ClassVar[str] = "update item"

    def describe(self) -> str:
        """Return one line for the printed plan."""
        return f'update item {self.key} "{self.title}": {"; ".join(self.changes)}'


@dataclass
class CreateNote(Action):
    """Create a shared child note (phase 6)."""

    source: Ref | None = None
    parent: Ref | None = None
    data: dict[str, Any] = field(default_factory=dict)
    title: str = ""
    phase: ClassVar[int] = 6
    verb: ClassVar[str] = "create note"

    def describe(self) -> str:
        """Return one line for the printed plan."""
        parent = self.parent.key if self.parent else "?"
        return f'create note "{self.title}" under the copy of {parent}'


@dataclass
class UpdateNote(Action):
    """Update the text and prefixed tags of a shared note (phase 6)."""

    key: str = ""
    version: int = 0
    data: dict[str, Any] = field(default_factory=dict)
    title: str = ""
    phase: ClassVar[int] = 6
    verb: ClassVar[str] = "update note"

    def describe(self) -> str:
        """Return one line for the printed plan."""
        return f'update note {self.key} "{self.title}"'


@dataclass
class TrashNote(Action):
    """Move a shared note that was removed on the other side to the trash (phase 6)."""

    key: str = ""
    version: int = 0
    title: str = ""
    pair: KeyPair | None = None  # dropped from the note matches once the note is in the trash
    phase: ClassVar[int] = 6
    verb: ClassVar[str] = "trash note"

    def describe(self) -> str:
        """Return one line for the printed plan."""
        return f'move note {self.key} "{self.title}" to the trash'


@dataclass
class UploadPdf(Action):
    """Upload a PDF of a personal item without annotations to its new group copy (phase 7)."""

    parent: Ref | None = None
    attachment: str = ""
    title: str = ""
    filename: str = ""
    phase: ClassVar[int] = 7
    verb: ClassVar[str] = "upload PDF"

    def describe(self) -> str:
        """Return one line for the printed plan."""
        parent = self.parent.key if self.parent else "?"
        return f'upload PDF "{self.filename}" of {parent} without annotations'


@dataclass
class ReviewItem(Action):
    """Move an item from the tree to the review folder (phase 8)."""

    key: str = ""
    version: int = 0
    keep_collections: list[str] = field(default_factory=list)
    title: str = ""
    reason: str = ""
    phase: ClassVar[int] = 8
    verb: ClassVar[str] = "move to review folder"

    def describe(self) -> str:
        """Return one line for the printed plan."""
        return f'move item {self.key} "{self.title}" to the review folder ({self.reason})'


@dataclass
class DeleteFolder(Action):
    """Delete an empty mirrored folder (phase 9)."""

    key: str = ""
    version: int = 0
    path: str = ""
    detach: list[str] = field(default_factory=list)  # items to take out first (forced delete)
    pair: KeyPair | None = None  # dropped from the folder matches once the folder is deleted
    depth: int = 0  # deeper folders are deleted first
    phase: ClassVar[int] = 9
    verb: ClassVar[str] = "delete folder"

    def describe(self) -> str:
        """Return one line for the printed plan."""
        return f'delete folder "{self.path}"'


@dataclass
class Conflict:
    """A change on both sides, or two items that are possibly the same document (spec 8.1)."""

    type: str
    fingerprint: str
    personal: dict[str, Any]
    group: dict[str, Any]
    options: tuple[str, str]


@dataclass
class Plan:
    """What one run does."""

    items: list[ItemMatch]
    folders: list[KeyPair]
    notes: list[KeyPair]
    actions: list[Action] = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)
    applied: list[tuple[Conflict, str]] = field(default_factory=list)
    info: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def ordered(self) -> list[Action]:
        """Return the actions in the order of writes."""
        return sorted(self.actions, key=lambda a: a.phase)
