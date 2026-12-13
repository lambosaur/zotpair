# zotpair cleanup: implementation plan (round 3, 2026-12-12)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Apply the findings of 02-audit.md that the owner marked "do":
remove dead and unreleased code, merge duplicated rules, fix seven wrong messages,
and make the docs match the code, without changing what `zotpair init|sync|status` does.

**Architecture:** No new module, dependency, option or abstraction.
Removals first (tests, dead code, unreleased compat, two error classes, the YAML loader subclass),
then simplifications inside existing files
(engine.py, config.py, cli.py, api.py, state.py, conflicts.py),
then the message fixes with a failing test each, then two engine refactors, then docs.
Every task is one commit and ends with `pixi run check`.

**Tech Stack:** Python 3.11, click, httpx, keyring, PyYAML; pytest with `tests/fake_zotero.py`; ruff,
mypy strict, rumdl; pixi.

**Spec:** `docs/review/2026-12-12/02-audit.md`
(findings F-001 to F-078) and the owner's decisions recorded below.
Behaviour reference: `README.md`.

## Decisions (owner, 2026-12-12)

| Finding        | Decision                                                                                          |
| -------------- | ------------------------------------------------------------------------------------------------- |
| F-001 to F-013 | do (all removals; F-012 with the schema renamed to 1 and the old 1 refused)                       |
| F-020 to F-043 | do (all simplifications; F-035 with the plain wording; F-042 and F-043 both)                      |
| F-044          | do: drop `ItemSnap.version`, `ItemSnap.trashed`, `FolderSnap.version` with the schema rename      |
| F-045          | do: collapse `PreconditionFailed` into `ApiError`, `WriteOutcomeUnknown` into `ZoteroUnavailable` |
| F-046          | reject: keep ruff `S101` and `ANN401`, keep the `noqa` comments                                   |
| F-047          | reject: keep `typos-lsp` in pixi.toml                                                             |
| F-048          | do: `make setup` fails when the doctor fails; `make doctor` named in CONTRIBUTING                 |
| F-049          | do: README says "no release tag yet" with a `feat/v1` install line; push `archive/pdf-push`       |
| F-050          | do: drop the spec section numbers from 24 docstrings; acceptance tests get one-line titles        |
| F-051          | do: drop `StrictLoader`, use `yaml.SafeLoader`                                                    |
| F-052          | do: add `inPublications` to `NOT_METADATA`                                                        |
| F-053          | do at merge: move `docs/review/` to a branch (see "At merge")                                     |
| F-060 to F-078 | keep                                                                                              |

Out of scope, dropped by the owner: a path-based CLI (`zotpair init <dir>`); a SQLite store.

## Global Constraints

- Check command after every task: `pixi run check` (hooks, mypy strict, pytest).
  Never `--no-verify`.
- Commit message: `refactor: <summary> (F-xxx)`; tests only: `test: ...`; docs only: `docs: ...`.
- No new file in `src/`, no new dependency, no new config key, no new CLI option.
- Never write to a real Zotero library.
  No `pytest -m integration`.
- Exit codes 0 to 5 and every message in README.md stay as they are,
  except the seven messages this plan changes (Tasks 13 to 15).
- `tests/integration/` is not edited except its README (Task 20).
- Line length 102 (ruff), Google docstrings on public functions
  (ruff `D`), one sentence per line in Markdown (rumdl).

## Review Focus

Behaviours the spec implies that no task's tests exercise before this plan;
each gets a test in the task named.

1. A `state.json` of the old schema is refused with a clear message, not a traceback: Task 4.
2. A `local_key` line with one token is ignored, not taken as this server's key: Task 4.
3. `config.render()` output, parsed back, equals `Config` with only the two required keys set:
   Phase 4 test A (pins Task 9).
4. The snapshot after a run holds `in_tree`, `folders`, `fields`, `tags`,
   `notes` for every matched item: Phase 4 test B (pins Tasks 4 and 17).
5. `zotpair --verbose sync x` is a usage error after Task 10,
   and `zotpair sync x --verbose` still prints requests: Task 10.

## Owner steps outside the repository

- After Task 4 is merged and before the next real `zotpair sync panorama`:
  the live file `~/.config/zotpair/pairs/panorama/state.json` says `"schema": 2`
  and carries the three dropped snapshot fields.
  Convert it once:

  ```sh
  python3 - <<'EOF'
  import json, pathlib
  p = pathlib.Path.home() / ".config/zotpair/pairs/panorama/state.json"
  d = json.loads(p.read_text())
  d["schema"] = 1
  for side in d["snapshot"].values():
      for item in side["items"].values():
          item.pop("version", None); item.pop("trashed", None)
      for folder in side["folders"].values():
          folder.pop("version", None)
  p.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n")
  EOF
  ```

- Reinstall the tool after the merge:
  `uv tool install --force git+https://github.com/lambosaur/zotpair.git@feat/v1` (or the tag).

---

## Phase 4: characterization tests (before any refactor)

One commit: `test: pin render defaults and snapshot keys before the cleanup`.

**Files:** Modify `tests/test_units.py`, `tests/test_sessions.py`.

- [ ] **Test A** in `tests/test_units.py`:

```python
def test_render_parses_to_defaults(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(config.render("ABCDEFGH", "x", 5, "g"))
    assert config.load(path) == config.Config(personal_collection="ABCDEFGH", group_id=5)
```

- [ ] **Test B** in `tests/test_sessions.py`:

```python
def test_snapshot_entry_keys(env: Env) -> None:
    a = env.zot.add_item(PERSONAL, [env.root], title="Alpha", DOI="10.1/a")
    assert env.sync() == Exit.OK, env.output
    snap = json.loads((env.pair_dir / "state.json").read_text())["snapshot"]["personal"]["items"][a]
    assert {"in_tree", "folders", "fields", "tags", "notes"} <= set(snap)
```

- [ ] Run `pixi run pytest tests/test_units.py tests/test_sessions.py -q`: both PASS
      (Test B also passes before Task 4: the set is a subset).
- [ ] `pixi run check`, then commit.

---

### Task 1: delete four duplicate tests (F-001, F-002, F-003, F-004)

**Files:** Delete `tests/test_smoke.py`; modify `tests/test_policies.py:157-162`,
`tests/test_fake.py:64-75`, `tests/test_units.py:116-119`.

- [ ] `git rm tests/test_smoke.py`.
- [ ] Delete `test_pdf_never_crosses` (tests/test_policies.py:157-162);
      keep `article` and the imports it still needs.
- [ ] Delete the two functions at tests/test_fake.py:64 and :71
      (the one asserting `"localized"` and the one that repeats tests/test_sessions.py:133).
- [ ] Delete the `attachments` unknown-key case at tests/test_units.py:116-119.
- [ ] Run `pixi run pytest -q`: 278 passed (was 282).
- [ ] `pixi run check`; commit `refactor: drop four duplicate tests (F-001, F-002, F-003, F-004)`.

### Task 2: dead code in src, fake and conftest (F-005, F-006, F-007, F-010)

**Files:** Modify `src/zotpair/state.py`, `src/zotpair/engine.py`, `src/zotpair/apply.py`,
`src/zotpair/paths.py`, `src/zotpair/auth.py`, `tests/conftest.py`, `tests/fake_zotero.py`.

- [ ] state.py:16: delete `SIDES`; change line 11 to `from zotpair.model import SIDES, Side`.
- [ ] engine.py:1049-1056 `sync_pair`: drop the `match: ItemMatch` parameter;
      update the 6 callers in engine.py (grep `sync_pair(`).
- [ ] apply.py:244: `parent = self.folder_key(action.parent, action.side)`; engine.py:495:
      `if create is None:`.
- [ ] engine.py:636-638: `_recover_item(entry)` and `_recover_note(entry)` read `entry.side` inside;
      drop the second parameter.
- [ ] paths.py:67-73: `def stamp() -> str` and `def iso() -> str` with `datetime.now()`;
      check the tests that monkeypatch them still match (`grep -n "stamp\|iso" tests/*.py`).
- [ ] auth.py:170 and :207: remove `= "<pair>"` defaults (every caller passes the name).
- [ ] conftest.py:41: delete `answers: int = 0`.
- [ ] fake_zotero.py: delete `requests` (:72 and the append at :247); the write-token reuse branch
      (:71 `tokens`, :344-348);
      the `live` parameter of `top_items`
      (:197, keep the live-only behaviour);
      the unused `lib` parameter of `_obj` (:225) and its call sites;
      `webpage` and `computerProgram` in `TYPE_FIELDS` (:44-45);
      the `items/trash` branch (:307) and the 428 branch (:318-319).
- [ ] `pixi run check`; commit
      `refactor: remove dead parameters, fields and fake branches (F-005, F-006, F-007, F-010)`.

### Task 3: pixi `format` task, version fallback, py.typed (F-008, F-011, F-013)

**Files:** Modify `pixi.toml:48`, `src/zotpair/__init__.py`, `pyproject.toml:28-29`;
delete `src/zotpair/py.typed`.

- [ ] pixi.toml: delete the line `format = { depends-on = ["hooks"] }`.
- [ ] `__init__.py`: body becomes the docstring, `__all__`,
      and `from zotpair._version import __version__`.
- [ ] `git rm src/zotpair/py.typed`;
      delete `[tool.setuptools.package-data]` and its `zotpair = ["py.typed"]` line.
- [ ] `pixi run zotpair --version` prints a version; `pixi run check`; commit
      `refactor: drop the format alias, the version fallback and py.typed (F-008, F-011, F-013)`.

### Task 4: schema 1 means the current format; drop unreleased compat and write-only snapshot fields (F-012, F-044)

**Files:** Modify `src/zotpair/state.py`, `src/zotpair/conflicts.py`, `src/zotpair/auth.py`,
`src/zotpair/engine.py`, `tests/conftest.py:168`, `tests/test_recovery.py:231-240`,
`tests/test_auth.py:88-91`, `tests/test_units.py:178-189`, `docs/design-notes.md:14-15`.

**Interfaces:** Produces
`ItemSnap(in_tree: bool, folders: list[str], fields: dict[str, Any], tags: list[str], notes: dict[str, str])`,
`FolderSnap(name: str, parent: str)`, `SCHEMA = 1`; `state.json` files with `"schema": 2` are refused.

- [ ] **Failing tests first.**
      Replace `test_state_schema_1_loads` (tests/test_recovery.py:231) with:

```python
def test_state_other_schema_refused(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    data = json.loads(State().to_json())
    data["schema"] = 2
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="schema 2, expected 1"):
        State.load(path)
```

  Replace `test_single_token_file_migrates` (tests/test_auth.py:88) with:

```python
def test_single_token_line_is_ignored(env: Env) -> None:
    (env.home / "local_key").write_text("k" * 32 + "\n")
    store = KeyStore(env.home, SERVER_ID)  # ZOTPAIR_KEY_STORE=file via env
    assert store.get() is None
```

(Set `ZOTPAIR_KEY_STORE=file` with `monkeypatch.setenv` as tests/test_auth.py:33 does.)
Delete `test_state_ignores_pending_uploads` (tests/test_units.py:178-189).

- [ ] Run the two new tests: FAIL (schema 2 loads; single token is read).
- [ ] state.py: `SCHEMA = 1`; delete `READABLE_SCHEMAS`;
      `from_dict` raises `ValueError(f"schema {data.get('schema')!r}, expected {SCHEMA}")`
      when `!= SCHEMA`; delete the fields `ItemSnap.version`, `ItemSnap.trashed`,
      `FolderSnap.version` and the comments "empty in older state files" (:72)
      and `pending_uploads` (:188); `ConflictRecord.options` loses its default.
- [ ] conflicts.py:127: `options = record.options`.
- [ ] auth.py:60-70: keep only the `len(parts) == 2` branch.
- [ ] engine.py: `item_snap` (:863-873), the recovery base at :691-700
      and `build_snapshot` (:1596-1600) stop passing `version`/`trashed`.
- [ ] conftest.py:168: `write_private(home / "local_key", f"{SERVER_ID} {KEY}\n")`
      (import `SERVER_ID` from `tests.fake_zotero`).
- [ ] docs/design-notes.md:14-15: snapshot holds "in-tree flag, tree folders, compared fields,
      prefixed tags, and a hash of each shared note; for each tree folder: name and parent".
- [ ] Run: `pixi run pytest -q`: PASS.
      `pixi run check`; commit
      `refactor: schema 1 is the only state format; drop unreleased compat and write-only snapshot fields (F-012, F-044)`.

### Task 5: two error classes collapse into their parents (F-045)

**Files:** Modify `src/zotpair/errors.py:46-48,62-64`, `src/zotpair/api.py:85,250`,
`src/zotpair/apply.py:14,204`, `tests/test_api.py:29-33`.

- [ ] Delete `PreconditionFailed` and `WriteOutcomeUnknown`. api.py:85 raises
      `ZoteroUnavailable(...)`, api.py:250 and apply.py:204 raise `ApiError(...)`, same messages.
- [ ] tests/test_api.py:29-33: `pytest.raises(ApiError, match="changed in Zotero")`.
- [ ] `pixi run check`; commit
      `refactor: collapse PreconditionFailed and WriteOutcomeUnknown into their parents (F-045)`.

### Task 6: plain SafeLoader (F-051)

**Files:** Modify `src/zotpair/yamlio.py:1-21,50-52`.

- [ ] Delete `StrictLoader` and the two resolver statements; `load` becomes `yaml.safe_load(text)`;
      drop the `S506` noqa; update the module docstring ("YAML reading, and block-style writing").
- [ ] `pixi run check`; commit `refactor: read YAML with SafeLoader (F-051)`.

### Task 7: one rule, one place in engine.py (F-020, F-021, F-022, F-023)

**Files:** Modify `src/zotpair/engine.py`, `src/zotpair/guard.py:48-51`, `src/zotpair/model.py`.

**Interfaces:** Produces `model.has_prefixed_tag(data: dict[str, Any], prefix: str) -> bool`;
`Planner._folder_fingerprint(pair: KeyPair) -> str`;
`Planner._outside_tree(side: Side, item: Item) -> list[str]` (the kept collections).

- [ ] F-020: add `_folder_fingerprint` returning `f"folder:{pair.personal}:{pair.group}"`;
      use it at engine.py:330 and :435.
- [ ] F-021: engine.py:1138-1152 becomes one branch:
      `if fresh or (policy == "fill_empty" and not text):` fill group, elif fill personal,
      `elif fresh and text:` content conflict;
      the two `elif p_ch ... / g_ch ...` and `elif p_ch and g_ch` branches stay.
- [ ] F-022: `_outside_tree` holds the comprehension of :281-285; `set_folders` and `review` call it.
- [ ] F-023: `has_prefixed_tag` in model.py
      (`any(t.startswith(prefix) for t in tag_names(data))`);
      engine.py:157-159, :168 and guard.py:50-51 use it (the guard keeps no trash check, as today).
- [ ] `pixi run check` (tests/test_merge_paths.py pins F-021); commit
      `refactor: one place for the folder fingerprint, the fill-empty branch, kept collections and the shared-tag test (F-020, F-021, F-022, F-023)`.

### Task 8: `Side` everywhere a side is meant (F-025)

**Files:** Modify `src/zotpair/api.py:37`, `src/zotpair/tree.py:74`, `src/zotpair/state.py:107`,
`src/zotpair/engine.py:691`.

- [ ] api.py: `side: Side` (import from model); tree.py:74: `side = lib.side`; state.py:107:
      `snapshot: dict[Side, SideSnap]`
      (and `from_dict`);
      engine.py:691: `pairs: tuple[tuple[Item | None, Side, str], ...] = (...)` before the loop.
- [ ] `npx -y pyright@1.1 --pythonpath .pixi/envs/default/bin/python src`: 0 errors.
      `pixi run check`; commit `refactor: type every side as Side (F-025)`.

### Task 9: config defaults once; one config path; one not-found message; inline count_open (F-024, F-027, F-028)

**Files:** Modify `src/zotpair/config.py`, `src/zotpair/sync.py:58-66,213-218`,
`src/zotpair/commands.py:57-61,73`, `src/zotpair/conflicts.py:142-144`.

- [ ] config.py:17-18: `FOLDER_MODES = get_args(FolderMode)`,
      `METADATA_UPDATES = get_args(MetadataUpdate)`; :120 `Config.logs_keep`;
      `render()` interpolates `Config.review_personal`, `Config.review_group`, `Config.folders`,
      `Config.tag_prefix`, `Config.note_tag_prefix`, `Config.metadata_update`, `Config.logs_keep`.
      Phase 4 Test A must still pass unchanged.
- [ ] sync.py: `resolve_pair` takes the `Pair`'s path or `Pair` gets built first;
      one `config_path` only.
      The "Pair not found" sentence lives in `paths.pair_dir`-adjacent helper
      `paths.pair_config(name) -> Path` that raises `ConfigError` when the file is missing;
      sync.py:215 and commands.py:58 call it.
- [ ] conflicts.py: delete `count_open`;
      commands.py:73 uses `len(conflicts.read(path, session).open_entries), len(session.conflicts)`.
- [ ] `pixi run check`; commit
      `refactor: one source for config defaults, the config path and the not-found message (F-024, F-027, F-028)`.

### Task 10: `--verbose` on the commands only (F-026)

**Files:** Modify `src/zotpair/cli.py:74-91`, `tests/test_sessions.py`.

- [ ] **Failing test first** in tests/test_sessions.py:

```python
def test_verbose_only_after_the_command(env: Env, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["--verbose", "sync", PAIR])
    assert stop.value.code == 1
    assert "No such option: --verbose" in capsys.readouterr().err
```

- [ ] Run it: FAIL (exit 0 or 4 today).
- [ ] cli.py: remove `@verbose_option` and `verbose` from `cli`, `ctx.obj`, `_verbose`;
      the three commands call `_run(verbose, ...)`.
- [ ] `pixi run check` (tests/test_sessions.py:458 keeps the per-command form green);
      commit `refactor: --verbose is a command option only (F-026)`.

### Task 11: one record per conflict (F-032)

**Files:** Modify `src/zotpair/conflicts.py:55-80`, `src/zotpair/sync.py:147-188`,
`tests/test_units.py` (the `conflicts.write` test near :124).

**Interfaces:** Produces
`conflicts.write(path: Path, pair: str, session: str, rows: list[tuple[ConflictRecord, Conflict, str | None]]) -> None`.

- [ ] Delete `Entry`; `write` reads id/type from the record,
      personal/group/options from the `Conflict`, and the choice.
      `_write_conflicts` builds `records` once and appends `(record, conflict, choice)` rows;
      sorts by `record.id`.
- [ ] The YAML output is byte-identical (the existing test of the file text pins it).
- [ ] `pixi run check`; commit `refactor: one record type per conflict (F-032)`.

### Task 12: get_json returns a list; token inside post_objects; no sort before the type filter; event names as a type (F-029, F-030, F-031)

**Files:** Modify `src/zotpair/api.py:125-208,257-272`, `src/zotpair/apply.py:164,223`,
`src/zotpair/plan.py:87`, `src/zotpair/logs.py:12-26`, `tests/test_units.py:158-159`.

**Interfaces:**
`LocalApi.get_json(path: str, params: dict[str, str] | None = None) -> list[dict[str, Any]]` (raises
`ApiError` on a non-list body);
`LocalApi.post_objects(lib, kind, objects, create: bool) -> WriteResult`;
`logs.Event = Literal["run_start", "plan", "write", "conflict", "choice", "warning", "error", "run_end"]`,
`RunLog.event(self, event: Event, **fields: Any) -> None`.

- [ ] api.py: `get_json` as above; the five wrappers return the call directly;
      `write_token` becomes `_write_token` used inside `post_objects` when `create`;
      apply.py:164 passes `create=create`.
- [ ] apply.py:223: `actions = self.plan.actions`
      (the filter order is the write order; `Plan.ordered()` stays for `print_plan`).
      plan.py:87: "(phase 3)".
- [ ] logs.py: `Event` Literal, drop `EVENTS` and the `ValueError`;
      delete the test at tests/test_units.py:158-159 that expects it.
- [ ] `pixi run check`; commit
      `refactor: list-only GET, token inside post_objects, no redundant sort, typed event names (F-029, F-030, F-031)`.

### Task 13: key messages: refused delete, no-terminal advice (F-034, F-035)

**Files:** Modify `src/zotpair/auth.py:110-130,164-183`, `src/zotpair/commands.py:273-274`,
`src/zotpair/sync.py:381`, `tests/test_auth.py`.

**Interfaces:** `authorize(api, store, interactive, say, wait, command: str) -> str`;
`ensure_key(api, store, interactive, say, wait, command: str) -> str`.
Callers: commands.py passes `f"zotpair init {name}"`,
sync.py passes `f"zotpair sync {pair.name} --execute"`.

- [ ] **Failing tests first**, tests/test_auth.py:

```python
def test_refused_delete_is_reported(env: Env, memory_keyring: MemoryKeyring) -> None:
    memory_keyring.store[("zotpair", SERVER_ID)] = KEY
    memory_keyring.fail_delete_silently = True   # delete raises PasswordDeleteError, key stays
    ...
    assert env.sync() == Exit.ZOTERO
    assert any("could not be removed from the OS keyring" in line for line in env.output)

def test_init_without_terminal_names_init(env: Env) -> None:
    ...  # api.ping ok, choose() returns 0, no key in the file store, interactive=False
    assert "Run `zotpair init test` once in a terminal" in str(exc.value)
```

Add to `MemoryKeyring` (conftest.py) a flag
that makes `delete_password` raise `keyring.errors.PasswordDeleteError` without deleting.

- [ ] Run: FAIL.
- [ ] auth.py `delete`: after `except PasswordDeleteError:` check
      `if self.get() is not None: raise AuthorizationError(<the existing by-hand text>)`.
      `authorize` message: "zotpair needs a write key from Zotero,
      and Zotero asks for it with a dialog that this run cannot answer (no terminal).
      Open a terminal and run `{env}{command}` there once; after that, scheduled runs work."
- [ ] `pixi run check` (README.md:158-160 names this exit-4 cause:
      update its wording in Task 20 if the sentence is quoted); commit
      `refactor: report a refused key delete; name the right command when no terminal (F-034, F-035)`.

### Task 14: run and read messages: 401 recorded, unreadable state, slow GET (F-033, F-037, F-038)

**Files:** Modify `src/zotpair/sync.py:249-255`, `src/zotpair/state.py:146-153`,
`src/zotpair/api.py:82-94`, `tests/test_auth.py:123-135`, `tests/test_units.py`,
`tests/test_api.py:60-64`.

- [ ] **Failing tests first.**
      Extend `test_second_401_exits_4`: `assert env.state().last_run["result"] == "error"`.
      Add `test_unreadable_state_says_cannot_read` (tests/test_units.py):
      make `state.json` a directory, `pytest.raises(ConfigError, match="Cannot read")`.
      Change tests/test_api.py:60:
      a `httpx.ReadError` after connect raises `ZoteroUnavailable` with `match="stopped answering"`;
      add the same for `httpx.ReadTimeout`.
- [ ] Run: FAIL.
- [ ] sync.py:249: `except ConflictsOpen as exc:`;
      `KeyRejected` falls to the `ZotpairError` branch. state.py:
      `except OSError as exc: raise ConfigError(f"Cannot read {path}: {exc}")`
      before the parse-error branch. api.py `_send`: for a GET with `connected`, raise
      `ZoteroUnavailable(f"Zotero stopped answering ({exc.__class__.__name__}). It may be busy with a large library: run the sync again.")`.
- [ ] `pixi run check`; commit
      `refactor: record a rejected key in last_run; say cannot read for an OSError; say stopped answering for a slow GET (F-033, F-037, F-038)`.

### Task 15: planner and applier details (F-036, F-039)

**Files:** Modify `src/zotpair/engine.py:1181-1185`, `src/zotpair/apply.py:160-166,197-200,497-512`,
`src/zotpair/commands.py:67-77`, `tests/test_merge_paths.py`, `tests/test_sessions.py`.

- [ ] **Failing tests first.**
      F-036: with `metadata_update: overwrite`,
      a content choice on a field the other item type lacks → `plan.warnings` holds "has no such
      field: not copied" (`tests/test_merge_paths.py`).
      F-039: a folder deleted in Zotero before the run's delete → no `delete_folder` log event
      and `written` not incremented
      (`tests/test_sessions.py`, use `zot.erase` on the collection before the sync,
      or a 404 injected by `before_write`).
- [ ] Run: FAIL.
- [ ] engine.py `_content_conflict`:
      `else: self._field_missing(source, target, name)`
      when the chosen side's field is missing. apply.py `_delete_folders`:
      log `delete_folder` only when `delete_collection` returned True;
      `_raise_failed` counts `successful` only, like `written`. commands.py:69:
      when `session.conflicts_file` is None, print "Conflicts file: none".
- [ ] `pixi run check`; commit
      `refactor: warn on a content choice with no field; log only real folder deletes; status without a conflicts file (F-036, F-039)`.

### Task 16: `inPublications` is not metadata (F-052)

**Files:** Modify `src/zotpair/model.py:17-37`, `tests/test_units.py`.

- [ ] **Failing test first**:
      `item_content_hash({"itemType": "journalArticle", "title": "A", "inPublications": False}) == item_content_hash({"itemType": "journalArticle", "title": "A"})`.
- [ ] Add `"inPublications"` to `NOT_METADATA`; engine.py:68 `_NOT_COPIED` keeps its entry.
- [ ] `pixi run check`; commit `refactor: inPublications is never compared or hashed (F-052)`.

### Task 17: snapshot helpers as functions; Planner methods private (F-042)

**Files:** Modify `src/zotpair/engine.py`.

**Interfaces:** Produces module functions `eligible(cfg: Config, item: Item) -> bool`,
`in_tree(cfg: Config, item: Item | None) -> bool`, `fields_of(item: Item) -> dict[str, Any]`,
`tag_prefix(cfg: Config, item: Item) -> str`, `shared_note(cfg: Config, note: Note) -> bool`,
`note_hashes(cfg: Config, item: Item) -> dict[str, str]`,
`item_snap(cfg: Config, item: Item) -> ItemSnap`.
`Planner.run()` is the only public method;
every other method gets a leading underscore and loses its docstring only if it is a pure restatement.

- [ ] Move the seven helpers out of `Planner`
      (they read `self.cfg` only); the class calls them with `self.cfg`.
- [ ] `build_snapshot` calls `item_snap(cfg, item)`; no `Planner(...)` there.
- [ ] Rename the 22 methods with no outside caller
      (02-audit.md F-042 list)
      to `_name`; `ruff check` no longer requires their docstrings
      (keep the ones that explain a decision).
- [ ] `pixi run check` (tests monkeypatch `Planner.run` only);
      commit `refactor: snapshot helpers as functions; Planner exposes run only (F-042)`.

### Task 18: shared lookups for matches and note parents (F-043)

**Files:** Modify `src/zotpair/state.py`, `src/zotpair/model.py`,
`src/zotpair/apply.py:84-106,133-146,308-322`,
`src/zotpair/engine.py:182-189,640-646,681-690,1319-1320,1408`, `tests/conftest.py:92-104`.

**Interfaces:** Produces
`state.match_with(items: list[ItemMatch], side: Side, key: str) -> ItemMatch | None`;
`state.counterpart(pairs: list[KeyPair], side: Side, key: str) -> str | None`;
`state.record_copy(items: list[ItemMatch], side: Side, source: str, key: str, replaces: str | None) -> None`;
`Tree.note_parent(self, key: str) -> str | None`.

- [ ] Add the four helpers; replace the eight hand-written scans in apply.py and engine.py;
      conftest `group_item`/`personal_item` use `match_with`.
- [ ] `pixi run check`; commit
      `refactor: one lookup each for matches, counterparts and note parents (F-043)`.

### Task 19: code text: docstrings, test names, spec numbers (F-040 code part, F-041, F-050)

**Files:** Modify 24 module/function docstrings
(list in 02-audit.md F-050),
`src/zotpair/errors.py:43`, `src/zotpair/lock.py:23`, `src/zotpair/sync.py:405`,
`tests/test_acceptance.py` (23 `# n` comments), `tests/test_merge_paths.py:138`,
`tests/test_paths.py:222`; `git mv tests/test_paths.py tests/test_planner_paths.py`; `.gitignore`.

- [ ] Remove "(spec section N)" / "(spec N)" from the docstrings;
      each still states what the module does.
- [ ] errors.py:43: "A folder of the other side has no counterpart yet."; lock.py:23:
      add 'or "unreadable content"'; sync.py:405: drop "(owner decision R2-50)".
- [ ] tests/test_acceptance.py: each `# n` becomes `# n: <one-line title of the case>` taken from the
      test's body (the number stays for the owner's spec).
- [ ] `.gitignore`: add `zotpair — specification v1.md` under a comment "Personal specification,
      not published".
- [ ] `pixi run check`; commit
      `docs: docstrings without spec numbers, titled acceptance cases, planner test file name (F-040, F-041, F-050)`.

### Task 20: prose docs and setup exit code (F-040 prose part, F-048, F-049)

**Files:** Modify `AGENTS.md:36-40,47-48`, `CONTRIBUTING.md:7,13-22`, `README.md:36-52,158-160`,
`docs/zotero-local-api.md:37,56-61`, `docs/design-notes.md:21`, `tests/integration/README.md`,
`pixi.toml:14,22-23`, `scripts/setup.sh:18`.

- [ ] AGENTS.md:40: "A dry run (`zotpair sync`, without `--execute`) writes nothing to Zotero;
      it writes the lock and the log of the pair, and may prune old logs."
      AGENTS.md:36-37: drop the clause "and so does each private function that takes a sync decision".
      AGENTS.md:47-48: "The specification file in the repository root is personal;
      `.gitignore` excludes it."
- [ ] README.md:36-52: "There is no release tag yet.
      Until `v0.1.0` exists, install the branch:
      `uv tool install git+https://github.com/lambosaur/zotpair.git@feat/v1`"
      (same for pipx); README.md:158-160: match the Task 13 wording if quoted.
- [ ] CONTRIBUTING.md:7: "A release tag
      (none yet, see README)";
      add after line 22: "`make doctor` checks the machine and the hooks;
      `make setup` fails when a check fails."
- [ ] scripts/setup.sh:18: `bash scripts/doctor.sh` (no `|| true`).
- [ ] docs/zotero-local-api.md:37: `apply.py`; :56-61: delete the two PDF-upload open points
      (the "Checked" row at :24 stays).
      docs/design-notes.md:21 and docs/zotero-local-api.md:24: keep the branch name;
      the branch is pushed in the next step.
- [ ] tests/integration/README.md:
      add `ZOTPAIR_IT_COLLECTION` with one line on `test_dry_run_reads_real_trees`.
- [ ] pixi.toml:14: comment "Tools that change file content, the editor servers,
      and actionlint are pinned exactly."
- [ ] `git push origin archive/pdf-push` (owner decision F-049).
- [ ] `pixi run check`; commit
      `docs: dry-run wording, install without a tag, doctor exit code, local-API notes (F-040, F-048, F-049)`.

---

## At merge (owner)

- F-053: `git subtree split -P docs/review -b review/reports`
  (or `git mv` to a branch of your choice),
  then `git rm -r docs/review` on `feat/v1` and drop the `.rumdl.toml:8` exclude.
  Decide before Phase 6 whether the round-3 reports move too.
- Tag `v0.1.0` when ready; then restore the `@v0.1.0` install lines (Task 20 made them `@feat/v1`).
- Convert the live `state.json` (see "Owner steps outside the repository") before the next real sync,
  and reinstall the tool.

## Found during execution

(Filled in Phase 5: new problems go here, not in the code.)

STOP.
Approve the plan, or mark tasks to change.

## Amendments (owner review, 2026-12-13)

- **Global constraints, relaxed.**
  "No new file in `src/`, no new dependency" becomes:
  a new file or an existing library is fine when it removes more code than it adds;
  say so in the commit message.
- **Live library.**
  The owner's personal PANORAMA collection and the group PANORAMA-RBP are the test bed.
  Never delete or edit an item that is in the personal collection today.
  Adding items, trashing those added items, and `pytest -m integration` on the test group are allowed.
  The final `zotpair sync panorama --execute` is the owner's.
- **Task 0 (new, before Task 1): Python 3.13 as the floor (owner request).**
  Files: `pyproject.toml` (`requires-python = ">=3.13"`, `[tool.ruff] target-version = "py313"`,
  `[tool.mypy] python_version = "3.13"`), `pixi.toml`
  (one environment: `python = "3.13.*"` in `[dependencies]`, delete `[feature.py311]`,
  `[feature.py313]`, `[environments]`), `.github/workflows/ci.yml`
  (drop `environments: default py313` and the `pixi run -e py313 test` step),
  `CONTRIBUTING.md:30-31`, `README.md` if it names a Python version.
  Steps: edit, `pixi install`, `pixi run ruff check --fix src tests`
  (the `UP` rules may rewrite syntax for 3.13),
  `pixi run check`, commit `refactor: Python 3.13 is the floor; one pixi environment`.
  Owner note: `uv tool install` fetches 3.13 itself.
- **Phase 6, live checks.**
  After the code is final: convert the live `state.json`
  (the one-liner above, with a backup copy first),
  run `pixi run zotpair sync panorama`
  (dry run, reads only),
  and `ZOTPAIR_IT_GROUP=6786852 pixi run pytest -m integration` on the test group.
  Report both outputs in 04-result.md.
