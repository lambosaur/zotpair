# Error handling and silent failures, review round 2, commit 6a8a750

Aspect: exceptions caught too broadly, warnings where the run should stop,
a run that ends with exit 0 and "Done" after a write failed or was skipped,
`state.json` saved after a partial failure, messages that hide the cause,
the key in an error or a log.
Scope: `src/zotpair/`, with priority on `git diff review/pre-v1..feat/v1 -- src`.

Five findings: 0 critical, 1 major, 4 minor.
All five were reproduced against `tests/fake_zotero.py` with scratch tests
(not in the repository), run from the repository root:
`PYTHONPATH=. pixi run pytest <scratch file> -p no:cacheprovider -p tests.conftest -q -s`.
The `Evidence` field of each finding gives the steps of its test.

## Findings

### ERR-1: the PDF push is lost when the run stops after the item create

- **Severity:** major.
- **File:line:** `src/zotpair/apply.py:563-572`
  (the only place that records a `PendingUpload`),
  `src/zotpair/apply.py:229-235` (phase order), `src/zotpair/engine.py:1350-1366`
  (an `UploadPdf` is planned only with a `CreateItem`),
  `src/zotpair/engine.py:556-590`
  (`_recover_item` plans no upload), `src/zotpair/api.py:92-96` (message).
- **What happens:** the push of a PDF is recorded in `pending_uploads` only when phase 7 starts.
  The group item is created in phase 2, and `state.json` records its match in that batch.
  If the run stops between phase 2 and phase 7, nothing records that the PDF still has to be pushed.
  This happens on a 412 in phase 3 to 6, a refused write, a lost answer, an interrupt,
  or a rejected key.
  The next run sees a matched pair and plans no upload: the PDF is never pushed,
  and no run reports it.
  The same happens when the answer to the create batch itself is lost:
  the next run pairs the copy from the journal, plans no upload, and says "Done: 0 objects written".
  The `WriteOutcomeUnknown` message of that run promises the opposite: "Run the sync again:
  zotpair finds the items and notes it created, and retries unfinished PDF uploads."
- **Intent:** owner decision "PDF push" in `00-intent.md`:
  "Push only when zotpair creates the group item.
  A failed upload is retried on later runs (`pending_uploads`)."
  `README.md:92`: "A failed upload (...) is retried at the next runs, and each run says so."
- **Evidence:** reproduced twice.
  1. `push: stripped_pdf_on_create`.
     P0 is synced.
     Then P1 is added with a PDF, and P0 gets the tag `shared:x`.
     The fake answers 412 to the group update of P0.
     Run 2: exit 1, "1 objects were written before the error; state.json records them.",
     and `pending_uploads == []`.
     Runs 3 and 4: exit 0, "Done", no line about the PDF.
     The group copy of P1 has no attachment.
  2. P1 is added with a PDF, and the answer to its create is lost
     (`lose_response_at = 1`): run 2 exits 4 with the message above.
     Run 3: "Recovered copy ... (lost answer)", then "Plan: 0 writes" and "Done: 0 objects written".
     Run 4: the same, and there is still no attachment and no pending upload.
- **Proposal:** fix.
  In `_create_items`, append the `PendingUpload` entries of each created group item
  before the `self.save()` of its batch; phase 7 then pushes them,
  and the retries already cover later runs.
  For the lost answer, journal the uploads with the create,
  or let `_recover_item` plan the `UploadPdf` actions of a recovered group copy, as `create()` does.
  Add one test per path: a stop between phase 2 and phase 7, and a lost create answer.

### ERR-2: a journal entry is dropped without a word when its source left the tree

- **Severity:** minor.
- **File:line:** `src/zotpair/engine.py:557-560` (silent `return`), `src/zotpair/apply.py:222`
  (`pending_creates = []`, with the comment "the planner recovered or re-planned every entry").
- **What happens:** run 1 creates the group copy G of P, and the answer is lost
  (exit 4; the journal holds the entry).
  Before run 2, the user moves P out of the tree.
  `_recover_item` finds no source
  (`source is None`), returns without a warning, and `Applier.run` clears the journal.
  G is now an unmatched group item, so run 2 creates a new personal copy of it in the tree.
  The item that the user removed comes back as a second personal item,
  instead of G going to the group review folder.
  The same silent return applies when the source is already matched,
  and in `_recover_note` (`engine.py:594-604`) when the parent match,
  the target or the source is missing.
- **Intent:** `00-intent.md`, "Lost answers": the next run pairs the copies.
  README, "Item removed from the tree": the group copy goes to the review folder.
  The comment at `apply.py:222` says that every entry was recovered or planned again.
- **Evidence:** reproduced.
  Run 2: exit 4, journal `[PendingCreate(side='group', kind='item', source=P1, ...)]`.
  Then P1 is moved to `OTHER`.
  Run 3: `personal  create item from <G> "One" in PANORAMA`, then "Done: 1 objects written".
  The journal is empty, and the personal tree root holds a new item, not P1.
- **Proposal:** later.
  The minimal fix is a plan warning for each journal entry that is neither recovered
  nor planned again.
  The full fix reads the source by key and pairs it, so that the removal rule applies.

### ERR-3: "Done" and `last_run: ok` after a warning

- **Severity:** minor.
- **File:line:** `src/zotpair/apply.py:597-604`, `src/zotpair/sync.py:409-418`,
  `src/zotpair/sync.py:414`.
- **What happens:**
  - `_retry_uploads` drops a pending push through `self.warn` and `self.log.event`,
    not through `_warn`, so `self.warnings` stays 0.
    The run prints "Warning: PDF ... is no longer pushed ...", then "Done: 2 objects written.",
    and records `last_run.result: ok`.
  - The warnings of the plan are not counted at all.
    Examples: personal duplicate "not pushed", field "not copied", group duplicates,
    a lost-answer copy not found.
    `last_run.result` stays `ok`, so `zotpair status` shows a clean run.
  - The `run_end` log event always has `result: "ok"`, also when `last_run.result` is `warnings`.
- **Intent:** spec section 5.1, exit 0: "Run finished; nothing left to do".
  Spec section 4.2: `last_run` holds the result of the last run.
  `sync.py:409` already has a `warnings` result, but some warnings never reach it.
- **Evidence:** reproduced.
  Upload 500, so the push is pending.
  Then the item is moved out of the tree.
  The next run prints the warning, then `Done: 2 objects written.`,
  with `last_run == {'result': 'ok', ...}`.
  The earlier run had `last_run.result: warnings`, and its `run_end` event has `result: 'ok'`.
- **Proposal:** fix.
  Three small changes: use `_warn` in `_retry_uploads`,
  count `plan.warnings` in `result` and in the final line, and log the same `result` in `run_end`.

### ERR-4: Ctrl-C or end of input at a prompt reports "Internal error: Abort"

- **Severity:** minor.
- **File:line:** `src/zotpair/cli.py:24-25` (`_wait`), `src/zotpair/cli.py:36-41` (`_choose`),
  `src/zotpair/sync.py:255-258`, `src/zotpair/cli.py:56-58`, `src/zotpair/cli.py:112-114`
  (unreachable).
- **What happens:** `click.prompt` raises `click.Abort`
  (a `RuntimeError`) on Ctrl-C or on end of input.
  During `sync --execute`, at "Press Enter to continue" before the authorization,
  `_sync_once` catches it as an unexpected exception.
  The run prints `Error: Internal error: Abort: . Log: ...`, exits 1,
  and records that message in `last_run`.
  During `init`, `cli._run` catches it and prints `Internal error: Abort:` with an empty text.
  The `except click.Abort` branch in `main()` ("Aborted.") never runs for these prompts.
  The user stopped on purpose, but the message says that zotpair has a bug.
- **Intent:** spec section 9.1: each message states the cause.
  `sync.py:251-254` already has the right message for an interrupt: "Interrupted.
  Log: ...".
- **Evidence:** reproduced: `run_sync(..., Console(out.append, True, wait))`,
  where `wait` raises `click.Abort`, raises `InternalError`, exit 1, "Internal error: Abort: .
  Log: ...".
- **Proposal:** fix.
  In `_wait` and `_choose`, turn `click.Abort` into `KeyboardInterrupt`;
  the existing interrupt paths then give "Interrupted.".

### ERR-5: a non-localhost upload address becomes a "will retry" warning, exit 0

- **Severity:** minor.
- **File:line:** `src/zotpair/api.py:346-347`, `src/zotpair/apply.py:549-557`.
- **What happens:** `upload_file` refuses an upload URL that is not on localhost,
  and raises `ApiError`.
  The refusal is right: no request leaves the machine.
  But `_push` catches every `ApiError` as a routine upload failure.
  The run goes on with phases 8 and 9 and ends with "Done with 1 warnings", exit 0.
  Each later run repeats the attempt and the warning.
  The other localhost check, the `Link: next` check in `get_json` (`api.py:154-155`),
  stops the run with exit 1.
- **Intent:** `00-intent.md`, safety rules: "Requests go to `localhost` only."
  Spec section 5.1, exit 1: unexpected API response, "Nothing more written after the error".
- **Evidence:** reproduced: the fake answers upload phase 1 with `url: http://evil.example/up`.
  Each of three runs exits 0 with
  `Warning: PDF "a.pdf" not uploaded to group attachment ... (Upload of ...: the upload address is not on localhost (http://evil.example/up).); zotpair will retry at the next run.`
- **Proposal:** later (owner decision).
  To stop the run, raise an error that `_push` does not catch (for example `WriteGuardError`).
  To keep the current behaviour, write it down in `docs/design-notes.md`.

## Same as another report, with new evidence

- **CR-3** (`code-review.md`, a push retried every run after a lost registration answer):
  the stripped copy is not the same file from one run to the next.
  `pdf.strip_annotations` on the same PDF, 1 s apart, gave two different md5 values:
  `pikepdf` writes a new document ID each time.
  So a retry can never reach the `exists` answer of `upload_file` (`api.py:341-342`),
  even if Zotero compares md5 values.
  This supports the fix of CR-3: in `_retry_blocker`,
  treat a group attachment that has an `md5` as done.

## Checked and cleared

- Key in logs: with `--verbose` (root logger at DEBUG, `httpx` at WARNING),
  a real local HTTP server and the calls `ping`, `authorize`, `post_objects`
  (success and HTTP 400),
  the 52 lines of the `httpcore.*` and `zotpair.api` loggers do not hold the key.
  Error messages quote only Zotero's response bodies, never request headers.
  A key with bad characters fails inside httpx as a `TransportError`,
  which `_send` reports by class name only.
- `pdf.strip_annotations` on odd `/Annots` values
  (integer, name, dictionary, string, array of integers):
  no exception escapes the `(PdfError, OSError, ValueError)` net of `_stripped`.
- `Applier.run` saves `plan.items`, `plan.folders` and `plan.notes` before the first write.
  The planner changes these lists only to follow what it read
  (merges, notes gone on both sides),
  never in advance of a write; a reviewed item and a trashed note keep their match
  until the write succeeds.
- A lost answer to a folder create: the next run pairs the folders by name
  and parent (`_plan_new_folders`).
  The review folder is found again by name.
- `_record_failure` suppressing only `OSError`: already reported as CR-2.

Not checked: the behaviour of the real Zotero for ERR-5
(whether a non-localhost upload URL can occur), and the open points of `docs/zotero-local-api.md`.
