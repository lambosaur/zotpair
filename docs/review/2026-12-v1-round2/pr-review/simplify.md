# Round 2, simplification review

Target: `feat/v1` at `6a8a750`.
Scope: `src/zotpair/` and `tests/fake_zotero.py`,
with priority on `git diff review/pre-v1..feat/v1 -- src`.
Aspect: dead code, duplicated logic, branches that no path can reach, functions longer than needed,
state or fields that nothing reads.
Each proposal keeps the behaviour identical, except where the entry says otherwise.

Counts: 0 critical, 1 major, 19 minor (20 entries).
Proposals: 12 fix, 6 later, 2 skip.
About 30 lines can go (the fix and later entries together), most of them in `sync.py`,
`engine.py` and `api.py`.

## How this was checked

- Read all of `src/zotpair/` and `tests/fake_zotero.py`, and the round 2 diff of each file.
- Branch coverage of the 221 tests, in a scratch virtual environment
  (`coverage run --branch`), to find lines that no test reaches.
  This repository has no coverage tool.
- A trial patch with every fix and later entry that keeps the behaviour identical
  (all entries except SIMP-10, SIMP-19 (b) and SIMP-20; SIMP-1 as option (a))
  on an export of `6a8a750`, in the scratch folder: 221 passed, `ruff check` clean,
  `mypy --strict` clean.
  The script is `apply_trials.py` in the scratch folder of this review.
  No repository file was changed.

## Summary

| ID      | Severity | File:line                                                | What can go                                                         | Lines | Proposal |
| ------- | -------- | -------------------------------------------------------- | ------------------------------------------------------------------- | ----- | -------- |
| SIMP-1  | major    | `plan.py:161`, `engine.py:1361`, `apply.py:512`          | `UploadPdf.title`: written, never read; hides a change of behaviour | 2     | fix      |
| SIMP-2  | minor    | `plan.py:195`, `engine.py:437`, `:470`, `:478`, `:517`   | `DeleteFolder.pair` and the `pair` parameter of `_delete_folder`    | 2     | fix      |
| SIMP-3  | minor    | `engine.py:754-758`, `engine.py:970`                     | Two hand-written copies of `_same`                                  | 3     | fix      |
| SIMP-4  | minor    | `engine.py:501`                                          | `item.key in tree.items`: always true since round 1                 | 0     | fix      |
| SIMP-5  | minor    | `engine.py:639`                                          | The second hash of the recovered note                               | 0     | fix      |
| SIMP-6  | minor    | `engine.py:1292`                                         | A copy of `_match_with("personal", key)`                            | 0     | fix      |
| SIMP-7  | minor    | `engine.py:773`, `engine.py:784`                         | The optional `replaced` and `merged = replaced or {}`               | 1     | fix      |
| SIMP-8  | minor    | `engine.py:1395-1398`                                    | Three dict builds for the folder snapshot rule                      | 1     | later    |
| SIMP-9  | minor    | `apply.py:595-596`                                       | A guard that cannot be true                                         | 2     | later    |
| SIMP-10 | minor    | `apply.py:601-603`                                       | A copy of `_warn` without the count (not identical)                 | 2     | skip     |
| SIMP-11 | minor    | `apply.py:150-154`                                       | The note scan of `_full`, a copy of `_parent_of`                    | 1     | later    |
| SIMP-12 | minor    | `sync.py:240-247`                                        | Two identical `except` bodies                                       | 4     | fix      |
| SIMP-13 | minor    | `sync.py:166-172`, `sync.py:355-363`                     | The `conflict` log event, written in two places                     | 6     | fix      |
| SIMP-14 | minor    | `sync.py:283`, `:291`, `:302`                            | `parsed = None` and two `is not None` tests                         | 0     | later    |
| SIMP-15 | minor    | `api.py:84-101`, `api.py:127`                            | A duplicated `except` branch in `_send`; a header read twice        | 5     | fix      |
| SIMP-16 | minor    | `cli.py:28`, `cli.py:49`                                 | The unused `verbose` parameter of `_console`                        | 0     | fix      |
| SIMP-17 | minor    | `config.py:117-119`, `config.py:134-138`                 | The second read of the review folder names and the tag prefixes     | 1     | fix      |
| SIMP-18 | minor    | `auth.py:170`, `auth.py:205`                             | `pair: str = "<pair>"` defaults that no caller uses                 | 0     | later    |
| SIMP-19 | minor    | `tests/fake_zotero.py:77`, `:89`, `:206`, `:234`, `:256` | State and parameters of the fake that nothing reads                 | 2     | later    |
| SIMP-20 | minor    | `engine.py:777`, `:781`, `:848`, `:896`, `apply.py:112`  | `if match.group` guards that cannot fail                            | 0     | skip     |

## Entries

### SIMP-1: `UploadPdf.title` is never read, and the group attachment lost its title

- Severity: major (dead code that hides a change of behaviour).
- File:line: `plan.py:161` (field), `engine.py:1361` (written), `apply.py:512` (what is sent instead).
- What can go: the planner computes `title=str(att.data.get("title") or filename)`,
  and nothing reads it.
  Since commit `2dd0f49` ("PDF push: recorded before any write"),
  `_attachment` creates the group attachment item with `"title": pending.filename`.
  Before that commit it sent `action.title`.
  `PendingUpload` has no title field, so the title of the personal attachment
  (for example "Full Text PDF") is lost; the group attachment shows the file name.
  The commit message and `docs/design-notes.md` do not mention this change.
- Lines saved: 2 (the field and the engine line).
- Test: `tests/test_pdf_upload.py` (all push tests).
  No test checks the title of the group attachment.
- Proposal: fix.
  The owner decides which way: (a) keep the current behaviour:
  remove `UploadPdf.title` and the engine line,
  and say in `docs/design-notes.md` that the group attachment takes the file name as its title;
  or (b) restore the earlier behaviour: add `title: str = ""` to `PendingUpload`
  (the default keeps old state files loadable),
  send `pending.title or pending.filename`, and add a test.
  Only (a) keeps the behaviour identical.

### SIMP-2: `DeleteFolder.pair` is never read

- Severity: minor.
- File:line: `plan.py:195` (field), `engine.py:517` (written), `engine.py:478` (parameter),
  `engine.py:437`, `engine.py:470` (callers).
- What can go: the field, `pair=pair`, and the `pair` parameter of `_delete_folder`,
  which only passes it on.
  The applier drops the folder match by key (`apply.py:649-651`), not with `action.pair`.
  `_Pending.pair` stays: `_folder_conflict` needs it.
  The comment at `engine.py:510` stays true.
- Lines saved: 2, and 3 arguments.
- Test: `tests/test_recovery.py::test_stop_before_delete_keeps_folder_pair`,
  `::test_folder_conflict_delete_choice_does_not_recreate`,
  `tests/test_policies.py::test_folder_rename_move_create_delete`.
  `tests/test_guard.py:62` already builds a `DeleteFolder` without `pair`.
- Proposal: fix.
  Also reported as TYPE-2 in `types.md`.

### SIMP-3: `_same` is used in one place; two older places spell it out

- Severity: minor.
- File:line: `engine.py:74` (helper, added after round 1), `engine.py:754-758` (`_changed`),
  `engine.py:970` (`sync_fields`).
- What can go: `fields.get(k) != base.fields.get(k) and not (is_empty(...) and is_empty(...))` is
  `not _same(fields.get(k), base.fields.get(k))`, and `pv == gv or (is_empty(pv) and is_empty(gv))` is
  `_same(pv, gv)`.
- Lines saved: 3.
- Test: `tests/test_merge_paths.py::test_new_empty_field_no_false_conflict`,
  `tests/test_acceptance.py::test_fill_empty`, `tests/test_policies.py::test_delete_vs_change`,
  `tests/test_paths.py::test_accept_removal_in_delete_vs_change`.
- Proposal: fix.

### SIMP-4: a condition left over from round 1 in `_delete_folder`

- Severity: minor.
- File:line: `engine.py:501`.
- What can go: `item.key in tree.items and` in `if item.key in tree.items and self.eligible(item)`.
  In round 1, `_folder_empty_after` returned a placeholder `Item(key="(subfolder)")`
  for a non-empty subfolder, and this test filtered it out.
  Round 2 removed the placeholder; the holders now all come from `tree.items.values()`
  (`engine.py:451`), so the test is always true.
- Lines saved: 0 (one clause).
- Test: `tests/test_recovery.py::test_folder_conflict_delete_choice_does_not_recreate`,
  `tests/test_paths.py::test_kept_subfolder_not_deleted_silently`.
- Proposal: fix.

### SIMP-5: `_recover_note` hashes the chosen note twice

- Severity: minor.
- File:line: `engine.py:613` (first hash, in the search), `engine.py:639` (second hash, for `exact`).
- What can go: the second hash.
  Set `exact = chosen is not None` right after the hash search (`engine.py:616`).
  This is identical: a free note with the sent hash is always found by the first search,
  and the similarity search runs only when the first search found nothing.
- Lines saved: 0 (one hash and one long line become one short line).
- Test: `tests/test_recovery.py::test_lost_note_batch_no_duplicate` (exact),
  `::test_copy_edited_after_crash_pairs_by_similarity` (similarity, then a conflict).
- Proposal: fix.

### SIMP-6: `_identity_same` repeats `_match_with`

- Severity: minor.
- File:line: `engine.py:1292`.
- What can go: `next((m for m in self.plan.items if m.personal == p.key), None)` is
  `self._match_with("personal", p.key)` (`engine.py:548`, added in the same round).
- Lines saved: 0.
- Test: `tests/test_merge_paths.py::test_two_same_choices_one_personal_item`.
- Proposal: fix.

### SIMP-7: `_plan_match` takes an optional argument that its only caller always gives

- Severity: minor.
- File:line: `engine.py:773` (signature), `engine.py:784`
  (`merged = replaced or {}`); the only caller is `engine.py:669`.
- What can go: the default `None` and the `merged` variable.
  Use `replaced: dict[str, str]` directly.
- Lines saved: 1.
- Test: `tests/test_merge_paths.py::test_personal_tag_crosses_in_merge_run`,
  `::test_merge_of_two_matched_personal_items_keeps_state_loadable`,
  `tests/test_acceptance.py::test_group_duplicates_merged`.
- Proposal: fix.

### SIMP-8: the folder snapshot builds three dicts for the rule that items state in one line

- Severity: minor.
- File:line: `engine.py:1395-1398`.
- What can go: the three `folders` dicts.
  The result is: a folder takes its `after` state if this run wrote it or did not see it before,
  else its `before` state.
  That is the item rule at `engine.py:1390`.
  One loop over `after[side].folders` with
  `if key not in written[side] and key in before[side].folders: folder = before[side].folders[key]`
  gives the same snapshot, and shows that items and folders follow one rule.
- Lines saved: 1.
- Test: `tests/test_recovery.py::test_change_during_run_crosses_next_run` covers the item rule only.
  No test changes a folder during a run.
- Proposal: later, with a folder-during-run test.

### SIMP-9: `_retry_uploads` checks for a removal that cannot happen

- Severity: minor.
- File:line: `apply.py:595-596`.
- What can go: `if pending not in self.state.pending_uploads: continue`.
  Coverage: never runs.
  `self.retry` is a copy of `state.pending_uploads` taken in `__init__` (`apply.py:87`).
  Before `_retry_uploads`, only `_uploads` removes entries, and only its own new ones.
  A new entry has the key of a group item that this run created,
  so it is never equal to an older entry.
- Lines saved: 2.
- Test: `tests/test_pdf_upload.py::test_retry_dropped_when_attachment_removed`,
  `::test_lost_upload_answer_keeps_pending`.
- Proposal: later (cheap defensive code; low value).

### SIMP-10: `_retry_uploads` repeats `_warn` without the warning count

- Severity: minor.
- File:line: `apply.py:601-603`, `_warn` at `apply.py:465-468`.
- What can go: the two lines `self.warn(message)`
  and `self.log.event("warning", ...)` are `_warn(message, pending.personal_parent)`,
  except that `_warn` also increments `self.warnings`.
- Lines saved: 2.
- Test: `tests/test_pdf_upload.py::test_retry_dropped_when_attachment_removed`.
- Proposal: skip here: it is not identical (a dropped retry would make `last_run.result` "warnings").
  `errors.md` reports this as a behaviour issue and proposes `_warn`.

### SIMP-11: `_full` repeats the child-note scan of `_parent_of`

- Severity: minor.
- File:line: `apply.py:150-154` (`_full`), `apply.py:142-144` (`_parent_of`).
- What can go: the second scan.
  For a key that is not a top-level item,
  take the parent from `_parent_of` and read `tree.items[parent].notes[key].data`.
- Lines saved: 1.
- Test: the note update and trash tests,
  for example `tests/test_merge_paths.py::test_group_note_removed_trashes_personal_copy`.
- Proposal: later.
  CR-8 in `code-review.md` proposes one note-to-parent index for both functions;
  that fix covers this one.

### SIMP-12: two identical `except` bodies in `_sync_once`

- Severity: minor.
- File:line: `sync.py:240-247`.
- What can go: `except ConflictsOpen` and `except KeyRejected` have the same body.
  Use `except (ConflictsOpen, KeyRejected) as exc:`.
  The two classes are siblings, so the order does not matter.
  The comment at `sync.py:239` covers both.
- Lines saved: 4.
- Test: `tests/test_auth.py::test_second_401_exits_4`,
  `tests/test_acceptance.py::test_fallback_key_file_and_revoked_key`,
  the conflict stop tests in `tests/test_sessions.py`.
- Proposal: fix.

### SIMP-13: the `conflict` log event is written in two places

- Severity: minor.
- File:line: `sync.py:166-172` (inside `_write_conflicts`, run with `--execute`), `sync.py:355-363`
  (dry run, with `dry_run=True`).
- What can go: both loops.
  Log the conflicts once in `_run`, at the start of `if plan.conflicts:`,
  with `**({} if execute else {"dry_run": True})`.
  The events, their fields and their order stay the same: `_write_conflicts` logs nothing else,
  and it logged the conflicts before it wrote the file.
- Lines saved: 6.
- Test: `tests/test_sessions.py::test_dry_run_with_conflicts_logs_events_and_writes_no_file`.
  No test checks the `conflict` events of a run with `--execute`.
- Proposal: fix.

### SIMP-14: `parsed = None` in `_run`

- Severity: minor.
- File:line: `sync.py:283`, `sync.py:291`, `sync.py:302`.
- What can go: the `None` state and the two `parsed is not None` tests.
  In the "conflicts file missing" branch,
  set `parsed = conflicts.Choices(by_fingerprint={}, open_entries=[])`;
  then `if parsed.open_entries:` and `choices = parsed.by_fingerprint`.
- Lines saved: 0 (two conditions become simpler).
- Test: `tests/test_sessions.py`
  (the "conflicts file missing" test at line 78, and the open-choices tests).
- Proposal: later (small gain).

### SIMP-15: `_send` has the "not reachable" error twice; `ping` reads one header twice

- Severity: minor.
- File:line: `api.py:84-101` (`_send`), `api.py:109` and `api.py:127` (`ping`).
- What can go: the first `except` branch.
  `httpx.ConnectError` and `httpx.ConnectTimeout` are subclasses of `httpx.TransportError`,
  so one branch does the same: raise `WriteOutcomeUnknown` if `method != "GET"`
  and the error is not a connect error, else `ZoteroUnavailable`.
  In `ping`, `"zotero": version` replaces the second read of `X-Zotero-Version`.
- Lines saved: 5.
- Test: `tests/test_recovery.py::test_lost_answer_message_and_exit_4`
  (lost answer to a write), the `zot.down` test in `tests/test_acceptance.py` (connect error).
  Coverage: no test reaches `api.py:97` (a GET that fails after it connected).
- Proposal: fix.
  CR-10 in `code-review.md` notes the same repetition.

### SIMP-16: `_console(verbose)` ignores its parameter

- Severity: minor.
- File:line: `cli.py:28`, `cli.py:49`.
- What can go: the `verbose` parameter.
  Round 1 removed `Console.verbose` (F113) and left this parameter.
  `_run` still uses `verbose` for the log level.
- Lines saved: 0.
- Test: `tests/test_acceptance.py:555` and `tests/test_auth.py:119` (`--verbose`).
- Proposal: fix.

### SIMP-17: `config.parse` reads the review folder names and the tag prefixes twice

- Severity: minor.
- File:line: `config.py:106-109` and `config.py:117-119` (read to check), `config.py:134-138`
  (read again for `Config`).
- What can go: the second reads.
  Build `Config` from `names["personal"]`, `names["group"]`, and two locals for the prefixes.
  Each default then appears in one place.
- Lines saved: 1.
- Test: `tests/test_units.py::test_config_defaults_and_errors`, `::test_empty_prefix_refused`.
- Proposal: fix.

### SIMP-18: unused defaults and an unused return value in `auth.py`

- Severity: minor.
- File:line: `auth.py:170` (`authorize`), `auth.py:205` (`ensure_key`).
- What can go: the default `pair: str = "<pair>"`.
  Every caller passes `pair` (`commands.py:45`, `sync.py:376`, `auth.py:210`),
  so the message never shows `<pair>`.
  `ensure_key` also returns the key, and its only caller (`sync.py:376`) does not read it.
- Lines saved: 0.
- Test: `tests/test_auth.py`, the init tests in `tests/test_acceptance.py`.
- Proposal: later (small gain).

### SIMP-19: state and parameters of the fake that nothing reads

- Severity: minor.
- File:line: `tests/fake_zotero.py`.
  - (a) Identical behaviour: `self.requests`
    (lines 77 and 256)
    is filled on every request and never read; `top_items(live=...)`
    (line 206)
    is never called with `live=False`; `_obj(self, lib, data)` (line 234) does not use `lib`
    (9 call sites);
    `_ids` (lines 89 and 95) formats each number as a string,
    and `new_key` converts it back with `int()`.
    `itertools.count(1)` gives the same numbers.
  - (b) Not identical: at line 405,
    `parent not in store and parent not in lib.items` checks `lib.items` twice for items,
    and for collections it accepts an item key as `parentCollection`.
    `parent not in store` is shorter and stricter.
- Lines saved: 2 (a).
- Test: the whole suite (all tests use the fake).
- Proposal: later.
  Do (b) with the known F097 (the fake accepts what the real API rejects).

### SIMP-20: `if match.group` guards that cannot fail

- Severity: minor.
- File:line: `engine.py:777`, `engine.py:781`, `engine.py:848`
  (`... if match.group else ...`),
  `engine.py:896` (`keys[0] if keys else None`), `apply.py:112` (`and match.group`).
- What can go: the `else` parts.
  `State.validate` refuses an empty group list at each load and save (`state.py:219-221`),
  and every planner path keeps at least one group key
  (`_follow_merges`, `_absorb_merged`, `_identity_same`, `_record_created_item`).
- Lines saved: 0.
- Test: none reaches the `else` parts.
- Proposal: skip.
  The guards are cheap.
  A type that holds the rule (a primary key plus a list of duplicates) is known F118.

## Known items, checked again

- F116 (dropped as taste), new evidence only: `same_place` returns early
  when `not self.mirror` (`engine.py:212-213`).
  Coverage: this line never runs, because all four callers check `self.mirror` first
  (`engine.py:800`, `engine.py:805`, `engine.py:915` inside `if self.mirror and folders ...`,
  `engine.py:924`).
  No proposal; the owner dropped F116.
- Deferred #14 (`conflicts.read` "not found" message), new evidence only:
  the message is not reachable from `status` either.
  `commands.py:71` checks `path.is_file()` before it calls `count_open`.
  Only `tests/test_units.py:255` reaches `conflicts.py:94-98`.
- F111, F115, F117, F118, F120, F122, F123, F124, F126, F130: seen again
  (for example `set_folders` and `review` compute `keep_collections` with the same comprehension,
  and the planner still formats fingerprints in several places).
  No new evidence; not reported again.

## Checked and kept

- vulture `identifiers.py:140` (`Identifiers.arxiv`, 60% confidence): false positive.
  `Identifiers.values` reads it with `getattr(self, kind)` (`identifiers.py:158`),
  where `kind` comes from `ORDER`, which contains `"arxiv"` (`identifiers.py:16`).
  The callers are `compare` (`identifiers.py:166-167`) and `matching._Index`
  (`matching.py:24`, `:32`, `:41`).
  Test: `tests/test_units.py:54-56` (an arXiv URL and an `arXiv:` line in `extra` match).
- vulture `lock.py:96`, `lock.py:98` (`exc_type`, `tb`): the `__exit__` protocol needs them.
- vulture `cli.py:77`, `cli.py:86`, `cli.py:96`: click registers the commands through the decorators.
- `pdf.strip_annotations` returns the number of removed annotations.
  The applier no longer reads it
  (round 1 logged it as `annotations_removed`),
  but tests use it to check the removal
  (`tests/test_units.py:137`, `:142`; `tests/test_pdf_upload.py:125`).
  Keep.
- `logs.prune` returns the removed files; only `tests/test_units.py:148` reads it.
  Keep.
- Reachable, but no test reaches these branches.
  They are not dead code; they are listed here for the test review: `engine.py:799-810`
  (`_plan_match`: one side back in the tree since the snapshot),
  `engine.py:414-420` (a folder conflict with no live side, after a choice), `engine.py:1185-1204`
  (a note conflict, after a choice),
  `engine.py:1294-1295` (a second `same` choice for one group item), `engine.py:995-1000`
  (the note text of a new match), `apply.py:585` (a pending upload whose item is no longer matched).
