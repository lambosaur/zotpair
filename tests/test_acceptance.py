"""The acceptance cases of the owner's specification, against the fake local API: one test each."""

from __future__ import annotations

import itertools
import os
import signal
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import GROUP, KEY, PAIR, PERSONAL, Env
from tests.fake_zotero import SERVER_ID, FakeZotero
from tests.test_lock import HOLD_WITH_PAIRLOCK, holder
from zotpair.api import LocalApi
from zotpair.errors import Exit
from zotpair.plan import UpdateItem
from zotpair.sync import Console, run_sync


def article(title: str, **fields: Any) -> dict[str, Any]:  # noqa: ANN401
    return {
        "itemType": "journalArticle",
        "title": title,
        "date": "2024",
        "creators": [{"creatorType": "author", "firstName": "Ada", "lastName": "Smith"}],
        **fields,
    }


def first_sync(env: Env) -> None:
    assert env.sync() == Exit.OK, env.output


def versions(zot: FakeZotero) -> tuple[int, int]:
    return zot.lib(PERSONAL).version, zot.lib(GROUP).version


# 1: first run pushes items folders not pdfs
def test_first_run_pushes_items_folders_not_pdfs(env: Env) -> None:
    zot = env.zot
    a = zot.add_item(
        PERSONAL,
        [env.root],
        **article(
            "Alpha",
            DOI="10.1/a",
            citationKey="smith2024",
            extra="Citation Key: smith2024\nPMCID: 1",
            tags=[{"tag": "red"}, {"tag": "shared:review"}],
        ),
    )
    zot.add_pdf(PERSONAL, a)
    zot.add_note(PERSONAL, a, "<p>shared idea</p>", ["shared:x"])
    zot.add_note(PERSONAL, a, "<p>private idea</p>")
    b = zot.add_item(PERSONAL, [env.folders["models"]], **article("Beta", url="https://b.org/x"))
    c = zot.add_item(PERSONAL, [env.folders["benchmarks"]], **article("Gamma", DOI="10.1/c"))

    first_sync(env)

    ga, gb, gc = env.group_item(a), env.group_item(b), env.group_item(c)
    group = zot.lib(GROUP)
    models = zot.collection_by_name(GROUP, "models")
    benchmarks = zot.collection_by_name(GROUP, "benchmarks")
    assert group.items[ga]["collections"] == []  # tree root = group library root
    assert group.items[gb]["collections"] == [models]
    assert group.items[gc]["collections"] == [benchmarks]
    assert zot.tags(GROUP, ga) == ["shared:review"]
    assert group.items[ga]["citationKey"] == ""
    assert group.items[ga]["extra"] == "PMCID: 1"
    notes = zot.children(GROUP, ga, "note")
    assert [n["note"] for n in notes] == ["<p>shared idea</p>"]
    assert zot.children(GROUP, ga, "attachment") == []  # PDFs never cross
    # The next run has nothing to do.
    assert env.sync() == Exit.OK
    assert "Plan: 0 writes." in env.output, env.output


# 2: collaborator item in group subfolder
def test_collaborator_item_in_group_subfolder(env: Env) -> None:
    zot = env.zot
    zot.add_item(PERSONAL, [env.folders["models"]], **article("Seed", DOI="10.1/s"))
    first_sync(env)
    models = zot.collection_by_name(GROUP, "models")
    g = zot.add_item(GROUP, [models], **article("New in group", DOI="10.1/new"))
    zot.add_pdf(GROUP, g)
    first_sync(env)
    p = env.personal_item(g)
    assert zot.lib(PERSONAL).items[p]["collections"] == [env.folders["models"]]
    assert zot.children(PERSONAL, p, "attachment") == []


# 3: move inside tree
def test_move_inside_tree(env: Env) -> None:
    zot = env.zot
    b = zot.add_item(PERSONAL, [env.folders["models"]], **article("Beta", DOI="10.1/b"))
    first_sync(env)
    zot.edit(PERSONAL, b, collections=[env.folders["benchmarks"]])
    first_sync(env)
    benchmarks = zot.collection_by_name(GROUP, "benchmarks")
    assert zot.lib(GROUP).items[env.group_item(b)]["collections"] == [benchmarks]


# 4: personal item leaves tree
def test_personal_item_leaves_tree(env: Env) -> None:
    zot = env.zot
    b = zot.add_item(PERSONAL, [env.folders["models"]], **article("Beta", DOI="10.1/b"))
    first_sync(env)
    zot.edit(PERSONAL, b, collections=[env.outside])
    first_sync(env)
    review = zot.collection_by_name(GROUP, "00_to_remove")
    assert zot.lib(GROUP).items[env.group_item(b)]["collections"] == [review]
    assert zot.lib(PERSONAL).items[b]["collections"] == [env.outside]


# 5: group item trashed
def test_group_item_trashed(env: Env) -> None:
    zot = env.zot
    b = zot.add_item(PERSONAL, [env.folders["models"], env.outside], **article("Beta", DOI="10.1/b"))
    first_sync(env)
    zot.trash(GROUP, env.group_item(b))
    first_sync(env)
    review = zot.collection_by_name(PERSONAL, "00_removed_in_group")
    assert zot.lib(PERSONAL).collections[review]["parentCollection"] == env.root
    assert sorted(zot.lib(PERSONAL).items[b]["collections"]) == sorted([env.outside, review])
    first_sync(env)
    assert "Plan: 0 writes." in env.output, env.output


# 6: group duplicates merged
def test_group_duplicates_merged(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g1 = env.group_item(p)
    g2 = zot.add_item(GROUP, [], **article("Alpha (again)", DOI="https://doi.org/10.1/A"))
    first_sync(env)
    assert env.state().items[0].group == [g1, g2]
    assert any("duplicate" in line for line in env.output)
    zot.merge(GROUP, keep=g2, gone=g1)
    before = zot.lib(PERSONAL).version
    first_sync(env)
    assert env.state().items[0].group == [g2]
    assert zot.lib(PERSONAL).version == before


# 7: one group duplicate trashed
def test_one_group_duplicate_trashed(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g1 = env.group_item(p)
    g2 = zot.add_item(GROUP, [], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    zot.trash(GROUP, g1)
    first_sync(env)
    assert env.state().items[0].group == [g2]
    assert len(zot.top_items(GROUP)) == 1
    first_sync(env)
    assert "Plan: 0 writes." in env.output


# 8: same doi added on both sides
def test_same_doi_added_on_both_sides(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    zot.add_pdf(PERSONAL, p)
    g = zot.add_item(GROUP, [], **article("Alpha", DOI="doi:10.1/A"))
    first_sync(env)
    assert len(zot.top_items(GROUP)) == 1
    assert len(zot.top_items(PERSONAL)) == 1
    assert env.group_item(p) == g
    assert zot.children(GROUP, g, "attachment") == []


# 9: same url with utm
def test_same_url_with_utm(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    p = zot.add_item(PERSONAL, [env.root], **article("Page", url="https://Example.org/a/"))
    g = zot.add_item(GROUP, [], **article("Page", url="https://example.org/a?utm_source=x#top"))
    first_sync(env)
    assert env.group_item(p) == g
    assert len(zot.top_items(GROUP)) == 1


# 10: identity conflict
def test_identity_conflict(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    p = zot.add_item(PERSONAL, [env.root], **article("A Study, of Things!"))
    g = zot.add_item(GROUP, [], **article("a study of things"))
    before = versions(zot)
    assert env.sync() == Exit.CONFLICTS
    assert versions(zot) == before
    text = env.conflicts_file().read_text()
    assert "type: identity" in text and p in text and g in text
    env.choose({1: "same"})
    first_sync(env)
    assert env.group_item(p) == g
    assert len(zot.top_items(GROUP)) == 1


@pytest.mark.parametrize("choice", [None, "same", "different"])
def test_identifier_match_before_identity(env: Env, choice: str | None) -> None:
    """A group item that matches by identifier is in no identity conflict (R2-05)."""
    zot = env.zot
    first_sync(env)
    p1 = zot.add_item(PERSONAL, [env.root], **article("Alpha"))
    g = zot.add_item(GROUP, [], **article("Alpha", DOI="10.1/a"))
    if choice is not None:  # the identity conflict is open when the DOI match arrives
        assert env.sync() == Exit.CONFLICTS
    p2 = zot.add_item(PERSONAL, [env.root], **article("Other title", DOI="10.1/a"))
    assert p1 < p2  # p1 is matched first
    if choice is not None:
        env.choose({1: choice})
    first_sync(env)
    assert env.group_item(p2) == g
    assert env.group_item(p1) != g
    assert len(zot.top_items(PERSONAL)) == 2
    assert len(zot.top_items(GROUP)) == 2
    first_sync(env)
    assert "Plan: 0 writes." in env.output


# 11: location conflict and choice
def test_location_conflict_and_choice(env: Env) -> None:
    zot = env.zot
    b = zot.add_item(PERSONAL, [env.root], **article("Beta", DOI="10.1/b"))
    first_sync(env)
    gb = env.group_item(b)
    zot.edit(PERSONAL, b, collections=[env.folders["models"]])
    zot.edit(GROUP, gb, collections=[zot.collection_by_name(GROUP, "benchmarks")])
    before = versions(zot)
    assert env.sync() == Exit.CONFLICTS
    assert versions(zot) == before
    session = env.state().session
    assert session is not None
    env.choose({1: "group"})
    first_sync(env)
    assert zot.lib(PERSONAL).items[b]["collections"] == [env.folders["benchmarks"]]
    assert list(env.pair_dir.glob("conflicts_*.yaml")) == []
    assert env.state().session is None
    choices = [e for e in env.log_events() if e["event"] == "choice"]
    assert choices and choices[-1]["choice"] == "group"
    assert choices[-1]["session"] == session.id


# 12: new conflict in open session
def test_new_conflict_in_open_session(env: Env) -> None:
    zot = env.zot
    b = zot.add_item(PERSONAL, [env.root], **article("Beta", DOI="10.1/b"))
    first_sync(env)
    gmodels = zot.collection_by_name(GROUP, "models")
    gbench = zot.collection_by_name(GROUP, "benchmarks")
    p = zot.add_item(PERSONAL, [env.folders["models"]], **article("No identifier"))
    g = zot.add_item(GROUP, [gbench], **article("No identifier"))
    assert env.sync() == Exit.CONFLICTS
    session = env.state().session
    assert session is not None
    env.choose({1: "same"})
    # Before the next run, the same item moves to different folders on each side.
    zot.edit(PERSONAL, b, collections=[env.folders["models"]])
    zot.edit(GROUP, env.group_item(b), collections=[gbench])
    assert env.sync() == Exit.CONFLICTS
    second = env.state().session
    assert second is not None and second.id == session.id
    text = env.conflicts_file().read_text()
    assert "type: location" in text and "choice: same" in text
    env.choose({2: "personal"})
    first_sync(env)
    # A new match in different folders goes to the folders of both sides.
    assert env.group_item(p) == g
    assert sorted(zot.lib(GROUP).items[g]["collections"]) == sorted([gmodels, gbench])
    assert sorted(zot.lib(PERSONAL).items[p]["collections"]) == sorted(
        [env.folders["models"], env.folders["benchmarks"]]
    )
    assert zot.lib(GROUP).items[env.group_item(b)]["collections"] == [gmodels]
    starts = [e for e in env.log_events() if e["event"] == "run_start"]
    assert starts[-1]["zotero"] == "10.0.9" and starts[-1]["schema"] == "44"


def test_choice_causes_new_conflict(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    from zotpair import sync

    counter = itertools.count()
    monkeypatch.setattr(sync, "stamp", lambda *_a: f"2026-12-03T10{next(counter):04d}")
    env.configure("metadata_update: fill_empty", "metadata_update: overwrite")
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a", volume="1"))
    first_sync(env)
    g = env.group_item(p)
    zot.edit(PERSONAL, p, collections=[env.outside], volume="2")
    zot.edit(GROUP, g, volume="3")
    assert env.sync() == Exit.CONFLICTS
    first = env.conflicts_file()
    session = env.state().session
    env.choose({1: "group"})  # bring the personal item back: both volumes changed
    assert env.sync() == Exit.CONFLICTS
    second = env.conflicts_file()
    assert second != first
    assert env.state().session.id == session.id  # type: ignore[union-attr]
    text = second.read_text()
    assert "type: content" in text and "choice: group" in text
    env.choose({2: "group"})
    first_sync(env)
    assert zot.lib(PERSONAL).items[p]["volume"] == "3"


# 13: shared and private notes
def test_shared_and_private_notes(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    zot.add_note(PERSONAL, p, "<p>p shared</p>", ["shared:x"])
    zot.add_note(PERSONAL, p, "<p>p private</p>")
    zot.add_note(GROUP, g, "<p>g shared</p>", ["shared:x"])
    zot.add_note(GROUP, g, "<p>g private</p>")
    first_sync(env)
    assert sorted(n["note"] for n in zot.children(GROUP, g, "note")) == [
        "<p>g private</p>",
        "<p>g shared</p>",
        "<p>p shared</p>",
    ]
    assert sorted(n["note"] for n in zot.children(PERSONAL, p, "note")) == [
        "<p>g shared</p>",
        "<p>p private</p>",
        "<p>p shared</p>",
    ]
    # An edit crosses; a removed shared tag removes the copy (to the trash).
    shared = next(n for n in zot.children(PERSONAL, p, "note") if n["note"] == "<p>p shared</p>")
    zot.edit(PERSONAL, shared["key"], note="<p>p shared, edited</p>")
    first_sync(env)
    assert "<p>p shared, edited</p>" in [n["note"] for n in zot.children(GROUP, g, "note")]
    zot.edit(PERSONAL, shared["key"], tags=[])
    first_sync(env)
    assert "<p>p shared, edited</p>" not in [n["note"] for n in zot.children(GROUP, g, "note")]
    first_sync(env)
    assert "Plan: 0 writes." in env.output


# 14: prefixed tags only
def test_prefixed_tags_only(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    zot.edit(PERSONAL, p, tags=[{"tag": "red"}, {"tag": "shared:review"}])
    first_sync(env)
    assert zot.tags(GROUP, g) == ["shared:review"]
    zot.edit(GROUP, g, tags=[{"tag": "blue"}])
    first_sync(env)
    assert zot.tags(PERSONAL, p) == ["red"]
    zot.edit(GROUP, g, tags=[{"tag": "blue"}, {"tag": "shared:group"}])
    first_sync(env)
    assert zot.tags(PERSONAL, p) == ["red", "shared:group"]


# 15: fill empty
def test_fill_empty(env: Env) -> None:
    zot = env.zot
    empty = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    full = zot.add_item(
        PERSONAL, [env.root], **article("Beta", DOI="10.1/b", publicationTitle="Nature")
    )
    first_sync(env)
    zot.edit(GROUP, env.group_item(empty), publicationTitle="Cell")
    zot.edit(GROUP, env.group_item(full), publicationTitle="Science")
    first_sync(env)
    assert zot.lib(PERSONAL).items[empty]["publicationTitle"] == "Cell"
    assert zot.lib(PERSONAL).items[full]["publicationTitle"] == "Nature"


# 16: citation key line not copied
def test_citation_key_line_not_copied(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(
        PERSONAL, [env.root], **article("Alpha", DOI="10.1/a", extra="tex.x: 1\nCitation Key: ab12")
    )
    first_sync(env)
    data = zot.lib(GROUP).items[env.group_item(p)]
    assert "Citation Key" not in data["extra"]
    assert data["extra"] == "tex.x: 1"


# 17: lock
def test_lock(env: Env) -> None:
    lock = env.pair_dir / "state.lock"
    for process in holder(HOLD_WITH_PAIRLOCK, lock):
        assert env.sync() == Exit.LOCKED
        os.kill(process.pid, signal.SIGKILL)
        process.wait()
        assert env.sync() == Exit.OK
        assert any("did not finish" in line and str(process.pid) in line for line in env.output)
    assert not lock.exists()


# 18: zotero not running
def test_zotero_not_running(env: Env) -> None:
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    env.zot.down = True
    before = versions(env.zot)
    assert env.sync() == Exit.ZOTERO
    assert versions(env.zot) == before


# 19: write guard
def test_write_guard(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    zot = env.zot
    first_sync(env)
    stranger = zot.add_item(PERSONAL, [env.outside], **article("Not in the pair", DOI="10.9/x"))

    from zotpair import engine

    original = engine.Planner.run

    def forced(self: engine.Planner) -> Any:  # noqa: ANN401
        plan = original(self)
        plan.actions.append(
            UpdateItem(side="personal", key=stranger, version=1, fields={"title": "x"})
        )
        return plan

    monkeypatch.setattr(engine.Planner, "run", forced)
    before = versions(zot)
    assert env.sync() == Exit.ERROR
    assert "Write guard" in env.output[-1]
    assert versions(zot) == before


# 20: concurrent edit 412
def test_concurrent_edit_412(env: Env) -> None:
    zot = env.zot
    p = zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    first_sync(env)
    g = env.group_item(p)
    zot.edit(PERSONAL, p, tags=[{"tag": "shared:x"}])

    def collaborator(fake: FakeZotero, count: int) -> None:
        if count == 1:
            fake.edit(GROUP, g, abstractNote="edited meanwhile")

    zot.before_write = collaborator
    zot.write_count = 0
    assert env.sync() == Exit.ERROR
    assert "changed in Zotero" in env.output[-1]
    zot.before_write = None
    first_sync(env)
    assert zot.tags(GROUP, g) == ["shared:x"]
    assert zot.lib(PERSONAL).items[p]["abstractNote"] == "edited meanwhile"


# 21: dry run writes nothing
def test_dry_run_writes_nothing(env: Env) -> None:
    zot = env.zot
    zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    before = versions(zot)
    assert env.sync(execute=False) == Exit.OK
    assert versions(zot) == before
    assert not (env.pair_dir / "state.json").exists()
    first_sync(env)
    zot.add_item(PERSONAL, [env.root], **article("Beta", DOI="10.1/b"))
    state = (env.pair_dir / "state.json").read_bytes()
    before = versions(zot)
    assert env.sync(execute=False) == Exit.OK
    assert versions(zot) == before
    assert (env.pair_dir / "state.json").read_bytes() == state


# 22: crash after first batch
@pytest.mark.parametrize("lost", ["response", "connection"])
def test_crash_after_first_batch(env: Env, lost: str) -> None:
    zot = env.zot
    first_sync(env)  # creates the group folders, so the next first write is the first item batch
    keys = [
        zot.add_item(PERSONAL, [env.root], **article(f"Item {n}", DOI=f"10.1/{n}")) for n in range(60)
    ]
    zot.write_count = 0
    if lost == "response":
        zot.lose_response_at = 1  # Zotero applies batch 1; zotpair never sees the answer
    else:
        zot.fail_at = 2  # Zotero quits after batch 1
    assert env.sync() == Exit.ZOTERO
    zot.lose_response_at = zot.fail_at = None
    assert 0 < len(zot.top_items(GROUP)) < 60
    first_sync(env)
    assert len(zot.top_items(GROUP)) == 60
    assert sorted(m.personal for m in env.state().items) == sorted(keys)


# 23: fallback key file and revoked key
def test_fallback_key_file_and_revoked_key(env: Env, tmp_path: Path) -> None:
    zot = env.zot
    (env.home / "local_key").unlink()
    zot.api_keys.clear()
    zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    zot.authorize_answers.append((200, {"key": "a" * 32, "remember": True}))
    assert env.sync(interactive=True) == Exit.OK, env.output
    key_file = env.home / "local_key"
    assert key_file.read_text() == f"{SERVER_ID} {'a' * 32}\n"
    assert (key_file.stat().st_mode & 0o777) == 0o600
    assert any("no keyring backend is available" in line for line in env.output)
    # Revoke all keys in Zotero: the next write gets 401, and zotpair asks again.
    zot.api_keys.clear()
    zot.add_item(PERSONAL, [env.root], **article("Beta", DOI="10.1/b"))
    zot.authorize_answers.append((200, {"key": "b" * 32, "remember": True}))
    assert env.sync(interactive=True) == Exit.OK, env.output
    assert key_file.read_text() == f"{SERVER_ID} {'b' * 32}\n"
    assert len(zot.top_items(GROUP)) == 2


def test_authorization_allow_once_and_deny(env: Env) -> None:
    zot = env.zot
    (env.home / "local_key").unlink()
    zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    zot.authorize_answers.append((200, {"key": "c" * 32, "remember": False}))
    assert env.sync(interactive=True) == Exit.ZOTERO
    assert "Always Allow" in env.output[-1]
    zot.authorize_answers.append((403, {"denied": True}))
    assert env.sync(interactive=True) == Exit.ZOTERO
    assert env.sync(interactive=False) == Exit.ZOTERO
    assert "no terminal" in env.output[-1]
    assert zot.top_items(GROUP) == {}


def test_server_id_change_and_missing_collection(env: Env) -> None:
    first_sync(env)
    env.zot.server_id = "OTHERDB00001"
    assert env.sync() == Exit.ZOTERO
    env.zot.server_id = "TESTSERVER01"
    env.zot.lib(PERSONAL).collections.pop(env.root)
    assert env.sync() == Exit.MISSING
    assert "personal.collection" in env.output[-1]


def test_open_choice_stops_with_2(env: Env) -> None:
    zot = env.zot
    first_sync(env)
    zot.add_item(PERSONAL, [env.root], **article("Same title"))
    zot.add_item(GROUP, [], **article("Same title"))
    assert env.sync() == Exit.CONFLICTS
    text = env.conflicts_file().read_text()
    assert env.sync() == Exit.CONFLICTS
    assert env.conflicts_file().read_text() == text
    env.choose({1: "maybe"})
    assert env.sync() == Exit.CONFLICTS


def test_cli_exit_codes(
    env: Env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from zotpair import cli

    monkeypatch.setattr(cli, "make_api", lambda: LocalApi(client=env.zot.client()))
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["sync", PAIR])
    assert exit_info.value.code == 0
    assert "Dry run" in capsys.readouterr().out
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["sync", PAIR, "--execute", "--verbose"])
    assert exit_info.value.code == 0
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["status", PAIR])
    assert exit_info.value.code == 0
    assert "Matches: 1 items" in capsys.readouterr().out
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["sync"])
    assert exit_info.value.code == 1
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["sync", "nope"])
    assert exit_info.value.code == 1


def test_status_without_zotero(env: Env) -> None:
    env.zot.down = True
    from zotpair.commands import status

    lines: list[str] = []
    assert status(PAIR, Console(say=lines.append)) == Exit.OK
    assert any(line.startswith("Session: none") for line in lines)


def test_init(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from zotpair.commands import init_pair

    monkeypatch.setenv("ZOTPAIR_HOME", str(tmp_path))
    zot = FakeZotero()
    zot.add_collection(PERSONAL, "B")
    a = zot.add_collection(PERSONAL, "A")
    zot.authorize_answers.append((200, {"key": KEY, "remember": True}))
    picks = iter([0, 0])
    lines: list[str] = []
    console = Console(say=lines.append, interactive=True)
    api = LocalApi(client=zot.client())
    assert init_pair("new", api, console, lambda _label, _options: next(picks)) == Exit.OK
    text = (tmp_path / "pairs" / "new" / "config.yaml").read_text()
    assert f'collection: "{a}"' in text and "id: 111" in text
    assert (tmp_path / "local_key").read_text() == f"{SERVER_ID} {KEY}\n"
    with pytest.raises(Exception, match="already exists"):
        init_pair("new", api, console, lambda _label, _options: 0)
    assert run_sync("new", False, LocalApi(client=zot.client()), console) == Exit.OK
