# silent-failure-hunter (pr-review-toolkit), full repository, 2026-12-12

Agent report, saved verbatim.
Scope: src/zotpair/ + tests/conftest.py + tests/fake_zotero.py.
Paths relative to the repository root.

## Findings

### 1. KeyRejected never reaches `last_run` (MEDIUM)

src/zotpair/sync.py:249-252 Catches `(ConflictsOpen, KeyRejected)`: logs an `error` event,
no `run_end`, no `_record_failure`.
Comment says "a rejected key is retried by run_sync",
but the retry's second KeyRejected (sync.py:441) goes through the same branch.
Net: `zotpair sync --execute` exits 4, `zotpair status` still shows the previous `last_run` ("ok").
Also the session log gets two `run_start` with no `run_end` between
(run_sync retries with the same session id).
User sees: exit 4 + "Zotero rejected the stored local key..." on stderr; `status` says last run ok.
Should see: `last_run.result == "error"` after the final KeyRejected; a `run_end` event per attempt.
Test: tests/test_auth.py:123 `test_second_401_exits_4` checks exit and message only;
no test reads `last_run` after a 401. none found for log `run_end`.

### 2. GET ReadTimeout/ReadError reported as "Zotero is not reachable... Start the Zotero app" (MEDIUM)

src/zotpair/api.py:82-94 Every `httpx.TransportError` on a GET maps to the "not reachable" message.
For `ReadTimeout` (60 s client timeout on a big library, api.py:71) or `ReadError`,
Zotero IS running and answered the connect; advice "Start the Zotero app,
check Settings > Advanced" is wrong.
The class name is in parentheses, so a careful reader can tell; the sentence still misstates.
Should see: a distinct message for connected-but-lost-or-slow reads
("Zotero accepted the connection but did not answer within 60 s; the library may be large, run
again").
Test: tests/test_api.py:60 `test_read_lost_after_connect_is_unavailable` pins `match="not reachable"`
for a ReadError: the test enshrines the misstatement.
No test for ReadTimeout (grep `Timeout` in tests/: none).

### 3. `State.load` labels an OSError "not valid" and advises restore/move away (MEDIUM)

src/zotpair/state.py:149-153 `except (ValueError, KeyError, TypeError, AttributeError, OSError)` → one
message "State file ... is not valid (...). restore it from a backup, or move it away".
For `PermissionError`/`IsADirectoryError` the file is fine; the advice
(move it away)
would lose the state. config.py:146-149
and conflicts.py:100-103 split OSError from parse errors correctly; state.py does not.
Should see: "Cannot read {path}: {exc}" for OSError,
"not valid" only for parse/schema/validate failures.
Test: tests/test_units.py:263 covers `[1, 2]` content
(AttributeError path) only; OSError on state.json: none found.

### 4. Log-dir write failure surfaces as "Internal error" (LOW-MEDIUM)

src/zotpair/sync.py:261-268 `RunLog.event` (logs.py:23-31) raises raw `OSError`;
it is not a `ZotpairError`, so a read-only/full `logs/` folder becomes "Internal error:
PermissionError: ...
Log: <path>" with a traceback in the log (which also cannot be written: suppressed at sync.py:204).
Same for `conflicts.write` OSError at sync.py:180
and `_write_file`/`write_private` OSError in auth.py.
"Internal error" means bug to the user; the cause is an environment problem.
Should see: a ConfigError-class message naming the folder and the permission problem, exit 1,
no "internal".
Test: tests/test_recovery.py:90-95 asserts the current behaviour
("Internal error: OSError: disk full") for a save failure.
So the wording is pinned, not fixed.

### 5. `_record_failure` swallows the save failure silently (LOW)

src/zotpair/sync.py:204-210 `contextlib.suppress(OSError, ValueError)` around `state.save`.
Docstring acknowledges it; the user is not told.
After it, `status` shows a stale `last_run` with no hint.
Justified as "second error never hides the first", but could append one console line
("last_run not updated: {exc}").
Test: tests/test_sessions.py:53 covers the log-event OSError branch;
the suppressed `state.save` branch: none found.

### 6. `_remember` silently keeps no version when Zotero's answer lacks one (LOW)

src/zotpair/apply.py:121-131
`info.get("version") or (info.get("data") or {}).get("version") or result.library_version`; if all
three are missing, the object simply gets no entry in `self.versions`, and a later write in the same
run sends the stale planned version → 412 "changed in Zotero after zotpair read it" (apply.py:204),
which misstates the cause (zotpair's own earlier write).
Test: none found (fake always returns `version` and `Last-Modified-Version`).

### 7. `tree.py` defaults a missing version to 0 (LOW, UNVERIFIED impact)

src/zotpair/tree.py:135 `int(obj.get("version", data.get("version", 0)))`.
A missing version means a malformed API answer; 0 is then sent as the body version on updates.
What Zotero does with version 0 on an existing key: UNVERIFIED.
Should raise ApiError on a missing version.
Test: none found.

### 8. `KeyStore.delete` swallows every `PasswordDeleteError` (LOW)

src/zotpair/auth.py:123-124 Intended for "no such password";
some backends raise `PasswordDeleteError` for other delete failures (macOS Keychain refusal) too.
Then run_sync re-authorizes and `set_password` overwrites, so the harm is bounded;
but a key that could not be deleted
and whose set then also fails yields "The OS keyring refused the key" with the delete failure
unmentioned.
Test: tests/test_auth.py:93 covers `KeyringLocked` on delete
(the other branch);
PasswordDeleteError-for-other-reasons: none found
(fake raises it only for missing key, tests/conftest.py:132).

### 9. `delete_collection` 404 logged and counted as a delete (LOW)

src/zotpair/apply.py:497-512 and api.py:301-302 `delete_collection` returns False on 404;
`_delete_folders` still adds `written_keys`, logs `delete_folder`, drops the pair.
State outcome is right; the log claims a delete that did not happen,
and the console says nothing about a folder gone before the run.
Test: tests/test_paths.py:189 `test_forced_delete_parent_with_child_no_404` is the inverse case;
404-return path: none found.

### 10. `status` prints "Conflicts file: <pair folder> (file missing)" when no file was ever named (LOW)

src/zotpair/commands.py:69-77 `folder / (session.conflicts_file or "")` → path is the pair folder;
detail "file missing" misstates (a session may exist with `conflicts_file=None`, sync.py:151).
Test: tests/test_sessions.py:174-191 cover file present and empty file; `conflicts_file=None` session:
none found.

### 11. `lock.acquire` exhausts 5 attempts with "Could not take the lock. Run again." exit 3 (LOW)

src/zotpair/lock.py:43-76 Message implies another run holds it
(exit LOCKED); the cause is a repeated remove-between-open-and-flock race.
Rare; message acceptable-ish but cause not stated.
Test: none found (grep "Could not take the lock" in tests: none).

### 12. `cli._run` `except Exception` prints no log path (LOW)

src/zotpair/cli.py:67-71 Exceptions outside `_sync_once`
(init, status, `KeyStore.delete` in run_sync:438,
`_sync_once` setup before `try` at sync.py:214-233 e.g. `State.load`, `PairLock`) reach here:
"Internal error: X: msg", traceback only with --verbose, no log written anywhere.
Acceptable as last net; noting that `State.load`'s ConfigError
before the `try` also writes no log/last_run (by design: state unreadable).
Test: tests/test_sessions.py:94, 464 cover the message format.

## Except blocks judged correct (one line each)

- src/zotpair/**init**.py:7,12: version fallback "0.0.0+unknown"; harmless.
- src/zotpair/cli.py:29 click.Abort → KeyboardInterrupt;
  cli.py:64 KeyboardInterrupt → "Interrupted." exit 1; cli.py:59 ZotpairError → "Error:
  ..." + exit code; cli.py:132,135 click.UsageError/Abort → exit 1 with click's own text.
- src/zotpair/auth.py:88,103,125 KeyringError → AuthorizationError with class name,
  message and the file-store hint.
- src/zotpair/apply.py:245 `except UnresolvedRef: continue` → followed by ApiError "cannot find the
  parent folder" when no folder is ready (bug-report wording).
  Test: none found for that raise.
- src/zotpair/config.py:146,148 and conflicts.py:100,102: YAML vs OSError split, path in message.
  Test: tests/test_units.py:263.
- src/zotpair/lock.py:31 `_describe` parse errors → "unreadable content" in the LockedError text
  and in `stale`; lock.py:50 BlockingIOError → LockedError exit 3 with holder;
  lock.py:59 FileNotFoundError race → retry; lock.py:83 suppress(FileNotFoundError) on release.
- src/zotpair/commands.py:75 ConfigError → inline "cannot read: ..." in status
  (read-only report); commands.py:91 AuthorizationError → inline in "Key:" line.
  Tests: tests/test_sessions.py:184, tests/test_auth.py:175.
- src/zotpair/paths.py:62 `except BaseException` → unlink tmp, re-raise.
  Correct cleanup.
- src/zotpair/identifiers.py:44 ValueError in URL parse → None
  (normalizer; None is the "no identifier" value).
- src/zotpair/sync.py:253 ZotpairError → `_record_failure` + re-raise;
  sync.py:257 KeyboardInterrupt → InternalError "Interrupted.
  <notes> Log: ..." exit 1 (test tests/test_sessions.py:411);
  sync.py:261 Exception → InternalError with traceback in the log, cause chained for --verbose
  (test tests/test_sessions.py:439);
  sync.py:273 prune OSError → console warning
  (test tests/test_sessions.py:140);
  sync.py:418 wraps ZotpairError with written count
  (all subclasses share `(message, exit_code)` ctor, errors.py:24);
  sync.py:426 BaseException → add_note + raise.
- src/zotpair/state.py:149: correct for parse/validate errors
  (finding 3 covers the OSError member only).
- tests/conftest.py:64 ZotpairError → exit code + "Error:" line: mirrors cli; fine for a harness.
  Note it also maps InternalError
  (a bug under test)
  to exit 1 rather than letting it propagate;
  tests asserting `== Exit.ERROR` could pass on a bug by accident.

## Fallbacks checked and judged fine

api.py:277-284 `body.get(...) or {}`
(followed by the missing-index check at 285-291);
api.py:145 `links.get("next", {}).get("url")`; apply.py:177 `a.data.get("note") or ""`;
auth.py:87 `get_password(...) or None`; model/engine `data.get("x") or ""`
(empty field semantics, model.py:67); fake_zotero.py `.get` uses are test-double leniency only.

## Not checked

engine.py logic beyond the grep of fallbacks
(1614 lines; no except blocks); tests/integration/ excluded as asked.
Zotero's behaviour on body version 0 (finding 7) UNVERIFIED.
