"""A run that stops early, or a lost answer, leaves state.json in a state the next run repairs."""

from __future__ import annotations

import pytest

from tests.conftest import GROUP, PERSONAL, Env
from tests.fake_zotero import FakeZotero
from tests.test_acceptance import article, first_sync
from zotpair.errors import Exit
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
    with pytest.raises(OSError, match="disk full"):
        env.sync()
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
