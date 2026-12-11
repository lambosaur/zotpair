# zotpair v1, review round 2: tests

Aspect: behavioural coverage, test quality, fidelity of the fake local API.
Target: `feat/v1` at `6a8a750`.
Priority: `git diff review/pre-v1..feat/v1 -- src tests`.
Intent sources: `docs/review/2026-12-v1-round2/00-intent.md`
(cited as "intent"),
`docs/review/2026-12-v1/05-execution-ledger.md` ("ledger"), the specification ("spec"),
`docs/zotero-local-api.md` ("API facts").
I changed no file in the repository except this report.

## Method

- Baseline: `pixi run pytest tests -p no:cacheprovider`: 221 passed, 10 deselected.
- Mutation testing.
  A script copies `src/zotpair` to the scratch folder, changes one line,
  and runs the repository tests with `PYTHONPATH` set to the copy.
  A sanity mutant (raise in `Planner.run`) fails 140 tests, so the copy is the code under test.
  31 mutants on the risky paths: 25 survive the full suite (appendix).
- Scratch tests: one test per surviving mutant that matters.
  Each one passes on the real code and fails on its mutant.
  Probes: tests that check the real code on paths that no repository test reaches.
- Scratch files (outside the repository):
  `/private/tmp/claude-501/-Users-l10n-Documents-Work-Projects-misc-orga-knowledge-base-seed/b8e69abe-42ac-4e52-ac3b-d5320e5c5926/scratchpad/r2/tests/test_r2_gaps.py`
  (13 tests),
  `/private/tmp/claude-501/-Users-l10n-Documents-Work-Projects-misc-orga-knowledge-base-seed/b8e69abe-42ac-4e52-ac3b-d5320e5c5926/scratchpad/r2/tests/test_r2_probe.py`
  (5 probes),
  `/private/tmp/claude-501/-Users-l10n-Documents-Work-Projects-misc-orga-knowledge-base-seed/b8e69abe-42ac-4e52-ac3b-d5320e5c5926/scratchpad/r2/tests/mutate.sh`
  and `specs/` (the mutants).
  Command: `PYTHONPATH=$PWD pixi run pytest <file> -p no:cacheprovider -c pyproject.toml --rootdir .`
  from the repository root; add `<scratch>/mut/<mutant>:` in front of `PYTHONPATH` to run on a mutant.

## Summary

| Severity | Count |
| -------- | ----- |
| critical | 1     |
| major    | 9     |
| minor    | 3     |

Most new tests of the fix plan are good: they drive the whole sync through the fake,
and they assert the end state of both libraries.
The weak spot is the lost-answer recovery: its main test proves the outcome,
but the rules that select a copy
(journal on disk before the send, `dateAdded`, the personal side, the candidate filters)
can each be removed and all 221 tests still pass.
Two fixes of round 1 have tests that do not pin the fix: the merge rebase
(F009, ledger Task 14) and the trash of a standalone note copy (F071).
The fake makes two upload answers and one create answer easier than the documented Zotero.

No finding repeats a known item without new evidence.
Related known items are named in each entry (A1, A11, F009, F071, F097).

## Findings

### TEST-1: the key-leak test never runs the authorization flow

- Severity: critical (the gap hides a possible exposure of the write key).
- File:line: `tests/test_auth.py:105-133`; key enters at `src/zotpair/api.py:256`,
  `src/zotpair/auth.py:184-196`.
- Missing: `test_key_never_printed_or_logged` uses a key that is already stored.
  The only place where a new key arrives from Zotero
  (the `local/authorize` answer) is never under a no-leak check.
  The tests that run the authorization
  (`test_fallback_key_file_and_revoked_key`, `test_file_store_by_env`, `test_init`)
  check where the key is stored, not what is printed or logged.
- Should check: intent, "Never print or log the key"; spec 3.2 (spec line 67).
  Known: round 1 A11, fixed for the stored key only.
- Evidence: mutant `leak_authorize` adds `log.warning("authorize answer %s", result)` to
  `LocalApi.authorize`.
  Without `--verbose`, Python prints a warning to stderr.
  All 221 tests pass.
- Proposal: fix.
  Run the same no-leak scan (stdout, stderr, caplog, all pair files) over `zotpair init`
  and over a sync that asks for a new key (`local_key` removed, `authorize_answers` set).
  Use a key value that differs from `KEY`.

### TEST-2: "recorded before the send" is tested only through the error path

- Severity: major.
- File:line: `src/zotpair/apply.py:183` (journal save), `src/zotpair/apply.py:570-571`
  (pending upload save);
  tests `tests/test_recovery.py:146-189`, `tests/test_pdf_upload.py:165-197`,
  `tests/test_acceptance.py:465-482`.
- Wrong: every lost-answer test raises a Python exception
  (`ReadError`, `ConnectError`, `WriteOutcomeUnknown`).
  `sync._record_failure` then saves `state.json`, and the in-memory journal goes to disk with it.
  So the save before the send is never needed by a test.
  If zotpair itself dies during the request
  (kill, power loss, out of memory), only that early save exists.
- Should check: intent, "Lost answers": "Before each create batch, `state.json` records what is sent";
  intent "PDF push" and commit `2dd0f49` ("recorded before any write").
- Evidence: mutant `journal_save` (no save in `_journal`) and mutant `uploads_save`
  (no save after the append in `_uploads`) both survive the suite.
  Scratch tests `test_journal_on_disk_before_send`
  and `test_pending_upload_on_disk_before_attachment_create` let Zotero apply the write
  and then raise `SystemExit` (no Python error path runs).
  Real code: the next run pairs the 3 copies, and uploads the PDF into the adopted attachment.
  `journal_save`: the next run stops on 3 identity conflicts
  (title-only items); a lost note batch would be created again.
  `uploads_save`: the PDF is never uploaded.
- Proposal: fix.
  Add the two scratch tests.
  Also assert `pending_creates == []`
  after the recovery run: it kills mutant `pending_reset` (`apply.py:222`),
  which keeps stale journal entries forever.

### TEST-3: the `dateAdded` rule of note recovery is untested

- Severity: major.
- File:line: `src/zotpair/engine.py:618-626`; tests `tests/test_recovery.py:199-216`.
- Missing: every similarity test creates the copy in the same second as `sent_at`.
  No test has an older similar note.
  The direction of the comparison is not pinned either.
- Should check: intent, "Lost answers":
  "for a note similarity at least 0.8 and `dateAdded` after the send".
- Evidence: mutants `dateadded_off` (filter removed) and `dateadded_rev`
  (`<=` instead of `>=`) survive the suite.
  Scratch test `test_older_similar_note_not_adopted`: the note batch never reaches Zotero (`fail_at`);
  then a collaborator note `<p>Key idea one!</p>` with `dateAdded` 2000 arrives on the same parent.
  Real code: the note is created again, both notes cross, exit 0.
  Both mutants pair the user's note with the collaborator's note, without a base,
  and stop on a `content` conflict.
  That conflict offers only `personal` or `group`,
  so either choice overwrites one of two different notes.
- Proposal: fix.
  Add the scratch test.

### TEST-4: recovery on the personal side is untested

- Severity: major.
- File:line: `src/zotpair/engine.py:575-579` (items), `src/zotpair/engine.py:633-637` (notes);
  tests `tests/test_recovery.py:146-216`, `tests/test_acceptance.py:465-482`.
- Missing: every lost-answer test loses a group-side create.
  Creates on the personal side (collaborator items, group notes) go through the same code with the key
  order reversed.
- Should check: intent, "Lost answers" (both sides write creates); spec case 22.
- Evidence: mutants `recover_item_swap` and `recover_note_swap`
  (always build the group-side pair) survive the suite.
  Scratch tests `test_lost_personal_create_no_duplicate`
  and `test_lost_personal_note_create_no_duplicate`:
  real code pairs the copy and the next run plans 0 writes.
  `recover_item_swap`: the recovery run stops on an identity conflict.
  `recover_note_swap`: two copies of the group note in the personal library.
- Proposal: fix.
  Add the two scratch tests (or parametrize the existing lost-answer tests by side).

### TEST-5: the candidate filters of the recovery are untested

- Severity: major.
- File:line: `src/zotpair/engine.py:561-567` (items), `src/zotpair/engine.py:604-607` (notes).
- Missing: no test has two journal entries with the same content,
  or a free note that is private or already paired.
- Should check: intent, "Lost answers"; `state.json` must stay valid (round 1 finding 1, `025dcf6`).
- Evidence: mutants `recover_item_matched`, `recover_item_intree`, `recover_note_shared`,
  `recover_note_paired` survive.
  Scratch test `test_lost_batch_with_identical_items`
  (two title-only personal items with equal content, one lost batch):
  real code pairs each entry with its own copy.
  `recover_item_matched` pairs both entries with the same copy;
  `state.save` raises `ValueError: group item key … appears in two matches` at the first save of the
  apply.
  The journal stays on disk, so every later run fails the same way until someone edits `state.json`.
  The deferred refactor F118 ("matched keys are built in 4 places") touches exactly these lookups.
- Proposal: fix.
  Add the scratch test.
  A private group note with the same text
  as the lost copy (`recover_note_shared`) is a second cheap case.

### TEST-6: lost answer of a standalone note: no test, and the code creates a duplicate

- Severity: major.
- File:line: `src/zotpair/engine.py:556-590`
  (standalone notes go through `_recover_item`: exact content only);
  tests `tests/test_recovery.py:159-216` (child notes only), `tests/test_recovery.py:282-304`.
- Missing: no test loses the create of a standalone shared note.
- Should check: intent, "Lost answers": "for a note similarity at least 0.8"; intent,
  "Notes that stop sharing" treats child and standalone notes alike.
- Evidence: probe `test_standalone_note_lost_answer_edited_copy`: lost answer,
  then the group copy is edited to `<p>Key idea one!</p>`.
  The next run warns "not found after a lost answer" and creates a second standalone note:
  the group has `['<p>Key idea one!</p>', '<p>Key idea one</p>']`.
  The same scenario with a child note (`test_copy_edited_after_crash_pairs_by_similarity`) pairs the
  copy.
- Proposal: fix after an owner ruling: either standalone notes get the similarity rule,
  or the intent row says "child note" and a test pins the duplicate plus its warning.

### TEST-7: the merge rebase of ledger Task 14 is not pinned (spec case 6)

- Severity: major.
- File:line: `src/zotpair/engine.py:783-788`; tests `tests/test_acceptance.py:141-154`,
  `tests/test_merge_paths.py:123-134`.
- Missing: case 6 merges into a group item that zotpair already saw
  (it has a snapshot), so the rebase never runs.
  `test_personal_tag_crosses_in_merge_run[False]` runs it,
  but `fresh_pair` gives the same result there (a tag added on one side).
  No test merges in the personal library into an item zotpair never saw.
- Should check: spec case 6 (spec line 367), "personal library unchanged"; ledger Task 14 ruling
  ("the merged side is rebased to its current state").
  Known: F009 and round 1 A1 ("Repeat with a merge in the personal library"); this is new evidence.
- Evidence: mutants `merge_rebase_g` and `merge_rebase_p`
  (rebase removed, so `fresh_pair` runs) survive the suite.
  Scratch tests: `test_merge_into_unseen_item_leaves_personal_unchanged`
  (kept item has an extra `shared:g2` tag: the mutant writes it into the personal library);
  `test_merge_run_keeps_personal_tag_removal`
  (the user removes `shared:x` in the same interval: the mutant puts it back on the personal item,
  so the user's change is silently undone);
  `test_personal_merge_into_unseen_item_leaves_group_unchanged` (the mutant writes to the group).
  All three pass on the real code.
- Proposal: fix.
  Add the three scratch tests.

### TEST-8: "a standalone note that goes to the trash" is untested (F071)

- Severity: major.
- File:line: `src/zotpair/engine.py:836-841`; tests `tests/test_recovery.py:290-304`,
  `tests/test_policies.py:164-172`.
- Missing: the F071 fix is tested for a standalone note that loses its tag,
  and for one that leaves the tree.
  No test trashes the source note.
  No test starts a standalone note on the group side.
- Should check: intent, "Notes that stop sharing": "A shared note
  (child or standalone) that loses its tag, or goes to the trash, sends its copy to the trash."
  Known: F071 (fixed in `a2e8961`); this is new evidence.
- Evidence: mutant `standalone_trashed` (drop `source.trashed`) survives the suite.
  The copy then goes to the group review folder and stays visible to the group.
  Scratch test `test_standalone_note_trashed_copy_trashed` kills it.
- Proposal: fix.
  Add the scratch test, plus one group-side standalone note
  (crosses, then untagged: personal copy trashed).

### TEST-9: the fake accepts a second upload that documented Zotero refuses

- Severity: major (the real behaviour is unverified;
  the consequence is certain if it matches the documentation).
- File:line: `tests/fake_zotero.py:463-483`
  (`_file` checks only that `If-None-Match` is present, never answers `exists`,
  and writes `md5` into the item at registration); code that depends on it:
  `src/zotpair/api.py:337-342`, `src/zotpair/apply.py:503`, `src/zotpair/apply.py:549-557`;
  tests `tests/test_pdf_upload.py:165-183`, `tests/integration/test_real_zotero.py:115-131`.
- Wrong: `test_lost_upload_answer_keeps_pending` replaces `upload_file` with a function that raises
  before any request.
  It models "nothing reached Zotero", not a lost answer.
  The fake has no state where the file already exists.
- Should check: intent, "PDF push": "A failed upload is retried on later runs"; API facts, upload row:
  `If-None-Match: *` (web API: 412 when the attachment already has a file).
  Related known: F097 (the fake never checks `md5` or `filesize`); this point is different and new.
- Evidence: probe `test_lost_registration_answer_then_retry` adds the documented precondition to the
  fake (412 when the attachment has a file), and loses the answer to the registration (write 4).
  Each later run warns "Upload authorization of … the object changed in Zotero
  after zotpair read it … zotpair will retry at the next run" and keeps the pending upload: 3 runs,
  3 warnings, never cleared.
  The `exists` short cut cannot help: the stripped copy has a new MD5 at each run
  (two strips of one source gave `80c999d9…` and `f91b9230…`).
  Mutants `exists_upload` and `att_md5` survive the suite.
- Proposal: later, then fix.
  Extend `test_upload_url_form` on real Zotero: read the attachment back
  (is `md5` in the local API JSON?), then upload a second time and record the answer.
  Make the fake answer the same, then add a test for a lost registration answer.

### TEST-10: the fake stores created objects as sent; recovery by content hash depends on it

- Severity: major.
- File:line: `tests/fake_zotero.py:124-138` (`_complete`); `src/zotpair/engine.py:561-567`
  (`item_content_hash` of the copy against the hash sent);
  `tests/test_acceptance.py:74`; `tests/integration/test_real_zotero.py:143-146`.
- Wrong: the API facts list one checked change that Zotero makes to a new item:
  "An empty `citationKey` on a new item is accepted, and Zotero fills in a key of its own."
  The fake keeps `""`, and case 1 asserts `group.items[ga]["citationKey"] == ""`: it asserts the fake,
  not Zotero. zotpair excludes `citationKey` from the hash, so this change is safe.
  But no test reads back a copy created on real Zotero
  and compares its `item_content_hash` with the hash that zotpair sent.
  In the fake the two hashes are equal by construction,
  so the lost-answer recovery of items cannot fail there.
- Should check: intent, "Lost answers": "same content"; spec case 22; API facts line 52.
- Evidence: code read.
  `test_empty_citation_key_filled_by_zotero` reads back only `citationKey`.
- Proposal: fix.
  Integration test: build `Planner.new_item_data` for a realistic item
  (creators, `extra` with several lines, `accessDate`, `date`),
  create it in the test group, read it back, assert equal `item_content_hash`.
  Make the fake fill `citationKey` on create, and change case 1 to assert `!= "smith2024"`.

### TEST-11: the inode check of the lock is untested

- Severity: minor (a narrow race; the consequence is two runs on one pair).
- File:line: `src/zotpair/lock.py:56-63`; tests `tests/test_lock.py`.
- Missing: no test removes the lock file between `open` and `flock`.
- Should check: intent, "Lock": `flock`; spec 4.3 (one run at a time).
- Evidence: mutant `lock_inode` (never retry) survives the suite.
  Scratch test `test_lock_retries_when_file_replaced` patches `fcntl.flock` to unlink the path first;
  it asserts that the held descriptor is the file at the path.
  Real code passes; the mutant fails.
- Proposal: fix (one small test).

### TEST-12: two retry promises of the PDF push are untested

- Severity: minor.
- File:line: `src/zotpair/apply.py:476-480`
  (file address error: keep and retry),
  `src/zotpair/apply.py:578-589`
  (retry blockers); tests `tests/test_pdf_upload.py:89-92`, `tests/test_pdf_upload.py:200-220`.
- Missing: (1) the file-address error is tested at the API level only;
  no sync test checks that the warning "will retry" is true and the pending entry stays.
  The code now differs from the ledger Task 16 ruling
  ("no pending entry"),
  so a test should pin the current choice. (2) The blockers "no longer matched"
  and "group attachment trashed" have no test; only an erased attachment is tested.
- Should check: intent, "PDF push"; the warning text at `apply.py:479`.
- Evidence: mutants `stripped_apierror`, `retry_matched`, `retry_trashed_att` survive the suite.
  Scratch test `test_file_address_error_keeps_pending` kills `stripped_apierror`.
- Proposal: fix (1); skip (2) unless the blockers change.

### TEST-13: the fake merge moves no child items and no tags

- Severity: minor.
- File:line: `tests/fake_zotero.py:192-200`.
- Wrong: Zotero moves the notes, attachments and tags of the merged items to the kept item.
  The fake only adds `dc:replaces` and joins the collections.
  No test merges an item that has shared notes.
- Should check: spec case 6; intent, "Notes"; API facts line 16 (merge relations).
- Evidence: probe `test_merge_with_shared_note_faithful`
  (children and tags moved): real code plans 0 writes, the note pair holds.
  Probe `test_merge_with_shared_note_fake_merge`
  (current fake): exit 2, a `content` conflict with the group note "(removed)".
  So the code is right, but a merge-with-notes test written on the current fake would fail,
  or push a wrong fix.
- Proposal: later.
  Make `FakeZotero.merge` move children and tags, then add a merge case with a shared note.

## Positive observations

- The new tests drive `run_sync` end to end and assert the state of both fake libraries,
  not internal calls: for example `test_412_in_second_batch_keeps_first`,
  `test_stop_before_trash_keeps_note_pair`, `test_change_during_run_crosses_next_run`,
  `test_update_safe_with_replace_semantics`.
- The fake now models partial batches, lost answers after the write,
  trashed items hidden from `itemKey`, relative upload URLs and replace semantics,
  and `tests/test_fake.py` pins those behaviours.
- Merges across two matches (`test_merge_of_two_matched_*`)
  and similarity pairs without a base (`test_copy_edited_after_crash_pairs_by_similarity`) kill their
  mutants (`absorb`, `merge_owner`, `dup_live`).
- Sessions are well covered: missing file, edited options, same-second files, error during apply,
  dropped choices.
- Probe `test_lost_folder_batch_no_duplicate_folders`:
  a lost answer to the folder batch causes no duplicate (folders match by name and parent).
  No repository test covers it, but the code is right.

## Appendix: mutants

Each mutant changes one line or block.
"Killed by" names the scratch test that fails on it.

| Mutant                 | File       | Change                                              | Suite     | Killed by                                                     |
| ---------------------- | ---------- | --------------------------------------------------- | --------- | ------------------------------------------------------------- |
| `leak_authorize`       | api.py     | log the authorize answer                            | survives  | (TEST-1 proposal)                                             |
| `journal_save`         | apply.py   | no save in `_journal`                               | survives  | `test_journal_on_disk_before_send`                            |
| `pending_reset`        | apply.py   | keep old `pending_creates` in `run`                 | survives  | `test_journal_on_disk_before_send`                            |
| `uploads_save`         | apply.py   | no save after the pending upload append             | survives  | `test_pending_upload_on_disk_before_attachment_create`        |
| `dateadded_off`        | engine.py  | no `dateAdded` filter                               | survives  | `test_older_similar_note_not_adopted`                         |
| `dateadded_rev`        | engine.py  | `<=` instead of `>=`                                | survives  | `test_older_similar_note_not_adopted`                         |
| `recover_item_swap`    | engine.py  | always the group-side `ItemMatch`                   | survives  | `test_lost_personal_create_no_duplicate`                      |
| `recover_note_swap`    | engine.py  | always the group-side `KeyPair`                     | survives  | `test_lost_personal_note_create_no_duplicate`                 |
| `recover_item_matched` | engine.py  | copy may be matched already                         | survives  | `test_lost_batch_with_identical_items`                        |
| `recover_item_intree`  | engine.py  | copy may be outside the tree                        | survives  | none written                                                  |
| `recover_note_shared`  | engine.py  | copy may be a private note                          | survives  | none written                                                  |
| `recover_note_paired`  | engine.py  | copy may be paired already                          | survives  | none written                                                  |
| `standalone_trashed`   | engine.py  | trashed source not "unshared"                       | survives  | `test_standalone_note_trashed_copy_trashed`                   |
| `merge_rebase_g`       | engine.py  | no rebase of an unseen kept group item              | survives  | `test_merge_into_unseen_item_…`, `test_merge_run_keeps_…`     |
| `merge_rebase_p`       | engine.py  | no rebase of an unseen kept personal item           | survives  | `test_personal_merge_into_unseen_item_leaves_group_unchanged` |
| `merge_trashed`        | engine.py  | a trashed kept item counts                          | survives  | none (likely equivalent: same removal rule, by code reading)  |
| `att_md5`              | apply.py   | adopt an attachment that has a file                 | survives  | needs a faithful fake (TEST-9)                                |
| `exists_upload`        | api.py     | ignore `{"exists": 1}`                              | survives  | needs a faithful fake (TEST-9)                                |
| `stripped_apierror`    | apply.py   | drop the pending upload on a file-address error     | survives  | `test_file_address_error_keeps_pending`                       |
| `retry_matched`        | apply.py   | no "no longer matched" blocker                      | survives  | none written                                                  |
| `retry_trashed_att`    | apply.py   | a trashed attachment counts as live                 | survives  | none written                                                  |
| `lock_inode`           | lock.py    | never retry after the file was replaced             | survives  | `test_lock_retries_when_file_replaced`                        |
| `keystore_env`         | auth.py    | accept any `ZOTPAIR_KEY_STORE` value                | survives  | `test_unknown_key_store_refused` (low value)                  |
| `no_chunk`             | api.py     | one `itemKey` request for all keys                  | survives  | none (the fake has no key limit; the real limit is unknown)   |
| `no_recovery`          | engine.py  | no `_recover_pending`                               | 5 fail    | (case 22 alone still passes: known A2)                        |
| `merge_owner`          | engine.py  | no owner check in `_follow_merges`                  | 1 fails   | -                                                             |
| `absorb`               | engine.py  | no `_absorb_merged`                                 | 1 fails   | -                                                             |
| `dup_live`             | engine.py  | keep trashed duplicates                             | 1 fails   | -                                                             |
| `replace_notes_drop`   | engine.py  | keep note pairs of a replaced copy                  | 1 fails   | -                                                             |
| `no_onebyone`          | api.py     | no one-by-one read of trashed keys                  | 1 fails   | -                                                             |
| `note_trash_pair`      | apply.py   | keep the note pair after its trash                  | survives  | none (likely equivalent: the next run drops the pair)         |
