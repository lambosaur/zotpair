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
