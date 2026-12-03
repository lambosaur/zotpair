"""The write guard and the applier refuse writes outside the pair."""

from __future__ import annotations

from pathlib import Path

import pytest

from zotpair.api import Library, LocalApi
from zotpair.apply import Applier
from zotpair.errors import ApiError, WriteGuardError
from zotpair.guard import WriteGuard
from zotpair.logs import RunLog
from zotpair.model import GROUP_ROOT, Folder, Side, Tree
from zotpair.plan import DeleteFolder, Plan
from zotpair.state import State

LIBS: dict[Side, Library] = {"personal": Library.personal(), "group": Library.group(111)}


def trees() -> dict[Side, Tree]:
    personal = Tree(side="personal", root="ROOT0001", root_name="P", review="REVIEW01")
    personal.review_keys = {"REVIEW01"}
    personal.folders["SUB00001"] = Folder("SUB00001", "sub", "ROOT0001", 1)
    group = Tree(side="group", root=GROUP_ROOT, root_name="G", review=None)
    return {"personal": personal, "group": group}


def guard() -> WriteGuard:
    return WriteGuard(LIBS, trees(), [])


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
        warn=lambda _m: None,
    )
    applier.review["personal"] = "REVIEW01"
    with pytest.raises(ApiError, match="Refusing to delete"):
        applier._delete_folders([DeleteFolder(side="personal", key=key, version=1, path="x")])
