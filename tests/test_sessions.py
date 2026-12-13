"""A run tells the truth when it stops: logs, messages, exit codes and the session."""

from __future__ import annotations

import json
from pathlib import Path

import click
import httpx
import pytest

from tests.conftest import GROUP, PAIR, PERSONAL, Env
from tests.fake_zotero import FakeZotero
from tests.test_acceptance import article, first_sync
from tests.test_recovery import reject_once, title_only
from zotpair import cli, engine, logs
from zotpair.api import LocalApi
from zotpair.errors import Exit
from zotpair.state import State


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


def test_refused_state_is_an_internal_error_that_names_the_log(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    first_sync(env)
    env.zot.add_item(PERSONAL, [env.root], **article("Beta", DOI="10.1/b"))

    def refuse(self: State, path: Path) -> None:  # State.validate refuses the state: a zotpair bug
        raise ValueError("personal note key N1 appears in two matches")

    monkeypatch.setattr(State, "save", refuse)
    assert env.sync() == Exit.ERROR
    assert "Internal error: ValueError: personal note key N1 appears" in env.output[-1]
    assert "Log: " in env.output[-1]
    assert events(env, "run_end")[-1]["result"] == "error"


def test_failed_error_event_still_records_last_run(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    first_sync(env)

    def boom(self: engine.Planner) -> None:
        raise RuntimeError("boom")

    original = logs.RunLog.event

    def no_error_event(self: logs.RunLog, event: logs.Event, **fields: object) -> None:
        if event == "error":
            raise OSError("disk full")
        original(self, event, **fields)

    monkeypatch.setattr(engine.Planner, "run", boom)
    monkeypatch.setattr(logs.RunLog, "event", no_error_event)
    assert env.sync() == Exit.ERROR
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
        "59 objects were written before the error; state.json records them, "
        "and the next run goes on from there."
    )


@pytest.mark.parametrize(
    ("stop", "start", "code"),
    [
        ("down", "Zotero is not reachable", Exit.ZOTERO),  # the read for the snapshot
        ("interrupt", "Interrupted.", Exit.ERROR),
        ("bug", "Internal error: RuntimeError: boom.", Exit.ERROR),
    ],
)
def test_stop_after_writes_counts_written(
    env: Env, monkeypatch: pytest.MonkeyPatch, stop: str, start: str, code: Exit
) -> None:
    from zotpair.apply import Applier

    first_sync(env)
    env.zot.add_item(PERSONAL, [env.root], **article("Beta", DOI="10.1/b"))
    original = Applier.run

    def run_then_stop(self: Applier) -> int:
        written = original(self)
        if stop == "down":
            env.zot.down = True
        elif stop == "interrupt":
            raise KeyboardInterrupt
        else:
            raise RuntimeError("boom")
        return written

    monkeypatch.setattr(Applier, "run", run_then_stop)
    assert env.sync() == code
    message = env.output[-1].removeprefix("Error: ")
    assert message.startswith(start)
    if stop == "down":
        assert message.endswith(
            "1 objects were written before the error; state.json records them, "
            "and the next run goes on from there."
        )
    else:
        assert "1 objects were written before the run stopped. Log: " in message
    monkeypatch.setattr(Applier, "run", original)
    env.zot.down = False
    first_sync(env)  # the next run completes the sync
    assert len(env.zot.top_items(GROUP)) == 1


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
    assert [e.get("dry_run") for e in events(env, "conflict")] == [True]
    # The run with --execute logs the same event once, without dry_run.
    assert env.sync() == Exit.CONFLICTS
    assert [e.get("dry_run") for e in events(env, "conflict")] == [True, None]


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


def test_folder_404_during_run_is_api_error(env: Env) -> None:
    zot = env.zot
    models = env.folders["models"]
    original = zot.handle

    def handle(request: httpx.Request) -> httpx.Response:
        if f"/collections/{models}/items" in str(request.url):
            zot.lib(PERSONAL).collections.pop(models, None)  # deleted during the run
        return original(request)

    zot.handle = handle  # type: ignore[method-assign]
    assert env.sync(execute=False) == Exit.ERROR
    assert "Not found in Zotero" in env.output[-1]


def test_dry_runs_prune_logs(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    import itertools

    from zotpair import sync

    counter = itertools.count()
    monkeypatch.setattr(sync, "stamp", lambda *_a: f"2026-12-03T10{next(counter):04d}")
    env.configure("keep: 30", "keep: 2")
    for _ in range(4):
        assert env.sync(execute=False) == Exit.OK
    assert len(list((env.pair_dir / "logs").glob("*.jsonl"))) == 2


def test_sync_prints_last_run(env: Env) -> None:
    first_sync(env)
    assert env.sync(execute=False) == Exit.OK
    assert env.output[0].startswith("Last run: ") and ", ok." in env.output[0]


def test_plan_warnings_make_last_run_warnings(env: Env) -> None:
    from zotpair.commands import status
    from zotpair.sync import Console

    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha copy", DOI="10.1/a"))  # not pushed
    assert env.sync() == Exit.OK  # a warning is no error: a job goes on
    assert env.output[-1] == "Done: 3 objects written, 1 warning."
    assert env.state().last_run["result"] == "warnings"  # type: ignore[index]
    assert env.state().last_run["warnings"] == 1  # type: ignore[index]
    assert events(env, "run_end")[-1]["result"] == "warnings"
    lines: list[str] = []
    status("test", Console(say=lines.append))
    assert any(line.startswith("Last run: ") and ", warnings (" in line for line in lines)


def test_init_deny_writes_nothing(tmp_path: object, monkeypatch: pytest.MonkeyPatch) -> None:
    from pathlib import Path

    from tests.fake_zotero import FakeZotero
    from zotpair.api import LocalApi
    from zotpair.commands import init_pair
    from zotpair.errors import AuthorizationError
    from zotpair.sync import Console

    home = Path(str(tmp_path))
    monkeypatch.setenv("ZOTPAIR_HOME", str(home))
    zot = FakeZotero()
    zot.add_collection(PERSONAL, "A")
    zot.authorize_answers.append((403, {"denied": True}))
    console = Console(say=lambda _m: None, interactive=True)
    with pytest.raises(AuthorizationError):
        init_pair("new", LocalApi(client=zot.client()), console, lambda _l, _o: 0)
    assert not (home / "pairs" / "new").exists()


def test_status_after_init_shows_key(tmp_path: object, monkeypatch: pytest.MonkeyPatch) -> None:
    from pathlib import Path

    from tests.conftest import KEY
    from tests.fake_zotero import FakeZotero
    from zotpair.api import LocalApi
    from zotpair.commands import init_pair, status
    from zotpair.sync import Console

    monkeypatch.setenv("ZOTPAIR_HOME", str(Path(str(tmp_path))))
    zot = FakeZotero()
    zot.add_collection(PERSONAL, "A")
    zot.authorize_answers.append((200, {"key": KEY, "remember": True}))
    console = Console(say=lambda _m: None, interactive=True)
    init_pair("new", LocalApi(client=zot.client()), console, lambda _l, _o: 0)
    lines: list[str] = []
    status("new", Console(say=lines.append))
    assert any(line.startswith("Key: stored") for line in lines)


def test_no_terminal_message_names_pair(env: Env) -> None:
    (env.home / "local_key").unlink()
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    assert env.sync(interactive=False) == Exit.ZOTERO
    assert "zotpair sync test --execute" in env.output[-1]


def test_unresolved_folder_names_folder(tmp_path: object) -> None:
    from pathlib import Path

    from tests.test_guard import LIBS, guard, trees
    from zotpair.api import LocalApi
    from zotpair.apply import Applier
    from zotpair.errors import ApiError
    from zotpair.logs import RunLog
    from zotpair.plan import CreateFolder, Plan, Ref
    from zotpair.state import State

    applier = Applier(
        LocalApi(),
        LIBS,
        trees(),
        Plan(items=[], folders=[], notes=[]),
        State(),
        guard(),
        RunLog(Path(str(tmp_path)), "t", 1),
        save=lambda: None,
    )
    orphan = CreateFolder(
        side="group",
        source=Ref("personal", "SUB00001"),
        name="sub",
        parent=Ref("personal", "NOPE0001"),
        path="P/x/sub",
    )
    with pytest.raises(ApiError, match="P/x/sub"):
        applier._create_folders([orphan])


def test_abort_at_key_prompt_is_an_interrupt(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ctrl-C or end of input at "Press Enter" stops the run like Ctrl-C elsewhere."""
    import click

    from zotpair import cli
    from zotpair.api import LocalApi
    from zotpair.errors import ZotpairError
    from zotpair.sync import Console, run_sync

    def abort(*_args: object, **_kwargs: object) -> None:
        raise click.Abort

    monkeypatch.setattr(click, "prompt", abort)
    (env.home / "local_key").unlink()
    env.zot.add_item(PERSONAL, [env.root], **article("Alpha", DOI="10.1/a"))
    console = Console(say=env.output.append, interactive=True, wait=cli._wait)
    with pytest.raises(ZotpairError) as caught:
        run_sync("test", True, LocalApi(client=env.zot.client()), console)
    assert str(caught.value).startswith("Interrupted. Log: ")
    assert caught.value.exit_code == Exit.ERROR


def test_abort_at_init_choice_is_an_interrupt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import click

    from tests.fake_zotero import FakeZotero
    from zotpair import cli
    from zotpair.api import LocalApi

    def abort(*_args: object, **_kwargs: object) -> None:
        raise click.Abort

    monkeypatch.setenv("ZOTPAIR_HOME", str(tmp_path))
    zot = FakeZotero()
    zot.add_collection(PERSONAL, "A")
    monkeypatch.setattr(cli, "make_api", lambda: LocalApi(client=zot.client()))
    monkeypatch.setattr(click, "prompt", abort)
    with pytest.raises(SystemExit) as caught:
        cli.main(["init", "new"])
    assert caught.value.code == Exit.ERROR
    assert capsys.readouterr().err == "Interrupted.\n"


@pytest.mark.parametrize("verbose", [False, True])
def test_internal_error_traceback_in_log_and_with_verbose(
    env: Env,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    verbose: bool,
) -> None:
    from tests.conftest import KEY, PAIR
    from zotpair import cli
    from zotpair.api import LocalApi
    from zotpair.apply import Applier

    def boom(self: Applier) -> int:  # after ensure_key: the key is in LocalApi.key
        raise RuntimeError("boom")

    first_sync(env)
    env.zot.add_item(PERSONAL, [env.root], **article("Beta", DOI="10.1/b"))
    monkeypatch.setattr(Applier, "run", boom)
    monkeypatch.setattr(cli, "make_api", lambda: LocalApi(client=env.zot.client()))
    with pytest.raises(SystemExit) as caught:
        cli.main(["sync", PAIR, "--execute", *(["--verbose"] if verbose else [])])
    assert caught.value.code == Exit.ERROR
    trace = str(events(env, "error")[-1]["traceback"])
    assert trace.startswith("Traceback") and "RuntimeError: boom" in trace
    err = capsys.readouterr().err
    assert ("Traceback" in err) == verbose
    assert err.splitlines()[-1].startswith("Error: Internal error: RuntimeError: boom.")
    logs_text = [f.read_text() for f in (env.pair_dir / "logs").glob("*.jsonl")]
    assert all(KEY not in text for text in [err, *logs_text])


def test_snapshot_entry_keys(env: Env) -> None:
    a = env.zot.add_item(PERSONAL, [env.root], title="Alpha", DOI="10.1/a")
    assert env.sync() == Exit.OK, env.output
    snap = json.loads((env.pair_dir / "state.json").read_text())["snapshot"]["personal"]["items"][a]
    assert set(snap) == {"in_tree", "folders", "fields", "tags", "notes"}


def test_verbose_only_after_the_command(
    env: Env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "make_api", lambda: LocalApi(client=env.zot.client()))
    with pytest.raises(SystemExit) as stop:
        cli.main(["--verbose", "sync", PAIR])
    assert stop.value.code == Exit.ERROR
    assert "No such option '--verbose'" in capsys.readouterr().err


def test_folder_already_gone_is_not_logged_as_deleted(env: Env) -> None:
    zot = env.zot
    sub = zot.add_collection(PERSONAL, "sub", env.folders["models"])
    first_sync(env)
    gsub = zot.collection_by_name(GROUP, "sub")
    zot.lib(PERSONAL).collections.pop(sub)

    def gone(z: FakeZotero, _n: int) -> None:  # the group folder vanishes before the delete
        z.lib(GROUP).collections.pop(gsub, None)

    zot.before_write = gone
    first_sync(env)
    assert [e for e in events(env, "write") if e["action"] == "delete_folder"] == []
    assert all(pair.group != gsub for pair in env.state().folders)


def test_status_session_without_a_file_name(env: Env) -> None:
    from zotpair.commands import status
    from zotpair.sync import Console

    identity_conflict(env)
    state = env.state()
    assert state.session is not None
    state.session.conflicts_file = None
    state.save(env.pair_dir / "state.json")
    lines: list[str] = []
    status("test", Console(say=lines.append))
    assert any("Conflicts file: none" in line for line in lines), lines


@pytest.mark.parametrize(
    ("line", "code"),
    [
        ("Warning: old logs", "\x1b[33m"),  # yellow
        ("Error: no pair", "\x1b[31m"),  # red
        ("Note: dropped", "\x1b[36m"),  # cyan
        ("Done: 3 objects written.", "\x1b[32m"),  # green
        ("Plan: 2 writes.", "\x1b[1m"),  # bold
    ],
)
def test_style_colors_lines_by_prefix(line: str, code: str) -> None:
    styled = cli.style(line)
    assert styled.startswith(code) and click.unstyle(styled) == line


def test_style_leaves_other_lines_alone() -> None:
    assert cli.style("  group     create item from A") == "  group     create item from A"
