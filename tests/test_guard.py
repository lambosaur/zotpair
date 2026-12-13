"""The write guard and the applier refuse writes outside the pair."""

from __future__ import annotations

from pathlib import Path

import pytest

from zotpair.api import Library, LocalApi
from zotpair.apply import Applier
from zotpair.config import Config
from zotpair.errors import ApiError, WriteGuardError
from zotpair.guard import WriteGuard
from zotpair.logs import RunLog
from zotpair.model import GROUP_ROOT, Folder, Item, Note, Side, Tree
from zotpair.plan import DeleteFolder, Plan, UpdateItem
from zotpair.state import ItemMatch, State

LIBS: dict[Side, Library] = {"personal": Library.personal(), "group": Library.group(111)}


def trees() -> dict[Side, Tree]:
    personal = Tree(root="ROOT0001", root_name="P", review="REVIEW01")
    personal.review_keys = {"REVIEW01"}
    personal.folders["SUB00001"] = Folder("SUB00001", "sub", "ROOT0001", 1)
    group = Tree(root=GROUP_ROOT, root_name="G", review=None)
    return {"personal": personal, "group": group}


CFG = Config(personal_collection="ROOT0001", group_id=111)


def guard(extra: dict[Side, Tree] | None = None) -> WriteGuard:
    return WriteGuard(CFG, extra or trees(), [])


def test_guard_refuses_folder_outside_tree() -> None:
    with pytest.raises(WriteGuardError, match="outside the personal tree"):
        guard().folder("personal", "OUTSIDE1", "create folder")


def test_guard_refuses_membership_change_outside_tree() -> None:
    with pytest.raises(WriteGuardError, match="OUTSIDE1"):
        guard().membership("personal", ["SUB00001"], ["SUB00001", "OUTSIDE1"], "update item")


@pytest.mark.parametrize("key", ["ROOT0001", "REVIEW01"])
def test_apply_refuses_to_delete_root_or_review(tmp_path: Path, key: str) -> None:
    applier = Applier(
        LocalApi(),
        LIBS,
        trees(),
        Plan(items=[], folders=[], notes=[]),
        State(),
        guard(),
        RunLog(tmp_path, "test", 1),
        save=lambda: None,
    )
    applier.review["personal"] = "REVIEW01"
    with pytest.raises(ApiError, match="Refusing to delete"):
        applier._delete_folders([DeleteFolder(side="personal", key=key, version=1, path="x")])


def tree_with_children() -> dict[Side, Tree]:
    both = trees()
    item = Item(
        key="ITEM0001",
        version=1,
        data={"itemType": "journalArticle", "collections": ["ROOT0001"]},
        folders=frozenset({"ROOT0001"}),
    )
    item.notes["NOTE0001"] = Note("NOTE0001", 1, {"itemType": "note", "note": "x", "tags": []})
    item.notes["NOTE0002"] = Note(
        "NOTE0002", 1, {"itemType": "note", "note": "y", "tags": [{"tag": "shared:x"}]}
    )
    both["personal"].items["ITEM0001"] = item
    both["personal"].items["LOOSE001"] = Item(
        key="LOOSE001",
        version=1,
        data={"itemType": "attachment", "collections": ["ROOT0001"]},
        folders=frozenset({"ROOT0001"}),
    )
    return both


# ATTACH01: a child attachment, which the tree does not read. LOOSE001: a standalone attachment.
@pytest.mark.parametrize("key", ["ATTACH01", "LOOSE001"])
def test_guard_refuses_attachment_update(key: str) -> None:
    with pytest.raises(WriteGuardError, match=key):
        guard(tree_with_children()).item("personal", key, "update")


def test_guard_refuses_unshared_note_update() -> None:
    checked = guard(tree_with_children())
    checked.item("personal", "NOTE0002", "update")  # shared: allowed
    with pytest.raises(WriteGuardError, match="NOTE0001"):
        checked.item("personal", "NOTE0001", "update")


def test_guard_library_mismatch_refused() -> None:
    with pytest.raises(WriteGuardError, match="groups/999"):
        guard().library("group", Library.group(999))


@pytest.mark.parametrize("field", ["collections", "deleted", "parentItem", "key", "version"])
def test_reserved_field_in_update_refused(tmp_path: Path, field: str) -> None:
    both = tree_with_children()
    applier = Applier(
        LocalApi(),
        LIBS,
        both,
        Plan(items=[], folders=[], notes=[]),
        State(),
        guard(both),
        RunLog(tmp_path, "test", 1),
        save=lambda: None,
    )
    action = UpdateItem(side="personal", key="ITEM0001", version=1, fields={field: "x"})
    with pytest.raises(WriteGuardError, match=field):
        applier._update_items([action])


def test_guard_allows_a_private_standalone_note_only_if_matched() -> None:
    both = trees()
    data = {"itemType": "note", "note": "x", "tags": [], "collections": ["ROOT0001"]}
    both["personal"].items["NOTE0003"] = Item("NOTE0003", 1, data, frozenset({"ROOT0001"}))
    with pytest.raises(WriteGuardError, match="NOTE0003"):
        guard(both).item("personal", "NOTE0003", "update")
    WriteGuard(CFG, both, [], [ItemMatch("NOTE0003", ["GNOTE001"])]).item("personal", "NOTE0003", "x")
