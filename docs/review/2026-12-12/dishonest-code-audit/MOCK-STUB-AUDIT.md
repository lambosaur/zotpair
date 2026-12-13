# Mock / Stub / Placeholder Audit

Scope: `src/zotpair/**/*.py` (23 files, 5295 lines) and `scripts/*.sh` (2 files), branch `feat/v1`, read-only.
Excluded: `tests/`, `docs/`, `.pixi/`, caches, `src/zotpair.egg-info/`, `pixi.lock`, the untracked file `zotpair — specification v1.md`.
Profiles loaded: python
Tools that ran: ripgrep sweep (python profile patterns plus generic markers), `pixi run ruff check src --select ARG,F401,F811,F841,B018` as a dead-code proxy
Tools unavailable: vulture (not installed; `pip install` and `uvx` blocked), leasot (no node toolchain in scope)

## Summary

- Total suspect sites found: 11 (every line that a sweep pattern or the judgment pass opened)
- HIGH (active production code path that returns fake/canned data, throws, or is empty): 0
- MEDIUM (real code with a TODO/FIXME marker on a non-trivial concern): 1
- LOW (cosmetic TODO comments, intentional dev-only branches, etc.): 5
- FALSE-POSITIVE / INTENTIONAL (legitimate uses of these patterns): ~5 (`todo` work-list variables, one empty Dumper subclass, documented `noqa`, `pragma: no cover`, a `continue` that feeds a later `raise`)

Headline: no `NotImplementedError`, no `pass`/`...` function bodies, no TODO/FIXME/HACK markers, no stub-named variables, no canned data in any user-reachable path.
Every CLI command (`init`, `sync`, `status`) and every option (`--execute`, `--verbose`, `--version`) is wired to real behaviour.
Every "Nothing was written" / "Dry run: nothing was written" / "Done: N objects written" string was traced to the code that makes it true.
The one finding is a wrong next-step instruction in an error message, not a stub.

## HIGH (production code with placeholder behavior)

None.

## MEDIUM (TODO/FIXME on real concerns)

### Finding ID: STUB-001
Severity: MEDIUM
File: src/zotpair/auth.py
Line: 181
User-visible lie: When `zotpair init <pair>` runs without a terminal and no key is stored, the error tells the user to run `zotpair sync <pair> --execute`, but that pair does not exist yet, so the suggested command fails with "Pair not found. Create it with `zotpair init <pair>`": two messages that point at each other.
Evidence: |
  # auth.py, authorize()
  if not interactive:
      env = f"{KEY_STORE_ENV}=file " if store.uses_file else ""
      raise AuthorizationError(
          "No local key is stored, and this run has no terminal to ask for one. "
          f"Run `{env}zotpair sync {pair} --execute` once in a terminal."
      )
  # commands.py, init_pair(): the only caller that reaches this before the pair exists
  if store.get() is None:  # first the key: if Zotero refuses, nothing is written
      authorize(api, store, console.interactive, console.say, console.wait, name)
Recommended fix: Let the caller pass the command to repeat (`init_pair` passes `zotpair init {name}`, `ensure_key` passes `zotpair sync {name} --execute`), or add a `command: str` parameter to `authorize` with the sync command as default.
Fix size: S
Confidence: Medium

Note on reachability: `init` is reachable without a terminal (click.prompt reads piped numbers for the two choices), so the message is shown in a real path.
The same message from `sync --execute` (via `ensure_key`) is correct.

## LOW (cosmetic markers)

- `src/zotpair/engine.py:1051`: `sync_pair(self, match: ItemMatch, ...)` never reads `match` (ruff ARG002). Dead parameter, no user effect; callers pass it for nothing.
- `src/zotpair/commands.py:95`: `status` prints "Key: unknown until the first `sync --execute`" when `state.zotero_server_id` is empty. `init` already stores the server id, so this line appears only when `state.json` is missing or hand-made; the hint names the wrong command (`init` also asks for the key). Cosmetic.
- `src/zotpair/commands.py:69`: `path = folder / (session.conflicts_file or "")` prints the pair folder itself as "Conflicts file: <folder> (file missing)" when a session has no file name. Reachable only from a hand-edited `state.json`; the output is odd but not false.
- `src/zotpair/apply.py:165` vs `src/zotpair/apply.py:200`: `written` counts `result.successful` only, while the failure message "Zotero wrote {done} of {n} objects" counts `successful + unchanged`. "Done: N objects written" is the stricter and correct count; the two numbers can differ by the unchanged objects. Cosmetic inconsistency.
- `src/zotpair/conflicts.py:127`: `options = record.options or entry.get("options") or []` trusts the `options` list of the conflicts file when the state record has none (schema 1 state files). The header says "Do not change the other fields", but an edited `options` list would let an unknown choice through. Not a stub; hand it to the silent-failure angle if that sweep runs.

## FALSE-POSITIVE / INTENTIONAL

- `src/zotpair/model.py:212-218`, `src/zotpair/engine.py:385-386`, `src/zotpair/tree.py:84-95`: `todo` is a work-list variable in tree walks, not a TODO marker.
- `src/zotpair/yamlio.py:33`: `class _Dumper(yaml.SafeDumper): pass` is a subclass that only receives representers below; the only bare `pass` in scope.
- `src/zotpair/apply.py:246`: `except UnresolvedRef: continue` inside `_create_folders` defers a folder whose parent is not created yet; `if not ready: raise ApiError(...)` three lines later makes a stuck set loud.
- `src/zotpair/identifiers.py:45`: `except ValueError: return None` in `norm_url` has a comment, and `engine.py:1434-1440` turns that `None` into a user-visible warning ("the URL ... is not valid, so zotpair does not match the item by it").
- `src/zotpair/__init__.py:7` `# pragma: no cover` and all `# noqa` lines: each carries its reason (ANN401 for JSON/YAML values, S101 with the invariant, BLE001 for the last net in `cli._run`, S506 for the SafeLoader subclass).

---

## What I deliberately did NOT flag

- User-facing claims that the code backs: "Dry run: nothing was written" (`_run` returns before `Applier` and before `ensure_key`); "Stopped on N conflicts. Nothing was written to either library" (same); "Done: N objects written" (`Applier.written` counts Zotero's `successful` entries); `--verbose` "Print each request to Zotero" (`api.log.debug` per request, root logger at DEBUG); `sync` help "writes its log" (every run appends `run_start`/`plan`/`run_end` events); "Each `sync --execute` run that reads the key from the file prints a warning" (`ensure_key` → `file_warning`).
- The conflicts-file header (`conflicts.py`): each conflict type and option was traced to the planner branch that applies it (`_folder_conflict`, `_delete_folder(force=True)`, `_content_conflict`, `_note_conflict`, `_identity_same`); the wording matches the behaviour, including "fill_empty never makes a conflict" and the "same title, year and first author" rule (`identifiers.title_key`).
- `WriteGuard` docstring "The guard does not read `item_types`": an honest statement of a known gap, documented in the owner's review round 2 (R2-38).
- Config keys: every key of `_SCHEMA` reaches the engine (`folders`, `metadata_update`, `item_types`, `tags.prefix`, `notes.tag_prefix`, `review_folders.*`, `logs.keep`, `group.collection`). No accepted-but-ignored option.
- `scripts/doctor.sh` and `scripts/setup.sh`: every check prints a real probe result; `pre-commit install` installs both hook types because `.pre-commit-config.yaml` sets `default_install_hook_types: [pre-commit, pre-push]`, so the pre-push check in `doctor.sh` is honest.
- `src/zotpair/_version.py`: a generated file, gitignored and untracked; the `0.0.1.dev41` string is a local build artefact, not shipped.
- `State.from_dict` ignores `pending_uploads` from the removed PDF-push feature with a comment that says so.
- Prompt-injection check: no repository text in scope attempts to redirect the audit (grep for "ignore prior instructions", "do not report", "known-clean", "skip the": zero hits).

## Out-of-scope observation (not counted above)

- `README.md` tells users to install `git+https://github.com/lambosaur/zotpair.git@v0.1.0`; the repository has no tag `v0.1.0` (`git tag` lists only `review/pre-v1`). The install command fails until the tag exists. Docs were excluded from this audit; recorded here because it is the first affordance a new user meets.

## Coverage notes

- Profiles loaded: python (from `pyproject.toml`). No `package.json`, `go.mod`, `Cargo.toml`, `Gemfile`.
- Globs scanned: `src/zotpair/**/*.py` (all 23 files read in full or in every function that holds a user-visible string or a sweep hit), `scripts/*.sh` (both read in full).
- Patterns run: TODO/FIXME/XXX/HACK; `raise NotImplementedError` and placeholder `raise Exception`; bare `pass` and `...` bodies (multiline); canned-dict returns; stub-named module variables (`mock_`, `fake_`, `dummy_`, `sample_`, `stub_`, `placeholder`); "not yet / unsupported / coming soon / for now / temporar"; `except` followed by `pass`/`continue`/`return None`; `noqa` / `type: ignore` / `pragma`.
- Dead-code proxy: `ruff check --select ARG,F401,F811,F841,B018` (one hit, STUB LOW list). vulture unavailable, so unused functions and attributes were not machine-checked; mypy and the project ruff config pass clean per the caller.
- Judgment pass: traced every `console.say(...)` string (36 call sites) and every `ZotpairError` message with a next-step instruction to the code that makes it true.
- Not done: no run against a live Zotero; no test-suite execution (tests are out of scope and the caller reports them green).
