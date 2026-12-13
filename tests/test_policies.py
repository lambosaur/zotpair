"""Policy tests beyond the acceptance cases: folders, removals, policies of the config."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.conftest import GROUP, PAIR, PERSONAL, Env
from tests.test_acceptance import article, first_sync
from zotpair.errors import Exit


def test_folder_rename_move_create_delete(env: Env) -> None:
    zot = env.zot
    zot.add_item(PERSONAL, [env.folders["models"]], **article("Beta", DOI="10.1/b"))
    first_sync(env)
    gmodels = zot.collection_by_name(GROUP, "models")
    # Rename in the personal library; create a subfolder in the group.
    zot.lib(PERSONAL).collections[env.folders["models"]]["name"] = "architectures"
    zot.lib(PERSONAL).collections[env.folders["models"]]["version"] += 1
    sub = zot.add_collection(GROUP, "transformers", gmodels)
    first_sync(env)
    assert zot.lib(GROUP).collections[gmodels]["name"] == "architectures"
    psub = zot.collection_by_name(PERSONAL, "transformers")
    assert zot.lib(PERSONAL).collections[psub]["parentCollection"] == env.folders["models"]
    # Delete the empty subfolder in the group: the personal copy goes too.
    zot.lib(GROUP).collections.pop(sub)
    first_sync(env)
    assert psub not in zot.lib(PERSONAL).collections


def test_deleted_folder_not_empty_is_a_conflict(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    gbench = zot.collection_by_name(GROUP, "benchmarks")
    zot.add_item(GROUP, [gbench], **article("Group only", DOI="10.1/g"))
    zot.lib(PERSONAL).collections.pop(env.folders["benchmarks"])
    assert env.sync() == Exit.CONFLICTS
    assert "type: folder" in env.conflicts_file().read_text()
    env.choose({1: "group"})
    first_sync(env)
    again = zot.collection_by_name(PERSONAL, "benchmarks")
    first_sync(env)
    created = [d for d in zot.top_items(PERSONAL).values() if d["title"] == "Group only"]
    assert created and created[0]["collections"] == [again]


def test_delete_vs_change(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    zot.trash(GROUP, g)
    zot.edit(PERSONAL, p, tags=[{"tag": "shared:keep"}])
    assert env.sync() == Exit.CONFLICTS
    assert "type: delete_vs_change" in env.conflicts_file().read_text()
    env.choose({1: "personal"})
    first_sync(env)
    assert not zot.lib(GROUP).items[g].get("deleted")
    assert zot.tags(GROUP, g) == ["shared:keep"]


def test_personal_item_back_from_review(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.folders["models"]], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    zot.trash(GROUP, g)
    first_sync(env)
    review = zot.collection_by_name(PERSONAL, "00_removed_in_group")
    assert zot.lib(PERSONAL).items[p]["collections"] == [review]
    # The user disagrees and moves the item back: the group copy comes back too.
    zot.edit(PERSONAL, p, collections=[env.folders["models"]])
    first_sync(env)
    assert not zot.lib(GROUP).items[g].get("deleted")
    assert zot.lib(GROUP).items[g]["collections"] == [zot.collection_by_name(GROUP, "models")]
    # The group copy is permanently deleted: the next return creates it again.
    zot.trash(GROUP, g)
    first_sync(env)
    zot.erase(GROUP, g)
    zot.edit(PERSONAL, p, collections=[env.root])
    first_sync(env)
    g2 = env.group_item(p)
    assert g2 != g and g2 in zot.top_items(GROUP)


def test_group_item_back_while_personal_outside_is_a_conflict(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    zot.edit(PERSONAL, p, collections=[env.outside])
    first_sync(env)
    zot.edit(GROUP, g, collections=[])
    assert env.sync() == Exit.CONFLICTS
    env.choose({1: "group"})
    first_sync(env)
    assert sorted(zot.lib(PERSONAL).items[p]["collections"]) == sorted([env.outside, env.root])


def test_overwrite_policy(env: Env) -> None:
    env.configure("metadata_update: fill_empty", "metadata_update: overwrite")
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a", volume="1"))
    first_sync(env)
    g = env.group_item(p)
    zot.edit(GROUP, g, volume="2")
    first_sync(env)
    assert zot.lib(PERSONAL).items[p]["volume"] == "2"
    zot.edit(GROUP, g, volume="3")
    zot.edit(PERSONAL, p, volume="4")
    assert env.sync() == Exit.CONFLICTS
    text = env.conflicts_file().read_text()
    assert "type: content" in text and "field: volume" in text
    env.choose({1: "personal"})
    first_sync(env)
    assert zot.lib(GROUP).items[g]["volume"] == "4"


def test_metadata_none(env: Env) -> None:
    env.configure("metadata_update: fill_empty", "metadata_update: none")
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    zot.edit(GROUP, env.group_item(p), publicationTitle="Cell")
    first_sync(env)
    assert zot.lib(PERSONAL).items[p]["publicationTitle"] == ""


def test_fresh_match_fills_empty_fields_under_overwrite(env: Env) -> None:
    env.configure("metadata_update: fill_empty", "metadata_update: overwrite")
    zot = env.zot
    first_sync(env)
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a", volume="3"))
    g = zot.add_item(GROUP, [], **article("Alpha", DOI="10.1/a", pages="7"))
    first_sync(env)  # matched by DOI: a new pair, no side wins, empty fields are filled both ways
    assert zot.lib(GROUP).items[g]["volume"] == "3"
    assert zot.lib(PERSONAL).items[p]["pages"] == "7"


def test_metadata_none_still_syncs_note_text(env: Env) -> None:
    env.configure("metadata_update: fill_empty", "metadata_update: none")
    zot = env.zot
    p = zot.add_item(
        PERSONAL, [env.root], itemType="note", note="<p>plan</p>", tags=[{"tag": "shared:x"}]
    )
    first_sync(env)
    zot.edit(PERSONAL, p, note="<p>plan v2</p>")
    first_sync(env)
    assert zot.lib(GROUP).items[env.group_item(p)]["note"] == "<p>plan v2</p>"


def test_folders_ignore(env: Env) -> None:
    env.configure("folders: mirror", "folders: ignore")
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.folders["models"]], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    assert zot.lib(GROUP).collections == {}
    assert zot.lib(GROUP).items[env.group_item(p)]["collections"] == []


def test_group_collection_and_item_types(env: Env) -> None:
    zot = env.zot
    shared = zot.add_collection(GROUP, "SHARED")
    zot.add_collection(GROUP, "elsewhere")
    env.configure("collection: null", f"collection: {shared}")
    env.configure("item_types: all", "item_types: [journalArticle]")
    a = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    zot.add_item(PERSONAL, [env.root], itemType="book", title="A book", ISBN="0306406152")
    first_sync(env)
    assert zot.lib(GROUP).items[env.group_item(a)]["collections"] == [shared]
    assert len(zot.top_items(GROUP)) == 1
    zot.edit(PERSONAL, a, collections=[env.outside])
    first_sync(env)
    review = zot.collection_by_name(GROUP, "00_to_remove")
    assert zot.lib(GROUP).collections[review]["parentCollection"] == shared


def test_standalone_note(env: Env) -> None:
    zot = env.zot
    zot.add_item(
        PERSONAL, [env.root], itemType="note", note="<p>plan</p>", tags=[{"tag": "shared:x"}]
    )
    zot.add_item(PERSONAL, [env.root], itemType="note", note="<p>secret</p>")
    first_sync(env)
    notes = [d["note"] for d in zot.top_items(GROUP).values() if d["itemType"] == "note"]
    assert notes == ["<p>plan</p>"]


def test_cli_init_refuses_existing_pair(env: Env, tmp_path: Path) -> None:
    from zotpair.commands import init_pair
    from zotpair.errors import ConfigError
    from zotpair.sync import Console

    try:
        init_pair(PAIR, None, Console(say=print), lambda _l, _o: 0)  # type: ignore[arg-type]
    except ConfigError as exc:
        assert "already exists" in str(exc)
    else:
        raise AssertionError("init must refuse an existing pair")


@pytest.mark.parametrize("winner", ["untagged", "edited"])
@pytest.mark.parametrize("untagged", [PERSONAL, GROUP])
def test_standalone_note_untagged_vs_edited(env: Env, untagged: str, winner: str) -> None:
    zot = env.zot
    note = zot.add_item(
        PERSONAL, [env.root], itemType="note", note="<p>plan</p>", tags=[{"tag": "shared:x"}]
    )
    first_sync(env)
    keys = {PERSONAL: note, GROUP: env.group_item(note)}
    edited = GROUP if untagged == PERSONAL else PERSONAL
    zot.edit(untagged, keys[untagged], tags=[], note="<p>my private thoughts</p>")
    zot.edit(edited, keys[edited], note="<p>plan, edited</p>")
    assert env.sync() == Exit.CONFLICTS
    assert "type: delete_vs_change" in env.conflicts_file().read_text()
    chosen = untagged if winner == "untagged" else edited
    env.choose({1: "personal" if chosen == PERSONAL else "group"})
    first_sync(env)
    texts = {
        side: [d["note"] for d in zot.lib(side).items.values() if d["itemType"] == "note"]
        for side in (PERSONAL, GROUP)
    }
    assert len(texts[PERSONAL]) == len(texts[GROUP]) == 1  # no second note
    assert "<p>my private thoughts</p>" not in texts[edited]
    if winner == "untagged":
        assert zot.lib(edited).items[keys[edited]].get("deleted")  # the trash, not the review folder
    else:
        assert texts[untagged] == ["<p>plan, edited</p>"]
        assert zot.tags(untagged, keys[untagged]) == ["shared:x"]
    first_sync(env)
    assert "Plan: 0 writes." in env.output


def test_forced_delete_never_writes_personal_attachments(env: Env) -> None:
    zot = env.zot
    bench = env.folders["benchmarks"]
    zot.add_item(PERSONAL, [bench], **article("Crossing", DOI="10.1/c"))
    loose = zot.add_item(
        PERSONAL, [bench], itemType="attachment", linkMode="imported_file", title="Loose"
    )
    private = zot.add_item(PERSONAL, [bench], itemType="note", note="<p>private</p>")
    first_sync(env)
    zot.lib(GROUP).collections.pop(zot.collection_by_name(GROUP, "benchmarks"))
    zot.lib(PERSONAL).collections[bench].update(name="bench2", version=99)
    assert env.sync() == Exit.CONFLICTS
    env.choose({1: "group"})
    first_sync(env)
    planned = " ".join(env.output)
    assert loose not in planned and private not in planned


def test_unknown_item_type_refused(env: Env) -> None:
    env.configure("item_types: all", "item_types: [journalArticle, notAType]")
    assert env.sync(execute=False) == Exit.ERROR
    assert "notAType" in env.output[-1]


def test_review_name_equal_to_tree_folder_refused(env: Env) -> None:
    first_sync(env)
    env.configure('personal: "00_removed_in_group"', 'personal: "models"')
    assert env.sync(execute=False) == Exit.ERROR
    assert "models" in env.output[-1] and "review_folders.personal" in env.output[-1]
