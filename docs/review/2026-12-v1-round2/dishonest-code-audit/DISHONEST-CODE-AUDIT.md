# Dishonest Code Audit: src/zotpair/**/*.py on feat/v1 at 6a8a750

Date: 2026-12-07
Scope: src/zotpair/**/*.py on feat/v1 at 6a8a750

No stub, placeholder or canned data is left in the package, and all round-1 HIGH findings are fixed; the one HIGH left is a PDF push that a stopped run loses without a word.

## Combined verdict

- HIGH findings: 0 safe-fail + 1 mock/stub - 0 dedup overlaps = **1**
- MEDIUM: 5 safe-fail + 0 mock/stub - 0 dedup overlaps = **5**
- LOW: 0 safe-fail + 0 mock/stub - 0 dedup overlaps = **0**
- FALSE-POSITIVE / INTENTIONAL: 0

- **State recorded after the write it protects** (HIGH-001): the pending upload is saved only when the upload phase starts, while the item match is saved at its create, so any stop in between loses the push and later runs report success. The same order problem shows in MED SAFE-002 (journal cleared before the batch keys are recorded).

## HIGH — block before ship

### Finding ID: HIGH-001
Source: mock-stub
Severity: HIGH
File: src/zotpair/apply.py
Line: 570
User-visible lie: With `attachments.push: stripped_pdf_on_create`, the plan prints `upload PDF "a.pdf" of <key> without annotations`; when the run stops after the group item is created but before phase 7 (a 412 in phase 3, any other write error, a lost answer, Ctrl-C), the error says "Run the sync again" (or, for a lost answer, "zotpair finds the items and notes it created, and retries unfinished PDF uploads"), and the next run prints "Done: 1 objects written." with exit 0. The PDF is never pushed, no pending upload is recorded, and no run ever warns about it. README.md:89-92 promises the upload on create and "A failed upload ... is retried at the next runs, and each run says so."
Evidence: |
  # apply.py:229-234: items are created in phase 2, uploads are recorded only in phase 7
          self._create_items(of(CreateItem))
          self._update_items(of(UpdateItem))
          self._notes(of(CreateNote), of(UpdateNote), of(TrashNote))
          self._uploads(of(UploadPdf))
  # apply.py:569-571 (_uploads): the first moment the push is written to state.json
              pending = PendingUpload(action.attachment, "", filename, action.parent.key, parent)
              self.state.pending_uploads.append(pending)  # recorded before any write
              self.save()
  # engine.py:1352-1364: UploadPdf is planned only by create(); the next run sees a matched
  # item (state.items, or _recover_item at engine.py:574-590), so it never plans the upload again.
  # Probe A (fake `reject` 412 on a phase-3 update in the same run):
  #   run 1  group  create item ... / group  upload PDF "a.pdf" ... / Error: items 2222222B in groups/111
  #          changed in Zotero after zotpair read it. ... Run the sync again. ... exit 1
  #   run 2  Plan: 1 write. ... Done: 1 objects written.   -> group attachments [], pending_uploads []
  # Probe B (fake `lose_response_at = 1`, the item create):
  #   run 1  Error: zotpair lost the answer to a write (ReadError); ... retries unfinished PDF uploads.
  #   run 2  note: Recovered copy 2222222C of item 2222222A (lost answer). / Done: 0 objects written.
  #   run 3  Done: 0 objects written.   -> group attachments [], pending_uploads []
Recommended fix: Record the push intent with the create, not in phase 7. In `_create_items`, when a group item create succeeds, append a `PendingUpload` (with `group_parent` = the new key) for each `UploadPdf` of that source, in the same `save()`; `_uploads` then pushes those entries, and `_retry_uploads` picks them up after any stop. For a lost answer, carry the intent in the journal: when `_recover_item` pairs a group copy and push is on, add the `PendingUpload` entries for the source's PDFs. Add two tests next to `test_lost_attachment_create_adopts_existing`: a 412 in phase 3 after a create (fake `reject`), and `lose_response_at = 1` on the item create; assert that the PDF reaches the group on the next run. Related to round 1 STUB-003 (F037), which is fixed; this is a different cause (the pending entry is written too late).
Fix size: M
Confidence: High ## MEDIUM (TODO/FIXME on real concerns) None. The codebase has no TODO/FIXME/XXX/HACK markers. ## LOW (cosmetic markers) - `src/zotpair/apply.py:602` with `src/zotpair/sync.py:409-418`: the retry-blocker warning ("PDF ... is no longer pushed: ...") calls `self.warn` directly and skips the `self.warnings` counter that `_warn` increments; planner warnings (for example "Personal item ... has the same identifier as ...: not pushed") are never counted either. Probe: the run prints the warning, then "Done: 2 objects written.", and `last_run.result` is "ok". Separately, the `run_end` log event always says `result: "ok"`, even when `last_run.result` is "warnings". - `src/zotpair/apply.py:551-556`: a PDF push whose upload registration answer was lost is retried with `If-None-Match: *`. If Zotero 10 answers 412 because the attachment already has a file, every later run warns "not uploaded ... (...the object changed in Zotero after zotpair read it. Nothing more was written. Run the sync again.); zotpair will retry at the next run." The embedded "Nothing more was written" is false (the run continues to phases 8 and 9), and the promised retry can never succeed. Not reproduced: the fake ignores `If-None-Match` for an attachment that has a file (`tests/fake_zotero.py:465-473`), and `docs/zotero-local-api.md` does not record this answer. Same root cause as code-review CR-3. - `src/zotpair/guard.py:21-24`: the class docstring says "Attachments: only those created in this run", and `created_item` (guard.py:93-95) says "an item that this run created". The applier also calls `created_item` for an attachment adopted by file name with no `md5` (apply.py:503-505) and for an attachment that an earlier run created (apply.py:607, "checked above"). The checks are real; the guard's stated rule is narrower than what it allows. - `src/zotpair/plan.py:195`: `DeleteFolder.pair` is set (engine.py:517) and never read. Its comment says the pair is "dropped from the folder matches once the folder is deleted"; the applier does that by key instead (apply.py:649-651). Dead field; same pattern as round 1 LOW-1 (`DeleteFolder.detach`, now removed). - `src/zotpair/cli.py:28`: `_console(verbose)` never reads `verbose`. Residue of round 1 LOW-10 (`Console.verbose` was removed). `--verbose` works through `logging` (cli.py:45-47). - `src/zotpair/engine.py:1027-1030`: with `metadata_update: overwrite`, a field changed on both sides where one item no longer has the field (its item type changed) becomes a `content` conflict. Choice `personal` when the group item lacks the field writes nothing, but the plan still prints `choice: content ... -> personal` as applied, and no warning is given (the one-sided case warns through `_field_missing`). Code-read only. Same pattern as round 1 LOW-15, which is fixed for `identity`. --- ## Round 1 items: status at `6a8a750` - STUB-001 (F010): fixed. Probe: personal folder deleted, group folder renamed, choice `personal`: run 2 plans only `delete folder "Test group/bench2"`, run 3 plans 0 writes, the folder is gone on both sides. The pair now stays in the plan until the delete (engine.py:510), so `_plan_new_folders` sees it as matched. - STUB-002 (F025): fixed. Probe with an item in the folder: run 2 writes 4 objects (leave folder, then review) with no 412, run 3 plans 0 writes. The phase 8 write uses the version from the phase 3 write (`Applier._version`, apply.py:126-128). - STUB-003 (F037): fixed (pending uploads, warn and continue, retry). See the new STUB-001 for a different gap on the same feature. - STUB-004 (F005): fixed. Every batch records and logs its `successful` objects and saves before `_raise_failed` (apply.py:190-212); `post_objects` refuses an answer with missing indexes (api.py:305-311). - LOW-1 to LOW-16: all fixed or removed. Two leave residue, reported above as new LOWs: LOW-1 (a new dead field, `DeleteFolder.pair`) and LOW-10 (`_console(verbose)`). ## What I deliberately did NOT flag - vulture "unused variable" `arxiv` (`src/zotpair/identifiers.py:140`, 60%): FALSE-POSITIVE. It is a dataclass field, set in `Identifiers.of` (identifiers.py:151) and read through `getattr(self, kind)` in `Identifiers.values` (identifiers.py:158), with `kind` from `ORDER` (identifiers.py:16). `compare` and the matching index (matching.py:23-41) use it, and `tests/test_units.py:54-56` covers it. Same item as round 1 (line 136 then). - vulture "unused function" `init`, `sync`, `status_command` (`src/zotpair/cli.py:77/86/96`): click registers them through decorators. - vulture `exc_type`, `tb` (`src/zotpair/lock.py:96/98`): the `__exit__` signature of the context-manager protocol. - `class _Dumper(yaml.SafeDumper): pass` (`src/zotpair/yamlio.py:32-33`): an empty subclass that holds registered representers. - Variables named `todo` (`src/zotpair/engine.py:361`, `src/zotpair/model.py:229`, `src/zotpair/tree.py:84`): worklists, not markers. - `make_api()` "Tests replace this function" (`src/zotpair/cli.py:19`): a test seam. In production it returns a real `LocalApi`. - Fallback strings `"unknown"` (api.py:109, 127-128), `'?'` (lock.py:30) and `"0.0.0+unknown"` (`__init__.py`): honest placeholders for missing headers or metadata, not stubs. - `upload_file` returns early on `exists` (api.py:341-342): the upload flow's answer that the file is already stored. - `KeyStore.delete` returns on `PasswordDeleteError` (auth.py:123-124): documented ("Deleting a key that is not stored is not an error"). - `_reviews` "The ... review folder does not exist. Run the sync again." (apply.py:614-615): a defensive stop; the planner always plans the review folder first. - Broad `except Exception` in `src/zotpair/cli.py:56` and `src/zotpair/sync.py:255`: both report the error and exit 1; sync also logs it and records `last_run`. - `contextlib.suppress(OSError)` in `src/zotpair/sync.py:196/241/245`: protects the first error message; covered from the error-path angle by the safe-fail audit and code-review CR-2. - The write-guard promise in the authorization notice (`src/zotpair/auth.py:156`): checked. Every write path in `apply.py` calls the guard before its request; the attachment upload is guarded through its parent item and `created_item`. - Messages about conflict stops and dry runs ("Nothing was written to either library", "Dry run: nothing was written."): checked again. Both stops come before any write to Zotero. - Known items seen again, not reported (no new evidence): ledger deferred #7 (spurious "not found after a lost answer" warnings), #8 (the stop on open choices logs `error` without `run_end` or `last_run`; the comment at sync.py:239 is true only for the plan-conflict stop), #10 (`_full` sends fields as read; the STUB-002 path writes an item twice, but only `collections` change). - `src/zotpair/_version.py`: generated file, excluded. - known_clean_surfaces: none were given, so there are no caller-cleared entries.
Source-finding IDs: STUB-001
Severity disagreement: none


## MEDIUM — fix this sprint

### Finding ID: MED-001
Source: safe-fail
Severity: MEDIUM
File: src/zotpair/engine.py
Line: 320-321, 790-794 (cause: src/zotpair/sync.py:402-403, src/zotpair/apply.py:274-279)
User-visible lie: After a run that stops after its first writes, the next run prints "Plan: 0 writes" for a folder that was renamed on one side and for an item that was removed on one side. The folder names then stay different for good. The removal comes back one run later as a false `delete_vs_change` conflict ("removed on one side and changed on the other side").
Evidence: |
  # apply.py: the pair is saved at once; the snapshot only at the end of a clean run (sync.py:403)
  self.state.folders.append(KeyPair(key, action.source.key)); ...; self.save()
  # engine.py:320 - a folder pair without a base on one side: no rename, no move, no message
  if bp is None or bg is None:
      continue
  # engine.py:790 - an item pair without a base, one copy out of the tree: no action, no message
  if sp is None or sg is None:
      if p_in and g_in:
          self.fresh_pair(match, p, g)
      return
Recommended fix: Give a new pair its base when the pair is saved, not only at the end of the run. In `Applier`, when you record a created folder, item or note, write the snapshot entries of both objects into `state.snapshot` before `self.save()`. Use the content that was sent, as `_recover_item` already does with `item_bases`. In the planner, replace the bare `continue` and `return` with a message. If a folder pair has no base and its name or parent differs, record a `folder` conflict (or at least a `plan.info` line). If an item pair has no base and only one copy is in the tree, add a `plan.warnings` line that names both keys. `docs/design-notes.md` says "a run after a crash is safe"; add a test that stops a run after a folder create and after an item create, then renames or trashes on one side.
Fix size: M
Confidence: High (reproduced with `Planner` and `build_snapshot`. Folder pair P/G, snapshot without G, personal folder renamed "Methods" to "Methods 2": run 1 plans no action. The next snapshot stores "Methods 2" / "Methods", and run 2 plans no action. Item pair without snapshot, personal copy trashed: run 1 plans nothing, and run 2 gives a `delete_vs_change` conflict.)
Source-finding IDs: SAFE-001
Severity disagreement: none

### Finding ID: MED-002
Source: safe-fail
Severity: MEDIUM
File: src/zotpair/apply.py
Line: 338-349, 412-427 (with src/zotpair/sync.py:196-201, 251-254)
User-visible lie: A Ctrl-C (or an internal error) just after Zotero answers a create batch prints "Interrupted. Log: …". The next run then makes a second copy of each note of that batch, in both libraries.
Evidence: |
  result = self._post(side, "items", objects, create=True)
  self._answered(entries)              # journal entries dropped in memory
  for index, action in enumerate(chunk):
      ...
      self.state.notes.append(pair)    # Ctrl-C here: only part of the batch is recorded
      self._logged(side, "create_note", item=key, source=action.source.key)
  self.save()
  # sync.py: the interrupt handler then saves that half-updated state
  except KeyboardInterrupt:
      _record_failure(log, state, state_path, execute, message, int(Exit.ERROR))  # state.save()
Recommended fix: Move `self._answered(entries)` after the loop, just before `self.save()`, in `_create_items` and in `_notes`. Then a state saved by a failure handler always keeps the journal of the copies that it does not record. Notes have no identifier, so the journal is their only link (`docs/design-notes.md`). Items without DOI, URL, ISBN, arXiv ID or PMID are duplicated in the same way.
Fix size: S
Confidence: Medium (the code path is certain. The trigger is a Ctrl-C or an exception in the few milliseconds of the loop. A Ctrl-C during the HTTP wait is safe: the journal is kept.)
Source-finding IDs: SAFE-002
Severity disagreement: none

### Finding ID: MED-003
Source: safe-fail
Severity: MEDIUM
File: src/zotpair/sync.py
Line: 390-403, 251-258, 192-201
User-visible lie: An error after all writes are done (the re-read for the snapshot) prints only "Error: Zotero is not reachable … Start the Zotero app" with exit 4. An interrupt or internal error during the writes prints "Interrupted. Log: …" or "Internal error: …". In both cases, nothing says that N objects were written. `zotpair status` then shows "Last run: …, error" without the count.
Evidence: |
  try:
      written = applier.run()
  except ZotpairError as exc:          # only this path adds "N objects were written"
      ...
  after = read_trees(api, pair, state)  # ZoteroUnavailable / ApiError here: no count in the message
  state.snapshot = build_snapshot(pair.cfg, state, trees, after, applier.written_keys)
  ...
  except KeyboardInterrupt:
      message = f"Interrupted. Log: {log.path}"      # no count
  except Exception as exc:
      message = f"Internal error: {type(exc).__name__}: {exc}. Log: {log.path}"
Recommended fix: Create the `Applier` before the `try` in `_sync_once`, or return it to the handler. Then `_record_failure` can add `written` to the `error` event and to `last_run`, and every handler can add "N objects were written before the error; state.json records them." For an error after `applier.run()` returned, say "All N planned writes were done; only the snapshot read failed. Run the sync again." This also limits SAFE-001: such a run has finished its writes. Round 1: SAFE-010, still present in part. Only the `ZotpairError` path inside `applier.run()` was fixed.
Fix size: S
Confidence: High
Source-finding IDs: SAFE-003
Severity disagreement: none

### Finding ID: MED-004
Source: safe-fail
Severity: MEDIUM
File: src/zotpair/auth.py
Line: 52-53, 84-85, 177-181
User-visible lie: A cron or launchd job without a keyring backend says "No local key is stored … Run `zotpair sync <pair> --execute` once in a terminal", but the key is stored, in the keyring of the terminal session. Following the advice stores the key in that keyring again, and the job fails the same way at the next run.
Evidence: |
  elif not keyring_usable():
      self.reason = "no keyring backend is available"     # silently switches to the file
  ...
  if self.uses_file:
      return self._file_keys().get(self.server_id)        # None: no word about why the file
  ...
  if not interactive:
      raise AuthorizationError(
          "No local key is stored, and this run has no terminal to ask for one. "
          f"Run `zotpair sync {pair} --execute` once in a terminal."
      )
Recommended fix: Give `authorize` the `store`, and name the store in the message. When `store.reason == "no keyring backend is available"`, say: "This session has no OS keyring, and file <path> holds no key for this Zotero. A key stored by a terminal run in the OS keyring is not readable here. Run once in a terminal with ZOTPAIR_KEY_STORE=file, and set ZOTPAIR_KEY_STORE=file in the job (README, Scheduling)." Round 1: SAFE-004, still present for the case without a backend. The locked-keyring case and the `set` and `delete` messages are fixed.
Fix size: S
Confidence: High (message text. The cron case without a backend is the case that the README "Scheduling" section describes. `docs/zotero-local-api.md` lists the headless keyring as not yet checked.)
Source-finding IDs: SAFE-004
Severity disagreement: none

### Finding ID: MED-005
Source: safe-fail
Severity: MEDIUM
File: src/zotpair/cli.py
Line: 56-58 (with src/zotpair/sync.py:255-258)
User-visible lie: An unexpected exception shows one line, such as "Internal error: KeyError: 'url'. Log: <path>". The log named there holds only the same line, and `--verbose` adds nothing. No place keeps the traceback, so the bug cannot be found without a reproduction.
Evidence: |
  # sync.py
  except Exception as exc:
      message = f"Internal error: {type(exc).__name__}: {exc}. Log: {log.path}"
      _record_failure(log, state, state_path, execute, message, int(Exit.ERROR))
      raise InternalError(message) from exc
  # cli.py
  except Exception as exc:  # noqa: BLE001 - the last net: a message and exit 1, not a traceback
      click.echo(f"Internal error: {type(exc).__name__}: {exc}", err=True)
      return int(Exit.ERROR)
Recommended fix: In `_sync_once`, add `traceback="".join(traceback.format_exception(exc))` to the `error` event of an internal error. In `cli._run`, print the traceback of `exc.__cause__` (or of `exc`) when `--verbose` is set. The key never appears in a traceback of this code (it is in a header, not in a local of the frames shown). Check this once before shipping. Round 1: SAFE-005, still present in part ("print the traceback only with `--verbose`"). The crash logging itself is fixed.
Fix size: S
Confidence: High ## LOW - L-01 `src/zotpair/cli.py:56-58`, `src/zotpair/sync.py:255-258`: `click.Abort` (Ctrl-C or end of input at "Press Enter to continue" or at an `init` choice) is a `RuntimeError`. The broad catches report it as "Internal error: Abort: ", exit 1, and `--execute` records `last_run: error`. The `except click.Abort` in `cli.main` (line 112) never sees it. Fix: catch `click.Abort` before `Exception` in both places and say "Cancelled. Nothing was written." - L-02 `src/zotpair/apply.py:597-604`, `src/zotpair/sync.py:409-418`: `_retry_uploads` drops a pending PDF with `self.warn`, not `self._warn`, so the warning is not counted. The run ends "Done: N objects written." with `last_run: ok`. Plan warnings (personal duplicates not pushed, fields not copied) are not counted either. `zotpair status` then shows "ok" for a run that printed warnings. Fix: use `_warn`, and add `len(plan.warnings)` to the result. - L-03 `src/zotpair/sync.py:192-201`, `src/zotpair/state.py:146-149`: `_record_failure` says "a second error here never hides the first", but it suppresses only `OSError`. `state.save` raises `ValueError` from `State.validate`. If a planner bug left a duplicate key, the handler raises that `ValueError` instead of the `InternalError`, and the console loses the log path. If `log.event` fails, `state.save` is skipped, because both are in one `suppress` block. Round 1: L-14, still present in part. - L-04 `src/zotpair/sync.py:347-350`, `:411-414`: `unlink` of the replaced or finished conflicts file, and the `run_end` log write, come after the final `state.save`. A `PermissionError` there turns a finished sync into "Internal error …", exit 1, and `_record_failure` overwrites `last_run: ok` with `error`. Fix: wrap these last steps in `try/except OSError` and print a warning. - L-05 `src/zotpair/engine.py:1027-1030`: a `content` choice for a field that the target item type does not have writes nothing. The choice is still logged as applied (`sync.py:400-401`), and the next snapshot absorbs the difference. It is reachable when the item type changed on one side. Round 1: SAFE-011, still present for `_content_conflict` (the one-sided case now warns: `_field_missing`). - L-06 `src/zotpair/identifiers.py:41-45`: a malformed URL no longer crashes the run, but it is dropped without a warning that names the item. Two copies whose only identifier was that URL become an `identity` conflict, or a new copy on each side. Round 1: SAFE-006, still present in part (the plan warning was not added). - L-07 `src/zotpair/apply.py:481-489`: "has no local file; not uploaded. Metadata is synced." and "annotation removal failed" drop the push for good. The message does not say that zotpair will not try again. A PDF that Zotero has not downloaded yet ("download files as needed") is never pushed later. Fix: end both messages with "zotpair does not retry; attach the PDF in the group by hand." Round 1: SAFE-008, still present in part. - L-08 `src/zotpair/api.py:268`: "Zotero rejected the stored local key." has no action. It is the final message when the retry in `run_sync` is rejected too. Round 1: L-02, still present. - L-09 `src/zotpair/api.py:137-156`: reads trust `Link: rel="next"` only and do not compare the count with `Total-Results`. Known: F040 (round 1 L-13). No new evidence. - L-10 `src/zotpair/api.py:97-101`: a `ReadTimeout` (60 s) or `RemoteProtocolError` on a GET gives "Zotero is not reachable … Start the Zotero app, and check Settings > Advanced". A slow read of a large library, with Zotero running, gets advice that does not apply. Fix: for `TimeoutException` say "Zotero did not answer within 60 s". Confidence Low: the paging and speed of the local API on large libraries are not documented. - L-11 `src/zotpair/engine.py:559-560`, `:594-603`: `_recover_item` and `_recover_note` return without a word when the source or the parent match is gone, and `Applier.run` then clears the journal (`apply.py:222`). After a lost answer, if the user deleted the source before the next run, the unpaired copy looks new. zotpair then copies it back into the library where it was deleted. Fix: add a `plan.warnings` line "copy of <source> may exist in <side>; its source is gone". - L-12 `src/zotpair/api.py:305-311`: when Zotero's answer gives no result for some indexes, `post_objects` raises before the caller records the `successful` ones. The message "gives no result for objects [i]" does not say that the other objects were written. The journal (items, notes) and name matching (folders) recover them; the written count is low. Fix: return the partial `WriteResult` with the missing indexes, and let `Applier` record, then raise. - L-13 `src/zotpair/sync.py:426-431`: when `KeyStore.delete()` fails in `run_sync`, the `AuthorizationError` is printed but not logged, and `last_run` is not updated. The `KeyRejected` stop before it logs only `error` (no `run_end`, no `last_run`). Related to known minor #8 (ledger), which covers the stop on open choices. - L-14 `src/zotpair/apply.py:549-557`, `src/zotpair/api.py:337-339`: after a lost answer to the upload registration, the retry sends `If-None-Match: *` for an attachment that may now have its file. If Zotero answers 412, `PreconditionFailed` prints "the object changed in Zotero after zotpair read it", and the pending upload is retried and warned about at every run, without end. Confidence Low: the local API answer to `If-None-Match: *` on an existing file is not documented in `docs/zotero-local-api.md`. ## FALSE-POSITIVE and INTENTIONAL - I-01 INTENTIONAL `src/zotpair/__init__.py:5-13`: the version falls back to `0.0.0+unknown` in a source tree without build. Recommended fix: none. - I-02 INTENTIONAL `src/zotpair/lock.py:22-32` (`_describe`): unreadable lock content gives "unreadable content" in a message. `flock` holds the lock, not the content. Recommended fix: none. - I-03 INTENTIONAL `src/zotpair/pdf.py:13-17` (`_subtype`): an annotation without a readable subtype is removed, and `strip_annotations` checks the copy again. Recommended fix: none. - I-04 INTENTIONAL `src/zotpair/paths.py:51-64` (`write_private`): `except BaseException` removes the temporary file and raises again. Recommended fix: none. - I-05 FALSE-POSITIVE `src/zotpair/api.py:341-342` (`upload_file`): `exists` is the documented answer when Zotero has the file. Recommended fix: none. - I-06 INTENTIONAL `src/zotpair/commands.py:72-76` (`status`): now `except ConfigError` only, with the message in the output of a read-only report. Recommended fix: none. - I-07 FALSE-POSITIVE `src/zotpair/sync.py:342-368`, `src/zotpair/conflicts.py:20`: "Nothing was written to either library" on conflicts is true: the stop comes before `ensure_key` and any write. Recommended fix: none. - I-08 FALSE-POSITIVE `src/zotpair/guard.py`, `src/zotpair/apply.py:190-212`: "Nothing more was written" (guard) and "Zotero wrote k of n objects of this batch; zotpair recorded them" are true. Each guard check runs before its batch, `self.save()` runs before `_raise_failed`, and `sync.py:395-399` adds the earlier writes. Recommended fix: none. - I-09 FALSE-POSITIVE `src/zotpair/engine.py:1255-1259`: personal duplicates are not pushed, with a warning at each run. Recommended fix: none. - I-10 INTENTIONAL `src/zotpair/tree.py:140-144`, `src/zotpair/api.py:199-204`: children of items outside the tree are skipped, and a 404 for a key means deleted for good. Recommended fix: none. - I-11 INTENTIONAL `src/zotpair/apply.py:246-256` (`_create_folders`): `except UnresolvedRef: continue` waits for the parent folder in a later pass. When no folder can proceed, it raises with the folder paths and "This is a bug". Recommended fix: none. - I-12 INTENTIONAL `src/zotpair/apply.py:517-530`, `:549-557` (`_attachment`, `_push`): `except ApiError` warns, counts the warning, keeps the upload in `pending_uploads`, and retries it at the next run. `KeyRejected`, `WriteOutcomeUnknown` and guard errors still stop the run. Recommended fix: none. - I-13 INTENTIONAL `src/zotpair/sync.py:240-247`, `:259-264`: `contextlib.suppress(OSError)` around the log write before a re-raise, and the log pruning that only warns, keep the first error visible. Recommended fix: none. - I-14 INTENTIONAL `src/zotpair/auth.py:121-124` (`delete`): `PasswordDeleteError` means that no key was stored; other keyring errors raise with a manual action. Recommended fix: none. ## Round 1 status Fixed: SAFE-001 (partial batch), SAFE-002 (lost answer: journal and message; see SAFE-002 above for a remaining window), SAFE-003, SAFE-007, SAFE-009, and L-01, L-03, L-04, L-05, L-06, L-07, L-09, L-10, L-11, L-12. Still present in part: SAFE-004 (now SAFE-004), SAFE-005 (now SAFE-005), SAFE-006 (L-06), SAFE-008 (L-07), SAFE-010 (now SAFE-003), SAFE-011 (L-05), L-14 (L-03). Still present: L-02 (L-08), L-13 (L-09, known F040). ## What is done well - Each create batch is journaled in `state.json` before it is sent, and the planner pairs the copies after a lost answer. - `post_objects` checks that every index of a batch has a result, and `Applier` records the successful ones before it stops. - PDF pushes are recorded before any write and retried, and the retry checks that the item still belongs. - `WriteOutcomeUnknown` separates "nothing was sent" (`ConnectError`) from "Zotero may have applied it". - Folder and note pairs leave `state.json` only after their write. - The lock is `flock`: a crash frees it, and a lock left by a killed run gives a warning, not a block. - Every failure after the log opens writes `error` and `run_end`, and `last_run` records it. ## Fix order 1. SAFE-002 (S): move `_answered` after the records. It is a two-line change that closes a duplicate path for notes. 2. SAFE-003 (S) and SAFE-005 (S): the written count and the traceback in every failure path. 3. SAFE-004 (S): the message for a session without keyring. 4. SAFE-001 (M): a base for each new pair when it is saved, and messages instead of the bare `continue`. 5. The LOW items, starting with L-01, L-02 and L-04, which give a wrong result line for a finished run.
Source-finding IDs: SAFE-005
Severity disagreement: none


## LOW — defer

_None._

## False positives / intentional patterns

_None._

## Cross-audit gaps (tuning signal)

- HIGH-001: mock-stub caught it — safe-fail could have caught it independently (it is a stop on an error path between two saves) and did not; the separate pr-review silent-failure run did catch it (`pr-review/errors.md` ERR-1) — tuning: ask safe-fail to walk each "save state, then write" pair for a stop between them.

## Coverage notes

- Profiles loaded: python.
- File globs scanned: `src/zotpair/**/*.py`.
- File globs excluded: `tests/`, `.pixi/`, caches.
- Tools that ran: vulture (by the orchestrator, `--min-confidence 60`), ruff, mypy, pyright, grep sweeps.
- Tools unavailable: none.
- Scopes the specialists could not reach: real Zotero answers (checked afterwards by the orchestrator: a second upload gets 412).

## Source reports
- Safe-fail: `docs/review/2026-12-v1-round2/dishonest-code-audit/SAFE-FAIL-AUDIT.md`
- Mock/stub: `docs/review/2026-12-v1-round2/dishonest-code-audit/MOCK-STUB-AUDIT.md`
- Machine-readable: `AGGREGATE.json` (this directory)
