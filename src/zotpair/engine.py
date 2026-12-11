"""Build the plan of a run from the snapshot and both trees (spec sections 6, 7 and 8).

The planner reads; it never writes. A change on one side only is applied to the other side.
A change on both sides is a conflict, except where a rule merges both: prefixed tags merge as
sets, `fill_empty` fills empty fields only, and equal changes agree. A conflict with a valid
choice becomes actions.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

from zotpair.config import Config
from zotpair.identifiers import Identifiers
from zotpair.matching import match_items
from zotpair.model import (
    NEVER_CROSS,
    SIDES,
    Folder,
    Item,
    Note,
    Side,
    Tree,
    citation_key_lines,
    is_empty,
    item_content_hash,
    merge_tags,
    metadata,
    note_hash,
    other,
    plain,
    prefixed,
    strip_citation_key,
    tag_names,
)
from zotpair.plan import (
    Action,
    Conflict,
    CreateFolder,
    CreateItem,
    CreateNote,
    DeleteFolder,
    Plan,
    Ref,
    ReviewItem,
    TrashNote,
    UpdateFolder,
    UpdateItem,
    UpdateNote,
)
from zotpair.state import FolderSnap, ItemMatch, ItemSnap, KeyPair, PendingCreate, SideSnap, State
from zotpair.yamlio import FlowMap

# Fields that a new copy never takes from its source.
_NOT_COPIED = {
    "key",
    "version",
    "collections",
    "relations",
    "dateAdded",
    "dateModified",
    "deleted",
    "parentItem",
    "tags",
    "inPublications",  # My Publications exists only in a personal library
}
_MAX_MERGE_CHAIN = 20
_SIMILAR = 0.8  # minimum text similarity to take an edited note as the lost copy


def _same(a: object, b: object) -> bool:
    """Return True for equal values; an empty value and a missing one are equal."""
    return a == b or (is_empty(a) and is_empty(b))


def _most_similar(html: str, notes: Iterable[Note | Item], sent_at: str) -> str | None:
    """Return the key of the note most similar to `html`, among the notes added after the send.

    Returns:
        None if no note reaches the similarity threshold: zotpair then creates the copy again.
    """
    text = plain(html, 10**9)
    scored = [
        (SequenceMatcher(None, text, plain(str(n.data.get("note") or ""), 10**9)).ratio(), n.key)
        for n in notes
        if str(n.data.get("dateAdded") or "") >= sent_at
    ]
    best = max(scored, default=None)
    return best[1] if best is not None and best[0] >= _SIMILAR else None


@dataclass
class _Pending:
    """A folder deletion that waits for the item plan, to check that the folder ends empty."""

    side: Side  # side where the folder still exists
    key: str
    pair: KeyPair


class Planner:
    """Compute the plan of one run. Create one planner for each run."""

    def __init__(
        self,
        cfg: Config,
        state: State,
        personal: Tree,
        group: Tree,
        choices: dict[str, str] | None = None,
    ) -> None:
        self.cfg = cfg
        self.trees: dict[Side, Tree] = {"personal": personal, "group": group}
        self.snap: dict[str, SideSnap] = state.snapshot
        self.choices = choices or {}
        self.plan = Plan(
            items=[ItemMatch(m.personal, list(m.group)) for m in state.items],
            folders=[KeyPair(m.personal, m.group) for m in state.folders],
            notes=[KeyPair(m.personal, m.group) for m in state.notes],
        )
        self.mirror = cfg.folders == "mirror"
        self.creating: dict[Side, set[str]] = {"personal": set(), "group": set()}
        self.deleting: dict[Side, set[str]] = {"personal": set(), "group": set()}
        self.pending: list[_Pending] = []
        self.updates: dict[tuple[Side, str], UpdateItem] = {}
        self.reviewed: dict[Side, set[str]] = {"personal": set(), "group": set()}
        self.journal = list(state.pending_creates)
        # Bases of pairs recovered from the journal: the content that zotpair sent.
        self.item_bases: dict[tuple[Side, str], ItemSnap] = {}
        self.note_bases: dict[tuple[Side, str], str] = {}

    # ---- entry point ----

    def run(self) -> Plan:
        """Return the plan."""
        self._recover_pending()
        if self.mirror:
            self._plan_folders()
        self._plan_matched_items()
        self._plan_unmatched_items()
        if self.mirror:
            self._plan_folder_deletions()
        self._plan_review_folders()
        return self.plan

    # ---- helpers: eligibility, folders, conflicts ----

    def _tag_prefix(self, item: Item) -> str:
        """Return the prefix of the tags that cross for this item: the note prefix for a note."""
        return self.cfg.note_tag_prefix if item.item_type == "note" else self.cfg.tag_prefix

    def _shared_note(self, note: Note) -> bool:
        """Return True for a note that crosses: not trashed, with a tag of the note prefix."""
        return not note.trashed and any(
            t.startswith(self.cfg.note_tag_prefix) for t in tag_names(note.data)
        )

    def eligible(self, item: Item) -> bool:
        """Return True for an item type that crosses, and for a standalone note that is shared."""
        if item.item_type in NEVER_CROSS:
            return False
        if self.cfg.item_types is not None and item.item_type not in self.cfg.item_types:
            return False
        if item.item_type == "note":
            return any(t.startswith(self.cfg.note_tag_prefix) for t in tag_names(item.data))
        return True

    def in_tree(self, item: Item | None) -> bool:
        """Return True if the item is in the tree, and eligible."""
        return item is not None and item.in_tree and self.eligible(item)

    def fields_of(self, item: Item) -> dict[str, Any]:
        """Return the compared fields of an item: metadata, and the text of a standalone note."""
        fields = metadata(item.data)
        if item.item_type == "note":
            fields["note"] = str(item.data.get("note") or "")
        return fields

    def _counterpart_folder(self, side: Side, key: str) -> str | None:
        src, dst = self.trees[side], self.trees[other(side)]
        if key == src.root:
            return dst.root
        for pair in self.plan.folders:
            if getattr(pair, side) == key:
                return str(getattr(pair, other(side)))
        return None

    def folder_ref(self, side: Side, key: str) -> Ref:
        """Return the folder of the other side that matches a folder of this side.

        A folder that this run creates on the other side gives a reference to itself (resolved
        when it exists); a folder without a counterpart gives the other side's root.
        """
        dst = other(side)
        if key in self.creating[side]:
            return Ref(side, key)
        counterpart = self._counterpart_folder(side, key)
        if counterpart is not None and self.trees[dst].is_tree_folder(counterpart):
            return Ref(dst, counterpart)
        return Ref(dst, self.trees[dst].root)

    def map_folders(self, side: Side, keys: frozenset[str] | list[str]) -> list[Ref]:
        """Map the folders of an item on one side to folders of the other side."""
        dst = other(side)
        root = Ref(dst, self.trees[dst].root)
        if not self.mirror:
            return [root]
        refs: list[Ref] = []
        for key in sorted(keys):
            if key in self.creating[side]:
                ref = Ref(side, key)
            else:
                counterpart = self._counterpart_folder(side, key)
                if (
                    counterpart is None
                    or counterpart in self.deleting[dst]
                    or not self.trees[dst].is_tree_folder(counterpart)
                ):
                    continue
                ref = Ref(dst, counterpart)
            if ref not in refs:
                refs.append(ref)
        return refs or [root]

    def same_place(self, p: Item, g: Item) -> bool:
        """Return True if both items are in matching folders."""
        if not self.mirror:
            return True
        mapped = set(self.map_folders("personal", p.folders))
        return mapped == {Ref("group", k) for k in g.folders}

    def paths(self, side: Side, keys: frozenset[str] | list[str]) -> str:
        """Return the folder paths of an item, for messages."""
        tree = self.trees[side]
        return ", ".join(sorted(tree.path(k) for k in keys)) or "(outside the tree)"

    def decide(self, conflict: Conflict) -> str | None:
        """Return the choice for a conflict, or record the conflict as open."""
        choice = self.choices.get(conflict.fingerprint)
        if choice is not None and choice in conflict.options:
            self.plan.applied.append((conflict, choice))
            return choice
        if all(c.fingerprint != conflict.fingerprint for c in self.plan.conflicts):
            self.plan.conflicts.append(conflict)
        return None

    def _item_info(self, side: Side, item: Item | None, key: str) -> FlowMap:
        info = FlowMap(item=key)
        if item is not None:
            info["title"] = item.title
            info["folder"] = self.paths(side, item.folders)
            if item.trashed:
                info["state"] = "in the trash"
            elif item.in_review:
                info["state"] = "in the review folder"
            elif not self.eligible(item):
                info["state"] = "not shared" if item.item_type == "note" else "type not synced"
            elif not item.folders:
                info["state"] = "outside the tree"
        else:
            info["state"] = "deleted"
        return info

    def update(self, side: Side, item: Item) -> UpdateItem:
        """Return the update action of an item, created on first use."""
        key = (side, item.key)
        if key not in self.updates:
            action = UpdateItem(side=side, key=item.key, version=item.version, title=item.title)
            self.updates[key] = action
            self.plan.actions.append(action)
        return self.updates[key]

    def set_folders(self, side: Side, item: Item, refs: list[Ref], why: str) -> None:
        """Plan new tree folders for an item, keeping its collections outside the tree."""
        tree = self.trees[side]
        action = self.update(side, item)
        action.folders = refs
        action.keep_collections = [
            c
            for c in item.data.get("collections") or []
            if not tree.is_tree_folder(c) and c not in tree.review_keys
        ]
        action.changes.append(why)

    def review(self, side: Side, item: Item, reason: str) -> None:
        """Plan the move of an item to the review folder of its side."""
        if item.key in self.reviewed[side]:
            return
        self.reviewed[side].add(item.key)
        tree = self.trees[side]
        keep = [
            c
            for c in item.data.get("collections") or []
            if not tree.is_tree_folder(c) and c not in tree.review_keys
        ]
        self.plan.actions.append(
            ReviewItem(
                side=side,
                key=item.key,
                version=item.version,
                keep_collections=keep,
                title=item.title,
                reason=reason,
            )
        )

    # ---- folders ----

    def _plan_folders(self) -> None:
        """Plan renames, moves, creates and (pending) deletes of the mirrored folders."""
        trees, snap = self.trees, self.snap
        for pair in list(self.plan.folders):
            pf = trees["personal"].folders.get(pair.personal)
            gf = trees["group"].folders.get(pair.group)
            bp = snap["personal"].folders.get(pair.personal)
            bg = snap["group"].folders.get(pair.group)
            if pf is None and gf is None:
                self.plan.folders.remove(pair)
                self.plan.info.append(f"Folder {pair.personal} / {pair.group} deleted on both sides.")
                continue
            if pf is None or gf is None:
                live_side: Side = "group" if pf is None else "personal"
                live = gf if pf is None else pf
                assert live is not None  # noqa: S101 - one of the two exists
                base = bg if pf is None else bp
                changed = base is not None and (live.name != base.name or live.parent != base.parent)
                chosen = self.choices.get(f"folder:{pair.personal}:{pair.group}")
                if changed or chosen == live_side:
                    cause = "deleted on one side, changed on the other"
                    self._folder_conflict(pair, live_side, live, cause)
                else:
                    self.deleting[live_side].add(live.key)
                    self.pending.append(_Pending(live_side, live.key, pair))
                continue
            if bp is None or bg is None:
                # A pair from a run that stopped before its snapshot: no side has a base to win.
                parent_differs = self.folder_ref("personal", pf.parent) != Ref("group", gf.parent)
                if pf.name != gf.name or parent_differs:
                    cause = "renamed or moved after a run that stopped before its end"
                    self._folder_conflict(pair, None, None, cause)
                continue
            p_ren, g_ren = pf.name != bp.name, gf.name != bg.name
            p_mov, g_mov = pf.parent != bp.parent, gf.parent != bg.parent
            parent_differs = self.folder_ref("personal", pf.parent) != Ref("group", gf.parent)
            if (p_ren and g_ren and pf.name != gf.name) or (p_mov and g_mov and parent_differs):
                self._folder_conflict(pair, None, None, "renamed or moved differently on each side")
                continue
            if (p_ren and not g_ren) or (p_mov and not g_mov):
                self._update_folder("group", gf, pf, p_ren and not g_ren, p_mov and not g_mov)
            if (g_ren and not p_ren) or (g_mov and not p_mov):
                self._update_folder("personal", pf, gf, g_ren and not p_ren, g_mov and not p_mov)
        for side in SIDES:
            self._plan_new_folders(side)

    def _update_folder(
        self, side: Side, target: Folder, source: Folder, name: bool, parent: bool
    ) -> None:
        """Plan an update of a folder from its counterpart: its name, its parent, or both."""
        tree = self.trees[side]
        src_side = other(side)
        # The other side's parent folder: the applier resolves it after this run's folder creates.
        new_parent = Ref(src_side, source.parent) if parent else None
        self.plan.actions.append(
            UpdateFolder(
                side=side,
                key=target.key,
                version=target.version,
                name=source.name if name else None,
                parent=new_parent,
                path=tree.path(target.key),
                to=self.trees[src_side].path(source.key),
            )
        )

    def _plan_new_folders(self, side: Side) -> None:
        """Match the new folders of a side by name and parent, or plan their copies."""
        tree = self.trees[side]
        dst = other(side)
        dst_tree = self.trees[dst]
        matched = {getattr(p, side) for p in self.plan.folders}
        matched_dst = {getattr(p, dst) for p in self.plan.folders}
        todo = (k for k in tree.folders if k not in matched and k not in self.creating[side])
        for key in sorted(todo, key=tree.depth):
            folder = tree.folders[key]
            parent = self.folder_ref(side, folder.parent)
            twin = None
            if parent.side == dst:
                for cand in dst_tree.folders.values():
                    if (
                        cand.key not in matched_dst
                        and cand.name == folder.name
                        and cand.parent == parent.key
                    ):
                        twin = cand.key
                        break
            if twin is not None:
                pair = KeyPair(key, twin) if side == "personal" else KeyPair(twin, key)
                self.plan.folders.append(pair)
                matched_dst.add(twin)
                self.plan.info.append(f'Folder "{tree.path(key)}" matched by name.')
                continue
            self.creating[side].add(key)
            self.plan.actions.append(
                CreateFolder(
                    side=dst,
                    source=Ref(side, key),
                    name=folder.name,
                    parent=parent,
                    path=tree.path(key),
                )
            )

    def _folder_conflict(
        self, pair: KeyPair, live_side: Side | None, live: Folder | None, cause: str
    ) -> None:
        """Plan a `folder` conflict, or apply its choice.

        `live_side` is the side where the folder still exists; None: it exists on both sides, and
        the chosen side gives its name and parent to the other. The choice of `live_side` creates
        the folder again where it was deleted; the other choice deletes it on `live_side` too
        (a forced delete).
        """
        info: dict[Side, FlowMap] = {}
        for side in SIDES:
            key = getattr(pair, side)
            tree = self.trees[side]
            entry = FlowMap(folder=key)
            entry["path"] = tree.path(key) if key in tree.folders else "(deleted)"
            info[side] = entry
        conflict = Conflict(
            type="folder",
            fingerprint=f"folder:{pair.personal}:{pair.group}",
            personal=info["personal"],
            group=info["group"],
            options=("personal", "group"),
        )
        conflict.personal["cause"] = cause
        choice = self.decide(conflict)
        if choice is None:
            return
        if live_side is None:
            pf = self.trees["personal"].folders[pair.personal]
            gf = self.trees["group"].folders[pair.group]
            if choice == "personal":
                self._update_folder("group", gf, pf, pf.name != gf.name, True)
            else:
                self._update_folder("personal", pf, gf, pf.name != gf.name, True)
            return
        assert live is not None  # noqa: S101 - set with live_side
        if choice == live_side:
            # Create the folder again on the side where it was deleted.
            self.plan.folders.remove(pair)
            self.creating[live_side].add(live.key)
            self.plan.actions.append(
                CreateFolder(
                    side=other(live_side),
                    source=Ref(live_side, live.key),
                    name=live.name,
                    parent=self.folder_ref(live_side, live.parent),
                    path=self.trees[live_side].path(live.key),
                )
            )
        else:
            self.deleting[live_side].add(live.key)
            self._delete_folder(live_side, live.key, force=True)

    def _folder_move(self, side: Side, key: str) -> UpdateFolder | None:
        """Return the planned update of a folder, if any."""
        for action in self.plan.actions:
            if isinstance(action, UpdateFolder) and action.side == side and action.key == key:
                return action
        return None

    def _parent_after(self, side: Side, key: str) -> str | None:
        """Return the parent of a folder after the planned folder moves (None: not known).

        A move into a folder that this run creates gives the parent of that new folder.
        """
        move = self._folder_move(side, key)
        if move is None or move.parent is None:
            folder = self.trees[side].folders.get(key)
            return folder.parent if folder else None
        ref = move.parent
        while ref.side != side:
            counterpart = self._counterpart_folder(ref.side, ref.key)
            if counterpart is not None:
                return counterpart
            create = next(
                (a for a in self.plan.actions if isinstance(a, CreateFolder) and a.source == ref),
                None,
            )
            if create is None or create.parent is None:
                return None
            ref = create.parent
        return ref.key

    def _inside_after(self, side: Side, sub: str, key: str) -> bool:
        """Return True if a subfolder is still below a folder after the planned folder moves."""
        tree = self.trees[side]
        seen: set[str] = set()
        current: str | None = sub
        while current != key:
            if current is None or current in seen:
                return True  # not known, or a loop: keep the folder, so the delete asks
            if current == tree.root:
                return False
            seen.add(current)
            current = self._parent_after(side, current)
        return True

    def _folder_empty_after(self, side: Side, key: str) -> tuple[list[Item], list[str]]:
        """Return what would stay in a folder after the planned item and folder writes.

        A subfolder that a planned folder move takes out of the folder is no longer in it.

        Returns:
            The items still in the folder or in its subfolders that are deleted too,
            and the subfolders that are not deleted.
        """
        tree = self.trees[side]
        subs = {sub for sub in tree.descendants(key) if self._inside_after(side, sub, key)}
        kept = sorted(sub for sub in subs if sub not in self.deleting[side])
        gone = {key} | (subs - set(kept))
        holders = []
        for item in tree.items.values():
            if item.trashed or not item.folders & gone:
                continue
            if item.key in self.reviewed[side]:
                continue
            action = self.updates.get((side, item.key))
            if (
                action is not None
                and action.folders is not None
                and all(ref.key not in gone for ref in action.folders)
            ):
                continue
            holders.append(item)
        return holders, kept

    def _plan_folder_deletions(self) -> None:
        """Plan the delete of each folder that the other side deleted, if it is empty after the plan.

        A folder that is not empty is a `folder` conflict. Deepest folders first.
        """
        for pending in sorted(self.pending, key=lambda p: -self.trees[p.side].depth(p.key)):
            holders, kept = self._folder_empty_after(pending.side, pending.key)
            if not holders and not kept:
                self._delete_folder(pending.side, pending.key, force=False)
                continue
            folder = self.trees[pending.side].folders[pending.key]
            self.deleting[pending.side].discard(pending.key)
            self._folder_conflict(
                pending.pair, pending.side, folder, "a folder to delete is not empty"
            )

    def _delete_folder(self, side: Side, key: str, force: bool) -> None:
        """Plan the delete of a folder.

        A forced delete (a conflict choice) first moves its items out and its kept subfolders up.
        """
        tree = self.trees[side]
        if force:
            holders, kept = self._folder_empty_after(side, key)
            survivor = tree.folders[key].parent
            while survivor in self.deleting[side] and survivor in tree.folders:
                survivor = tree.folders[survivor].parent
            for sub in kept:
                parent = self._parent_after(side, sub)
                if parent != key and parent not in self.deleting[side]:
                    continue
                # A subfolder that stays moves up, out of the folder that goes.
                # One update per folder: two updates in one batch would undo each other.
                folder = tree.folders[sub]
                move = self._folder_move(side, sub)
                if move is None:
                    move = UpdateFolder(
                        side=side, key=sub, version=folder.version, path=tree.path(sub)
                    )
                    self.plan.actions.append(move)
                move.parent = Ref(side, survivor)
                move.to = f"{tree.path(survivor)}/{move.name or folder.name}"
            for item in holders:
                # Items that never cross are not written: Zotero removes the folder from them.
                if self.eligible(item):
                    # Start from the folders that the plan already gives the item, if any.
                    action = self.updates.get((side, item.key))
                    planned = (
                        action.folders
                        if action is not None and action.folders is not None
                        else [Ref(side, k) for k in sorted(item.folders)]
                    )
                    rest = [
                        ref
                        for ref in planned
                        if ref.key != key and ref.key not in self.deleting[side]
                    ]
                    self.set_folders(
                        side, item, rest or [Ref(side, tree.root)], f'leave folder "{tree.path(key)}"'
                    )
        # The pair stays until the delete is written, so a stop before it keeps the intent.
        self.plan.actions.append(
            DeleteFolder(
                side=side,
                key=key,
                version=tree.folders[key].version,
                path=tree.path(key),
                depth=tree.depth(key),
            )
        )

    def _plan_review_folders(self) -> None:
        """Plan the review folder of each side that moves items to review and has none."""
        for side in SIDES:
            tree = self.trees[side]
            if self.reviewed[side] and tree.review is None:
                name = self.cfg.review_folder(side)
                self.plan.actions.append(
                    CreateFolder(
                        side=side,
                        source=None,
                        name=name,
                        parent=Ref(side, tree.root),
                        path=f"{tree.root_name}/{name}",
                    )
                )

    # ---- recovery after a lost answer ----

    def _recover_pending(self) -> None:
        """Pair the copies that a run created before it lost Zotero's answer (the journal)."""
        for entry in self.journal:
            if entry.kind == "item":
                self._recover_item(entry, entry.side)
            else:
                self._recover_note(entry, entry.side)

    def _match_with(self, side: Side, key: str) -> ItemMatch | None:
        for match in self.plan.items:
            if (side == "personal" and match.personal == key) or (
                side == "group" and key in match.group
            ):
                return match
        return None

    def _recover_item(self, entry: PendingCreate, side: Side) -> None:
        """Pair the copy of an item create, or of a create again that replaces a gone copy.

        The copy is paired even if its source left the tree or was deleted since the send:
        the removal rules then apply to the new pair in this run.
        """
        src = other(side)
        source = self.trees[src].items.get(entry.source)  # None: deleted for good
        match = self._match_with(src, entry.source)
        held = [] if match is None else (match.group if side == "group" else [match.personal])
        # A matched source: recorded, unless a create again whose match still holds the gone copy.
        if match is not None and entry.replaces not in held:
            return
        free = [
            item
            for key, item in sorted(self.trees[side].items.items())
            if self._match_with(side, key) is None and self.in_tree(item)
        ]
        copies = [
            item.key
            for item in free
            if item_content_hash(item.data) == entry.content_hash
            and str(item.data.get("dateAdded") or "") >= entry.sent_at
        ]
        if not copies and source is not None and source.item_type == "note":
            # A standalone note follows the rule of a child note: the most similar new note.
            notes = [item for item in free if item.item_type == "note"]
            similar = _most_similar(str(source.data.get("note") or ""), notes, entry.sent_at)
            copies = [] if similar is None else [similar]
        if not copies:
            self._not_recovered(entry, self.in_tree(source))
            return
        copy = self.trees[side].items[copies[0]]
        if match is None:
            self.plan.items.append(
                ItemMatch(entry.source, [copy.key])
                if side == "group"
                else ItemMatch(copy.key, [entry.source])
            )
        elif side == "group":  # the copy takes the place of the gone copy, as in the applier
            match.group = [copy.key, *(k for k in match.group if k != entry.replaces)]
        else:
            match.personal = copy.key
        if item_content_hash(copy.data) == entry.content_hash:
            # The copy holds what was sent: that is the base of both items.
            for item, base_side, key in ((copy, side, copy.key), (source, src, entry.source)):
                self.item_bases[(base_side, key)] = ItemSnap(
                    version=item.version if item else 0,
                    in_tree=True,
                    trashed=False,
                    folders=sorted(item.folders) if item else [],
                    fields=self.fields_of(copy),
                    tags=prefixed(tag_names(copy.data), self._tag_prefix(copy)),
                    notes={},
                )
        # A note found by similarity has no known base: different texts become a conflict.
        self.plan.info.append(f"Recovered copy {copy.key} of item {entry.source} (lost answer).")

    def _recover_note(self, entry: PendingCreate, side: Side) -> None:
        """Pair the copy of a child note create: the same content, or the most similar new note.

        The copy is paired even if its source note was deleted since the send:
        the trash rule of a note then applies to the new pair in this run.
        """
        src = other(side)
        if entry.parent is None or self._note_pair(src, entry.source) is not None:
            return  # recorded when Zotero answered
        match = self._match_with(src, entry.parent)
        target_key = (
            None if match is None else (match.group[0] if side == "group" else match.personal)
        )
        target = self.trees[side].items.get(target_key) if target_key else None
        source_parent = self.trees[src].items.get(entry.parent)
        source = source_parent.notes.get(entry.source) if source_parent else None  # None: deleted
        paired = {getattr(pair, side) for pair in self.plan.notes}
        free = [
            n
            for k, n in sorted(target.notes.items() if target else [])
            if k not in paired and self._shared_note(n)
        ]
        prefix = self.cfg.note_tag_prefix
        chosen = next(
            (
                n
                for n in free
                if note_hash(n.html, prefixed(tag_names(n.data), prefix)) == entry.content_hash
            ),
            None,
        )
        exact = chosen is not None
        if chosen is None and source is not None:
            similar = _most_similar(source.html, free, entry.sent_at)
            chosen = next((n for n in free if n.key == similar), None)
        if chosen is None:
            self._not_recovered(entry, source is not None and self._shared_note(source))
            return
        pair = (
            KeyPair(entry.source, chosen.key)
            if side == "group"
            else KeyPair(chosen.key, entry.source)
        )
        self.plan.notes.append(pair)
        if exact:
            # The copy holds what was sent: that is the base of both notes.
            self.note_bases[(side, chosen.key)] = entry.content_hash
            self.note_bases[(src, entry.source)] = entry.content_hash
        # A copy found by similarity has no known base: different texts become a conflict.
        self.plan.info.append(f"Recovered copy {chosen.key} of note {entry.source} (lost answer).")

    def _not_recovered(self, entry: PendingCreate, again: bool) -> None:
        """Warn about a journal entry whose copy was not found: no entry is dropped in silence."""
        tail = "; zotpair creates it again." if again else ", and its source is no longer shared."
        self.plan.warnings.append(
            f'The copy of {entry.kind} {entry.source} "{entry.title}" '
            f"was not found after a lost answer{tail}"
        )

    # ---- matched items ----

    def _resolve_merge(self, side: Side, key: str) -> str | None:
        """Return the item that replaced a merged-away item.

        None if the key was not merged away, or if the kept item is gone or trashed.
        """
        tree = self.trees[side]
        seen = {key}
        current = key
        for _ in range(_MAX_MERGE_CHAIN):
            kept = tree.replaced_by.get(current)
            if kept is None or kept in seen:
                break
            seen.add(kept)
            current = kept
        item = tree.items.get(current)
        if current != key and item is not None and not item.trashed:
            return current
        return None

    def _plan_matched_items(self) -> None:
        """Plan each matched item after its merges; a match absorbed into its twin is not planned."""
        for match in list(self.plan.items):
            replaced = self._follow_merges(match)
            if replaced and self._absorb_merged(match):
                continue
            self._plan_match(match, replaced)

    def _absorb_merged(self, match: ItemMatch) -> bool:
        """Join two matches whose personal items were merged, so each key is in one match.

        Returns:
            True if the match was removed (absorbed into the other one).
        """
        twin = next(
            (m for m in self.plan.items if m is not match and m.personal == match.personal), None
        )
        if twin is None:
            return False
        # Two personal items merged into one: their group copies are now duplicates.
        twin.group.extend(k for k in match.group if k not in twin.group)
        self.plan.items.remove(match)
        self.plan.warnings.append(
            f"Personal items merged into {match.personal}: group items "
            f"{', '.join(twin.group)} are now duplicates of one document. Merge them in the group."
        )
        return True

    def _follow_merges(self, match: ItemMatch) -> dict[str, str]:
        """Replace merged keys and drop removed group duplicates.

        Returns:
            For each kept key that replaced a matched key in this run: the replaced key.
        """
        trees = self.trees
        replaced: dict[str, str] = {}
        p = trees["personal"].items.get(match.personal)
        if p is None or p.trashed:
            kept = self._resolve_merge("personal", match.personal)
            if kept is not None:
                self.plan.info.append(f"Personal item {match.personal} merged into {kept}.")
                replaced[kept] = match.personal
                match.personal = kept
        keys: list[str] = []
        for gkey in match.group:
            g = trees["group"].items.get(gkey)
            if g is None or g.trashed:
                kept = self._resolve_merge("group", gkey)
                owner = next((m for m in self.plan.items if m is not match and kept in m.group), None)
                if kept is not None and owner is not None:
                    # Merged into the copy of another item: keep the merged-away copy, so the
                    # personal item follows the removal rule instead of sharing a group key.
                    self.plan.warnings.append(
                        f"Group item {gkey} was merged into {kept}, the copy of personal item "
                        f"{owner.personal}: personal items {match.personal} and {owner.personal} "
                        "are duplicates. Merge them in your library."
                    )
                    kept = None
                if kept is not None:
                    self.plan.info.append(f"Group item {gkey} merged into {kept}.")
                    replaced[kept] = gkey
                    gkey = kept
            if gkey not in keys:
                keys.append(gkey)
        live = [k for k in keys if self.in_tree(trees["group"].items.get(k))]
        if len(keys) > 1 and live:
            for gone in (k for k in keys if k not in live):
                self.plan.info.append(f"Group duplicate {gone} removed; the match keeps {live[0]}.")
            keys = live
        if len(keys) > 1:
            self.plan.warnings.append(
                f"Group duplicates {', '.join(keys)} of personal item {match.personal}: "
                "merge them in Zotero."
            )
        match.group = keys
        return replaced

    def item_snap(self, item: Item) -> ItemSnap:
        """Return the snapshot entry of an item in its current state."""
        return ItemSnap(
            version=item.version,
            in_tree=self.in_tree(item),
            trashed=item.trashed,
            folders=sorted(item.folders),
            fields=self.fields_of(item),
            tags=prefixed(tag_names(item.data), self._tag_prefix(item)),
            notes=self._note_hashes(item),
        )

    def _changed(self, item: Item, base: ItemSnap) -> bool:
        """Return True if an item differs from its base: folders, fields, prefixed tags or notes."""
        fields = self.fields_of(item)
        fields_differ = any(
            not _same(fields.get(k), base.fields.get(k)) for k in set(fields) | set(base.fields)
        )
        return (
            sorted(item.folders) != sorted(base.folders)
            or fields_differ
            or prefixed(tag_names(item.data), self._tag_prefix(item)) != base.tags
            or self._note_hashes(item) != base.notes
        )

    def _note_hashes(self, item: Item) -> dict[str, str]:
        """Return the hash of each shared child note of an item: what the snapshot compares."""
        return {
            key: note_hash(note.html, prefixed(tag_names(note.data), self.cfg.note_tag_prefix))
            for key, note in item.notes.items()
            if self._shared_note(note)
        }

    def _plan_match(self, match: ItemMatch, replaced: dict[str, str]) -> None:
        """Plan one matched item from its state on each side and the snapshot."""
        trees = self.trees
        p = trees["personal"].items.get(match.personal)
        g = trees["group"].items.get(match.group[0]) if match.group else None
        sp = self.snap["personal"].items.get(match.personal) or self.item_bases.get(
            ("personal", match.personal)
        )
        gkey = match.group[0] if match.group else ""
        sg = self.snap["group"].items.get(gkey) or self.item_bases.get(("group", gkey))
        # A kept item that zotpair never saw: the merge is that side's change, not an edit to copy.
        if sp is None and match.personal in replaced and p is not None:
            sp = self.item_snap(p)
        if sg is None and gkey in replaced and g is not None:
            sg = self.item_snap(g)
        p_in, g_in = self.in_tree(p), self.in_tree(g)
        if (sp is None or sg is None) and p_in != g_in:
            # A pair from a run that stopped before its snapshot: both copies were in the tree.
            # The live copy counts as unchanged, so the removal of the other copy applies.
            live = p if p_in else g
            assert live is not None  # noqa: S101 - in_tree checks
            sp = sg = self.item_snap(live)
        if sp is None or sg is None:
            if p_in and g_in:
                assert p is not None and g is not None  # noqa: S101 - in_tree checks
                self.fresh_pair(match, p, g)
            return
        if p_in and g_in:
            assert p is not None and g is not None  # noqa: S101 - in_tree checks
            if sp.in_tree and sg.in_tree:
                self.sync_pair(match, p, g, sp, sg, folders=True)
            elif sp.in_tree:
                if self.mirror and not self.same_place(p, g):
                    refs = self.map_folders("group", g.folders)
                    self.set_folders("personal", p, refs, "move like the group copy")
                self.sync_pair(match, p, g, sp, sg, folders=False)
            elif sg.in_tree:
                if self.mirror and not self.same_place(p, g):
                    refs = self.map_folders("personal", p.folders)
                    self.set_folders("group", g, refs, "back into the tree")
                self.sync_pair(match, p, g, sp, sg, folders=False)
            else:
                self.fresh_pair(match, p, g)
        elif p_in:
            assert p is not None  # noqa: S101 - in_tree checks
            if sg.in_tree:
                if self._changed(p, sp):
                    self.delete_vs_change(match, "group", p, g)
                else:
                    self.remove_copy("personal", p, g, "removed in the group")
            else:
                self.restore("group", match, p)
        elif g_in:
            assert g is not None  # noqa: S101 - in_tree checks
            if sp.in_tree and not self._changed(g, sg):
                for gkey in match.group:
                    gi = trees["group"].items.get(gkey)
                    if gi is not None and self.in_tree(gi):
                        self.remove_copy("group", gi, p, "removed in the personal library")
            else:
                self.delete_vs_change(match, "personal", p, g)

    def remove_copy(self, side: Side, copy: Item, source: Item | None, reason: str) -> None:
        """Remove the copy of a removed item.

        A note whose source lost its shared tag or went to the trash: the copy goes to the trash.
        Anything else: the copy goes to the review folder.
        """
        unshared = source is None or source.trashed or not self.eligible(source)
        if copy.item_type == "note" and unshared:
            self.plan.actions.append(
                TrashNote(side=side, key=copy.key, version=copy.version, title=copy.title)
            )
            return
        self.review(side, copy, reason)

    def delete_vs_change(
        self, match: ItemMatch, removed: Side, p: Item | None, g: Item | None
    ) -> None:
        """Handle an item removed on one side and changed (or restored) on the other."""
        gkey = match.group[0] if match.group else ""
        conflict = Conflict(
            type="delete_vs_change",
            fingerprint=f"delete_vs_change:{match.personal}:{gkey}",
            personal=self._item_info("personal", p, match.personal),
            group=self._item_info("group", g, gkey),
            options=("personal", "group"),
        )
        choice = self.decide(conflict)
        if choice is None:
            return
        live_side = other(removed)
        live = p if live_side == "personal" else g
        assert live is not None  # noqa: S101 - the live side is in the tree
        if choice == removed:
            # A note that lost its tag or went to the trash: its copy goes to the trash too.
            if live_side == "group":
                for key in match.group:
                    gi = self.trees["group"].items.get(key)
                    if gi is not None and self.in_tree(gi):
                        self.remove_copy("group", gi, p, "removed in the personal library (choice)")
            else:
                self.remove_copy("personal", live, g, "removed in the group (choice)")
        else:
            self.restore(removed, match, live, reshare=True)

    def restore(self, side: Side, match: ItemMatch, source: Item, reshare: bool = False) -> None:
        """Bring the copy on `side` back into the tree, or create it again if it is gone.

        Args:
            side: The side of the copy to bring back.
            match: The match of the item.
            source: The copy on the other side, in the tree.
            reshare: The user chose the changed copy of a note that lost its shared tag on `side`:
                that note takes the text and the shared tags of `source`, and no second note is
                created.
        """
        tree = self.trees[side]
        keys = match.group if side == "group" else [match.personal]
        target = next((tree.items[k] for k in keys if k in tree.items), None)
        refs = self.map_folders(other(side), source.folders)
        if (
            target is not None
            and not self.eligible(target)
            and not (reshare and target.item_type == "note")
        ):
            # A private copy (for example a standalone note without the shared tag): never write it.
            self.plan.warnings.append(
                f"The {side} copy {target.key} does not cross any more (private, or a type "
                f"that is not synced); zotpair keeps it and copies {source.key} as a new item."
            )
            self.create(side, source, replaces=target.key)
            return
        if target is not None:
            self.set_folders(side, target, refs, "back into the tree")
            if target.trashed:
                self.update(side, target).restore = True
            if not self.eligible(target):  # a note shared again by the choice
                prefix = self.cfg.note_tag_prefix
                self._write_field(side, target, "note", str(source.data.get("note") or ""))
                action = self.update(side, target)
                action.tags = merge_tags(
                    target.data, prefixed(tag_names(source.data), prefix), prefix
                )
                action.changes.append("shared again")
                return
            p, g = (source, target) if side == "group" else (target, source)
            sp = self.snap["personal"].items.get(p.key)
            sg = self.snap["group"].items.get(g.key)
            self.sync_pair(match, p, g, sp, sg, folders=False)
            return
        self.create(side, source, replaces=keys[0] if keys else None)

    def sync_pair(
        self,
        match: ItemMatch,
        p: Item,
        g: Item,
        sp: ItemSnap | None,
        sg: ItemSnap | None,
        folders: bool,
    ) -> None:
        """Apply the changes of each side since the snapshot to the other side."""
        if self.mirror and folders and sp is not None and sg is not None:
            p_mov = sorted(p.folders) != sorted(sp.folders)
            g_mov = sorted(g.folders) != sorted(sg.folders)
            if p_mov and not g_mov:
                self.set_folders("group", g, self.map_folders("personal", p.folders), "move")
            elif g_mov and not p_mov:
                self.set_folders("personal", p, self.map_folders("group", g.folders), "move")
            elif p_mov and g_mov and not self.same_place(p, g):
                self.location_conflict(p, g)
        self.sync_fields(p, g, sp.fields if sp else None, sg.fields if sg else None)
        self.sync_tags(p, g, sp.tags if sp else None, sg.tags if sg else None)
        if p.item_type != "note":
            self.sync_notes(p, g, sp.notes if sp else None, sg.notes if sg else None)

    def fresh_pair(self, match: ItemMatch, p: Item, g: Item) -> None:
        """Bring two newly matched items together: no snapshot, so no side wins alone."""
        if self.mirror and not self.same_place(p, g):
            # Put both copies in the folders of both sides: nothing is lost, nothing to ask.
            p_refs = [Ref("personal", k) for k in sorted(p.folders)]
            g_refs = [Ref("group", k) for k in sorted(g.folders)]
            p_refs += self.map_folders("group", g.folders)
            g_refs += self.map_folders("personal", p.folders)
            self.set_folders("personal", p, list(dict.fromkeys(p_refs)), "add the group folders")
            self.set_folders("group", g, list(dict.fromkeys(g_refs)), "add the personal folders")
        self.sync_pair(match, p, g, None, None, folders=False)

    def location_conflict(self, p: Item, g: Item) -> None:
        """Handle an item in different folders on each side."""
        conflict = Conflict(
            type="location",
            fingerprint=f"location:{p.key}:{g.key}",
            personal=self._item_info("personal", p, p.key),
            group=self._item_info("group", g, g.key),
            options=("personal", "group"),
        )
        choice = self.decide(conflict)
        if choice == "personal":
            self.set_folders("group", g, self.map_folders("personal", p.folders), "move (choice)")
        elif choice == "group":
            self.set_folders("personal", p, self.map_folders("group", g.folders), "move (choice)")

    def _write_field(self, side: Side, item: Item, name: str, value: Any) -> None:  # noqa: ANN401
        """Plan the write of one field; the citation key lines of the target's `extra` stay."""
        if name == "extra":
            keep = citation_key_lines(str(item.data.get("extra") or ""))
            value = "\n".join([*([value] if value else []), *keep])
        action = self.update(side, item)
        action.fields[name] = value
        action.changes.append(f"set {name}")

    def sync_fields(
        self,
        p: Item,
        g: Item,
        bp: dict[str, Any] | None,
        bg: dict[str, Any] | None,
    ) -> None:
        """Copy metadata fields by the policy of the config (spec section 7)."""
        policy = self.cfg.metadata_update
        fresh = bp is None or bg is None
        pf, gf = self.fields_of(p), self.fields_of(g)
        for name in sorted(set(pf) | set(gf)):
            pv, gv = pf.get(name), gf.get(name)
            if _same(pv, gv):
                continue
            text = name == "note"  # the text of a standalone note: always a content field
            if policy == "none" and not text:
                continue
            p_ch = bp is None or not _same(pv, bp.get(name))
            g_ch = bg is None or not _same(gv, bg.get(name))
            if not fresh and not text:
                if p_ch and not g_ch and not is_empty(pv) and name not in g.data:
                    self._field_missing(p, g, name)
                    continue
                if g_ch and not p_ch and not is_empty(gv) and name not in p.data:
                    self._field_missing(g, p, name)
                    continue
            fill_g = p_ch and not is_empty(pv) and name in g.data and is_empty(gv)
            fill_p = g_ch and not is_empty(gv) and name in p.data and is_empty(pv)
            if policy == "fill_empty" and not text or fresh and not text:
                # fill_empty, and any policy on a new match: copy only into empty fields
                # (never a conflict).
                if fill_g:
                    self._write_field("group", g, name, pv)
                elif fill_p:
                    self._write_field("personal", p, name, gv)
            elif fresh:
                # Note text of a new match: fill an empty side, else ask.
                if fill_g:
                    self._write_field("group", g, name, pv)
                elif fill_p:
                    self._write_field("personal", p, name, gv)
                else:
                    self._content_conflict(p, g, name, pv, gv)
            elif p_ch and not g_ch and name in g.data:
                self._write_field("group", g, name, pv)
            elif g_ch and not p_ch and name in p.data:
                self._write_field("personal", p, name, gv)
            elif p_ch and g_ch:
                self._content_conflict(p, g, name, pv, gv)

    def _field_missing(self, source: Item, target: Item, name: str) -> None:
        """Warn that a changed field is not copied: the item type of the target has no such field."""
        self.plan.warnings.append(
            f"Field {name} of item {source.key} changed, but item {target.key} "
            f"({target.item_type}) has no such field: not copied."
        )

    def _content_conflict(self, p: Item, g: Item, name: str, pv: Any, gv: Any) -> None:  # noqa: ANN401
        """Plan a `content` conflict on one field, or write the value of the chosen side."""

        def show(value: Any) -> str:  # noqa: ANN401
            text = plain(value, 80) if isinstance(value, str) else str(value)
            return text

        conflict = Conflict(
            type="content",
            fingerprint=f"content:{p.key}:{g.key}:{name}",
            personal=FlowMap(item=p.key, title=p.title, field=name, value=show(pv)),
            group=FlowMap(item=g.key, field=name, value=show(gv)),
            options=("personal", "group"),
        )
        choice = self.decide(conflict)
        if choice == "personal" and name in g.data:
            self._write_field("group", g, name, pv)
        elif choice == "group" and name in p.data:
            self._write_field("personal", p, name, gv)

    def sync_tags(self, p: Item, g: Item, bp: list[str] | None, bg: list[str] | None) -> None:
        """Add and remove prefixed tags on both sides (a three-way merge of sets)."""
        prefix = self._tag_prefix(p)
        pt = set(prefixed(tag_names(p.data), prefix))
        gt = set(prefixed(tag_names(g.data), prefix))
        if bp is None or bg is None:
            want_p = want_g = pt | gt
        else:
            add_p, rem_p = pt - set(bp), set(bp) - pt
            add_g, rem_g = gt - set(bg), set(bg) - gt
            want_p = (pt | add_g) - rem_g
            want_g = (gt | add_p) - rem_p
        targets: list[tuple[Side, Item, set[str], set[str]]] = [
            ("personal", p, pt, want_p),
            ("group", g, gt, want_g),
        ]
        for side, item, now, want in targets:
            if want != now:
                action = self.update(side, item)
                action.tags = merge_tags(item.data, sorted(want), prefix)
                added, removed = sorted(want - now), sorted(now - want)
                action.changes.append(
                    "tags" + (f" +{added}" if added else "") + (f" -{removed}" if removed else "")
                )

    # ---- notes ----

    def _note_pair(self, side: Side, key: str) -> KeyPair | None:
        for pair in self.plan.notes:
            if getattr(pair, side) == key:
                return pair
        return None

    def _note_data(self, note: Note) -> dict[str, Any]:
        """Return the data of a new note copy: the text and the prefixed tags only."""
        tags = prefixed(tag_names(note.data), self.cfg.note_tag_prefix)
        data: dict[str, Any] = {
            "itemType": "note",
            "note": note.html,
            "tags": [{"tag": t} for t in tags],
        }
        return data

    def sync_notes(
        self,
        p: Item,
        g: Item,
        bp: dict[str, str] | None,
        bg: dict[str, str] | None,
    ) -> None:
        """Create, update and remove the shared child notes of a matched item."""
        notes: dict[Side, dict[str, Note]] = {
            "personal": {k: n for k, n in p.notes.items() if self._shared_note(n)},
            "group": {k: n for k, n in g.notes.items() if self._shared_note(n)},
        }
        items: dict[Side, Item] = {"personal": p, "group": g}
        hashes = {"personal": self._note_hashes(p), "group": self._note_hashes(g)}
        bases: dict[Side, dict[str, str]] = {"personal": bp or {}, "group": bg or {}}
        known = set(bases["personal"]) | set(p.notes)
        # A pair recovered from the journal whose personal note is gone: its copy is under g.
        known |= {
            pr.personal
            for pr in self.plan.notes
            if ("personal", pr.personal) in self.note_bases and pr.group in g.notes
        }
        handled: set[str] = set()  # notes of a pair: never created again as new notes
        moved = {k for side in SIDES for k in notes[side] if self._moved_here(side, k, items, bases)}
        for pair in [
            pr
            for pr in self.plan.notes
            if pr.personal in known and pr.personal not in moved and pr.group not in moved
        ]:
            handled |= {pair.personal, pair.group}
            p_note = notes["personal"].get(pair.personal)
            g_note = notes["group"].get(pair.group)
            if p_note is None and g_note is None:
                self.plan.notes.remove(pair)
                continue
            if p_note is not None and g_note is not None:
                ph, gh = hashes["personal"][p_note.key], hashes["group"][g_note.key]
                if ph == gh:
                    continue
                p_base = self._note_base("personal", p_note.key, bases)
                g_base = self._note_base("group", g_note.key, bases)
                p_ch = p_base is None or ph != p_base
                g_ch = g_base is None or gh != g_base
                if p_ch and not g_ch:
                    self._update_note("group", g_note, p_note)
                elif g_ch and not p_ch:
                    self._update_note("personal", p_note, g_note)
                else:
                    self._note_conflict(pair, p_note, g_note)
                continue
            live_side: Side = "personal" if p_note is not None else "group"
            live = p_note if p_note is not None else g_note
            assert live is not None  # noqa: S101 - one of the two exists
            gone_side = other(live_side)
            gone_key = getattr(pair, gone_side)
            gone_base = self._note_base(gone_side, gone_key, bases)
            live_changed = hashes[live_side][live.key] != self._note_base(live_side, live.key, bases)
            if gone_base is None or live_changed:
                self._note_conflict(pair, p_note, g_note, items[gone_side].notes.get(gone_key))
            else:
                # The pair stays until the note is in the trash (see Applier._notes).
                self.plan.actions.append(
                    TrashNote(
                        side=live_side,
                        key=live.key,
                        version=live.version,
                        title=plain(live.html),
                        pair=pair,
                    )
                )
        for side in SIDES:
            for key, note in notes[side].items():
                if key in moved or (key not in handled and self._note_pair(side, key) is None):
                    self._create_note(other(side), note, items[side])

    def _moved_here(
        self, side: Side, key: str, items: dict[Side, Item], bases: dict[Side, dict[str, str]]
    ) -> bool:
        """Return True for a paired note that the user moved to this item from another item.

        The note was not here at the last run, and its copy is under another item. The note gets a
        new copy here; its old copy follows the rule of a removed note in the run of its own item
        (the trash, or a conflict if it changed).
        """
        pair = self._note_pair(side, key)
        if pair is None or key in bases[side]:
            return False
        dst = other(side)
        copy = getattr(pair, dst)
        return copy not in items[dst].notes and any(
            copy in item.notes for item in self.trees[dst].items.values()
        )

    def _note_base(self, side: Side, key: str, bases: dict[Side, dict[str, str]]) -> str | None:
        """Return the note hash at the last run, or the hash sent before a lost answer."""
        return bases[side].get(key) or self.note_bases.get((side, key))

    def _update_note(self, side: Side, target: Note, source: Note) -> None:
        """Plan the text and prefixed tags of the source on a note; a trashed note is restored."""
        wanted = prefixed(tag_names(source.data), self.cfg.note_tag_prefix)
        self.plan.actions.append(
            UpdateNote(
                side=side,
                key=target.key,
                version=target.version,
                data={
                    "note": source.html,
                    "tags": merge_tags(target.data, wanted, self.cfg.note_tag_prefix),
                },
                title=plain(source.html),
                restore=target.trashed,
            )
        )

    def _create_note(self, side: Side, note: Note, parent: Item) -> None:
        """Plan a copy of a note under the copy of its parent item."""
        src = other(side)
        self.plan.actions.append(
            CreateNote(
                side=side,
                source=Ref(src, note.key),
                parent=Ref(src, parent.key),
                data=self._note_data(note),
                title=plain(note.html),
            )
        )

    def _note_conflict(
        self, pair: KeyPair, p_note: Note | None, g_note: Note | None, removed: Note | None = None
    ) -> None:
        """Plan the choice for a shared note changed on both sides, or removed on one side.

        Args:
            pair: The note pair.
            p_note: The shared personal note, or None where the note was removed.
            g_note: The shared group note, or None where the note was removed.
            removed: The removed note, if it is still under its item (it lost its shared tag or
                went to the trash): the choice of the changed side shares it again.
        """

        def info(key: str, note: Note | None) -> FlowMap:
            entry = FlowMap(note=key)
            entry["text"] = plain(note.html, 80) if note is not None else "(removed)"
            return entry

        # A note removed (trash, lost tag, moved to another item) on one side: delete_vs_change.
        kind = "content" if p_note is not None and g_note is not None else "delete_vs_change"
        conflict = Conflict(
            type=kind,
            fingerprint=f"{kind}:{pair.personal}:{pair.group}:note",
            personal=info(pair.personal, p_note),
            group=info(pair.group, g_note),
            options=("personal", "group"),
        )
        choice = self.decide(conflict)
        if choice is None:
            return
        winner, loser = (p_note, g_note) if choice == "personal" else (g_note, p_note)
        loser_side: Side = "group" if choice == "personal" else "personal"
        if winner is not None and loser is not None:
            self._update_note(loser_side, loser, winner)
        elif winner is None and loser is not None:
            self.plan.actions.append(
                TrashNote(
                    side=loser_side,
                    key=loser.key,
                    version=loser.version,
                    title=plain(loser.html),
                    pair=pair,
                )
            )
        elif winner is not None and removed is not None:
            # The owner rule: the removed note takes the changed text and the shared tags again.
            self._update_note(loser_side, removed, winner)
        elif winner is not None:
            # The note moved to another item, or is gone: a new copy under this item.
            self.plan.notes.remove(pair)
            parent_tree = self.trees[other(loser_side)]
            parent = next((i for i in parent_tree.items.values() if winner.key in i.notes), None)
            if parent is not None:
                self._create_note(loser_side, winner, parent)

    # ---- unmatched items ----

    def _plan_unmatched_items(self) -> None:
        """Match the unmatched items by identifier.

        Then plan their copies, the duplicates and the identity conflicts.
        """
        trees = self.trees
        matched_p = {m.personal for m in self.plan.items}
        matched_g = {k for m in self.plan.items for k in m.group}
        matched: dict[Side, set[str]] = {"personal": matched_p, "group": matched_g}
        free: dict[Side, dict[str, Identifiers]] = {
            side: {
                k: Identifiers.of(i.data)
                for k, i in trees[side].items.items()
                if k not in matched[side] and self.in_tree(i)
            }
            for side in SIDES
        }
        for side in SIDES:
            for key, ids in free[side].items():
                item = trees[side].items[key]
                url = str(item.data.get("url") or "")
                if "://" in url and ids.url is None:  # urlsplit refused it (port, IPv6 host)
                    self.plan.warnings.append(
                        f'{side.capitalize()} item {key} "{item.title}": the URL {url!r} '
                        "is not valid, so zotpair does not match the item by it. "
                        "Correct the URL in Zotero."
                    )
        known_p = {
            m.personal: Identifiers.of(trees["personal"].items[m.personal].data)
            for m in self.plan.items
            if m.personal in trees["personal"].items
        }
        known_g = {
            k: Identifiers.of(trees["group"].items[k].data)
            for k in matched_g
            if k in trees["group"].items
        }
        result = match_items(free["personal"], free["group"], known_p, known_g)

        for pkey, gkeys in result.pairs:
            match = ItemMatch(pkey, list(gkeys))
            self.plan.items.append(match)
            self.plan.info.append(f"Personal item {pkey} matched with group item {', '.join(gkeys)}.")
            if len(gkeys) > 1:
                self.plan.warnings.append(
                    f"Group duplicates {', '.join(gkeys)} of personal item {pkey}: "
                    "merge them in Zotero."
                )
            self.fresh_pair(match, trees["personal"].items[pkey], trees["group"].items[gkeys[0]])
        for pkey, gkey in result.group_duplicates:
            for match in self.plan.items:
                if match.personal == pkey and gkey not in match.group:
                    match.group.append(gkey)
                    self.plan.warnings.append(
                        f"Group item {gkey} is a duplicate of group item {match.group[0]} "
                        f"(personal item {pkey}): no new item created. Merge them in Zotero."
                    )
        for pkey, twin in result.personal_duplicates:
            self.plan.warnings.append(
                f'Personal item {pkey} "{trees["personal"].items[pkey].title}" has the same '
                f"identifier as {twin}: not pushed. Merge the duplicates in Zotero."
            )
        held: dict[Side, set[str]] = {"personal": set(), "group": set()}
        different: dict[Side, set[str]] = {"personal": set(), "group": set()}
        for pkey, gkey in result.identity:
            p, g = trees["personal"].items[pkey], trees["group"].items[gkey]
            conflict = Conflict(
                type="identity",
                fingerprint=f"identity:{pkey}:{gkey}",
                personal=FlowMap(item=pkey, title=p.title, url=str(p.data.get("url") or "")),
                group=FlowMap(item=gkey, title=g.title, url=str(g.data.get("url") or "")),
                options=("same", "different"),
            )
            choice = self.decide(conflict)
            if choice == "same":
                self._identity_same(p, g, conflict, held)
            elif choice == "different":
                different["personal"].add(pkey)
                different["group"].add(gkey)
            else:
                held["personal"].add(pkey)
                held["group"].add(gkey)
        for side in SIDES:
            for key in sorted(different[side] - held[side]):
                self.create(other(side), trees[side].items[key])
        for pkey in result.new_personal:
            self.create("group", trees["personal"].items[pkey])
        for gkey in result.new_group:
            self.create("personal", trees["group"].items[gkey])

    def _identity_same(
        self, p: Item, g: Item, conflict: Conflict, held: dict[Side, set[str]]
    ) -> None:
        """Apply a `same` choice. A second `same` for one item makes a duplicate, not a new pair."""
        same_p = self._match_with("personal", p.key)
        if g.key in held["group"]:
            self.plan.applied.remove((conflict, "same"))
            self.plan.warnings.append(
                f"Choice same for {p.key} and {g.key} not applied: group item {g.key} already "
                f"matches another item. Personal item {p.key} is a duplicate: merge it in Zotero."
            )
        elif same_p is not None:
            same_p.group.append(g.key)
            self.plan.warnings.append(
                f"Group item {g.key} is a duplicate of group item {same_p.group[0]} "
                f"(personal item {p.key}): merge them in Zotero."
            )
        else:
            match = ItemMatch(p.key, [g.key])
            self.plan.items.append(match)
            self.fresh_pair(match, p, g)
        held["personal"].add(p.key)
        held["group"].add(g.key)

    def new_item_data(self, source: Item) -> dict[str, Any]:
        """Return the data of a new copy: no key, no citation key, prefixed tags only."""
        data = {k: v for k, v in source.data.items() if k not in _NOT_COPIED}
        if "citationKey" in data:
            data["citationKey"] = ""
        if "extra" in data:
            data["extra"] = strip_citation_key(str(data["extra"] or ""))
        tags = prefixed(tag_names(source.data), self._tag_prefix(source))
        data["tags"] = [{"tag": t} for t in tags]
        return data

    def create(self, side: Side, source: Item, replaces: str | None = None) -> None:
        """Plan a new copy of an item on `side`, with its shared notes."""
        src = other(side)
        if replaces is not None:
            # The notes of the gone copy are gone too: their pairs would raise false conflicts.
            self.plan.notes = [p for p in self.plan.notes if getattr(p, src) not in source.notes]
        refs = self.map_folders(src, source.folders)
        where = ", ".join(
            self.trees[r.side].path(r.key) + (" (new)" if r.side == src else "") for r in refs
        )
        self.plan.actions.append(
            CreateItem(
                side=side,
                source=Ref(src, source.key),
                data=self.new_item_data(source),
                folders=refs,
                replaces=replaces,
                title=source.title,
                where=where,
            )
        )
        if source.item_type == "note":
            return
        for note in source.notes.values():
            if self._shared_note(note):
                self._create_note(side, note, source)


def build_snapshot(
    cfg: Config,
    state: State,
    before: dict[Side, Tree],
    after: dict[Side, Tree],
    written: dict[Side, set[str]],
) -> dict[str, SideSnap]:
    """Return the snapshot of both trees for the matched items and all tree folders.

    An object takes its state from `after` (read after the writes) when this run wrote it or did
    not see it before; else from `before` (read for the plan). A change that someone made during
    the run then differs from the snapshot, and the next run carries it.
    """
    planner = Planner(cfg, state, after["personal"], after["group"])
    result: dict[str, SideSnap] = {}
    for side in SIDES:
        snap = SideSnap()
        keys = (
            [m.personal for m in state.items]
            if side == "personal"
            else [k for m in state.items for k in m.group]
        )
        for key in keys:
            fresh = key in written[side] or key not in before[side].items
            item = (after if fresh else before)[side].items.get(key)
            if item is None:
                continue
            snap.items[key] = planner.item_snap(item)
        folders = {**after[side].folders}
        folders.update({k: f for k, f in before[side].folders.items() if k in folders})
        folders.update({k: after[side].folders[k] for k in written[side] if k in after[side].folders})
        for key, folder in folders.items():
            snap.folders[key] = FolderSnap(
                name=folder.name, parent=folder.parent, version=folder.version
            )
        result[side] = snap
    return result


def actions_by_side(actions: list[Action]) -> dict[str, dict[str, int]]:
    """Count the actions of each kind for each target side."""
    counts: dict[str, dict[str, int]] = {"personal": {}, "group": {}}
    for action in actions:
        counts[action.side][action.verb] = counts[action.side].get(action.verb, 0) + 1
    return counts


__all__ = ["Planner", "actions_by_side", "build_snapshot"]
