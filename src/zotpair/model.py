"""The trees of a pair as zotpair sees them, and the field rules (spec sections 2 and 7)."""

from __future__ import annotations

import hashlib
import html
import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal

Side = Literal["personal", "group"]
SIDES: tuple[Side, Side] = ("personal", "group")
GROUP_ROOT = "/"  # the group library root, when the pair uses the whole group library

# Fields that zotpair never compares or copies as metadata.
NOT_METADATA = {
    "key",
    "version",
    "itemType",
    "collections",
    "relations",
    "tags",
    "dateAdded",
    "dateModified",
    "deleted",
    "citationKey",
    "parentItem",
    "note",
    "linkMode",
    "contentType",
    "charset",
    "filename",
    "md5",
    "mtime",
    "path",
}
# Top-level item types that never cross.
NEVER_CROSS = {"attachment", "annotation"}
_CITATION_KEY_LINE = re.compile(r"^\s*citation key\s*:.*$\n?", re.I | re.M)
_TAG = re.compile(r"<[^>]+>")


def other(side: Side) -> Side:
    """Return the other side."""
    return "group" if side == "personal" else "personal"


def strip_citation_key(extra: str) -> str:
    """Remove the `Citation Key:` lines from an `Extra` field."""
    return _CITATION_KEY_LINE.sub("", extra).strip("\n")


def citation_key_lines(extra: str) -> list[str]:
    """Return the `Citation Key:` lines of an `Extra` field (the lines that zotpair never copies)."""
    return [m.group(0).rstrip("\n") for m in _CITATION_KEY_LINE.finditer(extra)]


def metadata(data: dict[str, Any]) -> dict[str, Any]:
    """Return the metadata fields of an item, as zotpair compares and copies them."""
    fields = {k: v for k, v in data.items() if k not in NOT_METADATA}
    if "extra" in fields:
        fields["extra"] = strip_citation_key(fields["extra"] or "")
    return fields


def is_empty(value: object) -> bool:
    """Return True for an empty field: empty string, empty list or None."""
    return value is None or value == "" or value == []


def tag_names(data: dict[str, Any]) -> list[str]:
    """Return the names of the tags of an item."""
    return [str(t["tag"]) for t in data.get("tags") or []]


def prefixed(names: list[str], prefix: str) -> list[str]:
    """Return the sorted tag names that start with the prefix."""
    return sorted({n for n in names if n.startswith(prefix)})


def merge_tags(target: dict[str, Any], wanted: list[str], prefix: str) -> list[dict[str, Any]]:
    """Return the tags of a target item: its own unprefixed tags, plus the wanted prefixed tags."""
    own = [t for t in target.get("tags") or [] if not str(t["tag"]).startswith(prefix)]
    return own + [{"tag": name} for name in sorted(wanted)]


def note_hash(note_html: str, tags: list[str]) -> str:
    """Return a hash of the content of a shared note: its text and its prefixed tags."""
    payload = note_html + "\x00" + "\x00".join(sorted(tags))
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def item_content_hash(data: dict[str, Any]) -> str:
    """Return a hash of the non-empty metadata of an item: equal for an item and its new copy."""
    fields = {k: v for k, v in metadata(data).items() if not is_empty(v)}
    if data.get("itemType") == "note":
        fields["note"] = data.get("note") or ""
    payload = json.dumps(fields, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def plain(text: str, limit: int = 60) -> str:
    """Return the start of a note as plain text, for messages."""
    flat = " ".join(html.unescape(_TAG.sub(" ", text)).split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


@dataclass
class Folder:
    """A collection in a tree."""

    key: str
    name: str
    parent: str  # key of the parent folder; the root key for a top folder
    version: int


@dataclass
class Note:
    """A child note."""

    key: str
    version: int
    data: dict[str, Any]

    @property
    def html(self) -> str:
        """Return the HTML of the note."""
        return str(self.data.get("note") or "")

    @property
    def trashed(self) -> bool:
        """Return True if the note is in the trash."""
        return bool(self.data.get("deleted"))


@dataclass
class Attachment:
    """A child attachment (metadata only)."""

    key: str
    data: dict[str, Any]

    @property
    def is_pdf_file(self) -> bool:
        """Return True for a PDF that is a file (stored or linked), not in the trash."""
        return (
            self.data.get("contentType") == "application/pdf"
            and self.data.get("linkMode") in {"imported_file", "imported_url", "linked_file"}
            and not self.data.get("deleted")
        )


@dataclass
class Item:
    """A top-level item (a regular item or a standalone note) of one side."""

    key: str
    version: int
    data: dict[str, Any]
    folders: frozenset[str] = frozenset()  # tree folders that hold the item (the root included)
    in_review: bool = False
    notes: dict[str, Note] = field(default_factory=dict)
    attachments: list[Attachment] = field(default_factory=list)

    @property
    def item_type(self) -> str:
        """Return the Zotero item type."""
        return str(self.data.get("itemType", ""))

    @property
    def trashed(self) -> bool:
        """Return True if the item is in the trash."""
        return bool(self.data.get("deleted"))

    @property
    def in_tree(self) -> bool:
        """Return True if the item is in a folder of the tree and not in the trash."""
        return bool(self.folders) and not self.trashed

    @property
    def title(self) -> str:
        """Return a title for messages."""
        if self.item_type == "note":
            return plain(str(self.data.get("note") or ""))
        for name in ("title", "caseName", "nameOfAct", "subject"):
            if self.data.get(name):
                return str(self.data[name])
        return "(no title)"


@dataclass
class Tree:
    """The paired collection and its subfolders on one side, as read in this run."""

    side: Side
    root: str  # key of the paired collection, or GROUP_ROOT
    root_name: str
    review: str | None  # key of the review folder, if it exists
    review_keys: set[str] = field(default_factory=set)  # the review folder and its subfolders
    folders: dict[str, Folder] = field(default_factory=dict)  # subfolders; not root, not review
    items: dict[str, Item] = field(default_factory=dict)  # in the tree, the review folder, or matched
    replaced_by: dict[str, str] = field(default_factory=dict)  # merged-away key -> kept key
    other_collections: dict[str, str] = field(default_factory=dict)  # key -> name, outside the tree

    def path(self, folder: str) -> str:
        """Return the path of a folder, from the root name: `PANORAMA/models`."""
        parts = []
        key = folder
        seen = set()
        while key in self.folders and key not in seen:
            seen.add(key)
            parts.append(self.folders[key].name)
            key = self.folders[key].parent
        parts.append(self.root_name)
        return "/".join(reversed(parts))

    def depth(self, folder: str) -> int:
        """Return the depth of a folder below the root (1 for a top folder)."""
        depth = 0
        key = folder
        while key in self.folders and depth < 1000:
            depth += 1
            key = self.folders[key].parent
        return depth

    def descendants(self, folder: str) -> set[str]:
        """Return the subfolders of a folder, at any depth."""
        found: set[str] = set()
        todo = [folder]
        while todo:
            current = todo.pop()
            for key, sub in self.folders.items():
                if sub.parent == current and key not in found:
                    found.add(key)
                    todo.append(key)
        return found

    def is_tree_folder(self, key: str) -> bool:
        """Return True for the root and the subfolders of the tree."""
        return key == self.root or key in self.folders
