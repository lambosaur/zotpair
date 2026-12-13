"""Planner paths for notes, metadata fields and tags that the acceptance cases do not reach."""

from __future__ import annotations

import pytest

from tests.conftest import GROUP, PERSONAL, Env
from tests.test_acceptance import article, first_sync
from zotpair.errors import Exit
from zotpair.model import Side
from zotpair.state import State


def notes_of(env: Env, prefix: str, parent: str) -> list[str]:
    return sorted(n["note"] for n in env.zot.children(prefix, parent, "note"))


def matched_pair(env: Env, **fields: object) -> tuple[str, str]:
    p = env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a", **fields))
    first_sync(env)
    return p, env.group_item(p)


def test_group_note_edit_reaches_personal(env: Env) -> None:
    zot = env.zot
    p, g = matched_pair(env)
    zot.add_note(PERSONAL, p, "<p>v1</p>", ["shared:x"])
    first_sync(env)
    (copy,) = zot.children(GROUP, g, "note")
    zot.edit(GROUP, copy["key"], note="<p>v2</p>")
    first_sync(env)
    assert notes_of(env, PERSONAL, p) == ["<p>v2</p>"]


def test_group_note_removed_trashes_personal_copy(env: Env) -> None:
    zot = env.zot
    p, g = matched_pair(env)
    note = zot.add_note(GROUP, g, "<p>from group</p>", ["shared:x"])
    first_sync(env)
    assert notes_of(env, PERSONAL, p) == ["<p>from group</p>"]
    zot.trash(GROUP, note)
    first_sync(env)
    assert notes_of(env, PERSONAL, p) == []


def test_note_content_conflict_both_edited(env: Env) -> None:
    zot = env.zot
    p, g = matched_pair(env)
    note = zot.add_note(PERSONAL, p, "<p>v1</p>", ["shared:x"])
    first_sync(env)
    (copy,) = zot.children(GROUP, g, "note")
    zot.edit(PERSONAL, note, note="<p>mine</p>")
    zot.edit(GROUP, copy["key"], note="<p>theirs</p>")
    assert env.sync() == Exit.CONFLICTS
    assert "type: content" in env.conflicts_file().read_text()


def test_fill_empty_personal_to_group(env: Env) -> None:
    zot = env.zot
    p, g = matched_pair(env)
    zot.edit(PERSONAL, p, volume="12")
    first_sync(env)
    assert zot.lib(GROUP).items[g]["volume"] == "12"


def test_overwrite_personal_to_group(env: Env) -> None:
    env.configure("metadata_update: fill_empty", "metadata_update: overwrite")
    zot = env.zot
    p, g = matched_pair(env, volume="1")
    zot.edit(PERSONAL, p, volume="2")
    first_sync(env)
    assert zot.lib(GROUP).items[g]["volume"] == "2"


def test_extra_with_citation_key_on_update(env: Env) -> None:
    env.configure("metadata_update: fill_empty", "metadata_update: overwrite")
    zot = env.zot
    p, g = matched_pair(env, extra="old")
    zot.edit(GROUP, g, extra="old\nCitation Key: g2024")
    first_sync(env)
    zot.edit(PERSONAL, p, extra="new")
    first_sync(env)
    assert zot.lib(GROUP).items[g]["extra"] == "new\nCitation Key: g2024"


def test_content_choice_group(env: Env) -> None:
    env.configure("metadata_update: fill_empty", "metadata_update: overwrite")
    zot = env.zot
    p, g = matched_pair(env, volume="1")
    zot.edit(PERSONAL, p, volume="2")
    zot.edit(GROUP, g, volume="3")
    assert env.sync() == Exit.CONFLICTS
    env.choose({1: "group"})
    first_sync(env)
    assert zot.lib(PERSONAL).items[p]["volume"] == "3"


def test_standalone_attachment_never_crosses(env: Env) -> None:
    zot = env.zot
    zot.add_item(
        PERSONAL,
        [env.root],
        itemType="attachment",
        linkMode="imported_file",
        title="Loose PDF",
        contentType="application/pdf",
    )
    first_sync(env)
    assert zot.top_items(GROUP) == {}


def test_standalone_note_edit_crosses(env: Env) -> None:
    zot = env.zot
    note = zot.add_item(
        PERSONAL, [env.root], itemType="note", note="<p>plan</p>", tags=[{"tag": "shared:x"}]
    )
    first_sync(env)
    zot.edit(PERSONAL, note, note="<p>plan v2</p>")
    first_sync(env)
    notes = [d["note"] for d in zot.top_items(GROUP).values()]
    assert notes == ["<p>plan v2</p>"]


@pytest.mark.parametrize("seen", [True, False])
def test_personal_tag_crosses_in_merge_run(env: Env, seen: bool) -> None:
    zot = env.zot
    p, g1 = matched_pair(env)
    g2 = zot.add_item(GROUP, [], **article("Alpha (again)", DOI="10.1/a"))
    if seen:
        first_sync(env)  # g2 joins the match as a group duplicate
    zot.merge(GROUP, keep=g2, gone=g1)
    zot.edit(PERSONAL, p, tags=[{"tag": "shared:new"}])
    first_sync(env)
    assert env.state().items[0].group == [g2]
    assert zot.tags(GROUP, g2) == ["shared:new"]


def test_group_merge_into_unseen_item_leaves_personal_unchanged(env: Env) -> None:
    # Spec case 6: the kept item is the merging side's change, not an edit to copy (ledger Task 14).
    zot = env.zot
    p, g1 = matched_pair(env, tags=[{"tag": "shared:x"}])
    tags = [{"tag": "shared:x"}, {"tag": "shared:g2"}]
    g2 = zot.add_item(GROUP, [], **article("Alpha (again)", DOI="10.1/a", tags=tags))
    zot.merge(GROUP, keep=g2, gone=g1)
    before = zot.lib(PERSONAL).version
    first_sync(env)
    assert env.state().items[0].group == [g2]
    assert zot.lib(PERSONAL).version == before


def test_group_merge_run_keeps_personal_tag_removal(env: Env) -> None:
    zot = env.zot
    p, g1 = matched_pair(env, tags=[{"tag": "shared:x"}])
    g2 = zot.add_item(GROUP, [], **article("Alpha", DOI="10.1/a", tags=[{"tag": "shared:x"}]))
    zot.merge(GROUP, keep=g2, gone=g1)
    zot.edit(PERSONAL, p, tags=[])
    first_sync(env)
    assert zot.tags(PERSONAL, p) == []
    assert zot.tags(GROUP, g2) == []


def test_personal_merge_into_unseen_item_leaves_group_unchanged(env: Env) -> None:
    zot = env.zot
    p1, g = matched_pair(env, tags=[{"tag": "shared:x"}])
    tags = [{"tag": "shared:x"}, {"tag": "shared:mine"}]
    p2 = zot.add_item(PERSONAL, [env.root], **article("Alpha (again)", DOI="10.1/a", tags=tags))
    zot.merge(PERSONAL, keep=p2, gone=p1)
    before = zot.lib(GROUP).version
    first_sync(env)
    assert env.state().items[0].personal == p2
    assert zot.lib(GROUP).version == before
    assert zot.tags(GROUP, g) == ["shared:x"]


def test_two_same_choices_one_personal_item(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    p = zot.add_item(PERSONAL, [env.root], **article("No identifier"))
    g1 = zot.add_item(GROUP, [], **article("No identifier"))
    g2 = zot.add_item(GROUP, [], **article("No identifier"))
    assert env.sync() == Exit.CONFLICTS
    env.choose({1: "same", 2: "same"})
    first_sync(env)
    assert sorted(env.state().items[0].group) == sorted([g1, g2])
    assert env.state().items[0].personal == p
    first_sync(env)
    assert len(zot.top_items(PERSONAL)) == 1


def test_bad_url_port_does_not_crash(env: Env) -> None:
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", url="http://example.com:abc/x"))
    first_sync(env)
    assert len(env.zot.top_items(GROUP)) == 1


def test_field_missing_on_other_type_warns(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    g = zot.add_item(GROUP, [], itemType="preprint", title="Alpha", DOI="10.1/a")
    first_sync(env)
    zot.edit(PERSONAL, p, publicationTitle="Nature")
    first_sync(env)
    assert any("publicationTitle" in line and p in line and g in line for line in env.output)


def test_new_empty_field_no_false_conflict(env: Env) -> None:
    env.configure("metadata_update: fill_empty", "metadata_update: overwrite")
    zot = env.zot
    p, g = matched_pair(env)
    path = env.pair_dir / "state.json"
    state = State.load(path)
    pairs: tuple[tuple[Side, str], ...] = (("personal", p), ("group", g))
    for side, key in pairs:
        state.snapshot[side].items[key].fields.pop("volume")  # as before a schema update
    state.save(path)
    zot.edit(GROUP, g, volume="5")
    first_sync(env)
    assert zot.lib(PERSONAL).items[p]["volume"] == "5"


def test_citation_key_with_space_kept(env: Env) -> None:
    env.configure("metadata_update: fill_empty", "metadata_update: overwrite")
    zot = env.zot
    p, g = matched_pair(env, extra="old")
    zot.edit(GROUP, g, extra="old\nCitation Key : g2024")
    first_sync(env)
    zot.edit(PERSONAL, p, extra="new")
    first_sync(env)
    assert zot.lib(GROUP).items[g]["extra"] == "new\nCitation Key : g2024"


def test_merge_of_two_matched_personal_items_keeps_state_loadable(env: Env) -> None:
    zot = env.zot
    a = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    b = zot.add_item(PERSONAL, [env.root], **article("Beta", DOI="10.1/b"))
    first_sync(env)
    ga, gb = env.group_item(a), env.group_item(b)
    zot.merge(PERSONAL, keep=b, gone=a)
    first_sync(env)
    first_sync(env)  # state.json loads
    (match,) = env.state().items
    assert match.personal == b and sorted(match.group) == sorted([ga, gb])
    assert any("duplicate" in line for line in env.output)


def test_merge_of_two_matched_group_items_keeps_state_loadable(env: Env) -> None:
    zot = env.zot
    a = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    b = zot.add_item(PERSONAL, [env.root], **article("Beta", DOI="10.1/b"))
    first_sync(env)
    ga, gb = env.group_item(a), env.group_item(b)
    zot.merge(GROUP, keep=gb, gone=ga)
    first_sync(env)
    assert any("duplicate" in line for line in env.output)
    first_sync(env)  # state.json loads
    assert sorted(m.group for m in env.state().items) == sorted([[ga], [gb]])
    review = zot.collection_by_name(PERSONAL, "00_removed_in_group")
    assert zot.lib(PERSONAL).items[a]["collections"] == [review]
    assert len(zot.top_items(GROUP)) == 1


def test_state_never_saved_invalid(tmp_path: object) -> None:
    from pathlib import Path

    from zotpair.state import ItemMatch

    state = State(items=[ItemMatch("P1", ["G1"]), ItemMatch("P1", ["G2"])])
    with pytest.raises(ValueError, match="P1"):
        state.save(Path(str(tmp_path)) / "state.json")


def item_with_note(env: Env, title: str, doi: str) -> tuple[str, str, str]:
    """Return a matched personal item with a shared note, its group copy, and the note copy."""
    p = env.zot.add_item(PERSONAL, [env.root], **article(title, DOI=doi))
    note = env.zot.add_note(PERSONAL, p, "<p>idea</p>", ["shared:x"])
    first_sync(env)
    g = env.group_item(p)
    (copy,) = env.zot.children(GROUP, g, "note")
    return note, g, copy["key"]


@pytest.mark.parametrize("new_parent", [True, False])
@pytest.mark.parametrize("moved", [PERSONAL, GROUP])
def test_shared_note_moved_to_another_item(env: Env, moved: str, new_parent: bool) -> None:
    zot = env.zot
    note, g1, copy = item_with_note(env, "One", "10.1/one")
    p1 = env.personal_item(g1)
    if new_parent:
        target = zot.add_item(moved, [env.root] if moved == PERSONAL else [], **article("Two"))
    else:
        p2 = zot.add_item(PERSONAL, [env.root], **article("Two", DOI="10.1/two"))
        first_sync(env)
        target = p2 if moved == PERSONAL else env.group_item(p2)
    source, old = (note, copy) if moved == PERSONAL else (copy, note)
    zot.edit(moved, source, parentItem=target)  # the user drags the note to another item
    first_sync(env)
    other_side = GROUP if moved == PERSONAL else PERSONAL
    assert zot.lib(other_side).items[old]["deleted"]  # the old copy goes to the trash
    counterpart = env.group_item(target) if moved == PERSONAL else env.personal_item(target)
    assert notes_of(env, other_side, counterpart) == ["<p>idea</p>"]
    assert notes_of(env, moved, target) == ["<p>idea</p>"]
    assert notes_of(env, PERSONAL, p1) == notes_of(env, GROUP, g1) == []
    first_sync(env)
    assert "Plan: 0 writes." in env.output


@pytest.mark.parametrize("winner", ["removed", "edited"])
@pytest.mark.parametrize("removed", [PERSONAL, GROUP])
@pytest.mark.parametrize("how", ["untagged", "trashed"])
def test_child_note_removed_vs_edited(env: Env, how: str, removed: str, winner: str) -> None:
    # Owner rule of R2-08 for child notes: the trash, or the edited text shared again; no second note.
    zot = env.zot
    note, g, copy = item_with_note(env, "One", "10.1/one")
    keys = {PERSONAL: note, GROUP: copy}
    parents = {PERSONAL: env.personal_item(g), GROUP: g}
    edited = GROUP if removed == PERSONAL else PERSONAL
    if how == "untagged":
        zot.edit(removed, keys[removed], tags=[], note="<p>my private thoughts</p>")
    else:
        zot.trash(removed, keys[removed])
    zot.edit(edited, keys[edited], note="<p>idea, edited</p>")
    assert env.sync() == Exit.CONFLICTS
    assert "type: delete_vs_change" in env.conflicts_file().read_text()
    chosen = removed if winner == "removed" else edited
    env.choose({1: "personal" if chosen == PERSONAL else "group"})
    first_sync(env)
    for side in (PERSONAL, GROUP):
        kids = [d for d in zot.lib(side).items.values() if d.get("parentItem") == parents[side]]
        assert len(kids) == 1  # no second note, in the trash or not
    assert notes_of(env, edited, parents[edited]) in ([], ["<p>idea, edited</p>"])
    if winner == "removed":
        assert zot.lib(edited).items[keys[edited]].get("deleted")
    else:
        assert notes_of(env, removed, parents[removed]) == ["<p>idea, edited</p>"]
        assert zot.tags(removed, keys[removed]) == ["shared:x"]
    first_sync(env)
    assert "Plan: 0 writes." in env.output


def test_moved_note_whose_copy_changed_is_a_conflict(env: Env) -> None:
    zot = env.zot
    note, g1, copy = item_with_note(env, "One", "10.1/one")
    p2 = zot.add_item(PERSONAL, [env.root], **article("Two", DOI="10.1/two"))
    first_sync(env)
    zot.edit(GROUP, copy, note="<p>idea, edited by the group</p>")
    zot.edit(PERSONAL, note, parentItem=p2)
    assert env.sync() == Exit.CONFLICTS
    text = env.conflicts_file().read_text()
    assert text.count("- id:") == 1 and "type: delete_vs_change" in text
    env.choose({1: "personal"})
    first_sync(env)
    assert zot.lib(GROUP).items[copy]["deleted"]
    assert notes_of(env, GROUP, env.group_item(p2)) == ["<p>idea</p>"]


def test_content_choice_without_the_field_warns(env: Env) -> None:
    env.configure("metadata_update: fill_empty", "metadata_update: overwrite")
    zot = env.zot
    p, g = matched_pair(env, volume="1")
    zot.edit(PERSONAL, p, volume="2")
    zot.lib(GROUP).items[g].pop("volume")  # the group copy became a type without this field
    zot.edit(GROUP, g, itemType="book")
    assert env.sync() == Exit.CONFLICTS
    env.choose({1: "personal"})
    first_sync(env)
    assert any("has no such field: not copied" in line for line in env.output), env.output
