# silent-failure-hunter (pr-review-toolkit, whole branch), 2026-12-13

Agent report, saved verbatim (paths shortened).
Diff c138db6...HEAD, src and tests.

## Findings

- src/zotpair/state.py:170-173: MEDIUM: regression.
  The read `try` catches OSError only;
  `path.read_text` also raises UnicodeDecodeError on a non-UTF-8 state.json.
  Before the split, the single `except (ValueError, ...)` turned it into ConfigError.
  Now it escapes to cli.py:67: "Internal error: UnicodeDecodeError ...", exit 1,
  no advice. config.py:148 and conflicts.py:98 catch `(OSError, UnicodeDecodeError)`;
  state.py should too.
  Test: none found.
  **Fixed in 07fcd48 with a test.**
- src/zotpair/auth.py:125-129 with sync.py:436-440: LOW:
  `self.get()` inside the `except PasswordDeleteError` can itself raise AuthorizationError
  (locked keyring).
  That error replaces the refusal;
  the console line "Zotero rejected the stored key" (sync.py:440) comes after `delete()`,
  so it is never printed.
  Mitigation: the first attempt already wrote `last_run = error` with the KeyRejected text.
  Should: catch AuthorizationError from `get()` in `delete()` and raise the "remove by hand" message,
  or print the rejection line before `delete()`.
  Test: none found.
  **Deferred (ponytail-review finding 1).**
- src/zotpair/api.py:145: LOW: `raise ApiError(f"GET {path} returned an object, not a list.")` names
  no action.
  Test: none found.
- src/zotpair/apply.py:488-495: LOW: when `delete_collection` returns False (404),
  the pair is dropped and the key goes into `written_keys`, with no log event and no console line.
  Should: `log.event("warning", ...)`.
  **Deferred (ponytail-review finding 4).**
- src/zotpair/engine.py:1176-1185: LOW: wording.
  A content choice for a field the target type lacks is recorded as applied
  and the warning reads "Field X of item P changed, but item G (type) has no such field: not copied."
  It does not say the user's choice was dropped.
  Improvement over the silent branch; text could name the choice.
- src/zotpair/apply.py:195-197: LOW:
  "Zotero wrote {len(successful)} of {len(objects)} objects" does not name unchanged objects.
  Consistent with `written`.
- src/zotpair/api.py:86-90: LOW:
  "It may be busy with a large library" is a guess that fits ReadTimeout, not ReadError.
  Message still actionable.
- src/zotpair/sync.py:436-441: LOW, UNVERIFIED: the retry reuses the same log id and run number;
  with KeyRejected now through `_record_failure`, the log shows one run ending twice.
  Pre-existing numbering; the duplicate `run_end` is new.
- src/zotpair/conflicts.py:123: LOW: `options = record.options` with no fallback.
  A record with `options: []` (hand-edited) keeps every choice open forever;
  `validate()` does not check it.

## Items checked, no finding

authorize() no-terminal message with `command`
(tests/test_auth.py:50-69, :113);
KeyRejected through `_record_failure`
(test_auth.py:142-155; successful retry test_acceptance.py:495);
State.load OSError split (test_units.py:168); schema `!= SCHEMA` (test_recovery.py:231);
`_send` write-lost (test_recovery.py:156), not-reachable (test_sessions.py:95);
status "Conflicts file: none" (test_sessions.py:505); logs.Event Literal
(every call passes a literal).

## Every `except` in src after the diff

All classified correct except the two findings above
(state.py:172 UnicodeDecodeError, auth.py:125 get() inside the handler).
Full list in the agent transcript; the sites are: sync.py:200,203,242,243,246,250,254,266,418,426,436;
auth.py:86,101,125,130; config.py:146,148; paths.py:72; cli.py:29,59,64,67,122,125; identifiers.py:44;
api.py:81; state.py:172,176; lock.py:31,50,59,83; apply.py:241; conflicts.py:96,98; commands.py:74,91.

Not checked: tests/integration; `response.json()` on a 200 non-JSON body in get_json
(pre-existing, no except).
