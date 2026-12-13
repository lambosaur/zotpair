# Round 2: general code review

Aspect: bugs, logic errors, spec compliance, project rules (`AGENTS.md`).
Target: `feat/v1` at `6a8a750`, the whole of `src/zotpair/`.
Priority: the code changed after round 1
(`git diff review/pre-v1..feat/v1 -- src tests`):
recovery journal, PDF push and retries, merges, sessions, folder deletes, write versions.

## Counts

| Severity | Count |
| -------- | ----- |
| critical | 0     |
| major    | 5     |
| minor    | 3     |

## How to run the reproductions

The scripts are pytest files outside the repository.
They import the fixtures of `tests/conftest.py`.
Run them from the repository root, with the root on `PYTHONPATH`:

```sh
SCRATCH=/private/tmp/claude-501/-Users-l10n-Documents-Work-Projects-misc-orga-knowledge-base-seed/b8e69abe-42ac-4e52-ac3b-d5320e5c5926/scratchpad/r2/code
PYTHONPATH=. pixi run pytest "$SCRATCH/<file>.py" -p no:cacheprovider -q -s
```

Each test asserts the intended result, so a failing test reproduces the finding.

## Findings

### CODE-1 (major): a lost answer on a "create it again" makes a second copy

- **Where**: `engine.py:556-560`
  (`_recover_item` skips an entry whose source is already matched),
  `engine.py:873-896` (`restore` plans `create(..., replaces=...)` for a matched source),
  `apply.py:325-339` and `state.py:74-83` (the journal entry does not record `replaces`).
- **What happens**: P and G are matched.
  A collaborator deletes G for good; the user edits P.
  The run stops on `delete_vs_change`; the user chooses `personal`.
  The next run creates G2 in the group, and the answer is lost.
  The run after that does not pair G2: P still has a match
  (with the gone G), so `_recover_item` returns without a word.
  The planner creates the copy again (G3).
  - With a DOI: G2 joins the match as a "group duplicate", with the warning "no new item created",
    and G3 is created too.
    The group has two copies.
  - Without an identifier: G2 is a new group item, so it is also copied into the personal tree.
    Both libraries end with two copies.
    The same path runs for every create with `replaces`: a copy gone for good, and a private copy
    (`restore`, `engine.py:879-886`), on either side.
- **Intent**: owner decision "Lost answers: the next run pairs the copies" (`00-intent.md`);
  design notes, Writes: "After a lost answer, the next run pairs the copies that Zotero created".
- **Evidence**: reproduced.
  `test_r2_restore_lost.py`: both tests fail; group titles `['Alpha v2', 'Alpha v2']`,
  and without identifier personal titles `['Alpha v2', 'Alpha v2']` too.
- **Proposal**: fix.
  Record `replaces` in `PendingCreate`.
  In `_recover_item`, accept a matched source when the entry has `replaces` and the match still holds
  that key; then replace it with the found copy, as `_record_created_item` does.

### CODE-2 (major): a stop between item creates and uploads drops the PDF push for good

- **Where**: `apply.py:563-572` (`_uploads` records the `PendingUpload` only in phase 7),
  `engine.py:1352-1364` (uploads are planned only inside `create`), `engine.py:556-590`
  (a recovered match plans no upload).
- **What happens**: with `attachments.push: stripped_pdf_on_create`,
  the run creates the group item in phase 2.
  Anything that stops the run before phase 7 loses the push: a lost answer on the create batch,
  a 412 on another item in phase 3
  (a collaborator edit during the run), a refused note write, Zotero quitting.
  The next run sees a matched pair, plans no upload, and has no pending upload to retry.
  No warning is printed.
  The PDF never reaches the group.
- **Intent**: owner decision "PDF push: push only when zotpair creates the group item.
  A failed upload is retried on later runs (`pending_uploads`)" (`00-intent.md`);
  commit `2dd0f49` "PDF push: recorded before any write".
- **Evidence**: reproduced.
  `test_r2_pdf_lost_create.py`: `test_pdf_after_lost_item_create`
  and `test_pdf_after_412_in_phase_3` both end with `group attachments: [] pending: []`
  after two clean runs.
- **Proposal**: fix.
  Record the pending upload in the same save as the created item
  (in `_create_items`, for the `UploadPdf` actions of that source),
  so `_retry_uploads` picks it up later; `_uploads` then pushes the entries that exist.

### CODE-3 (major): a shared note moved to a new item crashes the run after a write

- **Where**: `engine.py:1347-1351`
  (`create` plans a `CreateNote` for each shared note of the source,
  also for a note that still has a pair), `apply.py:419-427`
  (the new pair is appended, then `save` runs `validate`), `state.py:203-226`, `sync.py:192-201`.
- **What happens**: P1 is matched with G1 and has the shared note N (paired with GN).
  The user drags N to a new item P2 in the tree.
  The plan: create G2, trash GN (its pair stays until the trash is written),
  and create a copy of N under G2.
  The note create succeeds; the applier appends the pair (N, GN2) next to
  (N, GN); `state.save` refuses the state ("personal note key ... appears in two matches").
  The `ValueError` is not a `ZotpairError`: `_record_failure` calls `state.save` again,
  which raises again, so the CLI prints "Internal error: ValueError: ..." without the log path,
  and `last_run` still says `ok`.
  GN2 exists in the group but is in no match,
  and its journal entry is skipped later because N is still paired (same cause as CODE-1).
  The next run stops on a false `content` conflict
  ("(removed)" on the group side);
  after the choice `personal`, the group has two copies of the note under G2
  and the personal item P2 has two copies of N.
- **Intent**: design notes, Writes
  ("the applier saves `state.json` after each batch"; "zotpair never writes a state it refuses",
  `state.py:147`); `_record_failure` docstring "a second error here never hides the first".
- **Evidence**: reproduced.
  `test_r2_note_moved.py`: run 1 raises
  `ValueError: personal note key 22222229 appears in two matches` out of `run_sync`; run 2 exits 2
  with one `content` conflict; run 3 leaves group notes `2222222G` and `2222222I` under the new item,
  and personal notes `22222229` and `2222222H` under P2.
- **Proposal**: fix.
  In `create`, skip a shared note that has a pair,
  or drop that pair and plan the trash of the old copy without a pair
  (as `create(replaces=...)` does).
  A note moved between two matched items gives a `content` conflict today
  (not reproduced here); the same rule applies.

### CODE-4 (major): a folder emptied by a subfolder move is "not empty"

- **Where**: `engine.py:439-476`
  (`_folder_empty_after` counts the subfolders of the current tree;
  it does not look at the planned `UpdateFolder` moves).
- **What happens**: on the personal side, the user moves subfolder S out of folder A,
  then deletes the now empty A.
  The plan moves S in the group, out of A.
  But A on the group side still has S in the tree read for the plan,
  so the delete becomes a `folder` conflict "a folder to delete is not empty".
  The sync stops until the user chooses.
  With `group`, A is created again in the personal library, against the user's delete.
  With `personal`, the plan holds two moves of S (see CODE-5).
- **Intent**: spec section 7, Folders:
  "delete a mirrored folder only if it is empty after the item moves, else conflict".
- **Evidence**: reproduced.
  `test_r2_folder_move_delete.py::test_move_sub_out_then_delete_parent`
  (passes, prints the trace):
  the first run plans `rename or move folder "Test group/A/S" to "PANORAMA/S"`
  and stops on `folder: ... cause: a folder to delete is not empty`.
- **Proposal**: fix.
  In `_folder_empty_after`, treat a subfolder with a planned `UpdateFolder` whose new parent is
  outside the folders that go as gone from the folder.

### CODE-5 (major): two updates of one folder in one batch; the second undoes the first

- **Where**: `engine.py:485-498`
  (the forced delete adds an `UpdateFolder` for a kept subfolder,
  also when `_plan_folders` already planned one for it, `engine.py:328-331`), `apply.py:284-308`
  (each object starts from the folder as read, `_folder_object`, with the planned version).
- **What happens**: continue CODE-4, with S also renamed to S2 on the personal side.
  After the choice `personal`, the batch holds two objects for the group S:
  first name S2 and the new parent, then the old name S (as read) and the parent of A.
  With the fake (patch semantics, versions checked before the batch), both are written:
  the group folder ends as "S" and the personal one as "S2".
  The snapshot takes each side as read, so no later run sees a difference:
  the names stay different for good, with no warning.
  On a real Zotero that checks versions object by object, the second object probably fails with 412,
  and the run stops with "changed in Zotero after zotpair read it",
  although zotpair made the change (unverified).
  This is the folder case of known minor #10, which the ledger calls latent for items;
  for folders it is reachable.
- **Intent**: design notes, Writes:
  "A later write of the same object in the run uses the version that the earlier write returned",
  and "the result is the same whether Zotero patches or replaces objects".
- **Evidence**: reproduced on the fake.
  `test_r2_folder_move_delete.py::test_rename_and_move_sub_out_then_delete_parent` fails:
  personal `S2`, group `S`, and the next run plans 0 writes.
- **Proposal**: fix.
  Plan at most one `UpdateFolder` for each folder:
  the forced delete changes the parent of an existing action for the same key,
  or skips a subfolder that already moves out.
  Fixing CODE-4 removes the common path, not this one.

### CODE-6 (minor): an invalid state on save escapes the failure record

- **Where**: `sync.py:192-201` (`_record_failure` suppresses `OSError` only); `state.py:146-149`
  (`save` raises `ValueError` from `validate`).
- **What happens**: when the applier builds a state that `validate` refuses
  (CODE-3 is one path), `_record_failure` raises the same `ValueError` again.
  The run ends without `last_run`
  ("Last run: ..., ok" at the next run), and the message has no log path.
- **Intent**: `_record_failure` docstring "A second error here never hides the first";
  ledger Task 21 "Unexpected exceptions become InternalError ... whose message names the log".
- **Evidence**: reproduced with `test_r2_note_moved.py`
  (traceback ends in `sync.py:201 _record_failure -> state.py:148 save -> ValueError`).
- **Proposal**: fix.
  Suppress `ValueError` too in `_record_failure`, or record `last_run` without a new validation.

### CODE-7 (minor): after a lost create answer, a source moved out of the tree comes back

- **Where**: `engine.py:556-560`
  (`_recover_item` returns without a warning when the source is not in the tree read).
- **What happens**: the answer to the create of P's copy is lost.
  Before the next run, the user moves P out of the tree.
  The next run cannot pair the copy, warns nothing,
  and copies the group copy into the personal tree as a new item.
  The user has two copies of P, and the group copy stays in the group tree instead of going to the
  review folder.
- **Intent**: spec section 7, "Item leaves the tree": the group item goes to `00_to_remove`;
  owner decision on lost answers.
- **Evidence**: reproduced.
  `test_r2_source_left.py` fails with two personal items "Alpha",
  one outside the tree and one new in the tree.
- **Proposal**: later.
  Narrow window (lost answer and a move before the next run).
  At least warn; better, pair the copy by content even when the source left the tree,
  so the normal removal rule applies.

### CODE-8 (minor, unverified): a retry after the file was registered may warn at every run

- **Where**: `apply.py:574-590` (`_retry_blocker` does not check whether the group attachment already
  has a file), `api.py:336-339` (each upload sends `If-None-Match: *`).
- **What happens**: if the answer to the upload registration
  (the last POST) is lost, the file is stored but the pending upload stays.
  The next run uploads again with `If-None-Match: *`.
  With the web API rules, Zotero answers 412 for an existing file;
  `PreconditionFailed` is an `ApiError`, so `_push` warns "will retry at the next run",
  and does so at every run.
- **Intent**: final fix #2 of the ledger (lost upload answers are retried safely).
- **Evidence**: reasoning only.
  The fake does not refuse a second upload,
  and `test_lost_upload_answer_keeps_pending` loses the answer before Zotero writes anything.
  The local API answer for an existing file is not in `docs/zotero-local-api.md`.
- **Proposal**: later.
  Check it with the integration suite; if it is a 412,
  drop the pending upload when the group attachment already has an `md5`.

## Checked, no finding

- Write guard: every write path in `apply.py` calls the guard first; restore, review, note,
  folder and upload targets stay in the trees, the review folders, or objects of this run.
- Requests: `_send` follows no redirects;
  the next-page link and the upload address are checked for localhost.
  The key is in headers only; `log.debug` logs method and path.
- A run with conflicts or open choices writes nothing to Zotero.
- Merges: the final fix #1 keeps `state.json` valid for the personal and group cases read here.
- Lock (`lock.py`): the inode check after `flock` covers the unlink race.
- Lost answers on updates, trashes, folder creates and deletes: the next run sees equal changes,
  matches the folder by name, or drops the pair; no duplicate found.
- Spec section 7 asymmetry in `_plan_match`
  (a group copy moved back gives `delete_vs_change`, a personal one is restored)
  matches the spec table "Item moved back from a review folder".

## Unverified

- Whether Zotero normalizes item fields or note HTML on create.
  If it does, the exact-content recovery
  (`item_content_hash`, `note_hash`)
  misses the copy: an item is created again, and a note is paired by similarity,
  which gives a `content` conflict.
- How a real multi-object `POST` handles two objects with the same key and version (CODE-5).
- The 412 answer for a second upload of an existing file (CODE-8).
