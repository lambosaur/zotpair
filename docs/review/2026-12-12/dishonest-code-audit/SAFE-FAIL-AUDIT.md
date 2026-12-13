# Safe-fail audit: silent failures and error handling

Repository: zotpair, branch `feat/v1`, 2026-12-12.
Scope: `src/zotpair/**/*.py`, `scripts/*.sh`. Excluded: `tests/`, `docs/`, `.pixi/`, caches,
`src/zotpair.egg-info/`, `pixi.lock`, the untracked specification file.
Method: every `except`, `contextlib.suppress`, `or <default>` and `.get(..., default)` site in scope
was read in context, with its callers and its tests. No file outside this report was changed.

Summary: 0 HIGH, 2 MEDIUM, 9 LOW. The error path of this code base is unusually explicit: every
caught exception is either re-raised, turned into a `ZotpairError` with a cause-object-action message,
or printed as a `Warning:` line and logged. The two MEDIUM findings are both "a choice or a retry is
reported as done while nothing happened", on narrow paths. No empty `except`, no bare `except:`, no
fallback to a mock or stub in production code.

## MEDIUM findings

### Finding ID: SAFE-001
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
Hidden errors: on macOS, `PasswordDeleteError` wraps every `SecItemDelete` status: item not found, but also `errSecAuthFailed`, `errSecInteractionNotAllowed` (locked keychain, no UI session), `errSecUserCanceled`. The `return` treats all of them as "nothing to delete". The comment on `sync.py:438` ("raises if the keyring refuses") is then wrong for this backend. The second `_sync_once` calls `ensure_key` -> `store.get()` -> the same rejected key -> a second 401 -> `KeyRejected` reaches the CLI with the text "Run the sync again in a terminal: zotpair deletes the key and asks Zotero for a new one", which the user can repeat forever.
User impact: an infinite "run again" loop with no hint that the keychain is the cause. `status` shows "Key: stored", which hides it too.
Recommended fix: after the `except PasswordDeleteError` branch, confirm the key is gone; if `self.get()` still returns a key, raise the same `AuthorizationError` as the `KeyringError` branch (remove the entry by hand, or `ZOTPAIR_KEY_STORE=file`). Alternatively check `self.get() is None` before `delete_password` and treat `PasswordDeleteError` as fatal when the key was present.
Fix size: S
Confidence: High (backend source read; the fixture `tests/conftest.py:132` only models the not-found case, so no test covers the refused-delete case; `tests/test_auth.py:123` covers the second 401 with a working delete)

### Finding ID: SAFE-002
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
Hidden errors: reachable with `metadata_update: overwrite` when one side changed the item type (the field vanished there: `gv is None` vs a non-empty base, so `g_ch` is True) and the other side edited the field. `sync_fields` raises a `content` conflict for it (line 1157-1158); the one-sided case has `_field_missing` (line 1160-1165) and warns, the conflict case has no equivalent. After the run the snapshot records both values, so the next run sees no change on either side and never asks again.
User impact: the user resolved a conflict, the run says "Done", the conflicts file is removed, and the field they chose was never copied. Nothing in `status`, the plan or the log says so.
Recommended fix: in `_content_conflict`, when the chosen value cannot be written (`name not in target.data`), call `_field_missing(source, target, name)` (a `Warning:` line, `last_run.result = "warnings"`) instead of falling through. Same guard for `_identity_same`, which already warns correctly and can serve as the model.
Fix size: S
Confidence: Medium (path is narrow: item type change plus `overwrite`; no test covers it)

## LOW findings

- `src/zotpair/engine.py:1404-1410` (`_note_conflict`, winner present, no `removed`): `self.plan.notes.remove(pair)` runs before `parent` is looked up; if `parent is None`, the pair is dropped and no copy is created, with the choice marked applied. Unreachable today (the winner always comes from `p.notes`/`g.notes` of items in the tree), but it is a silent branch guarding a plan invariant: make it an `assert` or raise `InternalError`, so a future regression shows up instead of losing the note sync. Fix: S.
- `src/zotpair/sync.py:204-210` (`_record_failure`): `suppress(OSError)` around the error events and `suppress(OSError, ValueError)` around `state.save`. Justified ("a second error here never hides the first"), tested at `tests/test_sessions.py:53`, but the user is sent to `Log: <path>` that may lack the error event, and `last_run` may still show the previous run with no hint. Add one `console.say("Warning: ... could not be written")` per suppressed branch. Fix: S.
- `src/zotpair/sync.py:436-441` (`run_sync`): the `KeyRejected` from `_run` may carry "N objects were written before the error" (`sync.py:421-425`); the retry swallows that text. Harmless in practice (a 401 hits the first write, so N is 0), but if it ever is not 0 the user never reads it. Print `str(exc)` before the retry, or only retry when `applier.written == 0`. Fix: S.
- `src/zotpair/api.py:82-94` (`_send`): a `ReadTimeout`/`RemoteProtocolError` on a GET is reported as "Zotero is not reachable ... Start the Zotero app", which is wrong when Zotero is running but slow or crashed mid-response. The class name is in the message, so a careful reader can tell. Split: connect errors keep the current text; other transport errors on a GET say "Zotero stopped answering (ReadTimeout). Run the sync again." Test `tests/test_api.py:62` covers only the connect case. Fix: S.
- `src/zotpair/conflicts.py:127` (`options = record.options or entry.get("options") or []`): for a schema-1 state (no `options` in `ConflictRecord`), the options list is trusted from the user-editable file. An edited option passes `read()` and is then dropped by `Planner.decide()` with the message "Choice ... no longer applies; dropped" (`sync.py:330-335`), which misdescribes the cause. Only for pairs created before schema 2. Fix: when `record.options` is empty, derive the options from the conflict type (`identity` -> same/different, else personal/group) instead of the file. Fix: S.
- `src/zotpair/auth.py:60-70` (`_file_keys`): a line of `local_key` with 0 or 3+ tokens is skipped in silence. The user then sees "No local key is stored" (non-interactive, exit 4) or is asked for a key again, while the file exists and holds the key. zotpair writes this file, so corruption is rare. Raise `AuthorizationError` naming the file and line, or warn. Fix: S.
- `scripts/setup.sh:18` (`bash scripts/doctor.sh || true`): `make setup` exits 0 even when the doctor prints `FAIL pixi environment does not run zotpair`. The FAIL line is visible, so this is a status-code lie only (CI or `make setup && ...`). Either drop `|| true`, or print "setup finished; doctor reported failures, see above" when it fails. Fix: S.
- `src/zotpair/apply.py:121-131` (`_remember`) with `src/zotpair/api.py:275-276`: if a write answer has neither an object `version` nor `Last-Modified-Version`, the version is not remembered and a later write of the same object in the same run sends the planned version. Zotero then answers 412 and the user reads "the object changed in Zotero after zotpair read it", which is false. Zotero 10 always sends both, so this is a defensive-path message issue. Fix: raise `ApiError("Zotero's answer carries no version ...")` instead of skipping. Fix: S.
- `src/zotpair/state.py:149-153` (`State.load`): the catch list is wide (`ValueError, KeyError, TypeError, AttributeError, OSError`) but every one becomes a `ConfigError` that names the file and the action (restore or move away). The message embeds `str(exc)`, which for a `KeyError` reads as `is not valid ('matches')`. Cosmetic: format `f"{type(exc).__name__}: {exc}"`. Tested at `tests/test_units.py:169,263`. Fix: S.

## FALSE-POSITIVE and INTENTIONAL sites (reviewed, no change needed)

- INTENTIONAL `src/zotpair/sync.py:249-252` `except (ConflictsOpen, KeyRejected)`: logs the error event under `suppress(OSError)` and re-raises; `ConflictsOpen` records its own `last_run` at `sync.py:360`. Tested `tests/test_sessions.py:161` (missing conflicts file is a visible warning plus log event).
- INTENTIONAL `src/zotpair/sync.py:253-255` `except ZotpairError`: records failure, re-raises. `sync.py:257-260` `except KeyboardInterrupt ... from None`: becomes `InternalError("Interrupted. ... Log: <path>")`, exit 1; `tests/test_sessions.py:93,411,435`.
- INTENTIONAL `src/zotpair/sync.py:261-268` `except Exception`: the last net inside the lock. Logs the traceback to the run log, records `last_run`, re-raises `InternalError(...) from exc`; `--verbose` prints the cause. `tests/test_sessions.py:30`, `tests/test_recovery.py:95`.
- INTENTIONAL `src/zotpair/sync.py:271-274` prune `OSError` -> `Warning:` line. Tested `tests/test_sessions.py:140`. (Not written to the run log; acceptable, the log dir is the thing that failed.)
- INTENTIONAL `src/zotpair/sync.py:418-429`: re-raises with the written count; `BaseException` branch adds a note and re-raises.
- INTENTIONAL `src/zotpair/cli.py:27-30` `click.Abort` -> `KeyboardInterrupt`; `cli.py:59-71` top-level `ZotpairError`/`KeyboardInterrupt`/`Exception` -> message on stderr and exit code, traceback with `--verbose`. `tests/test_sessions.py:464`.
- FALSE-POSITIVE `src/zotpair/cli.py:138` `int(result or 0)`: `Exit` values are ints, `None` only from `--help`/`--version`; `Exit.ERROR` (1) is truthy.
- INTENTIONAL `src/zotpair/lock.py:28-32` `_describe` -> "unreadable content" (shown to the user in the lock message); `lock.py:50-55` `BlockingIOError` -> `LockedError` with holder; `lock.py:57-63` `FileNotFoundError` -> retry, then `LockedError("Run again.")`; `lock.py:83` `suppress(FileNotFoundError)` on release. `tests/test_lock.py:69`.
- INTENTIONAL `src/zotpair/state.py:158-188` `.get` defaults (`conflicts_file`, `conflicts`, `runs`, `notes`, `last_run`, `pending_creates`): schema-1 compatibility, `READABLE_SCHEMAS = (1, 2)`; `tests/test_recovery.py:231`. The comment at `state.py:188` drops `pending_uploads` (PDF push, removed) without a message; documented in code and `tests/test_units.py:178`. Acceptable: nothing could retry them.
- INTENTIONAL `src/zotpair/auth.py:86-92, 101-107` `KeyringError` -> `AuthorizationError` with class name and the `ZOTPAIR_KEY_STORE=file` hint. `auth.py:52-53` fallback to the file store when no backend: `self.reason` is set and `file_warning()` prints a `Warning:` on every run (`tests/test_auth.py:75`). `auth.py:87` `or None` normalises an empty stored key.
- FALSE-POSITIVE `src/zotpair/api.py:84-89` `WriteOutcomeUnknown` promise "zotpair finds the items and notes it created": items and notes are journaled before the send (`apply.py:168-183`), folders are re-matched by name and parent (`engine.py:378-404`), updates re-read fresh versions. The promise holds.
- INTENTIONAL `src/zotpair/api.py:196-197` `items_by_key` 404 -> `continue`: a matched key deleted for good; the planner then applies the removal rule. `api.py:301-302` `delete_collection` 404 -> `False`: already gone. `tests/test_sessions.py:264`, `tests/test_paths.py:189`.
- INTENTIONAL `src/zotpair/api.py:277-291`: every `body.get(...) or {}` is followed by the `missing` check that raises when an object has no answer at all.
- FALSE-POSITIVE `src/zotpair/apply.py:243-253` `except UnresolvedRef: continue`: a no-progress pass raises `ApiError("... This is a bug of zotpair ...")`.
- FALSE-POSITIVE `src/zotpair/apply.py:137-146` `_full` falls back to `{}`: the guard (`guard.item`) rejects any key not read for the plan before `_full` runs.
- INTENTIONAL `src/zotpair/apply.py:197` label fallback chain: message text only.
- INTENTIONAL `src/zotpair/commands.py:72-76` `ConfigError` -> `cannot read: <exc>` in the `status` line; `commands.py:89-92` `AuthorizationError` -> shown as the key status. Both surface the error text.
- INTENTIONAL `src/zotpair/config.py:144-149`, `src/zotpair/conflicts.py:98-103`: specific `YAMLError` / `OSError, UnicodeDecodeError` -> `ConfigError` naming the file. `config.py:87-120` `.get` defaults run after `_check` validated every key and type. `tests/test_units.py:263`.
- INTENTIONAL `src/zotpair/conflicts.py:128-131`: a null or invalid choice goes to `open_entries`, printed with id, type, choice and options (`sync.py:301-311`); `tests/test_units.py:136`.
- INTENTIONAL `src/zotpair/paths.py:62-64` `except BaseException`: removes the temp file and re-raises. `paths.py:21` `os.environ.get("ZOTPAIR_HOME") or DEFAULT_HOME`: an empty variable means the default.
- FALSE-POSITIVE `src/zotpair/identifiers.py:41-45` `except ValueError -> None`: `engine.py:1431-1440` prints a `Warning:` naming the item and the URL. The other `or ""`/`.get` sites in `identifiers.py` and `model.py` are parsing defaults for optional Zotero fields.
- INTENTIONAL `src/zotpair/engine.py:189, 203, 226` root fallback for a folder without a counterpart: spec behaviour; the printed plan shows the target path (`where`).
- INTENTIONAL `src/zotpair/engine.py:757-763` `_not_recovered`, `1160-1165` `_field_missing`, `1510-1514` `_identity_same`, `1434-1440` URL: each silent branch of the planner ends in `plan.warnings`, which prints, logs and sets `last_run.result = "warnings"` (`tests/test_sessions.py:298`).
- INTENTIONAL `src/zotpair/engine.py:1592-1593` `build_snapshot ... if item is None: continue`: an item deleted for good gets no snapshot entry; `_plan_match` handles a missing base explicitly (`engine.py:912-922`).
- INTENTIONAL `src/zotpair/tree.py:24-27` cycle guard in `collection_paths`, `tree.py:135` `version` default 0, `tree.py:143` child of an item outside the tree skipped: Zotero data shapes, by design.
- INTENTIONAL `src/zotpair/logs.py:25-26` unknown event -> `ValueError` (a bug surfaces); write errors propagate to `_sync_once`.
- INTENTIONAL `src/zotpair/__init__.py:5-13` version fallback `0.0.0+unknown` for a source tree without build; `pragma: no cover`.
- INTENTIONAL `scripts/doctor.sh:22` no `set -e` (the script accumulates FAIL lines and exits 1 at the end); `:65` `|| echo .git/hooks` outside a repo; `:57,76` stderr of probes hidden, each with a FAIL/WARN line that names the fix.

## Not checked

- Behaviour of keyring backends other than macOS and SecretService for SAFE-001 (Windows raises `PasswordDeleteError` only for not-found, so the finding is macOS-specific).
- `tests/integration/` against a real Zotero; the audit read production code and unit/acceptance tests only.
