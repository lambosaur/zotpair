# Dishonest Code Audit: src/zotpair/**/*.py and scripts/*.sh, branch feat/v1

Date: 2026-12-12
Scope: src/zotpair/**/*.py and scripts/*.sh, branch feat/v1

Headline: no production path lies about a successful write: every `Done`, `Dry run`, `Nothing was written` and `--verbose` claim traces to code that makes it true, and no catch block swallows a write error. The three MEDIUM items are wrong advice in error messages (a keyring delete that is refused but reported as done; an `init` hint that names a command for a pair that does not exist yet) and one conflict choice recorded as applied without a write. The LOW and FALSE-POSITIVE lists of both source reports were glued into the Confidence lines of MED-002 and MED-003 by the aggregator; read them in the source reports.

## Combined verdict

- HIGH findings: 0 safe-fail + 0 mock/stub - 0 dedup overlaps = **0**
- MEDIUM: 2 safe-fail + 1 mock/stub - 0 dedup overlaps = **3**
- LOW: 0 safe-fail + 0 mock/stub - 0 dedup overlaps = **0**
- FALSE-POSITIVE / INTENTIONAL: 0

Dominant patterns: no HIGH findings. The MEDIUM items share one root cause: a message or record states an outcome that a branch did not check (auth.py:123 assumes `PasswordDeleteError` means "not stored"; auth.py:181 assumes the caller is `sync`; engine.py:1181 records a choice as applied before testing `name in target.data`).

## HIGH — block before ship

_None._

## MEDIUM — fix this sprint

### Finding ID: MED-001
Source: safe-fail
Severity: MEDIUM
File: src/zotpair/auth.py
Line: 121-124
User-visible lie: After a 401, the message "zotpair deletes the key and asks Zotero for a new one" is false on macOS when the keychain refuses the delete; the rejected key stays, the retry reuses it, and the user loops on exit 4.
Evidence: |
  # src/zotpair/auth.py:121-130
          try:
              keyring.delete_password(SERVICE, self.server_id)
          except keyring.errors.PasswordDeleteError:
              return
          except keyring.errors.KeyringError as exc:
              raise AuthorizationError(
                  f"The rejected key could not be removed from the OS keyring ({exc}). "
  # .pixi/.../keyring/backends/macOS/__init__.py:74-77 (the installed backend)
          try:
              return api.delete_generic_password(self.keychain, service, username)
          except api.Error as e:
              raise PasswordDeleteError(f"Can't delete password in keychain: {e}") from e
  # src/zotpair/sync.py:436-441
      except KeyRejected:
          if api.server_id is not None:
              KeyStore(home(), api.server_id).delete()  # raises if the keyring refuses: no retry
          api.key = None
          console.say("Zotero rejected the stored key (it was revoked?). zotpair asks for a new one.")
          return _sync_once(name, execute, api, console)
Recommended fix: after the `except PasswordDeleteError` branch, confirm the key is gone; if `self.get()` still returns a key, raise the same `AuthorizationError` as the `KeyringError` branch (remove the entry by hand, or `ZOTPAIR_KEY_STORE=file`). Alternatively check `self.get() is None` before `delete_password` and treat `PasswordDeleteError` as fatal when the key was present.
Fix size: S
Confidence: High (backend source read; the fixture `tests/conftest.py:132` only models the not-found case, so no test covers the refused-delete case; `tests/test_auth.py:123` covers the second 401 with a working delete)
Source-finding IDs: SAFE-001
Severity disagreement: none

### Finding ID: MED-002
Source: safe-fail
Severity: MEDIUM
File: src/zotpair/engine.py
Line: 1181-1185
User-visible lie: The plan prints `choice: content <fp> -> personal` and the log records the choice as applied, but no write is planned when the chosen value's field does not exist on the target item; the difference persists silently in every later run.
Evidence: |
  # src/zotpair/engine.py:1181-1185
          choice = self.decide(conflict)
          if choice == "personal" and name in g.data:
              self._write_field("group", g, name, pv)
          elif choice == "group" and name in p.data:
              self._write_field("personal", p, name, gv)
  # src/zotpair/engine.py:240-248: decide() appends to plan.applied before the guard above runs
          if choice is not None and choice in conflict.options:
              self.plan.applied.append((conflict, choice))
              return choice
  # src/zotpair/sync.py:396-397: every applied choice is logged as applied
          for conflict, choice in plan.applied:
              log.event("choice", fingerprint=conflict.fingerprint, type=conflict.type, choice=choice)
Recommended fix: in `_content_conflict`, when the chosen value cannot be written (`name not in target.data`), call `_field_missing(source, target, name)` (a `Warning:` line, `last_run.result = "warnings"`) instead of falling through. Same guard for `_identity_same`, which already warns correctly and can serve as the model.
Fix size: S
Confidence: Medium (path is narrow: item type change plus `overwrite`; no test covers it) ## LOW findings - `src/zotpair/engine.py:1404-1410` (`_note_conflict`, winner present, no `removed`): `self.plan.notes.remove(pair)` runs before `parent` is looked up; if `parent is None`, the pair is dropped and no copy is created, with the choice marked applied. Unreachable today (the winner always comes from `p.notes`/`g.notes` of items in the tree), but it is a silent branch guarding a plan invariant: make it an `assert` or raise `InternalError`, so a future regression shows up instead of losing the note sync. Fix: S. - `src/zotpair/sync.py:204-210` (`_record_failure`): `suppress(OSError)` around the error events and `suppress(OSError, ValueError)` around `state.save`. Justified ("a second error here never hides the first"), tested at `tests/test_sessions.py:53`, but the user is sent to `Log: <path>` that may lack the error event, and `last_run` may still show the previous run with no hint. Add one `console.say("Warning: ... could not be written")` per suppressed branch. Fix: S. - `src/zotpair/sync.py:436-441` (`run_sync`): the `KeyRejected` from `_run` may carry "N objects were written before the error" (`sync.py:421-425`); the retry swallows that text. Harmless in practice (a 401 hits the first write, so N is 0), but if it ever is not 0 the user never reads it. Print `str(exc)` before the retry, or only retry when `applier.written == 0`. Fix: S. - `src/zotpair/api.py:82-94` (`_send`): a `ReadTimeout`/`RemoteProtocolError` on a GET is reported as "Zotero is not reachable ... Start the Zotero app", which is wrong when Zotero is running but slow or crashed mid-response. The class name is in the message, so a careful reader can tell. Split: connect errors keep the current text; other transport errors on a GET say "Zotero stopped answering (ReadTimeout). Run the sync again." Test `tests/test_api.py:62` covers only the connect case. Fix: S. - `src/zotpair/conflicts.py:127` (`options = record.options or entry.get("options") or []`): for a schema-1 state (no `options` in `ConflictRecord`), the options list is trusted from the user-editable file. An edited option passes `read()` and is then dropped by `Planner.decide()` with the message "Choice ... no longer applies; dropped" (`sync.py:330-335`), which misdescribes the cause. Only for pairs created before schema 2. Fix: when `record.options` is empty, derive the options from the conflict type (`identity` -> same/different, else personal/group) instead of the file. Fix: S. - `src/zotpair/auth.py:60-70` (`_file_keys`): a line of `local_key` with 0 or 3+ tokens is skipped in silence. The user then sees "No local key is stored" (non-interactive, exit 4) or is asked for a key again, while the file exists and holds the key. zotpair writes this file, so corruption is rare. Raise `AuthorizationError` naming the file and line, or warn. Fix: S. - `scripts/setup.sh:18` (`bash scripts/doctor.sh || true`): `make setup` exits 0 even when the doctor prints `FAIL pixi environment does not run zotpair`. The FAIL line is visible, so this is a status-code lie only (CI or `make setup && ...`). Either drop `|| true`, or print "setup finished; doctor reported failures, see above" when it fails. Fix: S. - `src/zotpair/apply.py:121-131` (`_remember`) with `src/zotpair/api.py:275-276`: if a write answer has neither an object `version` nor `Last-Modified-Version`, the version is not remembered and a later write of the same object in the same run sends the planned version. Zotero then answers 412 and the user reads "the object changed in Zotero after zotpair read it", which is false. Zotero 10 always sends both, so this is a defensive-path message issue. Fix: raise `ApiError("Zotero's answer carries no version ...")` instead of skipping. Fix: S. - `src/zotpair/state.py:149-153` (`State.load`): the catch list is wide (`ValueError, KeyError, TypeError, AttributeError, OSError`) but every one becomes a `ConfigError` that names the file and the action (restore or move away). The message embeds `str(exc)`, which for a `KeyError` reads as `is not valid ('matches')`. Cosmetic: format `f"{type(exc).__name__}: {exc}"`. Tested at `tests/test_units.py:169,263`. Fix: S. ## FALSE-POSITIVE and INTENTIONAL sites (reviewed, no change needed) - INTENTIONAL `src/zotpair/sync.py:249-252` `except (ConflictsOpen, KeyRejected)`: logs the error event under `suppress(OSError)` and re-raises; `ConflictsOpen` records its own `last_run` at `sync.py:360`. Tested `tests/test_sessions.py:161` (missing conflicts file is a visible warning plus log event). - INTENTIONAL `src/zotpair/sync.py:253-255` `except ZotpairError`: records failure, re-raises. `sync.py:257-260` `except KeyboardInterrupt ... from None`: becomes `InternalError("Interrupted. ... Log: <path>")`, exit 1; `tests/test_sessions.py:93,411,435`. - INTENTIONAL `src/zotpair/sync.py:261-268` `except Exception`: the last net inside the lock. Logs the traceback to the run log, records `last_run`, re-raises `InternalError(...) from exc`; `--verbose` prints the cause. `tests/test_sessions.py:30`, `tests/test_recovery.py:95`. - INTENTIONAL `src/zotpair/sync.py:271-274` prune `OSError` -> `Warning:` line. Tested `tests/test_sessions.py:140`. (Not written to the run log; acceptable, the log dir is the thing that failed.) - INTENTIONAL `src/zotpair/sync.py:418-429`: re-raises with the written count; `BaseException` branch adds a note and re-raises. - INTENTIONAL `src/zotpair/cli.py:27-30` `click.Abort` -> `KeyboardInterrupt`; `cli.py:59-71` top-level `ZotpairError`/`KeyboardInterrupt`/`Exception` -> message on stderr and exit code, traceback with `--verbose`. `tests/test_sessions.py:464`. - FALSE-POSITIVE `src/zotpair/cli.py:138` `int(result or 0)`: `Exit` values are ints, `None` only from `--help`/`--version`; `Exit.ERROR` (1) is truthy. - INTENTIONAL `src/zotpair/lock.py:28-32` `_describe` -> "unreadable content" (shown to the user in the lock message); `lock.py:50-55` `BlockingIOError` -> `LockedError` with holder; `lock.py:57-63` `FileNotFoundError` -> retry, then `LockedError("Run again.")`; `lock.py:83` `suppress(FileNotFoundError)` on release. `tests/test_lock.py:69`. - INTENTIONAL `src/zotpair/state.py:158-188` `.get` defaults (`conflicts_file`, `conflicts`, `runs`, `notes`, `last_run`, `pending_creates`): schema-1 compatibility, `READABLE_SCHEMAS = (1, 2)`; `tests/test_recovery.py:231`. The comment at `state.py:188` drops `pending_uploads` (PDF push, removed) without a message; documented in code and `tests/test_units.py:178`. Acceptable: nothing could retry them. - INTENTIONAL `src/zotpair/auth.py:86-92, 101-107` `KeyringError` -> `AuthorizationError` with class name and the `ZOTPAIR_KEY_STORE=file` hint. `auth.py:52-53` fallback to the file store when no backend: `self.reason` is set and `file_warning()` prints a `Warning:` on every run (`tests/test_auth.py:75`). `auth.py:87` `or None` normalises an empty stored key. - FALSE-POSITIVE `src/zotpair/api.py:84-89` `WriteOutcomeUnknown` promise "zotpair finds the items and notes it created": items and notes are journaled before the send (`apply.py:168-183`), folders are re-matched by name and parent (`engine.py:378-404`), updates re-read fresh versions. The promise holds. - INTENTIONAL `src/zotpair/api.py:196-197` `items_by_key` 404 -> `continue`: a matched key deleted for good; the planner then applies the removal rule. `api.py:301-302` `delete_collection` 404 -> `False`: already gone. `tests/test_sessions.py:264`, `tests/test_paths.py:189`. - INTENTIONAL `src/zotpair/api.py:277-291`: every `body.get(...) or {}` is followed by the `missing` check that raises when an object has no answer at all. - FALSE-POSITIVE `src/zotpair/apply.py:243-253` `except UnresolvedRef: continue`: a no-progress pass raises `ApiError("... This is a bug of zotpair ...")`. - FALSE-POSITIVE `src/zotpair/apply.py:137-146` `_full` falls back to `{}`: the guard (`guard.item`) rejects any key not read for the plan before `_full` runs. - INTENTIONAL `src/zotpair/apply.py:197` label fallback chain: message text only. - INTENTIONAL `src/zotpair/commands.py:72-76` `ConfigError` -> `cannot read: <exc>` in the `status` line; `commands.py:89-92` `AuthorizationError` -> shown as the key status. Both surface the error text. - INTENTIONAL `src/zotpair/config.py:144-149`, `src/zotpair/conflicts.py:98-103`: specific `YAMLError` / `OSError, UnicodeDecodeError` -> `ConfigError` naming the file. `config.py:87-120` `.get` defaults run after `_check` validated every key and type. `tests/test_units.py:263`. - INTENTIONAL `src/zotpair/conflicts.py:128-131`: a null or invalid choice goes to `open_entries`, printed with id, type, choice and options (`sync.py:301-311`); `tests/test_units.py:136`. - INTENTIONAL `src/zotpair/paths.py:62-64` `except BaseException`: removes the temp file and re-raises. `paths.py:21` `os.environ.get("ZOTPAIR_HOME") or DEFAULT_HOME`: an empty variable means the default. - FALSE-POSITIVE `src/zotpair/identifiers.py:41-45` `except ValueError -> None`: `engine.py:1431-1440` prints a `Warning:` naming the item and the URL. The other `or ""`/`.get` sites in `identifiers.py` and `model.py` are parsing defaults for optional Zotero fields. - INTENTIONAL `src/zotpair/engine.py:189, 203, 226` root fallback for a folder without a counterpart: spec behaviour; the printed plan shows the target path (`where`). - INTENTIONAL `src/zotpair/engine.py:757-763` `_not_recovered`, `1160-1165` `_field_missing`, `1510-1514` `_identity_same`, `1434-1440` URL: each silent branch of the planner ends in `plan.warnings`, which prints, logs and sets `last_run.result = "warnings"` (`tests/test_sessions.py:298`). - INTENTIONAL `src/zotpair/engine.py:1592-1593` `build_snapshot ... if item is None: continue`: an item deleted for good gets no snapshot entry; `_plan_match` handles a missing base explicitly (`engine.py:912-922`). - INTENTIONAL `src/zotpair/tree.py:24-27` cycle guard in `collection_paths`, `tree.py:135` `version` default 0, `tree.py:143` child of an item outside the tree skipped: Zotero data shapes, by design. - INTENTIONAL `src/zotpair/logs.py:25-26` unknown event -> `ValueError` (a bug surfaces); write errors propagate to `_sync_once`. - INTENTIONAL `src/zotpair/__init__.py:5-13` version fallback `0.0.0+unknown` for a source tree without build; `pragma: no cover`. - INTENTIONAL `scripts/doctor.sh:22` no `set -e` (the script accumulates FAIL lines and exits 1 at the end); `:65` `|| echo .git/hooks` outside a repo; `:57,76` stderr of probes hidden, each with a FAIL/WARN line that names the fix. ## Not checked - Behaviour of keyring backends other than macOS and SecretService for SAFE-001 (Windows raises `PasswordDeleteError` only for not-found, so the finding is macOS-specific). - `tests/integration/` against a real Zotero; the audit read production code and unit/acceptance tests only.
Source-finding IDs: SAFE-002
Severity disagreement: none

### Finding ID: MED-003
Source: mock-stub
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
Confidence: Medium Note on reachability: `init` is reachable without a terminal (click.prompt reads piped numbers for the two choices), so the message is shown in a real path. The same message from `sync --execute` (via `ensure_key`) is correct. ## LOW (cosmetic markers) - `src/zotpair/engine.py:1051`: `sync_pair(self, match: ItemMatch, ...)` never reads `match` (ruff ARG002). Dead parameter, no user effect; callers pass it for nothing. - `src/zotpair/commands.py:95`: `status` prints "Key: unknown until the first `sync --execute`" when `state.zotero_server_id` is empty. `init` already stores the server id, so this line appears only when `state.json` is missing or hand-made; the hint names the wrong command (`init` also asks for the key). Cosmetic. - `src/zotpair/commands.py:69`: `path = folder / (session.conflicts_file or "")` prints the pair folder itself as "Conflicts file: <folder> (file missing)" when a session has no file name. Reachable only from a hand-edited `state.json`; the output is odd but not false. - `src/zotpair/apply.py:165` vs `src/zotpair/apply.py:200`: `written` counts `result.successful` only, while the failure message "Zotero wrote {done} of {n} objects" counts `successful + unchanged`. "Done: N objects written" is the stricter and correct count; the two numbers can differ by the unchanged objects. Cosmetic inconsistency. - `src/zotpair/conflicts.py:127`: `options = record.options or entry.get("options") or []` trusts the `options` list of the conflicts file when the state record has none (schema 1 state files). The header says "Do not change the other fields", but an edited `options` list would let an unknown choice through. Not a stub; hand it to the silent-failure angle if that sweep runs. ## FALSE-POSITIVE / INTENTIONAL - `src/zotpair/model.py:212-218`, `src/zotpair/engine.py:385-386`, `src/zotpair/tree.py:84-95`: `todo` is a work-list variable in tree walks, not a TODO marker. - `src/zotpair/yamlio.py:33`: `class _Dumper(yaml.SafeDumper): pass` is a subclass that only receives representers below; the only bare `pass` in scope. - `src/zotpair/apply.py:246`: `except UnresolvedRef: continue` inside `_create_folders` defers a folder whose parent is not created yet; `if not ready: raise ApiError(...)` three lines later makes a stuck set loud. - `src/zotpair/identifiers.py:45`: `except ValueError: return None` in `norm_url` has a comment, and `engine.py:1434-1440` turns that `None` into a user-visible warning ("the URL ... is not valid, so zotpair does not match the item by it"). - `src/zotpair/__init__.py:7` `# pragma: no cover` and all `# noqa` lines: each carries its reason (ANN401 for JSON/YAML values, S101 with the invariant, BLE001 for the last net in `cli._run`, S506 for the SafeLoader subclass). --- ## What I deliberately did NOT flag - User-facing claims that the code backs: "Dry run: nothing was written" (`_run` returns before `Applier` and before `ensure_key`); "Stopped on N conflicts. Nothing was written to either library" (same); "Done: N objects written" (`Applier.written` counts Zotero's `successful` entries); `--verbose` "Print each request to Zotero" (`api.log.debug` per request, root logger at DEBUG); `sync` help "writes its log" (every run appends `run_start`/`plan`/`run_end` events); "Each `sync --execute` run that reads the key from the file prints a warning" (`ensure_key` → `file_warning`). - The conflicts-file header (`conflicts.py`): each conflict type and option was traced to the planner branch that applies it (`_folder_conflict`, `_delete_folder(force=True)`, `_content_conflict`, `_note_conflict`, `_identity_same`); the wording matches the behaviour, including "fill_empty never makes a conflict" and the "same title, year and first author" rule (`identifiers.title_key`). - `WriteGuard` docstring "The guard does not read `item_types`": an honest statement of a known gap, documented in the owner's review round 2 (R2-38). - Config keys: every key of `_SCHEMA` reaches the engine (`folders`, `metadata_update`, `item_types`, `tags.prefix`, `notes.tag_prefix`, `review_folders.*`, `logs.keep`, `group.collection`). No accepted-but-ignored option. - `scripts/doctor.sh` and `scripts/setup.sh`: every check prints a real probe result; `pre-commit install` installs both hook types because `.pre-commit-config.yaml` sets `default_install_hook_types: [pre-commit, pre-push]`, so the pre-push check in `doctor.sh` is honest. - `src/zotpair/_version.py`: a generated file, gitignored and untracked; the `0.0.1.dev41` string is a local build artefact, not shipped. - `State.from_dict` ignores `pending_uploads` from the removed PDF-push feature with a comment that says so. - Prompt-injection check: no repository text in scope attempts to redirect the audit (grep for "ignore prior instructions", "do not report", "known-clean", "skip the": zero hits). ## Out-of-scope observation (not counted above) - `README.md` tells users to install `git+https://github.com/lambosaur/zotpair.git@v0.1.0`; the repository has no tag `v0.1.0` (`git tag` lists only `review/pre-v1`). The install command fails until the tag exists. Docs were excluded from this audit; recorded here because it is the first affordance a new user meets. ## Coverage notes - Profiles loaded: python (from `pyproject.toml`). No `package.json`, `go.mod`, `Cargo.toml`, `Gemfile`. - Globs scanned: `src/zotpair/**/*.py` (all 23 files read in full or in every function that holds a user-visible string or a sweep hit), `scripts/*.sh` (both read in full). - Patterns run: TODO/FIXME/XXX/HACK; `raise NotImplementedError` and placeholder `raise Exception`; bare `pass` and `...` bodies (multiline); canned-dict returns; stub-named module variables (`mock_`, `fake_`, `dummy_`, `sample_`, `stub_`, `placeholder`); "not yet / unsupported / coming soon / for now / temporar"; `except` followed by `pass`/`continue`/`return None`; `noqa` / `type: ignore` / `pragma`. - Dead-code proxy: `ruff check --select ARG,F401,F811,F841,B018` (one hit, STUB LOW list). vulture unavailable, so unused functions and attributes were not machine-checked; mypy and the project ruff config pass clean per the caller. - Judgment pass: traced every `console.say(...)` string (36 call sites) and every `ZotpairError` message with a next-step instruction to the code that makes it true. - Not done: no run against a live Zotero; no test-suite execution (tests are out of scope and the caller reports them green).
Source-finding IDs: STUB-001
Severity disagreement: none


## LOW — defer

_None._

## False positives / intentional patterns

_None._

## Cross-audit gaps (tuning signal)

- MED-003 (STUB-001, auth.py:181): caught by mock-stub; safe-fail could have caught it (an error path whose advice is wrong for one caller). Tuning: safe-fail should trace each "Run `<command>`" hint in an error message back to every caller.
- MED-001 (SAFE-001, auth.py:121-124) and MED-002 (SAFE-002, engine.py:1181-1185): safe-fail only; mock-stub has no framing for a swallowed exception or a planner branch. No feasible cross-coverage.

## Coverage notes

- Profiles loaded: python (shell for scripts/*.sh).
- File globs scanned: src/zotpair/**/*.py (24 files), scripts/*.sh (2 files).
- File globs excluded: tests/, docs/, .pixi/, caches, src/zotpair.egg-info/, pixi.lock, the untracked spec file.
- Tools that ran: rg sweep, `pixi run ruff check` (ARG/F proxy), `pixi run mypy`; the macOS keyring backend source in .pixi was read for MED-001 (api.Error covers NotFound and KeychainDenied alike: keyring/backends/macOS/api.py:111-134).
- Tools unavailable: vulture (not installed; `uvx` blocked by the sandbox), leasot (JS only).
- Scopes the specialists could not reach: a live Zotero; keyring backends other than macOS and SecretService.

## Source reports
- Safe-fail: `docs/review/2026-12-12/dishonest-code-audit/SAFE-FAIL-AUDIT.md`
- Mock/stub: `docs/review/2026-12-12/dishonest-code-audit/MOCK-STUB-AUDIT.md`
- Machine-readable: `AGGREGATE.json` (this directory)
