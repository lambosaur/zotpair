"""The `init` and `status` commands (spec section 5)."""

from __future__ import annotations

from collections.abc import Callable

from zotpair import config, yamlio
from zotpair.api import Library, LocalApi
from zotpair.auth import KeyStore, authorize
from zotpair.errors import AuthorizationError, ConfigError, Exit, MissingError
from zotpair.paths import ensure_dir, home, pair_dir, write_private
from zotpair.state import State
from zotpair.sync import Console
from zotpair.tree import collection_paths

Choose = Callable[[str, list[str]], int]


def init_pair(name: str, api: LocalApi, console: Console, choose: Choose) -> Exit:
    """Create `pairs/NAME/config.yaml` from the choices of the user. Write nothing to Zotero."""
    folder = pair_dir(name)
    if folder.exists():
        raise ConfigError(
            f"{folder} already exists. Edit its config.yaml, or choose another pair name."
        )
    server_id = api.ping()
    collections = [c for c in api.collections(Library.personal()) if not c["data"].get("deleted")]
    if not collections:
        raise MissingError("The personal library has no collection. Create one in Zotero first.")
    paths = collection_paths(collections)
    ordered = sorted(paths.items(), key=lambda kv: kv[1].casefold())
    index = choose("Personal collection", [f"{path}  ({key})" for key, path in ordered])
    pkey, ppath = ordered[index]
    groups = sorted(api.groups(), key=lambda g: str(g["data"]["name"]).casefold())
    if not groups:
        raise MissingError("You are a member of no group. Create the group on zotero.org first.")
    index = choose("Group", [f"{g['data']['name']}  ({g['id']})" for g in groups])
    group = groups[index]
    text = config.render(pkey, ppath, int(group["id"]), str(group["data"]["name"]))
    ensure_dir(folder)
    write_private(folder / "config.yaml", text)
    console.say(f"Created {folder / 'config.yaml'}.")
    store = KeyStore(home(), server_id)
    if store.get() is None:
        authorize(api, store, console.interactive, console.say, console.wait)
        console.say("Key stored.")
    console.say(f"Next: run `zotpair sync {name}` to see the plan (dry run).")
    return Exit.OK


def status(name: str, console: Console) -> Exit:
    """Print the state of a pair. Read files only; write nothing."""
    folder = pair_dir(name)
    if not (folder / "config.yaml").is_file():
        raise ConfigError(
            f'Pair "{name}" not found in {folder.parent}. Create it with `zotpair init {name}`.'
        )
    state = State.load(folder / "state.json")
    say = console.say
    say(f"Pair: {name} ({folder})")
    session = state.session
    if session is None:
        say("Session: none open.")
    else:
        path = folder / (session.conflicts_file or "")
        detail = "file missing"
        if session.conflicts_file and path.is_file():
            try:
                data = yamlio.load(path.read_text(encoding="utf-8"))
                entries = data.get("conflicts") or []
                open_count = sum(
                    1 for e in entries if e.get("choice") not in (e.get("options") or [])
                )
                detail = f"{open_count} open choices of {len(entries)}"
            except Exception as exc:  # noqa: BLE001 - status reports any problem of the file
                detail = f"cannot read: {exc}"
        say(f"Session: {session.id} open, run {session.runs}. Conflicts file: {path} ({detail}).")
    if state.last_run:
        details = ", ".join(
            f"{k}: {v}" for k, v in state.last_run.items() if k not in {"time", "result"}
        )
        extra = f" ({details})" if details else ""
        say(f"Last run: {state.last_run.get('time')}, {state.last_run.get('result')}{extra}.")
    else:
        say("Last run: none with --execute.")
    say(f"Matches: {len(state.items)} items, {len(state.folders)} folders, {len(state.notes)} notes.")
    if state.zotero_server_id:
        store = KeyStore(home(), state.zotero_server_id)
        try:
            stored = "stored" if store.get() else "not stored"
        except AuthorizationError as exc:
            stored = str(exc)
        say(f"Key: {stored}; storage: {store.location()}.")
    else:
        say("Key: unknown until the first `sync --execute`.")
    say(f"Logs: {folder / 'logs'}")
    return Exit.OK
