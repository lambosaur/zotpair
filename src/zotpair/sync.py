"""The steps of `zotpair sync` (spec section 6.1)."""

from __future__ import annotations

import contextlib
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from zotpair import conflicts, logs
from zotpair.api import Library, LocalApi
from zotpair.apply import Applier
from zotpair.auth import KeyStore, ensure_key
from zotpair.config import Config, load
from zotpair.engine import Planner, actions_by_side, build_snapshot
from zotpair.errors import (
    ConfigError,
    ConflictsOpen,
    Exit,
    InternalError,
    KeyRejected,
    MissingError,
    ZoteroUnavailable,
    ZotpairError,
)
from zotpair.guard import WriteGuard
from zotpair.lock import PairLock
from zotpair.logs import RunLog
from zotpair.model import GROUP_ROOT, SIDES, Side, Tree, other
from zotpair.paths import home, iso, pair_dir, stamp
from zotpair.plan import Conflict, Plan
from zotpair.state import ConflictRecord, Session, State
from zotpair.tree import read_tree, resolve_collection


@dataclass
class Console:
    """How a run talks to the user."""

    say: Callable[[str], None]
    interactive: bool = False
    wait: Callable[[], None] = lambda: None


@dataclass
class Pair:
    """The resolved libraries and roots of a pair."""

    name: str
    folder: Path
    cfg: Config
    libraries: dict[Side, Library]
    roots: dict[Side, str]
    root_names: dict[Side, str]

    @property
    def config_path(self) -> Path:
        """Return the path of `config.yaml`."""
        return self.folder / "config.yaml"


def resolve_pair(api: LocalApi, name: str, folder: Path, cfg: Config) -> Pair:
    """Find the personal collection and the group, or stop with exit code 5."""
    config_path = folder / "config.yaml"
    personal = Library.personal()
    collections = api.collections(personal)
    proot = resolve_collection(
        collections, cfg.personal_collection, "Personal", "personal.collection", str(config_path)
    )
    pname = next(str(c["data"]["name"]) for c in collections if c["key"] == proot)
    groups = {int(g["id"]): g for g in api.groups()}
    if cfg.group_id not in groups:
        raise MissingError(
            f"Group {cfg.group_id} not found in Zotero. Check group.id in {config_path}, "
            "and that Zotero has synced the group."
        )
    group = Library.group(cfg.group_id)
    gname = str(groups[cfg.group_id]["data"]["name"])
    if cfg.group_collection:
        gcols = api.collections(group)
        groot = resolve_collection(
            gcols, cfg.group_collection, "Group", "group.collection", str(config_path)
        )
        gname = next(str(c["data"]["name"]) for c in gcols if c["key"] == groot)
    else:
        groot = GROUP_ROOT
    return Pair(
        name=name,
        folder=folder,
        cfg=cfg,
        libraries={"personal": personal, "group": group},
        roots={"personal": proot, "group": groot},
        root_names={"personal": pname, "group": gname},
    )


def read_trees(api: LocalApi, pair: Pair, state: State) -> dict[Side, Tree]:
    """Read both trees."""
    matched: dict[Side, set[str]] = {
        "personal": {m.personal for m in state.items},
        "group": {k for m in state.items for k in m.group},
    }
    # The source of a lost create is read even outside the tree: its copy is paired all the same.
    for entry in state.pending_creates:
        if entry.kind == "item":
            matched[other(entry.side)].add(entry.source)
    return {
        side: read_tree(
            api,
            pair.libraries[side],
            pair.cfg,
            pair.roots[side],
            pair.root_names[side],
            matched[side],
        )
        for side in SIDES
    }


def print_plan(plan: Plan, console: Console) -> None:
    """Print the plan: counts, notes, applied choices, each action, warnings, conflicts."""
    counts = actions_by_side(plan.actions)
    total = len(plan.actions)
    console.say(f"Plan: {total} write{'s' if total != 1 else ''}.")
    for side in SIDES:
        parts = [f"{n} {verb}" for verb, n in sorted(counts[side].items())]
        console.say(f"  to {side + ':':<10} {', '.join(parts) if parts else 'nothing'}")
    for line in plan.info:
        console.say(f"  note: {line}")
    for conflict, choice in plan.applied:
        console.say(f"  choice: {conflict.type} {conflict.fingerprint} -> {choice}")
    if plan.actions:
        console.say("Actions:")
        for action in plan.ordered():
            console.say(f"  {action.side:<9} {action.describe()}")
    for warning in plan.warnings:
        console.say(f"Warning: {warning}")
    if plan.conflicts:
        console.say(f"Conflicts: {len(plan.conflicts)}.")
        for conflict in plan.conflicts:
            console.say(f"  {conflict.type}: personal {dict(conflict.personal)}")
            console.say(f"  {' ' * len(conflict.type)}  group    {dict(conflict.group)}")


def _write_conflicts(
    pair: Pair, state: State, plan: Plan, run: int, log: RunLog
) -> tuple[Path, Path | None]:
    """Write a new conflicts file. Return its path and the path of the file it replaces."""
    session = state.session or Session(id=log.session, conflicts_file=None)
    old_ids = {r.fingerprint: r.id for r in session.conflicts}
    next_id = max(old_ids.values(), default=0) + 1
    entries: list[conflicts.Entry] = []
    records: list[ConflictRecord] = []

    def add(conflict: Conflict, choice: str | None) -> None:
        nonlocal next_id
        entry_id = old_ids.get(conflict.fingerprint)
        if entry_id is None:
            entry_id = next_id
            next_id += 1
        entries.append(conflicts.Entry(entry_id, conflict, choice))
        records.append(
            ConflictRecord(entry_id, conflict.type, conflict.fingerprint, list(conflict.options))
        )

    for conflict, choice in plan.applied:
        add(conflict, choice)
    for conflict in plan.conflicts:
        add(conflict, None)
        log.event(
            "conflict",
            type=conflict.type,
            fingerprint=conflict.fingerprint,
            personal=dict(conflict.personal),
            group=dict(conflict.group),
        )
    entries.sort(key=lambda e: e.id)
    base = f"conflicts_{stamp()}"
    name = f"{base}.yaml"
    number = 2
    while (pair.folder / name).exists():  # two runs in the same second
        name = f"{base}-{number}.yaml"
        number += 1
    path = pair.folder / name
    conflicts.write(path, pair.name, session.id, entries)
    old = None
    if session.conflicts_file and session.conflicts_file != name:
        old = pair.folder / session.conflicts_file
    session.conflicts = sorted(records, key=lambda r: r.id)
    session.conflicts_file = name
    session.runs = run
    state.session = session
    return path, old


def _record_failure(
    log: RunLog,
    state: State,
    state_path: Path,
    execute: bool,
    message: str,
    code: int,
    **fields: Any,  # noqa: ANN401 - more JSON fields of the error event
) -> None:
    """Log a failed run and record it in `last_run`. A second error here never hides the first.

    A state that `State.validate` refuses (ValueError) cannot be saved: `last_run` then stays old.
    """
    with contextlib.suppress(OSError):
        log.event("error", message=message, exit=code, **fields)
        log.event("run_end", result="error", exit=code)
    with contextlib.suppress(OSError, ValueError):
        if execute and state_path.exists():
            state.last_run = {"time": iso(), "result": "error", "message": message}
            state.save(state_path)


def _sync_once(name: str, execute: bool, api: LocalApi, console: Console) -> Exit:
    folder = pair_dir(name)
    if not (folder / "config.yaml").is_file():
        raise ConfigError(
            f'Pair "{name}" not found in {folder.parent}. Create it with `zotpair init {name}`.'
        )
    lock = PairLock(folder / "state.lock")
    with lock:
        if lock.stale:
            console.say(f"Warning: {lock.stale}")
        cfg = load(folder / "config.yaml")
        state_path = folder / "state.json"
        state = State.load(state_path)
        if state.last_run:
            console.say(f"Last run: {state.last_run.get('time')}, {state.last_run.get('result')}.")
        else:
            console.say("Last run: none with --execute.")
        session = state.session
        log_id = session.id if session else stamp()
        run = (session.runs + 1) if session else 1
        log = RunLog(folder / "logs", log_id, run)
        try:
            server_id = api.ping()
            log.event("run_start", pair=name, execute=execute, **api.versions)
            if lock.stale:
                log.event("warning", message=lock.stale)
            if state.zotero_server_id and state.zotero_server_id != server_id:
                raise ZoteroUnavailable(
                    f"The Zotero database changed: Zotero-Server-ID is {server_id}, "
                    f"and {state_path} was made with {state.zotero_server_id}. "
                    "Open the right Zotero profile, "
                    "or move the state file away to start the pair again."
                )
            pair = resolve_pair(api, name, folder, cfg)
            return _run(pair, state, state_path, execute, api, console, log, run, server_id)
        # A stop on conflicts records its own last_run; a rejected key is retried by run_sync.
        except ConflictsOpen as exc:
            with contextlib.suppress(OSError):
                log.event("error", message=str(exc), exit=int(exc.exit_code))
            raise
        except KeyRejected as exc:
            with contextlib.suppress(OSError):
                log.event("error", message=str(exc), exit=int(exc.exit_code))
            raise
        except ZotpairError as exc:
            _record_failure(log, state, state_path, execute, str(exc), int(exc.exit_code))
            raise
        # The notes of the exception hold the count of written objects (see `_run`).
        except KeyboardInterrupt as exc:
            message = " ".join(["Interrupted.", *getattr(exc, "__notes__", []), f"Log: {log.path}"])
            _record_failure(log, state, state_path, execute, message, int(Exit.ERROR))
            raise InternalError(message) from None
        except Exception as exc:
            cause = f"Internal error: {type(exc).__name__}: {exc}."
            message = " ".join([cause, *getattr(exc, "__notes__", []), f"Log: {log.path}"])
            trace = traceback.format_exc()  # code lines and messages, no local values: no key
            _record_failure(
                log, state, state_path, execute, message, int(Exit.ERROR), traceback=trace
            )
            raise InternalError(message) from exc
        finally:
            # Every run prunes old logs, dry runs included; the log of this session stays.
            try:
                logs.prune(folder / "logs", cfg.logs_keep, protect=log.session)
            except OSError as exc:
                console.say(f"Warning: zotpair could not remove old logs ({exc}).")


def _run(
    pair: Pair,
    state: State,
    state_path: Path,
    execute: bool,
    api: LocalApi,
    console: Console,
    log: RunLog,
    run: int,
    server_id: str,
) -> Exit:
    """Read the choices, plan, stop on conflicts or apply, then save the snapshot."""
    choices: dict[str, str] = {}
    session = state.session
    if session is not None and session.conflicts_file:
        path = pair.folder / session.conflicts_file
        parsed = None
        if not path.exists():
            # Nothing was applied, so building the conflicts again loses only the choices.
            message = f"conflicts file missing ({path}); zotpair builds the conflicts again."
            console.say(f"Warning: {message}")
            log.event("warning", message=message)
        else:
            parsed = conflicts.read(path, session)
        if parsed is not None and parsed.open_entries:
            console.say(f"Open choices in {path}:")
            for entry in parsed.open_entries:
                console.say(
                    f"  id {entry.get('id')}: {entry.get('type')} — choice {entry.get('choice')!r}, "
                    f"options {entry.get('options')}"
                )
            raise ConflictsOpen(
                f"{len(parsed.open_entries)} choices are open in {path}. Set each one, then run: "
                f"zotpair sync {pair.name} --execute"
            )
        choices = parsed.by_fingerprint if parsed is not None else {}
    if pair.cfg.item_types:
        unknown = sorted(set(pair.cfg.item_types) - api.item_types())
        if unknown:
            raise ConfigError(
                f"Unknown item types in item_types of {pair.config_path}: {', '.join(unknown)}. "
                "Use the names of Zotero item types, such as journalArticle."
            )
    trees = read_trees(api, pair, state)
    for side in SIDES:
        review = trees[side].review
        if review is not None and any(getattr(p, side) == review for p in state.folders):
            raise ConfigError(
                f'The review folder "{pair.cfg.review_folder(side)}" (review_folders.{side} in '
                f"{pair.config_path}) is a synced folder of the tree. Choose another name."
            )
    plan = Planner(pair.cfg, state, trees["personal"], trees["group"], choices).run()
    used = {c.fingerprint for c, _ in plan.applied}
    for fingerprint, choice in choices.items():
        if fingerprint not in used:
            dropped = "dropped" if execute else "it would be dropped"
            message = f"Choice {choice!r} for {fingerprint} no longer applies; {dropped}."
            console.say(f"Note: {message}")
            log.event("choice", fingerprint=fingerprint, choice=choice, applied=False)
    log.event(
        "plan",
        execute=execute,
        writes=len(plan.actions),
        counts=actions_by_side(plan.actions),
        conflicts=len(plan.conflicts),
    )
    for warning in plan.warnings:
        log.event("warning", message=warning)
    print_plan(plan, console)

    if plan.conflicts:
        if execute:
            path, replaced = _write_conflicts(pair, state, plan, run, log)
            state.zotero_server_id = server_id
            state.last_run = {"time": iso(), "result": "conflicts", "conflicts": len(plan.conflicts)}
            state.save(state_path)
            if replaced is not None:  # only after the save: state.json never names a missing file
                replaced.unlink(missing_ok=True)
            log.event("run_end", result="conflicts", exit=int(Exit.CONFLICTS))
            raise ConflictsOpen(
                f"Stopped on {len(plan.conflicts)} conflicts. Nothing was written to either library. "
                f"Set each choice in {path}, then run: zotpair sync {pair.name} --execute"
            )
        for conflict in plan.conflicts:
            log.event(
                "conflict",
                type=conflict.type,
                fingerprint=conflict.fingerprint,
                personal=dict(conflict.personal),
                group=dict(conflict.group),
                dry_run=True,
            )
        log.event("run_end", result="conflicts", exit=int(Exit.CONFLICTS), dry_run=True)
        raise ConflictsOpen(
            f"The plan has {len(plan.conflicts)} conflicts. Nothing was written. "
            f"Run `zotpair sync {pair.name} --execute` to write the conflicts file."
        )

    if not execute:
        console.say("Dry run: nothing was written. Run again with --execute to apply the plan.")
        log.event("run_end", result="dry_run", exit=int(Exit.OK))
        return Exit.OK

    store = KeyStore(home(), server_id)
    ensure_key(api, store, console.interactive, console.say, console.wait, pair.name)
    state.zotero_server_id = server_id
    guard = WriteGuard(pair.cfg, trees, plan.notes, plan.items)
    applier = Applier(
        api,
        pair.libraries,
        trees,
        plan,
        state,
        guard,
        log,
        save=lambda: state.save(state_path),
    )
    try:
        written = applier.run()
        for conflict, choice in plan.applied:
            log.event("choice", fingerprint=conflict.fingerprint, type=conflict.type, choice=choice)
        after = read_trees(api, pair, state)
        state.snapshot = build_snapshot(pair.cfg, state, trees, after, applier.written_keys)
        done_file = None
        if state.session is not None:
            if state.session.conflicts_file:
                done_file = pair.folder / state.session.conflicts_file
            state.session = None
        # Plan warnings (owner decision R2-50) show in `status`, but exit 0: nothing is left to do.
        warnings = len(plan.warnings)
        result = "warnings" if warnings else "ok"
        state.last_run = {"time": iso(), "result": result, "written": written}
        if warnings:
            state.last_run["warnings"] = warnings
        state.save(state_path)
        if done_file is not None:  # only after the save: state.json never names a missing file
            done_file.unlink(missing_ok=True)
        log.event("run_end", result=result, written=written, warnings=warnings, exit=int(Exit.OK))
        counted = f", {warnings} warning{'s' if warnings != 1 else ''}" if warnings else ""
        console.say(f"Done: {written} objects written{counted}.")
        return Exit.OK
    except ZotpairError as exc:
        if not applier.written:
            raise
        raise type(exc)(
            f"{exc} {applier.written} objects were written before the error; "
            "state.json records them, and the next run goes on from there.",
            exc.exit_code,
        ) from exc
    except BaseException as exc:  # an interrupt or a bug: _sync_once puts the note in its message
        if applier.written:
            exc.add_note(f"{applier.written} objects were written before the run stopped.")
        raise


def run_sync(name: str, execute: bool, api: LocalApi, console: Console) -> Exit:
    """Run `zotpair sync`. On a rejected key, ask for a new key once and run again."""
    try:
        return _sync_once(name, execute, api, console)
    except KeyRejected:
        if api.server_id is not None:
            KeyStore(home(), api.server_id).delete()  # raises if the keyring refuses: no retry
        api.key = None
        console.say("Zotero rejected the stored key (it was revoked?). zotpair asks for a new one.")
        return _sync_once(name, execute, api, console)
