"""The write guard: every write must target the pair (spec section 3.3).

The local key has no scope, so zotpair checks each write before it sends it.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from zotpair.api import Library
from zotpair.config import Config
from zotpair.errors import WriteGuardError
from zotpair.model import GROUP_ROOT, NEVER_CROSS, SIDES, Side, Tree, tag_names
from zotpair.state import ItemMatch, KeyPair


class WriteGuard:
    """Allow writes only to the objects of the pair read for the plan, and those created in this run.

    What it allows, on each side:

    - Libraries: the library that the config names for the side.
    - Folders: the tree folders, the review folder and its subfolders, the personal root
      collection (the group root is the library itself), and folders created in this run.
    - Items: every top-level item read for the plan, except attachments and annotations.
      These are the items in the tree folders and the review folder (trashed ones too),
      and the items read by key wherever they are in the library: the matched items of
      `state.json`, and the sources of the journal entries (lost creates).
      A standalone note only while it carries the shared tag or is matched in the plan
      (`item_matches`).
      The guard does not read `item_types`: an item of a type left out there is allowed too.
    - Child notes of those items: shared notes, and notes paired in the plan (`note_pairs`).
    - Items and notes created in this run.
    """

    def __init__(
        self,
        cfg: Config,
        trees: dict[Side, Tree],
        note_pairs: list[KeyPair],
        item_matches: Iterable[ItemMatch] = (),
    ) -> None:
        self.prefixes: dict[Side, str] = {"personal": "users/0", "group": f"groups/{cfg.group_id}"}
        self.folders: dict[Side, set[str]] = {}
        self.items: dict[Side, set[str]] = {}
        self.roots: dict[Side, str] = {}
        prefix = cfg.note_tag_prefix

        def shared(data: dict[str, Any]) -> bool:
            return any(t.startswith(prefix) for t in tag_names(data))

        for side in SIDES:
            tree = trees[side]
            self.roots[side] = tree.root
            self.folders[side] = set(tree.folders) | set(tree.review_keys)
            if tree.root != GROUP_ROOT:
                self.folders[side].add(tree.root)
            paired = {getattr(pair, side) for pair in note_pairs}
            # A matched standalone note that lost its tag: a choice may share it again.
            matched = {
                k for m in item_matches for k in ([m.personal] if side == "personal" else m.group)
            }
            keys: set[str] = set()
            for item in tree.items.values():
                if item.item_type in NEVER_CROSS:
                    continue
                if item.item_type == "note" and not shared(item.data) and item.key not in matched:
                    continue
                keys.add(item.key)
                keys |= {k for k, n in item.notes.items() if shared(n.data) or k in paired}
            self.items[side] = keys

    def library(self, side: Side, lib: Library) -> None:
        """Check that a write goes to the library of its side, as the config names it."""
        if self.prefixes[side] != lib.prefix:
            raise WriteGuardError(
                f"Write guard: a {side} write targets {lib.prefix}, not "
                f"{self.prefixes[side]}. Nothing more was written."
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
