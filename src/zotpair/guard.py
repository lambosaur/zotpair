"""The write guard: every write must target the pair (spec section 3.3).

The local key has no scope, so zotpair checks each write before it sends it.
"""

from __future__ import annotations

from collections.abc import Iterable

from zotpair.api import Library
from zotpair.errors import WriteGuardError
from zotpair.model import GROUP_ROOT, SIDES, Side, Tree
from zotpair.state import ItemMatch


class WriteGuard:
    """Allow writes only to the trees, the review folders, and objects created in this run."""

    def __init__(
        self, libraries: dict[Side, Library], trees: dict[Side, Tree], matches: list[ItemMatch]
    ) -> None:
        self.libraries = libraries
        self.folders: dict[Side, set[str]] = {}
        self.items: dict[Side, set[str]] = {}
        self.roots: dict[Side, str] = {}
        for side in SIDES:
            tree = trees[side]
            self.roots[side] = tree.root
            self.folders[side] = set(tree.folders) | set(tree.review_keys)
            if tree.root != GROUP_ROOT:
                self.folders[side].add(tree.root)
            keys = set(tree.items)
            for item in tree.items.values():
                keys |= set(item.notes)
                keys |= {a.key for a in item.attachments}
            self.items[side] = keys
        self.items["personal"] |= {m.personal for m in matches}
        self.items["group"] |= {k for m in matches for k in m.group}

    def library(self, side: Side, lib: Library) -> None:
        """Check that a write goes to the library of its side."""
        if self.libraries[side].prefix != lib.prefix:
            raise WriteGuardError(
                f"Write guard: a {side} write targets {lib.prefix}, not "
                f"{self.libraries[side].prefix}. Nothing more was written."
            )

    def folder(self, side: Side, key: str | None, what: str) -> None:
        """Check a folder target. None is the group library root."""
        if key is None and self.roots[side] == GROUP_ROOT:
            return
        if key is None or key not in self.folders[side]:
            raise WriteGuardError(
                f"Write guard: {what} targets folder {key} outside the {side} tree. "
                "Nothing more was written."
            )

    def item(self, side: Side, key: str, what: str) -> None:
        """Check an item target."""
        if key not in self.items[side]:
            raise WriteGuardError(
                f"Write guard: {what} targets item {key} outside the {side} tree. "
                "Nothing more was written."
            )

    def membership(self, side: Side, old: Iterable[str], new: Iterable[str], what: str) -> None:
        """Check that a change of the collections of an item touches only folders of the pair."""
        for key in set(old) ^ set(new):
            self.folder(side, key, what)

    def created_folder(self, side: Side, key: str) -> None:
        """Allow later writes to a folder that this run created."""
        self.folders[side].add(key)

    def created_item(self, side: Side, key: str) -> None:
        """Allow later writes to an item that this run created."""
        self.items[side].add(key)
