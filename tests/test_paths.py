"""Planner paths for folders and items that the acceptance cases do not reach."""

from __future__ import annotations

import pytest

from tests.conftest import GROUP, PERSONAL, Env
from tests.test_acceptance import article, first_sync
from zotpair.errors import Exit


def folders_named(env: Env, prefix: str, name: str) -> list[str]:
    return [k for k, c in env.zot.lib(prefix).collections.items() if c["name"] == name]


def test_move_group_to_personal(env: Env) -> None:
    zot = env.zot
    b = zot.add_item(PERSONAL, [env.folders["models"]], **article("Beta", DOI="10.1/b"))
    first_sync(env)
    zot.edit(GROUP, env.group_item(b), collections=[zot.collection_by_name(GROUP, "benchmarks")])
    first_sync(env)
    assert zot.lib(PERSONAL).items[b]["collections"] == [env.folders["benchmarks"]]


def test_nested_new_folders(env: Env) -> None:
    zot = env.zot
    a = zot.add_collection(PERSONAL, "a", env.folders["models"])
    b = zot.add_collection(PERSONAL, "b", a)
    item = zot.add_item(PERSONAL, [b], **article("Deep", DOI="10.1/deep"))
    first_sync(env)
    group = zot.lib(GROUP).collections
    ga, gb = zot.collection_by_name(GROUP, "a"), zot.collection_by_name(GROUP, "b")
    assert group[ga]["parentCollection"] == zot.collection_by_name(GROUP, "models")
    assert group[gb]["parentCollection"] == ga
    assert zot.lib(GROUP).items[env.group_item(item)]["collections"] == [gb]


def test_group_rename_and_move_reach_personal(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    gmodels = zot.collection_by_name(GROUP, "models")
    gbench = zot.collection_by_name(GROUP, "benchmarks")
    zot.lib(GROUP).collections[gmodels].update(name="arch", version=99)
    zot.lib(GROUP).collections[gbench].update(parentCollection=gmodels, version=99)
    first_sync(env)
    personal = zot.lib(PERSONAL).collections
    assert personal[env.folders["models"]]["name"] == "arch"
    assert personal[env.folders["benchmarks"]]["parentCollection"] == env.folders["models"]


def test_folder_conflict_two_renames(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    zot.lib(PERSONAL).collections[env.folders["models"]].update(name="m1", version=99)
    gmodels = zot.collection_by_name(GROUP, "models")
    zot.lib(GROUP).collections[gmodels].update(name="m2", version=99)
    assert env.sync() == Exit.CONFLICTS
    assert "type: folder" in env.conflicts_file().read_text()


def test_new_folder_matched_by_name(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    zot.add_collection(PERSONAL, "new", env.root)
    zot.add_collection(GROUP, "new")
    first_sync(env)
    assert len(folders_named(env, PERSONAL, "new")) == 1
    assert len(folders_named(env, GROUP, "new")) == 1
    pnew = folders_named(env, PERSONAL, "new")[0]
    assert any(pair.personal == pnew for pair in env.state().folders)


def test_folder_deleted_on_both_sides(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    gbench = zot.collection_by_name(GROUP, "benchmarks")
    zot.lib(PERSONAL).collections.pop(env.folders["benchmarks"])
    zot.lib(GROUP).collections.pop(gbench)
    first_sync(env)
    assert folders_named(env, PERSONAL, "benchmarks") == []
    assert folders_named(env, GROUP, "benchmarks") == []
    assert all(pair.group != gbench for pair in env.state().folders)


def test_identity_different_creates_both(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    zot.add_item(PERSONAL, [env.root], **article("Same title"))
    zot.add_item(GROUP, [], **article("Same title"))
    assert env.sync() == Exit.CONFLICTS
    env.choose({1: "different"})
    first_sync(env)
    assert len(zot.top_items(GROUP)) == 2
    assert len(zot.top_items(PERSONAL)) == 2
    first_sync(env)
    assert "Plan: 0 writes." in env.output


def test_accept_removal_in_delete_vs_change(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    zot.edit(PERSONAL, p, collections=[env.outside])
    zot.edit(GROUP, g, tags=[{"tag": "shared:x"}])
    assert env.sync() == Exit.CONFLICTS
    env.choose({1: "personal"})
    first_sync(env)
    review = zot.collection_by_name(GROUP, "00_to_remove")
    assert zot.lib(GROUP).items[g]["collections"] == [review]


def test_group_item_erased_directly(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    zot.erase(GROUP, env.group_item(p))
    first_sync(env)
    review = zot.collection_by_name(PERSONAL, "00_removed_in_group")
    assert zot.lib(PERSONAL).items[p]["collections"] == [review]


def test_item_back_from_group_review(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.folders["models"]], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    zot.edit(PERSONAL, p, collections=[env.outside])
    first_sync(env)
    assert zot.lib(GROUP).items[g]["collections"] == [zot.collection_by_name(GROUP, "00_to_remove")]
    zot.edit(PERSONAL, p, collections=[env.folders["models"]])
    first_sync(env)
    assert zot.lib(GROUP).items[g]["collections"] == [zot.collection_by_name(GROUP, "models")]


def test_new_item_put_in_review_is_ignored(env: Env) -> None:
    zot = env.zot
    preview = zot.add_collection(PERSONAL, "00_removed_in_group", env.root)
    greview = zot.add_collection(GROUP, "00_to_remove")
    zot.add_item(PERSONAL, [preview], **article("Parked", DOI="10.1/parked"))
    zot.add_item(GROUP, [greview], **article("Parked too", DOI="10.1/parked2"))
    first_sync(env)
    assert [d["title"] for d in zot.top_items(GROUP).values()] == ["Parked too"]
    assert [d["title"] for d in zot.top_items(PERSONAL).values()] == ["Parked"]


def test_two_personal_items_one_doi_warns(env: Env) -> None:
    zot = env.zot
    zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    zot.add_item(PERSONAL, [env.root], **article("Alpha copy", DOI="10.1/a"))
    first_sync(env)
    assert len(zot.top_items(GROUP)) == 1
    assert any("same identifier" in line for line in env.output)


@pytest.mark.parametrize("url", ["http://example.org:port/a", "http://[bad/a"])
def test_malformed_url_warns_with_the_item_key(env: Env, url: str) -> None:
    p = env.zot.add_item(PERSONAL, [env.root], **article("Alpha", url=url))
    first_sync(env)
    assert any(
        line.startswith(f'Warning: Personal item {p} "Alpha"') and url in line for line in env.output
    ), env.output


def test_item_in_tree_and_review_stays_in_tree(env: Env) -> None:
    zot = env.zot
    preview = zot.add_collection(PERSONAL, "00_removed_in_group", env.root)
    p = zot.add_item(PERSONAL, [env.folders["models"], preview], **article("Both", DOI="10.1/both"))
    first_sync(env)
    g = env.group_item(p)
    assert zot.lib(GROUP).items[g]["collections"] == [zot.collection_by_name(GROUP, "models")]
    first_sync(env)
    assert "Plan: 0 writes." in env.output


def test_personal_shared_tag_removal_crosses(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    zot.edit(PERSONAL, p, tags=[{"tag": "shared:x"}, {"tag": "red"}])
    first_sync(env)
    assert zot.tags(GROUP, g) == ["shared:x"]
    zot.edit(PERSONAL, p, tags=[{"tag": "red"}])
    first_sync(env)
    assert zot.tags(GROUP, g) == []


def test_forced_delete_parent_with_child_no_404(env: Env) -> None:
    zot = env.zot
    sub = zot.add_collection(PERSONAL, "sub", env.folders["models"])
    first_sync(env)
    gmodels = zot.collection_by_name(GROUP, "models")
    zot.lib(GROUP).collections.pop(zot.collection_by_name(GROUP, "sub"))
    zot.lib(GROUP).collections.pop(gmodels)
    zot.lib(PERSONAL).collections[env.folders["models"]].update(name="models2", version=99)
    assert env.sync() == Exit.CONFLICTS
    env.choose({1: "group"})
    first_sync(env)
    assert env.folders["models"] not in zot.lib(PERSONAL).collections
    assert sub not in zot.lib(PERSONAL).collections


def test_kept_subfolder_not_deleted_silently(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    new = zot.add_collection(PERSONAL, "new", env.folders["models"])
    item = zot.add_item(PERSONAL, [new], **article("In new", DOI="10.1/new"))
    zot.lib(GROUP).collections.pop(zot.collection_by_name(GROUP, "models"))
    assert env.sync() == Exit.CONFLICTS
    env.choose({1: "group"})
    first_sync(env)
    assert env.folders["models"] not in zot.lib(PERSONAL).collections
    assert zot.lib(PERSONAL).collections[new]["parentCollection"] == env.root
    gnew = zot.collection_by_name(GROUP, "new")
    assert zot.lib(GROUP).collections[gnew]["parentCollection"] in (False, None)
    assert zot.lib(GROUP).items[env.group_item(item)]["collections"] == [gnew]


@pytest.mark.parametrize("target", ["root", "new folder", "renamed"])
def test_subfolder_moved_out_then_parent_deleted(env: Env, target: str) -> None:
    # Spec 7, Folders: a folder emptied by a planned folder move is empty (R2-02).
    zot = env.zot
    a = zot.add_collection(PERSONAL, "A", env.root)
    s = zot.add_collection(PERSONAL, "S", a)
    item = zot.add_item(PERSONAL, [s], **article("In S", DOI="10.1/s"))
    first_sync(env)
    lib = zot.lib(PERSONAL)
    parent = zot.add_collection(PERSONAL, "N", env.root) if target == "new folder" else env.root
    name = "S2" if target == "renamed" else "S"
    lib.collections[s].update(parentCollection=parent, name=name, version=99)
    lib.collections.pop(a)
    assert env.sync() == Exit.OK, env.output
    assert folders_named(env, GROUP, "A") == []
    gs = zot.collection_by_name(GROUP, name)
    gparent = zot.collection_by_name(GROUP, "N") if target == "new folder" else False
    assert zot.lib(GROUP).collections[gs]["parentCollection"] == gparent
    assert zot.lib(GROUP).items[env.group_item(item)]["collections"] == [gs]
    first_sync(env)
    assert zot.lib(PERSONAL).collections[s]["name"] == name


def test_item_kept_in_deleted_subfolder_holds_parent(env: Env) -> None:
    # R2-03: F's subfolder S is deleted by choice; a new match puts item I back in S.
    zot = env.zot
    f = zot.add_collection(PERSONAL, "F", env.root)
    s = zot.add_collection(PERSONAL, "S", f)
    first_sync(env)
    gs = zot.collection_by_name(GROUP, "S")
    zot.lib(GROUP).collections[gs].update(name="S2", version=99)
    zot.lib(PERSONAL).collections.pop(s)
    assert env.sync() == Exit.CONFLICTS
    env.choose({1: "personal"})
    # Before the next run: F is deleted too, and the same paper is added on both sides.
    zot.lib(PERSONAL).collections.pop(f)
    p = zot.add_item(PERSONAL, [env.folders["models"]], **article("Same", DOI="10.1/i"))
    g = zot.add_item(GROUP, [gs], **article("Same", DOI="10.1/i"))
    assert env.sync() == Exit.CONFLICTS
    assert "a folder to delete is not empty" in env.conflicts_file().read_text()
    env.choose({2: "personal"})
    first_sync(env)
    assert folders_named(env, GROUP, "F") == folders_named(env, GROUP, "S2") == []
    gmodels = zot.collection_by_name(GROUP, "models")
    assert zot.lib(GROUP).items[g]["collections"] == [gmodels]
    assert env.folders["models"] in zot.lib(PERSONAL).items[p]["collections"]


def test_forced_delete_keeps_the_planned_folders_of_an_item(env: Env) -> None:
    # A new match plans both copies in the folders of both sides; a forced delete keeps them.
    zot = env.zot
    f = zot.add_collection(PERSONAL, "F", env.root)
    first_sync(env)
    gf = zot.collection_by_name(GROUP, "F")
    zot.lib(PERSONAL).collections.pop(f)
    p = zot.add_item(PERSONAL, [env.folders["models"]], **article("Same", DOI="10.1/i"))
    g = zot.add_item(GROUP, [gf], **article("Same", DOI="10.1/i"))
    assert env.sync() == Exit.CONFLICTS
    env.choose({1: "personal"})
    first_sync(env)
    assert folders_named(env, GROUP, "F") == []
    gmodels = zot.collection_by_name(GROUP, "models")
    assert zot.lib(GROUP).items[g]["collections"] == [gmodels]
    assert env.folders["models"] in zot.lib(PERSONAL).items[p]["collections"]


def test_nested_forced_deletes_move_a_subfolder_once(env: Env) -> None:
    # R2-04: F is matched before its parent A, so F's forced delete moves N first; one update of N.
    zot = env.zot
    f = zot.add_collection(PERSONAL, "F", env.root)
    first_sync(env)
    a = zot.add_collection(PERSONAL, "A", env.root)
    first_sync(env)
    zot.lib(PERSONAL).collections[f].update(parentCollection=a, version=99)
    first_sync(env)
    ga, gf = zot.collection_by_name(GROUP, "A"), zot.collection_by_name(GROUP, "F")
    gn = zot.add_collection(GROUP, "N", gf)
    zot.lib(GROUP).collections[ga].update(name="A2", version=99)
    zot.lib(GROUP).collections[gf].update(name="F2", version=99)
    zot.lib(PERSONAL).collections.pop(a)
    zot.lib(PERSONAL).collections.pop(f)
    assert env.sync() == Exit.CONFLICTS
    env.choose({1: "personal", 2: "personal"})
    first_sync(env)
    writes = [e for e in env.log_events() if e.get("action") == "update_folder"]
    assert [e["folder"] for e in writes if e["folder"] == gn] == [gn]
    assert folders_named(env, GROUP, "A2") == folders_named(env, GROUP, "F2") == []
    assert zot.lib(GROUP).collections[gn]["parentCollection"] in (False, None)
    p_n = zot.collection_by_name(PERSONAL, "N")
    assert zot.lib(PERSONAL).collections[p_n]["parentCollection"] == env.root


def test_move_into_new_folder_keeps_parent(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    arch = zot.add_collection(PERSONAL, "arch", env.root)
    zot.lib(PERSONAL).collections[env.folders["models"]].update(parentCollection=arch, version=99)
    first_sync(env)
    garch = zot.collection_by_name(GROUP, "arch")
    gmodels = zot.collection_by_name(GROUP, "models")
    assert zot.lib(GROUP).collections[gmodels]["parentCollection"] == garch
