"""A run that stops early, or a lost answer, leaves state.json in a state the next run repairs."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from tests.conftest import GROUP, PERSONAL, Env
from tests.fake_zotero import FakeZotero
from tests.test_acceptance import article, first_sync
from zotpair.errors import ConfigError, Exit
from zotpair.guard import WriteGuard
from zotpair.state import State


def concurrent_edit_of(key: str) -> object:
    def hook(fake: FakeZotero, count: int) -> None:
        if count == 1:
            fake.edit(GROUP, key, abstractNote="edited by a collaborator during the run")

    return hook


def test_stop_before_trash_keeps_note_pair(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    note = zot.add_note(PERSONAL, p, "<p>idea</p>", ["shared:x"])
    first_sync(env)
    g = env.group_item(p)
    zot.edit(PERSONAL, note, tags=[])  # unshare: the group copy goes to the trash in phase 6
    zot.edit(PERSONAL, p, tags=[{"tag": "shared:y"}])  # phase 3 update of g, which fails
    zot.before_write = concurrent_edit_of(g)  # type: ignore[assignment]
    zot.write_count = 0
    assert env.sync() == Exit.ERROR
    assert len(env.state().notes) == 1
    zot.before_write = None
    first_sync(env)
    assert zot.children(GROUP, g, "note") == []
    assert len(zot.children(PERSONAL, p, "note")) == 1


def test_stop_before_delete_keeps_folder_pair(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    gbench = zot.collection_by_name(GROUP, "benchmarks")
    zot.lib(PERSONAL).collections.pop(env.folders["benchmarks"])
    zot.edit(PERSONAL, p, tags=[{"tag": "shared:y"}])
    zot.before_write = concurrent_edit_of(g)  # type: ignore[assignment]
    zot.write_count = 0
    assert env.sync() == Exit.ERROR
    assert any(pair.group == gbench for pair in env.state().folders)
    zot.before_write = None
    first_sync(env)
    assert gbench not in zot.lib(GROUP).collections
    assert [c["name"] for c in zot.lib(PERSONAL).collections.values()].count("benchmarks") == 0


def test_folder_conflict_delete_choice_does_not_recreate(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    gmodels = zot.collection_by_name(GROUP, "models")
    zot.lib(GROUP).collections.pop(gmodels)
    zot.lib(PERSONAL).collections[env.folders["models"]].update(name="models2", version=99)
    assert env.sync() == Exit.CONFLICTS
    env.choose({1: "group"})
    first_sync(env)
    names = {c["name"] for lib in (PERSONAL, GROUP) for c in zot.lib(lib).collections.values()}
    assert "models2" not in names
    first_sync(env)
    assert "Plan: 0 writes." in env.output


def test_conflicts_file_deleted_after_state_save(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    zot = env.zot
    first_sync(env)
    zot.add_item(PERSONAL, [env.root], **article("Same title"))
    zot.add_item(GROUP, [], **article("Same title"))
    assert env.sync() == Exit.CONFLICTS
    path = env.conflicts_file()
    env.choose({1: "same"})
    original = State.save

    def failing_save(self: State, target: object) -> None:
        if self.session is None:
            raise OSError("disk full")
        original(self, target)  # type: ignore[arg-type]

    monkeypatch.setattr(State, "save", failing_save)
    assert env.sync() == Exit.ERROR
    assert "Internal error: OSError: disk full" in env.output[-1]
    assert path.exists()


def reject_once(prefix: str, title: str, code: int) -> object:
    done: list[bool] = []

    def reject(lib: str, _index: int, obj: dict[str, object]) -> int | None:
        if lib == prefix and obj.get("title") == title and not done:
            done.append(True)
            return code
        return None

    return reject


def title_only(env: Env, count: int) -> list[str]:
    return [env.zot.add_item(PERSONAL, [env.root], **article(f"Item {n}")) for n in range(count)]


def test_partial_create_batch_is_recorded(env: Env) -> None:
    first_sync(env)
    keys = title_only(env, 3)
    env.zot.reject = reject_once(GROUP, "Item 1", 409)  # type: ignore[assignment]
    assert env.sync() == Exit.ERROR
    assert "wrote 2 of 3" in env.output[-1]
    assert len(env.state().items) == 2
    first_sync(env)
    assert len(env.zot.top_items(GROUP)) == 3
    assert sorted(m.personal for m in env.state().items) == sorted(keys)


def test_412_in_second_batch_keeps_first(env: Env) -> None:
    first_sync(env)
    keys = title_only(env, 60)
    env.zot.reject = reject_once(GROUP, "Item 55", 412)  # type: ignore[assignment]
    assert env.sync() == Exit.ERROR
    assert "changed in Zotero" in env.output[-1]
    assert len(env.state().items) == 59
    first_sync(env)
    assert len(env.zot.top_items(GROUP)) == 60
    assert sorted(m.personal for m in env.state().items) == sorted(keys)


def test_zotero_quits_between_batches(env: Env) -> None:
    first_sync(env)
    title_only(env, 60)
    env.zot.write_count = 0
    env.zot.fail_at = 2
    assert env.sync() == Exit.ZOTERO
    assert len(env.state().items) == 50
    env.zot.fail_at = None
    first_sync(env)
    assert len(env.zot.top_items(GROUP)) == 60


def lose_next_write(env: Env) -> None:
    env.zot.write_count = 0
    env.zot.lose_response_at = 1


def test_lost_answer_message_and_exit_4(env: Env) -> None:
    first_sync(env)
    title_only(env, 1)
    lose_next_write(env)
    assert env.sync() == Exit.ZOTERO
    assert "lost the answer to a write" in env.output[-1]


def shared_note_after_lost_answer(
    env: Env, text: str = "<p>Key idea one</p>"
) -> tuple[str, str, str]:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    note = zot.add_note(PERSONAL, p, text, ["shared:x"])
    lose_next_write(env)
    assert env.sync() == Exit.ZOTERO
    zot.lose_response_at = None
    return p, env.group_item(p), note


def test_lost_note_batch_no_duplicate(env: Env) -> None:
    p, g, _ = shared_note_after_lost_answer(env)
    first_sync(env)
    assert len(env.zot.children(GROUP, g, "note")) == 1
    assert len(env.state().notes) == 1
    first_sync(env)
    assert "Plan: 0 writes." in env.output


def test_lost_title_only_items_no_duplicate(env: Env) -> None:
    first_sync(env)
    keys = title_only(env, 60)
    lose_next_write(env)
    assert env.sync() == Exit.ZOTERO
    env.zot.lose_response_at = None
    first_sync(env)
    assert len(env.zot.top_items(GROUP)) == 60
    assert sorted(m.personal for m in env.state().items) == sorted(keys)


def test_source_note_edited_after_crash_pairs_and_updates(env: Env) -> None:
    p, g, note = shared_note_after_lost_answer(env)
    env.zot.edit(PERSONAL, note, note="<p>Key idea one, edited</p>")
    first_sync(env)
    assert [n["note"] for n in env.zot.children(GROUP, g, "note")] == ["<p>Key idea one, edited</p>"]


def test_copy_edited_after_crash_pairs_by_similarity(env: Env) -> None:
    p, g, note = shared_note_after_lost_answer(env)
    (copy,) = env.zot.children(GROUP, g, "note")
    env.zot.edit(GROUP, copy["key"], note="<p>Key idea one!</p>")
    # Paired by similarity: no known base, so different texts are a conflict, not an overwrite.
    assert env.sync() == Exit.CONFLICTS
    assert "type: content" in env.conflicts_file().read_text()
    assert len(env.zot.children(GROUP, g, "note")) == 1
    assert env.zot.lib(PERSONAL).items[note]["note"] == "<p>Key idea one</p>"


def test_no_similar_copy_creates_again_and_warns(env: Env) -> None:
    p, g, note = shared_note_after_lost_answer(env)
    (copy,) = env.zot.children(GROUP, g, "note")
    env.zot.edit(GROUP, copy["key"], note="<p>Something completely different</p>")
    first_sync(env)
    assert len(env.zot.children(GROUP, g, "note")) == 2
    assert any(note in line and "creates it again" in line for line in env.output)


def test_journal_entries_removed_after_success(env: Env) -> None:
    first_sync(env)
    title_only(env, 3)
    first_sync(env)
    assert env.state().pending_creates == []


def test_state_other_schema_refused(tmp_path: object) -> None:
    import json
    from pathlib import Path

    path = Path(str(tmp_path)) / "state.json"
    data = json.loads(State().to_json())
    data["schema"] = 2
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="schema 2, expected 1"):
        State.load(path)


def test_journal_entry_checked_on_load(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    data = json.loads(State().to_json())
    entry = {  # no "replaces": a journal written before it existed
        "side": "group",
        "kind": "item",
        "source": "AAAA2222",
        "parent": None,
        "content_hash": "0123",
        "sent_at": "2026-12-01T10:00:00Z",
    }
    data["pending_creates"] = [entry]
    path.write_text(json.dumps(data))
    assert State.load(path).pending_creates[0].replaces is None
    data["pending_creates"] = [{**entry, "side": "Group"}]
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="side 'Group'"):
        State.load(path)


@pytest.mark.parametrize("outside", ["personal", "group"])
def test_restore_keeps_live_shared_notes(env: Env, outside: str) -> None:
    zot = env.zot
    shared_root = zot.add_collection(GROUP, "SHARED")
    elsewhere = zot.add_collection(GROUP, "elsewhere")
    env.configure("collection: null", f"collection: {shared_root}")
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    note = zot.add_note(PERSONAL, p, "<p>idea</p>", ["shared:x"])
    first_sync(env)
    g = env.group_item(p)
    (copy,) = zot.children(GROUP, g, "note")
    if outside == "personal":
        zot.edit(PERSONAL, p, collections=[env.outside])
        zot.edit(GROUP, g, tags=[{"tag": "shared:keep"}])
        winner = "group"
    else:
        zot.edit(GROUP, g, collections=[elsewhere])
        zot.edit(PERSONAL, p, tags=[{"tag": "shared:keep"}])
        winner = "personal"
    assert env.sync() == Exit.CONFLICTS
    env.choose({1: winner})
    first_sync(env)
    assert not zot.lib(PERSONAL).items[note].get("deleted")
    assert not zot.lib(GROUP).items[copy["key"]].get("deleted")


def test_recreated_copy_has_no_stale_note_conflict(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    zot.add_note(PERSONAL, p, "<p>idea</p>", ["shared:x"])
    first_sync(env)
    g = env.group_item(p)
    (copy,) = zot.children(GROUP, g, "note")
    zot.trash(GROUP, g)
    first_sync(env)  # the personal item goes to the review folder
    zot.erase(GROUP, copy["key"])
    zot.erase(GROUP, g)
    zot.edit(PERSONAL, p, collections=[env.root])  # the user brings it back: a new group copy
    first_sync(env)
    assert env.group_item(p) != g
    first_sync(env)
    assert "Plan: 0 writes." in env.output


def standalone(env: Env) -> tuple[str, str]:
    note = env.zot.add_item(
        PERSONAL, [env.root], itemType="note", note="<p>plan</p>", tags=[{"tag": "shared:x"}]
    )
    first_sync(env)
    return note, env.group_item(note)


def test_standalone_note_untagged_copy_trashed(env: Env) -> None:
    note, copy = standalone(env)
    env.zot.edit(PERSONAL, note, tags=[])
    first_sync(env)
    assert env.zot.lib(GROUP).items[copy].get("deleted")
    assert env.zot.lib(GROUP).items[copy]["collections"] == []


@pytest.mark.parametrize("how", ["trash", "untag"])
@pytest.mark.parametrize("removed", [PERSONAL, GROUP])
@pytest.mark.parametrize("start", [PERSONAL, GROUP])
def test_standalone_note_removed_copy_trashed(env: Env, start: str, removed: str, how: str) -> None:
    zot = env.zot
    tags = [{"tag": "shared:x"}]
    folders = [env.root] if start == PERSONAL else []
    note = zot.add_item(start, folders, itemType="note", note="<p>plan</p>", tags=tags)
    first_sync(env)
    copy = env.group_item(note) if start == PERSONAL else env.personal_item(note)
    keys = {start: note, (GROUP if start == PERSONAL else PERSONAL): copy}
    if how == "trash":
        zot.trash(removed, keys[removed])
    else:
        zot.edit(removed, keys[removed], tags=[])
    first_sync(env)
    other_side = GROUP if removed == PERSONAL else PERSONAL
    assert zot.lib(other_side).items[keys[other_side]].get("deleted")  # not the review folder


def test_standalone_note_moved_out_copy_reviewed(env: Env) -> None:
    note, copy = standalone(env)
    env.zot.edit(PERSONAL, note, collections=[env.outside])
    first_sync(env)
    assert not env.zot.lib(GROUP).items[copy].get("deleted")
    review = env.zot.collection_by_name(GROUP, "00_to_remove")
    assert env.zot.lib(GROUP).items[copy]["collections"] == [review]


def test_update_safe_with_replace_semantics(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a", volume="7"))
    first_sync(env)
    g = env.group_item(p)
    zot.replace_on_update = True
    zot.edit(PERSONAL, p, tags=[{"tag": "shared:x"}])
    zot.lib(PERSONAL).collections[env.folders["models"]].update(name="arch", version=99)
    first_sync(env)
    group = zot.lib(GROUP).items[g]
    assert (group["title"], group["DOI"], group["volume"]) == ("Alpha", "10.1/a", "7")
    assert zot.tags(GROUP, g) == ["shared:x"]
    gmodels = zot.lib(GROUP).collections[zot.collection_by_name(GROUP, "arch")]
    assert gmodels["parentCollection"] in (False, None)


def test_forced_delete_two_writes_same_item_no_412(env: Env) -> None:
    zot = env.zot
    x = zot.add_item(PERSONAL, [env.folders["benchmarks"]], **article("X", DOI="10.1/x"))
    first_sync(env)
    gx = env.group_item(x)
    gbench = zot.collection_by_name(GROUP, "benchmarks")
    zot.lib(PERSONAL).collections.pop(env.folders["benchmarks"])  # x leaves the tree with it
    zot.lib(GROUP).collections[gbench].update(name="bench2", version=99)
    assert env.sync() == Exit.CONFLICTS
    env.choose({1: "personal"})
    first_sync(env)
    review = zot.collection_by_name(GROUP, "00_to_remove")
    assert zot.lib(GROUP).items[gx]["collections"] == [review]


def test_change_during_run_crosses_next_run(env: Env) -> None:
    zot = env.zot
    a = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    b = zot.add_item(PERSONAL, [env.root], **article("Beta", DOI="10.1/b"))
    first_sync(env)
    gb = env.group_item(b)
    zot.edit(PERSONAL, a, tags=[{"tag": "shared:x"}])  # one write in the next run

    def collaborator(fake: FakeZotero, count: int) -> None:
        if count == 1:  # after zotpair read both trees, before its first write
            fake.edit(GROUP, gb, tags=[{"tag": "shared:during"}])

    zot.before_write = collaborator
    zot.write_count = 0
    first_sync(env)
    zot.before_write = None
    first_sync(env)
    assert zot.tags(PERSONAL, b) == ["shared:during"]


def test_restore_finds_trashed_copy_outside_the_tree(env: Env) -> None:
    zot = env.zot
    shared_root = zot.add_collection(GROUP, "SHARED")
    elsewhere = zot.add_collection(GROUP, "elsewhere")
    env.configure("collection: null", f"collection: {shared_root}")
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    zot.edit(GROUP, g, collections=[elsewhere])
    zot.trash(GROUP, g)
    first_sync(env)  # the personal item goes to the review folder
    zot.edit(PERSONAL, p, collections=[env.root])  # the user brings it back
    first_sync(env)
    assert env.group_item(p) == g  # restored, not created again
    assert not zot.lib(GROUP).items[g].get("deleted")
    assert shared_root in zot.lib(GROUP).items[g]["collections"]


@pytest.mark.parametrize("kind", ["item", "note"])
def test_interrupt_while_recording_creates_no_duplicate(
    env: Env, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    if kind == "note":
        zot.add_note(PERSONAL, p, "<p>idea</p>", ["shared:x"])
    else:
        title_only(env, 1)
    interrupted: list[str] = []

    def interrupt(_guard: WriteGuard, _side: str, key: str) -> None:
        if not interrupted:  # Ctrl-C after Zotero answered, before zotpair recorded the key
            interrupted.append(key)
            raise KeyboardInterrupt

    monkeypatch.setattr(WriteGuard, "created_item", interrupt)
    assert env.sync() == Exit.ERROR
    assert interrupted
    first_sync(env)
    assert len(zot.top_items(GROUP)) == (1 if kind == "note" else 2)
    assert len(zot.children(GROUP, g, "note")) == (1 if kind == "note" else 0)
    first_sync(env)
    assert "Plan: 0 writes." in env.output


def test_older_identical_item_not_adopted(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    (p,) = title_only(env, 1)
    older: list[str] = []

    def collaborator(fake: FakeZotero, count: int) -> None:
        if count == 1:  # an identical item added before the send arrives during the run
            data = {**article("Item 0"), "dateAdded": "2000-01-01T00:00:00Z"}
            older.append(fake.add_item(GROUP, [], **data))

    zot.before_write = collaborator
    lose_next_write(env)
    assert env.sync() == Exit.ZOTERO
    zot.before_write = None
    zot.lose_response_at = None
    (copy,) = set(zot.top_items(GROUP)) - set(older)
    first_sync(env)
    assert env.group_item(p) == copy


@pytest.mark.parametrize("ids", [{"DOI": "10.1/a"}, {}], ids=["doi", "no_identifier"])
@pytest.mark.parametrize("gone", ["group", "personal"])
def test_lost_answer_on_create_again_no_duplicate(env: Env, gone: str, ids: dict[str, str]) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", **ids))
    first_sync(env)
    g = env.group_item(p)
    if gone == "group":
        zot.erase(GROUP, g)
        zot.edit(PERSONAL, p, title="Beta")
    else:
        zot.erase(PERSONAL, p)
        zot.edit(GROUP, g, title="Beta")
    assert env.sync() == Exit.CONFLICTS  # delete_vs_change
    env.choose({1: "personal" if gone == "group" else "group"})  # keep: create the copy again
    lose_next_write(env)
    assert env.sync() == Exit.ZOTERO
    zot.lose_response_at = None
    first_sync(env)
    for prefix in (PERSONAL, GROUP):
        assert [i["title"] for i in zot.top_items(prefix).values()] == ["Beta"]
    live = list(zot.top_items(GROUP))
    assert [m.group for m in env.state().items] == [live]  # the gone copy left the match
    first_sync(env)
    assert "Plan: 0 writes." in env.output


def test_standalone_copy_edited_after_crash_pairs_by_similarity(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    note = zot.add_item(
        PERSONAL, [env.root], itemType="note", note="<p>Key idea one</p>", tags=[{"tag": "shared:x"}]
    )
    lose_next_write(env)
    assert env.sync() == Exit.ZOTERO
    zot.lose_response_at = None
    (copy,) = zot.top_items(GROUP)
    zot.edit(GROUP, copy, note="<p>Key idea one!</p>")
    # Paired by similarity, as a child note: no known base, so different texts are a conflict.
    assert env.sync() == Exit.CONFLICTS, env.output
    assert "type: content" in env.conflicts_file().read_text()
    assert list(zot.top_items(GROUP)) == [copy]
    assert zot.lib(PERSONAL).items[note]["note"] == "<p>Key idea one</p>"


@pytest.mark.parametrize("removal", ["leave", "trash", "erase"])
def test_source_removed_after_lost_answer_copy_reviewed(env: Env, removal: str) -> None:
    zot = env.zot
    first_sync(env)
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    lose_next_write(env)
    assert env.sync() == Exit.ZOTERO
    zot.lose_response_at = None
    (copy,) = zot.top_items(GROUP)
    if removal == "leave":
        zot.edit(PERSONAL, p, collections=[env.outside])
    elif removal == "trash":
        zot.trash(PERSONAL, p)
    else:
        zot.erase(PERSONAL, p)
    first_sync(env)  # paired by content, then the removal rule: the copy goes to the review folder
    review = zot.collection_by_name(GROUP, "00_to_remove")
    assert zot.lib(GROUP).items[copy]["collections"] == [review]
    assert list(zot.top_items(PERSONAL)) == ([p] if removal == "leave" else [])
    assert env.state().pending_creates == []
    first_sync(env)
    assert "Plan: 0 writes." in env.output


@pytest.mark.parametrize("source_side", ["personal", "group"])
def test_source_note_erased_after_lost_answer_copy_trashed(env: Env, source_side: str) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    (src, src_parent), (dst, dst_parent) = (PERSONAL, p), (GROUP, g)
    if source_side == "group":
        (src, src_parent), (dst, dst_parent) = (dst, dst_parent), (src, src_parent)
    note = zot.add_note(src, src_parent, "<p>Key idea one</p>", ["shared:x"])
    lose_next_write(env)
    assert env.sync() == Exit.ZOTERO
    zot.lose_response_at = None
    (copy,) = zot.children(dst, dst_parent, "note")
    zot.erase(src, note)
    first_sync(env)  # paired by content, then the trash rule of a note
    assert zot.lib(dst).items[copy["key"]].get("deleted")
    assert zot.children(src, src_parent, "note") == []
    first_sync(env)
    assert "Plan: 0 writes." in env.output


def test_unrecovered_journal_entry_warns(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    zot.write_count = 0
    zot.fail_at = 1  # the create never reaches Zotero
    assert env.sync() == Exit.ZOTERO
    zot.fail_at = None
    zot.erase(PERSONAL, p)
    first_sync(env)
    assert any(p in line and '"Alpha"' in line for line in env.output), env.output


def stop_after_first_write(env: Env) -> None:
    """Run a sync that Zotero answers once, then stops answering: the new pairs have no snapshot."""
    env.zot.write_count = 0
    env.zot.fail_at = 2
    assert env.sync() == Exit.ZOTERO
    env.zot.fail_at = None


def test_folder_renamed_after_stopped_run_is_a_conflict(env: Env) -> None:
    zot = env.zot
    b = zot.add_item(PERSONAL, [env.root], **article("Beta", DOI="10.1/b"))
    first_sync(env)
    new = zot.add_collection(PERSONAL, "new", env.root)
    zot.add_item(PERSONAL, [new], **article("Alpha", DOI="10.1/a"))  # write 2: never sent
    stop_after_first_write(env)  # write 1: the group copy of "new"
    gnew = zot.collection_by_name(GROUP, "new")
    zot.lib(GROUP).collections[gnew].update(name="new2", version=99)
    # No snapshot: the planner cannot tell which side renamed the folder, so it asks.
    assert env.sync() == Exit.CONFLICTS
    assert "type: folder" in env.conflicts_file().read_text()
    env.choose({1: "group"})
    first_sync(env)
    assert zot.lib(PERSONAL).collections[new]["name"] == "new2"
    assert len(zot.top_items(GROUP)) == 2
    assert b in zot.top_items(PERSONAL)


@pytest.mark.parametrize("removed", ["personal", "group"])
def test_item_removed_after_stopped_run_follows_removal(env: Env, removed: str) -> None:
    zot = env.zot
    b = zot.add_item(PERSONAL, [env.root], **article("Beta", DOI="10.1/b"))
    first_sync(env)
    a = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    zot.edit(PERSONAL, b, tags=[{"tag": "shared:x"}])  # write 2: never sent
    stop_after_first_write(env)  # write 1: the group copy of a
    ga = env.group_item(a)
    if removed == "personal":
        zot.trash(PERSONAL, a)
    else:
        zot.trash(GROUP, ga)
    first_sync(env)  # the live copy counts as unchanged: it goes to the review folder
    if removed == "personal":
        review = zot.collection_by_name(GROUP, "00_to_remove")
        assert zot.lib(GROUP).items[ga]["collections"] == [review]
    else:
        review = zot.collection_by_name(PERSONAL, "00_removed_in_group")
        assert zot.lib(PERSONAL).items[a]["collections"] == [review]
    first_sync(env)
    assert "Plan: 0 writes." in env.output


def test_journal_on_disk_before_send(env: Env) -> None:
    first_sync(env)
    title_only(env, 3)
    original = env.zot.handle

    def kill_after_create(request: httpx.Request) -> httpx.Response:
        response = original(request)
        if request.method == "POST" and request.url.path.endswith("/items"):
            env.zot.handle = original  # type: ignore[method-assign]
            raise SystemExit(
                "killed after Zotero wrote the batch"
            )  # no error handler of zotpair runs
        return response

    env.zot.handle = kill_after_create  # type: ignore[method-assign]
    with pytest.raises(SystemExit):
        env.sync()
    first_sync(env)  # only the journal saved before the send can pair the 3 copies
    assert len(env.zot.top_items(GROUP)) == 3
    assert env.state().pending_creates == []


# Rules that choose a recovered copy: when, on which side, and among which candidates.


def test_older_similar_note_not_adopted(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    zot.add_note(PERSONAL, p, "<p>Key idea one</p>", ["shared:x"])
    zot.write_count = 0
    zot.fail_at = 1  # the note batch never reaches Zotero
    assert env.sync() == Exit.ZOTERO
    zot.fail_at = None
    # A collaborator's note, written before zotpair's send, arrives with the group sync.
    zot.add_item(
        GROUP,
        itemType="note",
        parentItem=g,
        note="<p>Key idea one!</p>",
        tags=[{"tag": "shared:y"}],
        dateAdded="2000-01-01T00:00:00Z",
    )
    first_sync(env)
    assert sorted(n["note"] for n in zot.children(GROUP, g, "note")) == [
        "<p>Key idea one!</p>",
        "<p>Key idea one</p>",
    ]


def test_lost_personal_create_no_duplicate(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    g = zot.add_item(GROUP, [], **article("Group only"))
    lose_next_write(env)
    assert env.sync() == Exit.ZOTERO
    zot.lose_response_at = None
    first_sync(env)
    assert list(zot.top_items(PERSONAL)) == [env.personal_item(g)]
    first_sync(env)
    assert "Plan: 0 writes." in env.output


def test_lost_personal_note_create_no_duplicate(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    zot.add_note(GROUP, g, "<p>from group</p>", ["shared:x"])
    lose_next_write(env)
    assert env.sync() == Exit.ZOTERO
    zot.lose_response_at = None
    first_sync(env)
    assert len(zot.children(PERSONAL, p, "note")) == 1
    first_sync(env)
    assert "Plan: 0 writes." in env.output


def test_lost_batch_with_identical_items(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    a = zot.add_item(PERSONAL, [env.root], **article("Same"))
    b = zot.add_item(PERSONAL, [env.root], **article("Same"))
    lose_next_write(env)
    assert env.sync() == Exit.ZOTERO
    zot.lose_response_at = None
    first_sync(env)  # each entry takes its own copy: a matched copy is never taken again
    assert len(zot.top_items(GROUP)) == 2
    assert env.group_item(a) != env.group_item(b)


def test_lost_batch_with_identical_notes(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    for _ in range(2):
        zot.add_note(PERSONAL, p, "<p>same</p>", ["shared:x"])
    lose_next_write(env)
    assert env.sync() == Exit.ZOTERO
    zot.lose_response_at = None
    first_sync(env)  # each entry takes its own copy: a paired note is never taken again
    assert len(zot.children(GROUP, g, "note")) == 2
    assert len(env.state().notes) == 2
    first_sync(env)
    assert "Plan: 0 writes." in env.output


def test_private_standalone_note_not_adopted(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    note = zot.add_item(
        PERSONAL, [env.root], itemType="note", note="<p>plan</p>", tags=[{"tag": "shared:x"}]
    )
    private: list[str] = []

    def collaborator(fake: FakeZotero, count: int) -> None:
        if count == 1:  # a private note with the same text, written just before the copy
            private.append(fake.add_item(GROUP, [], itemType="note", note="<p>plan</p>"))

    zot.before_write = collaborator
    lose_next_write(env)
    assert env.sync() == Exit.ZOTERO
    zot.before_write = None
    zot.lose_response_at = None
    (copy,) = set(zot.top_items(GROUP)) - set(private)
    first_sync(env)  # a note that does not cross (private) is never a candidate
    assert env.group_item(note) == copy
    assert not zot.lib(PERSONAL).items[note].get("deleted")


def test_private_child_note_not_adopted(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    zot.add_note(PERSONAL, p, "<p>Key idea one</p>", ["shared:x"])
    zot.write_count = 0
    zot.fail_at = 1  # the note batch never reaches Zotero
    assert env.sync() == Exit.ZOTERO
    zot.fail_at = None
    private = zot.add_note(GROUP, g, "<p>Key idea one</p>")  # a collaborator's private note
    first_sync(env)  # a private note is never a candidate: the shared note is created again
    assert len(zot.children(GROUP, g, "note")) == 2
    assert zot.tags(GROUP, private) == []
