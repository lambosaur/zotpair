# zotpair v1 review fixes: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the 95 findings with Decision = `fix` in `docs/review/2026-12-v1/03-findings.md`,
without changing the behaviour the owner approved.

**Architecture:** Same modules and layers (planner reads, applier writes, guard checks).
Most fixes are local.
Five changes cross modules: the lock uses `fcntl.flock`, updates send full objects,
pairs are dropped only after their write, partial batch results are recorded,
and lost creates are recovered by content.

**Tech Stack:** Python 3.11+, httpx, click, keyring, pikepdf, pyyaml;
pytest against `tests/fake_zotero.py`; pixi.

**Spec:** `zotpair — specification v1.md`
(repository root, untracked, never commit it),
and `docs/review/2026-12-v1/03-findings.md` (each task names its rows).
Approved owner decisions that no task may undo: PDF push off by default;
a new match in different folders goes to the folders of both sides;
merges via `dc:replaces` on the kept item; a different URL does not block matching;
personal duplicates are warned and not pushed; notes are trashed, never deleted.

## Global Constraints

- Python `>=3.11`; run-time dependencies stay `click`, `httpx`, `keyring`, `pikepdf`, `pyyaml`
  (no new one).
- Requests go to `http://localhost:23119/api/` only; the key is never printed,
  logged or sent elsewhere.
- Exit codes: 0 ok, 1 error, 2 conflicts, 3 locked, 4 Zotero not reachable / authorization,
  5 collection or group missing.
- Folders of `$ZOTPAIR_HOME` mode `0700`, files `0600`; `state.json` written atomically.
- At most 50 objects per write; zotpair never deletes an item.
- Each task: failing test first, then the fix, then `pixi run check` green,
  then one commit on `feat/v1`.
  Stop the plan if `pixi run check` fails after a task.
- Characterization tasks (2 to 4) add tests for paths that work today.
  If one of their tests fails, do not fix code in that task:
  mark it `@pytest.mark.xfail(strict=True, reason="F0xx: <cause>")` and report it.
- Docs that a task makes wrong are updated in the same task.

## Decisions taken in this plan

The owner confirmed these choices on 2026-12-03.

- **Lock:** `state.lock` is held with `fcntl.flock`
  (Linux and macOS; not for network drives);
  a dead run frees it, so no stale-lock race and no PID reuse problem (F012, F013, F080).
- **Updates:** each update sends the full object as read, with the changes applied,
  so the result is the same with PATCH or replace semantics (F008).
- **Recovery journal:** before each create batch, `state.json` records what is sent
  (source key, parent, hash of the sent content, time).
  After a lost answer, the next run pairs the copy whose content equals what was sent,
  among the unpaired objects under the same matched parent (notes)
  or with the same field hash (items).
  If the copy was edited meanwhile,
  it takes the most similar unpaired note created after the journal time
  (similarity at least 0.8); else it creates again and warns.
  Once paired, the normal rules carry later edits of either side (F005, F006).
- **Failed PDF uploads:** recorded in `state.json`
  (`pending_uploads`, state schema 2) and tried again on the next runs (F037, F038).
- **Key store for jobs without a desktop session:** `ZOTPAIR_KEY_STORE=file` puts the key in
  `local_key`; the file holds one line per Zotero database (F014, F015, F041).
- **Standalone notes:** like attached notes, the `shared:` tag decides:
  when the source loses the tag or goes to the trash, the copy goes to the trash directly.
  A standalone note moved out of the tree still sends its copy to the review folder (F071).
- **Missing conflicts file:** the session restarts and the conflicts are built again
  (nothing was applied) (F045).

## Review Focus

- Non-ASCII titles and file names
  (accents, CJK, spaces)
  in PDFs and in the conflicts file must round-trip: Task 16 and Task 22 each add one test.
- Two runs started in the same second must not overwrite each other's conflicts file:
  Task 22 adds the test.
- A group where you have no file-edit right
  (upload answers 403) must warn, keep metadata, and retry later: Task 16 adds the test.
- An item in a tree folder and in the review folder at the same time stays in the tree:
  Task 2 adds the test.
- Zotero quitting between two batches must leave `state.json` with the first batch:
  Task 9 adds the test.

---

### Task 1: Fake local API parity

Rows: test infrastructure for F005, F006, F007, F011, F020, F044.

**Files:**

- Modify: `tests/fake_zotero.py`
- Test: `tests/test_fake.py` (new)

**Interfaces:**

- Produces on `FakeZotero`:
  - `reject: Callable[[str, int, dict[str, Any]], int | None] | None`:
    called per object of a write as `(prefix, index, obj)`; a returned code fails that object only.
  - Per-object failures no longer block the other objects of the batch
    (web API semantics), for version checks too.
  - `relative_upload_url: bool = False`: upload phase 1 returns `/api/local/uploads/<key>`.
  - `local_api_enabled: bool = True`: when False, `GET /api/` returns 403.
  - `upload_status: int = 201`: status of the upload POST.
  - `GET {prefix}/items/{key}/children` (with `includeTrashed`), and `GET itemTypes`
    (list of `{"itemType", "localized"}` for the types of `TYPE_FIELDS` plus `note`, `attachment`).
- [ ] **Step 1: Write tests** `test_partial_batch_applies_others`, `test_relative_upload_url`,
      `test_children_endpoint`, `test_item_types_endpoint`,
      `test_local_api_disabled` against the fake through `httpx`
      (no zotpair code),
      asserting the status codes and that a rejected object at index 1 leaves objects 0 and 2 stored.
- [ ] **Step 2: Run** `pixi run pytest tests/test_fake.py -q`; expected: FAIL.
- [ ] **Step 3: Implement** the attributes and endpoints above in `FakeZotero`.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS (all existing tests unchanged).
- [ ] **Step 5: Commit**
      `git commit -m "Fake local API: partial batches, children, item types, upload URL and 403 modes"`.

### Task 2: Characterization: folder and item paths

Rows: F048, F051, F055, F056, F096.

**Files:**

- Test: `tests/test_paths.py` (new)
- [ ] **Step 1: Write tests** (each one runs `env.sync()` against the fake and asserts the libraries):
  - `test_move_group_to_personal`: a group move reaches the personal item (F048).
  - `test_nested_new_folders`: `models/a/b` created in one run, parents first (F051).
  - `test_group_rename_and_move_reach_personal`, `test_folder_conflict_two_renames`
    (exit 2, type `folder`),
    `test_new_folder_matched_by_name`, `test_folder_deleted_on_both_sides`
    (pair dropped, no write) (F055).
  - `test_identity_different_creates_both`, `test_accept_removal_in_delete_vs_change`,
    `test_group_item_erased_directly`, `test_item_back_from_group_review`,
    `test_new_item_put_in_review_is_ignored`, `test_two_personal_items_one_doi_warns` (F056).
  - `test_item_in_tree_and_review_stays_in_tree` (Review Focus).
  - `test_personal_shared_tag_removal_crosses` (F096).
- [ ] **Step 2: Run** `pixi run pytest tests/test_paths.py -q`; expected: PASS,
      or xfail per Global Constraints.
- [ ] **Step 3: Run** `pixi run check`; expected: PASS.
- [ ] **Step 4: Commit** `git commit -m "Tests: folder and item paths of the planner"`.

### Task 3: Characterization: notes, fields and tags

Rows: F050.

**Files:**

- Test: `tests/test_merge_paths.py` (new)
- [ ] **Step 1: Write tests:** `test_group_note_edit_reaches_personal`,
      `test_group_note_removed_trashes_personal_copy`, `test_note_content_conflict_both_edited`
      (exit 2, type `content`),
      `test_fill_empty_personal_to_group`, `test_overwrite_personal_to_group`,
      `test_extra_with_citation_key_on_update`
      (target keeps its `Citation Key:` line),
      `test_content_choice_group`, `test_standalone_attachment_never_crosses`,
      `test_standalone_note_edit_crosses`.
- [ ] **Step 2: Run** `pixi run pytest tests/test_merge_paths.py -q`; expected: PASS,
      or xfail per Global Constraints.
- [ ] **Step 3: Run** `pixi run check`; expected: PASS.
- [ ] **Step 4: Commit** `git commit -m "Tests: note, field and tag merge paths"`.

### Task 4: Characterization: write guard and API error mapping

Rows: F017, F059.

**Files:**

- Test: `tests/test_guard.py` (new), `tests/test_api.py` (new)
- [ ] **Step 1: Write tests:**
  - `test_guard_refuses_folder_outside_tree`, `test_guard_refuses_membership_change_outside_tree`,
    `test_apply_refuses_to_delete_root_or_review`
    (WriteGuard and Applier units with a built `Tree`) (F017).
  - `test_412_on_request`, `test_other_write_status_is_api_error`, `test_failed_code_other_than_412`,
    `test_ping_without_server_id`, `test_read_500_is_api_error`, `test_missing_group_exits_5` (F059).
- [ ] **Step 2: Run** `pixi run pytest tests/test_guard.py tests/test_api.py -q`; expected: PASS,
      or xfail per Global Constraints.
- [ ] **Step 3: Run** `pixi run check`; expected: PASS.
- [ ] **Step 4: Commit** `git commit -m "Tests: write guard refusals and API error mapping"`.

### Task 5: No proxy for the local API

Rows: F001.

**Files:**

- Modify: `src/zotpair/api.py:70-71`
- Test: `tests/test_api.py`
- [ ] **Step 1: Write test** `test_client_ignores_proxy_env(monkeypatch)`: set `HTTP_PROXY`,
      `HTTPS_PROXY`, `ALL_PROXY` to `http://proxy.invalid:9`; `LocalApi().client.trust_env is False`.
- [ ] **Step 2: Run** it; expected: FAIL.
- [ ] **Step 3: Implement:** build the default client with `trust_env=False`.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Local API client ignores proxy settings (F001)"`.

### Task 6: Lock with flock

Rows: F012, F013, F080.

**Files:**

- Modify: `src/zotpair/lock.py`
- Test: `tests/test_lock.py` (new), `tests/test_acceptance.py` (case 17)

**Interfaces:**

- Produces: `PairLock(path)` with the same `acquire()`, `release()`,
  context manager and `stale: str | None`.
  `acquire` opens or creates the file, takes `fcntl.flock(fd, LOCK_EX | LOCK_NB)`,
  checks that `os.fstat(fd).st_ino == os.stat(path).st_ino`
  (else retry),
  sets `stale` when the file held content from an earlier run,
  then writes its own `{"pid", "started"}`.
  `release` unlinks the path, then closes the descriptor.
- [ ] **Step 1: Write tests:** `test_second_process_gets_locked`
      (a `subprocess` holds the lock; `acquire` raises `LockedError`),
      `test_killed_holder_frees_lock`
      (kill -9 the holder; `acquire` succeeds and `stale` mentions the old pid),
      `test_empty_lock_file_is_not_a_race`
      (an empty file held by another process still blocks), `test_release_only_removes_own_lock`.
      Rewrite case 17 to use a real second process.
- [ ] **Step 2: Run** `pixi run pytest tests/test_lock.py -q`; expected: FAIL.
- [ ] **Step 3: Implement** `PairLock` with `flock` as above; delete `_running`.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Lock the pair with flock (F012, F013, F080)"`.

### Task 7: Key storage, messages and jobs without a desktop session

Rows: F014, F015, F041, F054, F058.

**Files:**

- Modify: `src/zotpair/auth.py`, `src/zotpair/sync.py:320-329`, `README.md` (Scheduling)
- Test: `tests/test_auth.py` (new), `tests/conftest.py` (in-memory keyring backend)

**Interfaces:**

- Produces:
  - `ZOTPAIR_KEY_STORE` environment variable: `keyring` (default) or `file`.
  - `KeyStore.get() -> str | None` raises `AuthorizationError` naming the keyring error
    when the keyring fails (locked, no D-Bus); it returns None only when no key is stored.
  - `local_key` format: one line `<server_id> <key>` per database;
    a single token without a space is read as the key of the current server.
  - `KeyStore.delete()` raises `AuthorizationError` if the keyring delete fails;
    `run_sync` then does not retry.
  - Warnings say "the key is in <location>" only when the file is used.
- [ ] **Step 1: Write tests:** `test_locked_keyring_message`, `test_file_store_by_env`,
      `test_old_fallback_file_with_working_keyring_not_reported_as_no_backend`,
      `test_two_databases_in_fallback_file`, `test_single_token_file_migrates`,
      `test_failed_delete_stops_retry`, `test_keyring_round_trip`
      (in-memory backend)
      (F058), `test_authorize_429_and_200_without_key`, `test_second_401_exits_4`,
      `test_key_never_printed_or_logged`
      (run `--execute --verbose`; the key string is absent from output, `logs/*.jsonl`,
      `state.json` and the conflicts file) (F054).
- [ ] **Step 2: Run** `pixi run pytest tests/test_auth.py -q`; expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above; README Scheduling:
      run the first `--execute` and the job with `ZOTPAIR_KEY_STORE=file`.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit**
      `git commit -m "Key storage: true messages, file store for jobs, one key per database (F014, F015, F041)"`.

### Task 8: Drop pairs only after their write

Rows: F004, F010, F068.

**Files:**

- Modify: `src/zotpair/plan.py` (TrashNote, DeleteFolder, CreateFolder),
  `src/zotpair/engine.py:416-417`, `:453-478`, `:853`, `:883`, `:942-944`,
  `src/zotpair/apply.py:120-125`, `src/zotpair/sync.py:161-178`, `:308-313`
- Test: `tests/test_recovery.py` (new)

**Interfaces:**

- Produces: `TrashNote.pair: KeyPair | None`, `DeleteFolder.pair: KeyPair | None`,
  `CreateFolder.replaces: KeyPair | None`.
  The planner keeps these pairs in `plan.notes` / `plan.folders`;
  the applier removes `action.pair` after the trash or delete write,
  and `action.replaces` when the new folder exists.
  Pairs whose objects are gone on both sides are still dropped at plan time (no write).
- [ ] **Step 1: Write tests:** `test_stop_before_trash_keeps_note_pair`
      (412 in phase 3; next run trashes, does not re-create),
      `test_stop_before_delete_keeps_folder_pair`,
      `test_folder_conflict_delete_choice_does_not_recreate` (F010),
      `test_conflicts_file_deleted_after_state_save`
      (make `State.save` fail; the conflicts file still exists) (F068).
- [ ] **Step 2: Run** `pixi run pytest tests/test_recovery.py -q`; expected: FAIL.
- [ ] **Step 3: Implement** the fields and the removal points; in `sync.py`,
      delete the old conflicts file after `state.save`.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit**
      `git commit -m "Drop note and folder pairs only after their write (F004, F010, F068)"`.

### Task 9: Record partial batch results

Rows: F005, F039, F053, F090.

**Files:**

- Modify: `src/zotpair/api.py:54-60`, `:219-254`,
  `src/zotpair/apply.py:108-115` and every caller of `_post`
- Test: `tests/test_recovery.py`, `tests/test_acceptance.py` (case 20)

**Interfaces:**

- Produces: `WriteResult.failed: dict[int, dict[str, Any]]`;
  `post_objects` returns per-object failures instead of raising,
  and raises `ApiError` when an index is in none of `successful`, `unchanged`, `failed`.
  `Applier._post(side, kind, objects, create) -> WriteResult`;
  each caller records the `successful` indices, saves state,
  then calls `Applier._raise_failed(kind, objects, result)`, which raises `PreconditionFailed`
  (code 412) or `ApiError` with "Zotero wrote N of M objects of this batch; zotpair recorded them."
  `written` counts `successful` only.
- [ ] **Step 1: Write tests:** `test_partial_create_batch_is_recorded`
      (fake `reject` index 1 of 3; exit 1; `state.json` has 2 matches;
      next run creates only the third), `test_unknown_index_is_api_error`,
      `test_unchanged_not_counted_as_written`, `test_zotero_quits_between_batches`
      (Review Focus),
      case 20: the 412 hits the second batch and the first batch stays in `state.json` (F053).
- [ ] **Step 2: Run** the new tests; expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit**
      `git commit -m "Record partial batch results; true written count (F005, F039, F053, F090)"`.

### Task 10: Lost answers and the recovery journal

Rows: F006.

**Files:**

- Modify: `src/zotpair/api.py:78-87`, `src/zotpair/errors.py`, `src/zotpair/state.py`
  (schema 2),
  `src/zotpair/apply.py` (create phases), `src/zotpair/engine.py` (unmatched items, `sync_notes`)
- Test: `tests/test_recovery.py`, `tests/test_acceptance.py` (case 22)

**Interfaces:**

- Produces:
  - `errors.WriteOutcomeUnknown(ZoteroUnavailable)`: raised for `httpx.ReadError`, `ReadTimeout`,
    `RemoteProtocolError` on a POST or DELETE; message: "zotpair lost the answer to a write;
    Zotero may have applied it.
    Run the sync again: zotpair finds the copies it created."
    `_send` gets `write: bool`.
  - `state.PendingCreate(side: str, kind: str, source: str, parent: str | None, content_hash: str, sent_at: str)`;
    `State.pending_creates: list[PendingCreate]`; `SCHEMA = 2`; `from_dict` reads schema 1 (empty
    lists) and 2.
  - The applier appends one `PendingCreate` per object and saves `state.json`
    before each create batch, and removes the entries of the objects Zotero confirmed.
  - `Planner.content_hash(item_or_note) -> str`: sha256 of the sent content
    (notes: text and prefixed tags; items: non-empty `fields_of` as sorted JSON).
  - Recovery, before planning creates: for each pending entry,
    the target side is searched among unpaired notes under the counterpart of `parent` (notes)
    or unpaired items (items, by hash lookup).
    Equal `content_hash`: pair, no write.
    Otherwise, for notes: the unpaired note under that parent with `dateAdded >= sent_at`
    and the highest `difflib.SequenceMatcher` ratio of plain text, if the ratio is at least 0.8: pair.
    Otherwise: plan the create again and add a warning naming the source.
    The entry is then removed.
  - Paired objects get no snapshot entry, so the next run treats them as a new pair
    (text differences become a content conflict, never a silent overwrite).
- [ ] **Step 1: Write tests:** `test_lost_answer_message_and_exit_4`,
      `test_lost_note_batch_no_duplicate`, `test_lost_title_only_items_no_duplicate`
      (60 title-only items, answer of batch 1 lost; next run: 60 group items),
      `test_source_note_edited_after_crash_pairs_and_updates`,
      `test_copy_edited_after_crash_pairs_by_similarity`,
      `test_no_similar_copy_creates_again_and_warns`, `test_journal_entries_removed_after_success`,
      `test_state_schema_1_loads`.
- [ ] **Step 2: Run** them; expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit**
      `git commit -m "Lost write answers: honest message, recovery journal (F006)"`.

### Task 11: Child notes of items read by key

Rows: F007, F029, F071.

**Files:**

- Modify: `src/zotpair/api.py` (new `children`), `src/zotpair/tree.py:119-149`,
  `src/zotpair/engine.py:650-665`
- Test: `tests/test_recovery.py`

**Interfaces:**

- Produces: `LocalApi.children(lib: Library, key: str) -> list[dict[str, Any]]`
  (`GET {prefix}/items/{key}/children?includeTrashed=1`);
  `read_tree` calls it for each matched item read by key.
  `Planner.create(side, source, replaces)` drops the note pairs whose `other(side)` key is a note of
  `source`.
  A matched standalone note whose source loses its `shared:` tag
  or goes to the trash gets `TrashNote` on its copy
  (not `ReviewItem`); moved out of the tree, it still goes to the review folder (F071).
- [ ] **Step 1: Write tests:** `test_restore_keeps_live_shared_notes`
      (both configurations: whole group library and `group.collection`),
      `test_recreated_copy_has_no_stale_note_conflict`, `test_standalone_note_untagged_copy_trashed`,
      `test_standalone_note_moved_out_copy_reviewed`.
- [ ] **Step 2: Run** them; expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit**
      `git commit -m "Child notes of items read by key; standalone note copies trashed (F007, F029, F071)"`.

### Task 12: Privacy and write guard

Rows: F002, F003, F021, F022.

**Files:**

- Modify: `src/zotpair/engine.py`
  (`restore`, `_folder_empty_after`, `_delete_folder`),
  `src/zotpair/guard.py`, `src/zotpair/apply.py:228-290`, `src/zotpair/sync.py:291`
- Test: `tests/test_guard.py`, `tests/test_policies.py`

**Interfaces:**

- Produces:
  - `WriteGuard(cfg: Config, trees, matches)`: expected prefixes from `cfg`
    (`users/0`, `groups/<cfg.group_id>`);
    item writes only to top-level items that are not attachments or annotations
    (in the tree, in a review folder, or matched),
    to shared or paired notes, and to objects created in this run.
  - `restore()`: when the copy to bring back is not eligible
    (for example a standalone note without the shared tag),
    it does not write to it; it drops the match and plans `create(other side's copy)` instead.
  - A forced folder delete detaches only items that cross;
    other items keep their folder until Zotero deletes it.
  - `Applier` refuses `fields` or note `data` that contain `key`, `version`, `collections`, `deleted`,
    `parentItem`, `tags`, `relations` or `itemType` (`WriteGuardError`).
- [ ] **Step 1: Write tests:** `test_private_note_text_never_reaches_group_on_restore`,
      `test_forced_delete_never_writes_personal_attachments`, `test_guard_refuses_attachment_update`,
      `test_guard_refuses_unshared_note_update`, `test_guard_library_mismatch_refused`,
      `test_reserved_field_in_update_refused`.
- [ ] **Step 2: Run** them; expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above;
      update the `WriteGuard(...)` calls of `tests/test_guard.py` (Task 4) to the new signature.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit**
      `git commit -m "Privacy and write guard: eligibility on restore, strict item rules (F002, F003, F021, F022)"`.

### Task 13: Full-object updates and version tracking

Rows: F008, F025.

**Files:**

- Modify: `src/zotpair/apply.py`, `tests/fake_zotero.py` (option `replace_on_update: bool`)
- Test: `tests/test_recovery.py`

**Interfaces:**

- Produces: every update object is `{**data_as_read, **changes, "key": key, "version": current}`;
  `Applier.versions: dict[tuple[Side, str], int]` holds the version returned by each write
  (from `successful[i]["version"]`, else `library_version`),
  and later writes of the same object use it.
  Fake option `replace_on_update`: an update replaces the whole object.
- [ ] **Step 1: Write tests:** `test_update_safe_with_replace_semantics`
      (fake `replace_on_update=True`; after a tag change, all other fields are intact),
      `test_forced_delete_two_writes_same_item_no_412` (F025).
- [ ] **Step 2: Run** them; expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit**
      `git commit -m "Send full objects on update; track versions between phases (F008, F025)"`.

### Task 14: Merges keep the other side's changes

Rows: F009.

**Files:**

- Modify: `src/zotpair/engine.py:512-551`
- Test: `tests/test_merge_paths.py`

**Interfaces:**

- Produces: `_follow_merges(match) -> dict[str, str]`
  (kept key to replaced key);
  `_plan_match` uses the snapshot of the kept key, else of the replaced key, as base,
  and plans normally.
  Case 6 (personal library unchanged when nothing else changed) still passes.
- [ ] **Step 1: Write test** `test_personal_tag_crosses_in_merge_run`.
- [ ] **Step 2: Run** it; expected: FAIL.
- [ ] **Step 3: Implement** the interface above.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Merges keep the changes of the other side (F009)"`.

### Task 15: Snapshot from the plan-time state

Rows: F030.

**Files:**

- Modify: `src/zotpair/engine.py:1081-1111`, `src/zotpair/apply.py`, `src/zotpair/sync.py:304-313`
- Test: `tests/test_recovery.py`

**Interfaces:**

- Consumes: `Applier.written_keys: dict[Side, set[str]]`
  (written item and folder keys; for a note, its parent item key).
- Produces:
  `build_snapshot(cfg, state, before: dict[Side, Tree], after: dict[Side, Tree], written: dict[Side, set[str]]) -> dict[str, SideSnap]`:
  an object uses `after` when its key is written or absent from `before`, else `before`.
- [ ] **Step 1: Write test** `test_change_during_run_crosses_next_run`
      (fake `before_write` edits an untouched group item; the next run carries the change).
- [ ] **Step 2: Run** it; expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Build the snapshot from the plan-time state (F030)"`.

### Task 16: PDF uploads

Rows: F011, F018, F037, F038, F047, F052, F069.

**Files:**

- Modify: `src/zotpair/api.py:165-173`, `:262-296`, `src/zotpair/apply.py:297-339`,
  `src/zotpair/pdf.py`, `src/zotpair/state.py`
  (schema 2), `src/zotpair/engine.py`, `src/zotpair/sync.py`
- Test: `tests/test_pdf_upload.py` (new), `tests/test_acceptance.py` (case 8)

**Interfaces:**

- Produces:
  - `state.PendingUpload(personal_attachment: str, group_attachment: str, filename: str)`;
    `State.pending_uploads: list[PendingUpload]`
    (schema 2 from Task 10; a missing key reads as an empty list);
    `from_dict` reads schema 1 (empty list) and 2.
  - `LocalApi.file_path` returns None on 404 and raises `ApiError` on any other non-200.
  - `upload_file` joins a URL that starts with `/`
    (not `//`)
    to the server root with `client.base_url.join(url)`, and refuses `//host` and non-local hosts.
  - An upload error after the attachment item exists: warning, `pending_uploads` entry,
    the run continues; each run retries the pending uploads in phase 7.
  - `strip_annotations` copies the source to the temporary folder first and opens the copy;
    the output name is `Path(filename).name` or `<attachment key>.pdf`.
  - The run ends with "Done with N warnings" and `last_run.result = "warnings"`
    when an upload was skipped; exit 0.
  - The broad `except Exception` becomes `except (pikepdf.PdfError, OSError, ValueError)`.
- [ ] **Step 1: Write tests:** `test_relative_upload_url`, `test_double_slash_url_refused`,
      `test_failed_check_no_upload`
      (patch `count_annotations` to return 1),
      `test_strip_error_no_upload`, `test_missing_local_file_warns`,
      `test_api_error_on_file_url_is_not_missing_file`, `test_upload_403_pending_and_retried`
      (Review Focus),
      `test_several_pdfs_one_item`, `test_acroform_removed_with_widgets`,
      `test_count_annotations_counts_non_links` (F052), `test_unicode_filename_round_trip`
      (Review Focus),
      `test_filename_with_path_stays_in_temp`, `test_pending_uploads_default_empty`;
      case 8 runs with `push: stripped_pdf_on_create` (F047).
- [ ] **Step 2: Run** `pixi run pytest tests/test_pdf_upload.py -q`; expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit**
      `git commit -m "PDF uploads: URL form, retries, copy first, tested safety rule (F011, F018, F037, F038, F047, F052, F069)"`.

### Task 17: Folder planning

Rows: F026, F027, F028.

**Files:**

- Modify: `src/zotpair/engine.py:317-478`, `src/zotpair/plan.py` (DeleteFolder),
  `src/zotpair/api.py` (`delete_collection`), `src/zotpair/apply.py:359-370`
- Test: `tests/test_paths.py`

**Interfaces:**

- Produces:
  - `DeleteFolder.depth: int`; the applier deletes deepest first;
    `delete_collection(...) -> bool` returns False on 404 (already gone with its parent).
  - `_folder_empty_after(side, key) -> tuple[list[Item], list[str]]`
    (items that stay, subfolders that stay);
    a forced delete also deletes the subfolders and detaches their crossing items.
  - `UpdateFolder.parent` is always `Ref(source_side, source.parent)`;
    the applier resolves it after the creates.
- [ ] **Step 1: Write tests:** `test_forced_delete_parent_with_child_no_404`,
      `test_kept_subfolder_not_deleted_silently`, `test_move_into_new_folder_keeps_parent`.
- [ ] **Step 2: Run** them; expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit**
      `git commit -m "Folder planning: delete order, kept subfolders, moves into new folders (F026, F027, F028)"`.

### Task 18: Matching and field rules

Rows: F031, F032, F033, F034, F035.

**Files:**

- Modify: `src/zotpair/engine.py`
  (identity loop, `sync_fields`, `_citation_key_lines`),
  `src/zotpair/identifiers.py:37-51`, `src/zotpair/model.py:39-50`
- Test: `tests/test_units.py`, `tests/test_merge_paths.py`

**Interfaces:**

- Produces:
  - A second `same` for a personal item already matched in this run adds the group item
    as a group duplicate (warning); for a group item already matched, it warns
    (personal duplicate); `decide` records `applied` only for a choice that planned something.
  - `norm_url` returns None for a URL that `urlsplit` rejects (port, IPv6).
  - A changed field that the other item type lacks adds a plan warning naming the field
    and both items.
  - `_same(a, b) -> bool` treats empty and missing values as equal;
    `sync_fields` uses it for `p_ch` and `g_ch`.
  - `model.citation_key_lines(extra: str) -> list[str]` uses `_CITATION_KEY_LINE`;
    `engine._citation_key_lines` is deleted.
- [ ] **Step 1: Write tests:** `test_two_same_choices_one_personal_item`,
      `test_bad_url_port_does_not_crash`, `test_field_missing_on_other_type_warns`,
      `test_new_empty_field_no_false_conflict`, `test_citation_key_with_space_kept`.
- [ ] **Step 2: Run** them; expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Matching and field rules (F031, F032, F033, F034, F035)"`.

### Task 19: Config validation

Rows: F020, F065.

**Files:**

- Modify: `src/zotpair/config.py`, `src/zotpair/sync.py`
  (item type check), `src/zotpair/api.py` (`item_types`)
- Test: `tests/test_units.py`, `tests/test_policies.py`

**Interfaces:**

- Produces: `parse` refuses an empty `tags.prefix` or `notes.tag_prefix`, an empty review folder name,
  a name with `/`, and equal review names; `LocalApi.item_types() -> set[str]`
  (`GET itemTypes`);
  `sync` stops with `ConfigError` naming each unknown type of `item_types`;
  a review folder name equal to a subfolder of the tree is refused at run time with `ConfigError`.
  The schema comment says "a tuple of strings lists the allowed values;
  a tuple of types lists the allowed types" (F065).
- [ ] **Step 1: Write tests:** `test_empty_prefix_refused`, `test_bad_review_names_refused`,
      `test_unknown_item_type_refused`, `test_review_name_equal_to_tree_folder_refused`.
- [ ] **Step 2: Run** them; expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit**
      `git commit -m "Config validation: prefixes, review names, item types (F020, F065)"`.

### Task 20: State, folders and file reading

Rows: F023, F024, F088.

**Files:**

- Modify: `src/zotpair/state.py:135-167`, `src/zotpair/paths.py:34-38`,
  `src/zotpair/config.py:126-133`, `src/zotpair/conflicts.py:97-100`
- Test: `tests/test_units.py`

**Interfaces:**

- Produces: `State.from_dict` refuses duplicate personal keys, a group key in two matches,
  an empty `group` list, duplicate keys in folder or note pairs, and wrong field types
  (`ConfigError` naming the key);
  `ensure_dir(path)` sets `0700` on `home()`, `home()/pairs` and every folder below that it creates;
  `State.load`, `config.load` and `conflicts.read` turn `OSError`,
  `UnicodeDecodeError` and `AttributeError` into `ConfigError` with the path.
- [ ] **Step 1: Write tests:** `test_state_duplicate_keys_refused`, `test_state_empty_group_refused`,
      `test_home_and_pairs_mode_0700`, `test_unreadable_files_are_config_errors`.
- [ ] **Step 2: Run** them; expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit**
      `git commit -m "Validate state.json, folder modes, file read errors (F023, F024, F088)"`.

### Task 21: Run errors and messages

Rows: F042, F043, F044, F087.

**Files:**

- Modify: `src/zotpair/sync.py:181-216`, `src/zotpair/cli.py:45-53`, `:100-110`,
  `src/zotpair/api.py:91-100`
- Test: `tests/test_sessions.py` (new)

**Interfaces:**

- Produces:
  - `_sync_once` order: lock, config, state, log open, ping, server check, pair resolution;
    every exception (also non-`ZotpairError` and `KeyboardInterrupt`) logs `error` and `run_end`,
    and sets `last_run` on `--execute`; an `OSError` in the handler does not hide the first error.
  - `cli._run` turns other exceptions into "Internal error: <type>: <message>.
    Log: <path>" with exit 1; Ctrl-C gives exit 1 with "Interrupted".
  - A mid-apply error message ends with "N objects were written before the error;
    state.json records them."
  - `ping`: 403 says the local API is turned off and names the setting;
    200 without `Zotero-Server-ID` says Zotero 10 is needed; other statuses name the status.
  - A `logs.prune` error is a warning, not a failure.
- [ ] **Step 1: Write tests:** `test_unexpected_exception_logged_and_exit_1`,
      `test_ping_error_is_logged`, `test_mid_apply_error_counts_written`,
      `test_local_api_disabled_message`, `test_prune_error_is_warning`.
- [ ] **Step 2: Run** them; expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit**
      `git commit -m "Run errors: always logged, honest messages (F042, F043, F044, F087)"`.

### Task 22: Sessions and conflicts file

Rows: F045, F046, F049, F057, F083, F084, F089, F091, F093.

**Files:**

- Modify: `src/zotpair/sync.py`, `src/zotpair/conflicts.py`, `src/zotpair/state.py` (ConflictRecord),
  `src/zotpair/commands.py:62-77`, `src/zotpair/engine.py:217-230`
- Test: `tests/test_sessions.py`, `tests/test_acceptance.py` (case 12)

**Interfaces:**

- Produces:
  - Missing conflicts file of an open session: warning "conflicts file missing;
    zotpair builds the conflicts again", choices empty, the session continues (F045).
  - `ConflictRecord.options: list[str]`;
    `conflicts.read` checks each choice against the stored options and the stored type (F089).
  - `conflicts.count_open(path, session) -> tuple[int, int]` used by `status`;
    an empty or broken file is reported, not a traceback (F091).
  - Conflicts file: `options` in flow style `[personal, group]`;
    `_item_info` shows "not shared" or "type not synced" for a removal by tag or type (F084).
  - Conflicts file names are unique within the pair folder (`conflicts_<stamp>-2.yaml` on a clash).
  - A dry run with conflicts logs one `conflict` event each (F083) and says "would be dropped"
    for choices that no longer apply (F093).
- [ ] **Step 1: Write tests:** `test_missing_conflicts_file_restarts_session`,
      `test_edited_options_refused`, `test_status_open_count_matches_sync`,
      `test_status_empty_conflicts_file`,
      `test_dry_run_with_conflicts_logs_events_and_writes_no_file` (F049),
      `test_dropped_choice_dry_run_wording`, `test_error_during_apply_in_open_session` (F057),
      `test_same_second_conflicts_files_do_not_clash`
      (Review Focus),
      `test_unicode_title_in_conflicts_file`
      (Review Focus);
      case 12 rebuilt: `delete_vs_change` choice `personal` with `metadata_update: overwrite`
      and both sides edited causes a new `content` conflict,
      and the second run writes a new file with another time stamp
      (`monkeypatch` `zotpair.sync.stamp`) (F046).
- [ ] **Step 2: Run** them; expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit**
      `git commit -m "Sessions and conflicts file (F045, F046, F049, F057, F083, F084, F089, F091, F093)"`.

### Task 23: CLI details

Rows: F079, F081, F082, F085, F086, F092, F094.

**Files:**

- Modify: `src/zotpair/api.py:108-121`, `src/zotpair/errors.py`, `src/zotpair/sync.py`,
  `src/zotpair/commands.py`, `src/zotpair/auth.py:110-114`, `src/zotpair/apply.py:146-152`
- Test: `tests/test_sessions.py`

**Interfaces:**

- Produces:
  - `get_json` raises `MissingError` only through `resolve_pair`;
    any other 404 is `ApiError` with the path;
    the unused `exit_code` argument of `ZotpairError` is removed (F079).
  - Logs are pruned at the end of every run, dry runs included; the open session log is kept (F081).
  - `sync` prints "Last run: <time>, <result>." first (F082).
  - `init` authorizes before it writes `config.yaml`
    and also writes `state.json` with `zotero_server_id`; on failure it writes nothing (F085, F094).
  - `authorize(..., pair: str)` puts the pair name in its message (F092).
  - `status` docstring: "Reads files and the keyring" (F094).
  - `_create_folders` catches only `UnresolvedRef(ApiError)` and names the folders (F086).
- [ ] **Step 1: Write tests:** `test_folder_404_during_run_is_api_error`, `test_dry_runs_prune_logs`,
      `test_sync_prints_last_run`, `test_init_deny_writes_nothing`,
      `test_status_after_init_shows_key`, `test_no_terminal_message_names_pair`,
      `test_unresolved_folder_names_folder`.
- [ ] **Step 2: Run** them; expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `pixi run check`; expected: PASS.
- [ ] **Step 5: Commit**
      `git commit -m "CLI details: 404 mapping, log pruning, last run, init order (F079, F081, F082, F085, F086, F092, F094)"`.

### Task 24: Action types and dead code

Rows: F066, F113.

**Files:**

- Modify: `src/zotpair/plan.py`, `src/zotpair/apply.py`, `src/zotpair/sync.py`,
  `src/zotpair/conflicts.py`, `src/zotpair/api.py`, `src/zotpair/model.py`, `src/zotpair/tree.py`,
  `src/zotpair/engine.py`

**Interfaces:**

- Produces: action dataclasses with `kw_only=True` and no placeholder defaults for `key`, `version`,
  `source`, `parent`; `UploadPdf.side: Literal["group"]`; the `assert` lines in `apply.py` are gone.
  Removed: `DeleteFolder.detach`, `Console.verbose` and `lines`, `print_plan(execute)`,
  `Choices.by_id`, `Tree.side`, `Tree.other_collections`, the `GROUP_ROOT` re-export,
  unused parameters of `_changed` and `_note_data`.
- [ ] **Step 1: Run** `pixi run check` before the change; expected: PASS
      (the tests of Tasks 1 to 23 cover the behaviour).
- [ ] **Step 2: Refactor** as above; mypy proves every action is built with all fields.
- [ ] **Step 3: Run** `pixi run check`; expected: PASS.
- [ ] **Step 4: Commit** `git commit -m "Required action fields; remove dead code (F066, F113)"`.

### Task 25: Integration tests on a real Zotero, honest claims

Rows: F016, F019.

**Files:**

- Create: `tests/integration/test_real_zotero.py`, `tests/integration/README.md`
- Modify: `pyproject.toml` (marker `integration`, excluded by default), `README.md:28-29`,
  `tests/fake_zotero.py:3-4`, `CONTRIBUTING.md` (Tests), `docs/zotero-local-api.md` (open points)

**Interfaces:**

- Produces: tests marked `integration`, skipped unless `ZOTPAIR_IT_GROUP`
  (group id)
  and `ZOTPAIR_IT_COLLECTION` (personal test collection key) are set;
  they use a separate `ZOTPAIR_HOME` and run with `pixi run pytest -m integration`.
  Tests, one per open point: `test_partial_post_patches`, `test_failed_412_in_batch`,
  `test_deleted_0_restores`, `test_upload_url_form`, `test_collection_delete_cascade`,
  `test_empty_citation_key_accepted`.
  Each test writes only inside the test group and the test collection, and cleans up what it created.
- [ ] **Step 1: Write** the tests and the README
      (how to run them: test group, test collection, Always Allow).
- [ ] **Step 2: Run** `pixi run check`; expected: PASS with the integration tests deselected.
- [ ] **Step 3: Update** the claims: "reads checked on Zotero 10.0.9;
      writes are checked by the integration tests" (README, fake docstring, CONTRIBUTING).
- [ ] **Step 4: Commit**
      `git commit -m "Opt-in integration tests against a real Zotero; honest test claims (F016, F019)"`.

### Task 26: Documentation

Rows: F061, F062, F063, F099, F100, F101, F102, F103, F104, F105, F106, F107, F108, F109, F110.

**Files:**

- Modify: `README.md`, `AGENTS.md`, `docs/design-notes.md`, `docs/zotero-local-api.md`,
  docstrings and comments of `api.py`, `conflicts.py`, `identifiers.py`, `matching.py`, `engine.py`,
  `sync.py`, `auth.py`, `yamlio.py`, `tests/conftest.py`
- [ ] **Step 1: Edit** each row as its Problem cell says.
      In particular:
  - README: `init` asks for the key (F061).
  - README: the exit-code table covers a dry run with conflicts and "no key and no terminal";
    the Conflicts section lists the five types (F062).
  - design-notes: the rule for items brought back into the tree (F063).
  - AGENTS.md: "every public function has a docstring;
    private functions that take sync decisions have one too", with docstrings added to `_plan_match`,
    `_follow_merges`, `_plan_folders`, `_plan_new_folders`, `_plan_unmatched_items`, `sync_fields`,
    `sync_tags`, `sync_notes`, `Applier._create_folders`, `Applier._uploads`, `sync._run` (F099).
  - The code map gets the missing modules (F103).
- [ ] **Step 2: Run** `pixi run check`; expected: PASS.
- [ ] **Step 3: Commit**
      `git commit -m "Docs: README, design notes, AGENTS and docstrings match the code (F061-F063, F099-F110)"`.
