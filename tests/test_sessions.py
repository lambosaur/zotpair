"""A run tells the truth when it stops: logs, messages, exit codes and the session."""

from __future__ import annotations

import pytest

from tests.conftest import GROUP, PERSONAL, Env
from tests.test_acceptance import article, first_sync
from tests.test_recovery import reject_once, title_only
from zotpair import engine, logs
from zotpair.errors import Exit


def events(env: Env, kind: str) -> list[dict[str, object]]:
    return [e for e in env.log_events() if e["event"] == kind]


def test_unexpected_exception_logged_and_exit_1(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    first_sync(env)

    def boom(self: engine.Planner) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(engine.Planner, "run", boom)
    assert env.sync() == Exit.ERROR
    assert "Internal error: RuntimeError: boom" in env.output[-1]
    assert "Log: " in env.output[-1]
    assert str(events(env, "error")[-1]["message"]).startswith("Internal error")
    assert events(env, "run_end")[-1]["result"] == "error"
    assert env.state().last_run["result"] == "error"  # type: ignore[index]


def test_ping_error_is_logged(env: Env) -> None:
    env.zot.local_api_enabled = False
    assert env.sync() == Exit.ZOTERO
    assert events(env, "error")


def test_mid_apply_error_counts_written(env: Env) -> None:
    first_sync(env)
    title_only(env, 60)
    env.zot.reject = reject_once(GROUP, "Item 55", 409)  # type: ignore[assignment]
    assert env.sync() == Exit.ERROR
    assert env.output[-1].endswith(
        "59 objects were written before the error; state.json records them."
    )


def test_local_api_disabled_message(env: Env) -> None:
    env.zot.local_api_enabled = False
    assert env.sync() == Exit.ZOTERO
    assert "local API is turned off" in env.output[-1]
    assert "Zotero 10" not in env.output[-1]


def test_prune_error_is_warning(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    def failing(*_args: object, **_kwargs: object) -> list[object]:
        raise OSError("read-only folder")

    monkeypatch.setattr(logs, "prune", failing)
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    assert env.sync() == Exit.OK
    assert any("could not remove old logs" in line for line in env.output)


def identity_conflict(env: Env, title: str = "Same title") -> None:
    first_sync(env)
    env.zot.add_item(PERSONAL, [env.root], **article(title))
    env.zot.add_item(GROUP, [], **article(title))
    assert env.sync() == Exit.CONFLICTS


def test_missing_conflicts_file_restarts_session(env: Env) -> None:
    identity_conflict(env)
    env.conflicts_file().unlink()
    assert env.sync() == Exit.CONFLICTS
    assert any("conflicts file missing" in line for line in env.output)
    assert "type: identity" in env.conflicts_file().read_text()


def test_edited_options_refused(env: Env) -> None:
    identity_conflict(env)
    path = env.conflicts_file()
    text = path.read_text().replace("options: [same, different]", "options: [same, maybe]")
    path.write_text(text.replace("choice: null", "choice: maybe"))
    assert env.sync() == Exit.CONFLICTS
    assert "choices are open" in env.output[-1]


def test_status_open_count_matches_sync(env: Env) -> None:
    from zotpair.commands import status
    from zotpair.sync import Console

    identity_conflict(env)
    lines: list[str] = []
    status("test", Console(say=lines.append))
    assert any("1 open choices of 1" in line for line in lines)


def test_status_empty_conflicts_file(env: Env) -> None:
    from zotpair.commands import status
    from zotpair.sync import Console

    identity_conflict(env)
    env.conflicts_file().write_text("")
    lines: list[str] = []
    assert status("test", Console(say=lines.append)) == Exit.OK
    assert any(line.startswith("Session:") and "conflicts" in line for line in lines)


def test_dry_run_with_conflicts_logs_events_and_writes_no_file(env: Env) -> None:
    first_sync(env)
    env.zot.add_item(PERSONAL, [env.root], **article("Same title"))
    env.zot.add_item(GROUP, [], **article("Same title"))
    assert env.sync(execute=False) == Exit.CONFLICTS
    assert list(env.pair_dir.glob("conflicts_*.yaml")) == []
    assert events(env, "conflict")


def test_dropped_choice_dry_run_wording(env: Env) -> None:
    identity_conflict(env)
    env.choose({1: "same"})
    group_key = next(iter(env.zot.top_items(GROUP)))
    env.zot.erase(GROUP, group_key)
    assert env.sync(execute=False) == Exit.OK
    assert any("would be dropped" in line for line in env.output)
    assert env.conflicts_file().exists()


def test_error_during_apply_in_open_session(env: Env) -> None:
    identity_conflict(env)
    env.choose({1: "different"})
    env.zot.reject = reject_once(GROUP, "Same title", 409)  # type: ignore[assignment]
    assert env.sync() == Exit.ERROR
    assert env.state().session is not None
    assert env.conflicts_file().exists()
    first_sync(env)
    assert env.state().session is None


def test_same_second_conflicts_files_do_not_clash(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    from zotpair import sync

    monkeypatch.setattr(sync, "stamp", lambda *_a: "2026-12-03T120000")
    zot = env.zot
    b = zot.add_item(PERSONAL, [env.root], **article("Beta", DOI="10.1/b"))
    identity_conflict(env)
    first = env.conflicts_file()
    env.choose({1: "same"})
    zot.edit(PERSONAL, b, collections=[env.folders["models"]])
    zot.edit(GROUP, env.group_item(b), collections=[zot.collection_by_name(GROUP, "benchmarks")])
    assert env.sync() == Exit.CONFLICTS
    second = env.conflicts_file()
    assert second != first and second.name.endswith("-2.yaml")
    assert "choice: same" in second.read_text()


def test_unicode_title_in_conflicts_file(env: Env) -> None:
    identity_conflict(env, "Ünïcödé 論文")
    assert "Ünïcödé 論文" in env.conflicts_file().read_text(encoding="utf-8")
    env.choose({1: "same"})
    first_sync(env)


def test_conflict_entry_says_not_shared(env: Env) -> None:
    zot = env.zot
    note = zot.add_item(
        PERSONAL, [env.root], itemType="note", note="<p>plan</p>", tags=[{"tag": "shared:x"}]
    )
    first_sync(env)
    zot.edit(PERSONAL, note, tags=[])
    zot.edit(GROUP, env.group_item(note), note="<p>plan, edited</p>")
    assert env.sync() == Exit.CONFLICTS
    assert "state: not shared" in env.conflicts_file().read_text()
