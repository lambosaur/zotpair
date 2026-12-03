# Dishonest Code Audit: src/zotpair/**/*.py on feat/v1

Date: 2026-12-03
Scope: src/zotpair/**/*.py on feat/v1

No stub, placeholder or canned data ships in `src/zotpair/`; the lies sit in failure and recovery paths, where the CLI reports a state of the libraries or of `state.json` that is not true.

## Combined verdict

- HIGH findings: 4 safe-fail + 1 mock/stub - 0 dedup overlaps = **5**
- MEDIUM: 7 safe-fail + 3 mock/stub - 1 dedup overlaps = **9**
- LOW: 0 safe-fail + 0 mock/stub - 0 dedup overlaps = **0**
- FALSE-POSITIVE / INTENTIONAL: 0

- **Writes not recorded, or intent recorded too early (HIGH-001, HIGH-002, HIGH-003, HIGH-005).** `state.json` and the libraries disagree after a partial batch, a lost response, a stop before a planned delete, or a forced folder delete planned together with a create. Shared notes and items without identifiers cannot be re-matched, so the next run duplicates or resurrects them while the messages say nothing was written.
- **Key storage messages do not match the keyring state (HIGH-004).** A locked or unreachable keyring is reported as "no key stored" or "no keyring backend", so the documented cron set-up fails with a misleading exit 4.

## HIGH — block before ship

### Finding ID: HIGH-001
Source: safe-fail
Severity: HIGH
File: src/zotpair/api.py
Line: 232-245
User-visible lie: A per-object failure in a batch prints "Nothing more was written. Run the sync again.", but the other objects of the same batch were written, and the rerun creates them again.
Evidence: |
  body = response.json()
  failed = body.get("failed") or {}
  for index, info in failed.items():
      obj = objects[int(index)]
      label = obj.get("key") or obj.get("title") or obj.get("name") or index
      if info.get("code") == 412:
          raise PreconditionFailed(
              f"{kind} {label} in {lib.prefix} changed in Zotero after zotpair read it. "
              "Nothing more was written. Run the sync again."
          )
      raise ApiError(...)
  # never reached on failure: the `successful` keys of the same batch are dropped
Recommended fix: Parse `successful`, `unchanged` and `failed` before any exception. Return them in `WriteResult`. Check that every index of the batch is in exactly one of the three, else raise `ApiError`. In `Applier`, record each successful create (`_record_created_item`, `state.notes.append`, `state.folders.append`), add the successful count to `self.written`, and call `self.save()`. Then raise one error that names the failed objects and says "N other objects of this batch were written." Make `tests/fake_zotero.py` able to answer a mixed batch: now it answers all-or-nothing (`_post_objects`, lines 376-377), so no test can see this case. `docs/zotero-local-api.md` lists the 412-in-`failed` behaviour as an open point.
Fix size: M
Confidence: High (reproduced: a mock answer with `successful: {0}` and `failed: {1: 412}` raises `PreconditionFailed` and the key of object 0 is lost).
Source-finding IDs: SAFE-001
Severity disagreement: none

### Finding ID: HIGH-002
Source: safe-fail
Severity: HIGH
File: src/zotpair/api.py
Line: 71, 78-87
User-visible lie: When the answer to a write is lost or late (`ReadError`, `ReadTimeout` after 60 s), zotpair prints "Zotero is not reachable … Start the Zotero app", but Zotero runs and has applied the write. The rerun then duplicates the notes in both libraries.
Evidence: |
  self.client = client or httpx.Client(base_url=BASE_URL, timeout=60.0)
  ...
  try:
      response = self.client.request(method, path, headers=headers, **kwargs)
  except httpx.TransportError as exc:
      raise ZoteroUnavailable(
          f"Zotero is not reachable at {BASE_URL} ({exc.__class__.__name__}). "
          "Start the Zotero app, and check Settings > Advanced > "
          '"Allow other applications on this computer to communicate with Zotero".'
      ) from exc
Recommended fix: Split the cases. `httpx.ConnectError` and `ConnectTimeout`: keep the present message (nothing was sent). Any other `TransportError` on `POST` or `DELETE`: raise an error such as "Zotero did not answer the write of N items in groups/X. Zotero may have applied it. Run `zotpair sync <pair>` (dry run) and check the plan for duplicates before `--execute`." Before a create batch, save the planned creates as pending in `state.json` (source key and write token). On the next run, read the destination for objects that carry those sources, or re-send the same `Zotero-Write-Token` while Zotero has not restarted. Without this, a lost answer to a `CreateNote` batch always duplicates the notes.
Fix size: L
Confidence: High (reproduced with `FakeZotero.lose_response_at`: one shared note gave 2 notes in the group copy and 2 notes in the personal item, and the run printed the "Start the Zotero app" message with exit code 4). The test `test_acceptance.py:451` uses items with a DOI only, so matching hides the loss.
Source-finding IDs: SAFE-002
Severity disagreement: none

### Finding ID: HIGH-003
Source: safe-fail
Severity: HIGH
File: src/zotpair/apply.py
Line: 1-4, 120-125
User-visible lie: The module promises that "a crash or a 412 response keeps the matches", but `run()` saves matches without the folders and notes that it will delete or trash later. After any stop before phase 6 or 9, the next run creates again the folder or note that the user deleted.
Evidence: |
  # apply.py docstring
  `state.json` is saved after each batch, so a crash or a
  412 response keeps the matches of the batches that Zotero accepted.

  def run(self) -> int:
      self.state.items = self.plan.items
      self.state.folders = self.plan.folders   # pairs of DeleteFolder already removed
      self.state.notes = self.plan.notes       # pairs of TrashNote already removed
      self.save()
  # engine.py:477-478  `if pair in self.plan.folders: self.plan.folders.remove(pair)`
  # engine.py:878-883  TrashNote planned, then `self.plan.notes.remove(pair)`
Recommended fix: Keep each folder pair and note pair in `state` until its write succeeds. `_delete_folders` already removes the folder pair after the delete (lines 367-369); do the same for notes in `_notes` after the trash write. The planner can mark the pairs to drop (for example `plan.drop_folders`, `plan.drop_notes`), and `Applier` removes them after the write. Add a test: delete a personal folder, stop the run at its first write, check the next plan.
Fix size: M
Confidence: High (reproduced: personal folder `models` deleted, Zotero down at the first write, exit 4, nothing written; the next dry run plans `personal  create folder "Test group/models"`).
Source-finding IDs: SAFE-003
Severity disagreement: none

### Finding ID: HIGH-004
Source: safe-fail
Severity: HIGH
File: src/zotpair/auth.py
Line: 39-72, 110-114
User-visible lie: When the OS keyring is locked, errors, or is not reachable (cron, launchd, no D-Bus), zotpair says "No local key is stored" and tells the user to do the terminal run that they already did. When the keyring rejects a write, it says "No keyring backend is available".
Evidence: |
  if keyring_usable():
      try:
          value = keyring.get_password(SERVICE, self.server_id)
      except keyring.errors.KeyringError:
          value = None                          # error dropped, no log
  ...
      try:
          keyring.set_password(SERVICE, self.server_id, key)
          return None
      except keyring.errors.KeyringError:
          pass                                  # then: "No keyring backend is available"
  ...
      with contextlib.suppress(keyring.errors.KeyringError):
          keyring.delete_password(SERVICE, self.server_id)
Recommended fix: Return the cause with the result. On `KeyringError` in `get`, keep the exception, and if the file has no key raise `AuthorizationError("The OS keyring <name> did not give the key (<error>). …")` instead of "No local key is stored". When `keyring_usable()` is false and there is no file, say "No OS keyring in this session, and no fallback file. A key stored by a terminal run in the keyring is not readable here", and give the way to put the key in the fallback file. In `set`, put the keyring error in the warning instead of "No keyring backend is available". In `delete`, warn when the keyring delete fails; else the retry in `run_sync` re-reads the rejected key. `uses_file()` is also true when a stale fallback file exists and the keyring holds the key, so every run prints the false "No keyring backend" warning. `commands.status` prints "Key: not stored" in the same cases (commands.py:88-90). `README.md` lines 137-138 promise that a job without a keyring uses the fallback file; this is true only if the terminal run also had no keyring.
Fix size: M
Confidence: High (reproduced with a keyring backend that raises `KeyringLocked`: `get()` returns None, `ensure_key` raises "No local key is stored…", `set()` returns "No keyring backend is available…"). ## MEDIUM
Source-finding IDs: SAFE-004
Severity disagreement: none

### Finding ID: HIGH-005
Source: mock-stub
Severity: HIGH
File: src/zotpair/engine.py
Line: 341
User-visible lie: The conflicts file says `folder ... personal = apply the personal state on both sides`. When the folder was deleted in the personal library and renamed in the group, choosing `personal` plans `create folder` in the personal library as well as `delete folder` in the group. The run prints "Done: 2 objects written." and exits 0. The next run creates the folder in the group again, so the folder exists on both sides: the deletion the user chose is undone.
Evidence: |
  # engine.py:415-417 (_folder_conflict, the user chose the deleted side)
          else:
              self.deleting[live_side].add(live.key)
              self._delete_folder(live_side, live.key, pair, force=True)
  # engine.py:477-478 (_delete_folder drops the folder match)
          if pair in self.plan.folders:
              self.plan.folders.remove(pair)
  # engine.py:339-341 (_plan_new_folders runs later in the same loop; it skips matched and
  # creating keys, but not keys in self.deleting, so the doomed folder looks new)
          matched = {getattr(p, side) for p in self.plan.folders}
          todo = (k for k in tree.folders if k not in matched and k not in self.creating[side])
  # Probe output, run 2 (choice: personal):
  #   personal  create folder "Test group/bench2"
  #   group     delete folder "Test group/bench2"
  #   Done: 2 objects written.
  # Run 3:  group  create folder "PANORAMA/bench2"
  # End state: personal ['...', 'bench2', ...], group ['bench2', 'models']
Recommended fix: In `_plan_new_folders`, also skip `k in self.deleting[side]`. Add a test to `tests/test_policies.py`: delete a folder in the personal library, rename it in the group, choose `personal`, and assert that the folder is gone on both sides after two runs.
Fix size: S
Confidence: High ## MEDIUM (TODO/FIXME on real concerns)
Source-finding IDs: STUB-001
Severity disagreement: none


## MEDIUM — fix this sprint

### Finding ID: MED-001
Source: safe-fail
Severity: MEDIUM
File: src/zotpair/sync.py
Line: 187-216
User-visible lie: After a crash with a Python exception, a Ctrl-C, or an error before the run log opens, `zotpair status` still shows the previous "Last run: …, ok", and the session log has no `error` or `run_end` event.
Evidence: |
  with lock:
      cfg = load(folder / "config.yaml")
      server_id = api.ping()                 # ZoteroUnavailable: no log, no last_run
      ...
      pair = resolve_pair(api, name, folder, cfg)   # MissingError: same
      log = RunLog(folder / "logs", log_id, run)
      ...
      try:
          return _run(pair, state, state_path, execute, api, console, log, run, server_id)
      except ZotpairError as exc:            # JSONDecodeError, KeyError, OSError,
          log.event("error", ...)            # httpx.DecodingError, click.Abort: not caught
Recommended fix: Open the `RunLog` before `ping` and `resolve_pair`, inside the `try`. Add a second handler `except BaseException as exc` that logs `error` with `type(exc).__name__`, saves `last_run = {"result": "crash", …}` when `execute` is true, and re-raises. In `cli._run`, catch `Exception` after `ZotpairError`, print "Internal error: <type>: <message>. Details in <log path>. Writes up to the error are in the log.", and return `Exit.ERROR`; print the traceback only with `--verbose`. Wrap `response.json()` in `api.py` (lines 121, 198, 232, 276) so that a non-JSON answer is an `ApiError`. `cli.main` prints only "Aborted." on Ctrl-C (cli.py:107-109), also during `--execute` writes.
Fix size: M
Confidence: High
Source-finding IDs: SAFE-005
Severity disagreement: none

### Finding ID: MED-002
Source: safe-fail
Severity: MEDIUM
File: src/zotpair/identifiers.py
Line: 37-51
User-visible lie: One item with a malformed URL (`http://host:80a/`, `http://[x/`) in either tree stops every sync with a Python traceback that names no item.
Evidence: |
  def norm_url(value: str | None) -> str | None:
      if not value or "://" not in value:
          return None
      parts = urlsplit(value.strip())        # ValueError: Invalid IPv6 URL
      host = (parts.hostname or "").lower()
      if parts.port:                         # ValueError: Port could not be cast to integer
          host = f"{host}:{parts.port}"
Recommended fix: Catch `ValueError` in `norm_url` and return None (no URL identifier), and add a plan warning that names the item key and the bad URL. `engine._plan_unmatched_items` calls `Identifiers.of` for each free item (engine.py:957-974), so one item blocks the whole pair.
Fix size: S
Confidence: High (checked with the project interpreter: `Identifiers.of({"url": "http://example.org:80a/x"})` raises `ValueError`).
Source-finding IDs: SAFE-006
Severity disagreement: none

### Finding ID: MED-003
Source: safe-fail
Severity: MEDIUM
File: src/zotpair/api.py
Line: 91-100
User-visible lie: On Zotero 10 with the local API turned off, zotpair says "The Zotero app (version 10.0.9) has no local API with write support. zotpair needs Zotero 10 or later."
Evidence: |
  response = self._send("GET", "")
  server_id = response.headers.get("Zotero-Server-ID")
  if response.status_code != 200 or not server_id:
      version = response.headers.get("X-Zotero-Version", "unknown")
      raise ZoteroUnavailable(
          f"The Zotero app (version {version}) has no local API with write support. "
          "zotpair needs Zotero 10 or later."
      )
Recommended fix: Branch on the status. 403: "The local API of Zotero is off. Turn on Settings > Advanced > 'Allow other applications on this computer to communicate with Zotero'." Other non-200: give the status and the first 200 characters of the body. 200 without `Zotero-Server-ID`: keep the version message. The port 23119 also serves the browser connector when the local API is off, so the `TransportError` message in `_send` (which names this setting) does not appear in that case.
Fix size: S
Confidence: Medium (the 403 for a disabled local API comes from the Zotero source, not checked here; the contradictory message is reproduced with a mock 403 and `X-Zotero-Version: 10.0.9`).
Source-finding IDs: SAFE-007
Severity disagreement: none

### Finding ID: MED-004
Source: safe-fail
Severity: MEDIUM
File: src/zotpair/apply.py
Line: 302-322
User-visible lie: A PDF that is not uploaded is reported as "has no local file" for any HTTP error, and the run ends with "Done", exit code 0 and `last_run: ok`, although zotpair never tries that upload again.
Evidence: |
  source = self.api.file_path(self.libs["personal"], action.attachment)
  if source is None or not source.is_file():
      message = (f'PDF "{action.filename}" of personal item {action.parent.key} '
                 "has no local file; not uploaded. Metadata is synced.")
      self.warn(message)
      ...
      continue
  ...
      removed = strip_annotations(source, stripped)
  except Exception as exc:  # noqa: BLE001 - any PDF error skips this upload only
Recommended fix: In `api.file_path` (api.py:165-173) return None only for 404 and a non-`file` scheme; raise `ApiError` for 401 and 5xx. Narrow the catch to `(pikepdf.PdfError, ValueError, OSError)`, so that a bug in `pdf.py` is not reported as a PDF problem. Count the skipped uploads, print them in the final line ("Done: N objects written; 2 PDFs not uploaded, see warnings"), store them in `last_run`, and say in the warning that zotpair does not retry (uploads are planned only when the group copy is created, engine.py:1066).
Fix size: S
Confidence: High (a mock 500 on `file/view/url` returns None).
Source-finding IDs: SAFE-008
Severity disagreement: none

### Finding ID: MED-005
Source: both
Severity: MEDIUM
File: src/zotpair/apply.py
Line: 332-335
User-visible lie: When the file upload fails after the attachment item was created, the error names only the upload; the group keeps an attachment item without a file, and no later run reports or repairs it.
Evidence: |
  done = self._post("group", "items", [attachment], create=True)
  key = str(done[0]["key"])
  self.guard.created_item("group", key)
  self.api.upload_file(self.libs["group"], key, stripped, action.filename)
  # ApiError "Upload of KEY returned HTTP 500." ; the item KEY stays in the group
Recommended fix: Catch `ApiError` and `OSError` around `upload_file`, log an `error` event with the attachment key, and say "The attachment item KEY in the group has no file. Delete it in Zotero, or attach the PDF by hand." Do not stop the whole run for one upload, as the PDF-error path already does. Count it with the skipped uploads of SAFE-008.
Fix size: S
Confidence: High
Source-finding IDs: SAFE-009, STUB-003
Severity disagreement: none

### Finding ID: MED-006
Source: safe-fail
Severity: MEDIUM
File: src/zotpair/sync.py
Line: 211-216
User-visible lie: An error in the middle of `--execute` prints only the failed request (for example "Write of 50 items in groups/1 returned HTTP 500"), with the same exit code 1 as a config error; nothing says that earlier batches were written.
Evidence: |
  except ZotpairError as exc:
      log.event("error", message=str(exc), exit=int(exc.exit_code))
      if execute and not isinstance(exc, ConflictsOpen | KeyRejected) and state_path.exists():
          state.last_run = {"time": iso(), "result": "error", "message": str(exc)}
          state.save(state_path)
      raise
Recommended fix: Keep the `Applier` in a variable that the handler can read. Add `written` to `last_run` and to the `error` event, and print "N objects were written before the error; see <log path>" when N > 0.
Fix size: S
Confidence: High
Source-finding IDs: SAFE-010
Severity disagreement: none

### Finding ID: MED-007
Source: safe-fail
Severity: MEDIUM
File: src/zotpair/engine.py
Line: 744-767
User-visible lie: A field change on one side is dropped without a note when the matched item on the other side has another item type without that field; the plan says nothing, and the next snapshot absorbs the change.
Evidence: |
  p_ch = bp is None or pv != bp.get(name)
  g_ch = bg is None or gv != bg.get(name)
  fill_g = p_ch and not is_empty(pv) and name in g.data and is_empty(gv)
  fill_p = g_ch and not is_empty(gv) and name in p.data and is_empty(pv)
  ...
  elif p_ch and not g_ch and name in g.data:
      self._write_field("group", g, name, pv)
  elif g_ch and not p_ch and name in p.data:
      self._write_field("personal", p, name, gv)
  # name not in the other item's data: no action, no info, no warning
Recommended fix: When a changed field is missing from the other item, add `plan.info` "Field publicationTitle of item KEY not copied: the group copy (preprint) has no such field." The same applies to `_content_conflict` (lines 782-785): a choice on such a field is logged as applied but writes nothing.
Fix size: S
Confidence: Medium (items of different types match by DOI; the skip itself is probably wanted, because Zotero rejects unknown fields; the silence is the problem). ## LOW - L-01 `src/zotpair/apply.py:146-152`: `except ApiError: continue` in `_create_folders`, then "Folder parents cannot be resolved. Run `zotpair sync` again." The message names no folder, and a rerun does not fix a planner bug. Fix: collect the paths of the pending folders and the `ApiError` text into the message. - L-02 `src/zotpair/api.py:210`, `src/zotpair/sync.py:324-329`: "Zotero rejected the stored local key." has no action (`errors.py` says each message states the action). The retry prints "zotpair asks for a new one", but if the keyring delete failed (SAFE-004), it reads the same key and fails again with the same bare message. - L-03 `src/zotpair/lock.py:47-60`: a lock file that is empty, not JSON, or not readable counts as stale and is deleted. Another run between `os.open` and `json.dump` sees an empty file and takes the lock: two runs at once. The message says "process -1, started ?". `unlink` of a lock without permission raises a traceback. Fix: write the lock to a temporary file, then `os.link` it into place; treat an unreadable lock as held, with its path in the message. - L-04 `src/zotpair/sync.py:172-173` and `:309-313`: the old conflicts file is deleted before `state.save`. If the save fails, `state.json` points to a deleted file, and the next run says "Restore the file", which zotpair deleted. Fix: save the state first, then delete the old file. - L-05 `src/zotpair/sync.py:315`, `src/zotpair/logs.py:43`: an `OSError` in `logs.prune` after a successful sync gives a traceback and exit 1, before "Done" is printed; the user thinks the sync failed. Fix: catch `OSError` in `prune` and warn. - L-06 `src/zotpair/state.py:129`, `src/zotpair/config.py:130-133`, `src/zotpair/conflicts.py:97-100`: `State.load` does not catch `AttributeError` (a `state.json` that holds a list); `config.load` and `conflicts.read` do not wrap `OSError` and `UnicodeDecodeError`. Each gives a traceback instead of a `ConfigError` with the path. - L-07 `src/zotpair/conflicts.py:118-124`, `src/zotpair/sync.py:250-254`: `read` checks a choice against the `options` of the file, which the user can edit. An edited option passes, then the run prints "Choice … no longer applies; dropped", which is false: the conflict still exists, the choice is not valid. Fix: check the choice against the options of the conflict type (`identity`: same/different, else personal/group). - L-08 `src/zotpair/commands.py:40-46`: `init` writes `config.yaml`, then asks for the key. On "Deny", the message is "Zotero authorization denied. Nothing was written.", and `zotpair init <pair>` again refuses with "already exists". Fix: in `init`, say "config.yaml is created; the key will be asked at the first `sync --execute`." - L-09 `src/zotpair/api.py:115-116`: every 404 is `MissingError` (exit 5, "personal collection or group missing"). A tree folder deleted during the read gives exit 5 and "Not found in Zotero: users/0/collections/K/items." Fix: use exit 5 only for the root and the group; say "changed during the read, run again" otherwise. - L-10 `src/zotpair/apply.py:114`: `self.written += len(objects)` counts objects that Zotero reported as `unchanged`, so "Done: N objects written." can overstate. - L-11 `src/zotpair/commands.py:68-76`: for an empty conflicts file, status prints "cannot read: 'NoneType' object has no attribute 'get'". Its open-choice count does not check ids, so status can say "0 open choices" while `sync` stops with a `ConfigError` on the same file. The broad catch itself is intentional (see I-06). - L-12 `src/zotpair/auth.py:110-114`: the message has the literal text `zotpair sync <pair> --execute`; the pair name is known to the caller. - L-13 `src/zotpair/api.py:108-129`: the reads trust that `Link: rel="next"` is the only paging signal and do not compare the count with `Total-Results`. A truncated read looks like removed items. Confidence Low: the paging of the local API is not documented in `docs/zotero-local-api.md`. - L-14 `src/zotpair/sync.py:213-215`: when the handler's `state.save` or `log.event` raises `OSError`, it hides the first error behind a second traceback. ## FALSE-POSITIVE and INTENTIONAL - I-01 INTENTIONAL `src/zotpair/__init__.py:5-13`: the version falls back to `0.0.0+unknown` in a source tree without build. Visible in `--version`; no effect on sync. Recommended fix: none. - I-02 INTENTIONAL `src/zotpair/lock.py:14-21` (`_running`): `PermissionError` means that the process exists under another user, so "running" is correct. Recommended fix: none. - I-03 INTENTIONAL `src/zotpair/pdf.py:12-16` (`_subtype`): an annotation without a readable subtype is removed; this fails toward removal, and `strip_annotations` checks the copy again (lines 61-63). Recommended fix: none. - I-04 INTENTIONAL `src/zotpair/paths.py:41-54` (`write_private`): `except BaseException` removes the temporary file and raises again. Correct. Recommended fix: none. - I-05 FALSE-POSITIVE `src/zotpair/api.py:277-278` (`upload_file`): `if auth.get("exists"): return` is the documented answer when Zotero already has the file. Recommended fix: none. - I-06 INTENTIONAL `src/zotpair/commands.py:75` (`status`): `except Exception` in a read-only report, with the error text in the output. Recommended fix: none for the catch; see L-11 for the message. - I-07 FALSE-POSITIVE `src/zotpair/sync.py:273-281`, `src/zotpair/conflicts.py:20`: "Nothing was written to either library" on conflicts is true: the conflict check comes before any write. Recommended fix: none. - I-08 FALSE-POSITIVE `src/zotpair/guard.py:40-64`: "Nothing more was written" in `WriteGuardError` is true: each guard check runs before its batch is sent. Recommended fix: none. - I-09 FALSE-POSITIVE `src/zotpair/engine.py:995-999`: personal duplicates are not pushed, but a warning is printed and logged on each run. Recommended fix: none. - I-10 INTENTIONAL `src/zotpair/tree.py:127-128`, `src/zotpair/api.py:153-163`: annotations and children of items outside the tree are skipped; missing keys in `items_by_key` mean deleted items. Recommended fix: none. ## What is done well - `write_private` writes each file of a pair atomically with mode 0600. - The write guard checks every write against the pair before it is sent, with clear messages. - `config.parse` and `conflicts.read` give one message per problem, with the key, the file and the action. - `strip_annotations` checks its output again and fails rather than upload a PDF with annotations. - `ZotpairError` carries its exit code, and `cli._run` maps it in one place. ## Fix order 1. SAFE-003 (M): keep pairs until their write succeeds. It needs no Zotero facts. 2. SAFE-001 (M) and SAFE-002 (L): record partial and possibly-applied creates. Extend `tests/fake_zotero.py` to answer mixed batches first. 3. SAFE-004 (M): keyring causes in messages; this blocks the documented cron use. 4. SAFE-006 (S), SAFE-007 (S), SAFE-008 (S), SAFE-009 (S), SAFE-010 (S): small message and catch fixes. 5. SAFE-005 (M): crash logging and `last_run`.
Source-finding IDs: SAFE-011
Severity disagreement: none

### Finding ID: MED-008
Source: mock-stub
Severity: MEDIUM
File: src/zotpair/engine.py
Line: 264
User-visible lie: In the same forced folder delete (STUB-001, with an item in the folder), the plan updates the group item in phase 3 ("leave folder") and then moves it to the review folder in phase 8. The phase 8 move still uses the version read before phase 3. Zotero answers 412 and zotpair prints "Error: items 2222222B in groups/111 changed in Zotero after zotpair read it. Nothing more was written. Run the sync again." Nobody else changed the item: zotpair changed it earlier in the same run. When the user runs again as told, zotpair prints "Choice 'personal' for folder:... no longer applies; dropped." and asks a new `delete_vs_change` question. The folder created in phase 1 stays.
Evidence: |
  # engine.py:457-467 (forced delete: UpdateItem on each item in the folder)
              for item in self._folder_empty_after(side, key):
                  if item.key in tree.items:
                      detach.append(item.key)
                      ...
                      self.set_folders(side, item, rest or [Ref(side, tree.root)], f'leave folder ...')
  # engine.py:264-268 (review: a separate ReviewItem that keeps the version read at the start)
          self.plan.actions.append(
              ReviewItem(
                  side=side,
                  key=item.key,
                  version=item.version,
  # Probe plan, run 2:
  #   group  update item 2222222B "A": leave folder "Test group/bench2"
  #   group  move item 2222222B "A" to the review folder (removed in the personal library)
  #   Error: items 2222222B in groups/111 changed in Zotero after zotpair read it. ...
Recommended fix: Plan at most one write for each item in each run. When `review()` runs for an item that already has an `UpdateItem` (or the reverse), merge the review move into that action. Another option: skip the forced-delete detach for items in `self.reviewed`. This only works if `_folder_conflict` runs after item planning, as `_plan_folder_deletions` already does. Add a regression test with an item in the folder.
Fix size: M
Confidence: High
Source-finding IDs: STUB-002
Severity disagreement: none

### Finding ID: MED-009
Source: mock-stub
Severity: MEDIUM
File: src/zotpair/api.py
Line: 298
User-visible lie: When a multi-object write comes back with some objects in `failed`, `post_objects` raises on the first failure and drops the `successful` entries of the same batch. The message ends "Nothing more was written." But Zotero accepted the other objects of that batch, and they are not in `state.json` or the session log. Created copies are not recorded as matches. A standalone shared note, or an item with no identifier, then looks like a new item on the next run, and zotpair copies it back to the other side: a duplicate.
Evidence: |
  body = response.json()
          failed = body.get("failed") or {}
          for index, info in failed.items():
              obj = objects[int(index)]
              label = obj.get("key") or obj.get("title") or obj.get("name") or index
              if info.get("code") == 412:
                  raise PreconditionFailed(
                      f"{kind} {label} in {lib.prefix} changed in Zotero after zotpair read it. "
                      "Nothing more was written. Run the sync again."
                  )
              raise ApiError(
Recommended fix: Raise only after the successes are returned, for example with an exception that carries the `WriteResult`. In `Applier`, record and log the accepted objects of the batch (matches, `write` events, `save()`), then stop. Make `tests/fake_zotero.py` able to return mixed `successful` and `failed` results. Today it returns all or nothing (fake_zotero.py:376-377), so the tests cannot see this. `docs/zotero-local-api.md` lists per-object failure as an open point that has not been checked.
Fix size: M
Confidence: Medium ## LOW (cosmetic markers) - `src/zotpair/plan.py:196`: the planner fills `DeleteFolder.detach` (engine.py:455-474), but `Applier._delete_folders` never reads it. The comment "items to take out first" suggests that the applier does this. The real take-out is the separate `UpdateItem`. Dead field, misleading comment. - `src/zotpair/engine.py:424`: the placeholder `Item(key="(subfolder)")` stands for "a live subfolder is left". The forced path (engine.py:458) drops it without notice. The early return also skips the items of the folder itself. Zotero deletes the subfolders with the folder, but the plan line says only `delete folder "X"`. Not reproduced. Related to STUB-001. - `src/zotpair/apply.py:114`: `self.written += len(objects)` also counts objects that Zotero returns as `unchanged`, so "Done: N objects written." and `last_run.written` can be too high. - `src/zotpair/api.py:232`: `file_path` returns None on any non-200 answer. The warning then says the PDF "has no local file", even when the cause was an API error. - `src/zotpair/auth.py:58-61`: if a keyring backend exists but raises `KeyringError`, the key goes to the fallback file. The warning (auth.py:84) then says "No keyring backend is available". The same text shows when an old fallback file exists next to a working keyring (`uses_file`, auth.py:72; `location`, auth.py:77). - `src/zotpair/commands.py:202`: after `init` stored a key ("Key stored."), `status` prints "Key: unknown until the first `sync --execute`." - `src/zotpair/sync.py:252`: a dry run prints "Choice ... no longer applies; dropped.", but a dry run changes nothing in the conflicts file. - `src/zotpair/sync.py:211`: only a `ZotpairError` updates `state.last_run` and logs `error`. Another exception during apply (for example a `KeyError` at apply.py:163/221/266 if Zotero leaves out an index, or a JSON decode error) leaves `status` showing the result of the previous run, and the log has no `run_end`. - `src/zotpair/sync.py:116`: the `execute` parameter of `print_plan` is never used. - `src/zotpair/sync.py:41-42`: `Console.verbose` and `Console.lines` are never read. `--verbose` works through `logging` (api.py:152). - `src/zotpair/tree.py:105`: `Tree.other_collections` (model.py:347) is computed and never read. - `src/zotpair/api.py:123`: `WriteResult.library_version` and `WriteResult.unchanged` are parsed and never read. - `src/zotpair/conflicts.py:264`: the file header says identity conflicts mean "no shared DOI, URL or ISBN". Matching also uses the arXiv ID and the PMID (identifiers.py:138). - `src/zotpair/sync.py:264`: spec section 9 says "`status` and each run print the time of the last run". `sync` never prints `state.last_run`. This is a gap against the spec, not a false claim in the code. - `src/zotpair/engine.py:1012-1023`: if the user answers `same` to two identity conflicts that share one personal item, the second answer does nothing, but the plan still prints it as an applied choice. - `src/zotpair/lock.py:378-386`: another run's lock file, read between its `os.open` and its `json.dump`, parses as invalid. It is then removed as "stale", and the message is wrong (race window). --- ## What I deliberately did NOT flag - vulture "unused function" `init`, `sync`, `status_command` (`src/zotpair/cli.py:72/81/91`): click registers them through decorators. - vulture "unused variable" `arxiv` (`src/zotpair/identifiers.py:136`): read through `getattr` in `Identifiers.values`. - vulture `exc_type`, `tb` (`src/zotpair/lock.py:74/76`): the `__exit__` signature of the context-manager protocol. - `class _Dumper(yaml.SafeDumper): pass` (`src/zotpair/yamlio.py:29`): an empty subclass that holds a registered representer. - `pass` in `except keyring.errors.KeyringError` (`src/zotpair/auth.py:59`): falls through to the fallback file, and the caller prints a warning. The docstring documents this. Only the wording of the warning is a LOW. - Variables named `todo` (`src/zotpair/tree.py:84`, `src/zotpair/model.py:216`, `src/zotpair/engine.py:341`): worklists, not markers. - `make_api()` "Tests replace this function" (`src/zotpair/cli.py:19`): a test seam. In production it returns a real `LocalApi`. - Broad `except Exception` in `src/zotpair/apply.py:315` (prints a warning, logs an `error` event, skips only that PDF) and in `src/zotpair/commands.py:185` (`status` prints "cannot read: ..."): honest reporting. - PDF skip warnings (`src/zotpair/apply.py:303-322`): they state that the file was not uploaded and why. - `_subtype` returns None on a malformed annotation (`src/zotpair/pdf.py:15`): the annotation is then removed. This is the safe default, and a check after the removal confirms the result. - Messages about conflict stops and dry runs ("Nothing was written to either library", "Dry run: nothing was written."): checked. The conflict stop and the dry-run return both come before any write to Zotero or `state.json`. - The write-guard promise in the authorization notice (`src/zotpair/auth.py:94`): checked. Every write path in `apply.py` calls the guard before its request. - Config keys `folders`, `metadata_update`, `attachments.push`, `item_types`, `logs.keep`, `review_folders`, `tags.prefix`, `notes.tag_prefix`: all are used by the engine, the applier or the log pruning. None is a placeholder. - `src/zotpair/_version.py`: generated file, excluded. - known_clean_surfaces: none were given, so there are no caller-cleared entries.
Source-finding IDs: STUB-004
Severity disagreement: none


## LOW — defer

_None._

## False positives / intentional patterns

_None._

## Cross-audit gaps (tuning signal)

- HIGH-005: mock-stub caught it — safe-fail could not (a planning logic defect, not an error path) — none.
- HIGH-001: safe-fail caught it as HIGH; mock-stub also reported it (STUB-004) as MEDIUM — both covered; severity merged to HIGH — none.

## Coverage notes

- Profiles loaded: python.
- File globs scanned: `src/zotpair/**/*.py` (25 files).
- File globs excluded: tests, docs, scripts, `.pixi/`.
- Tools that ran: ripgrep sweep, vulture (through uvx), probe scripts against `tests/fake_zotero.py` (outside the repository).
- Tools unavailable: leasot, pipx.
- Scopes the specialists could not reach: real Zotero 10 write answers (partial batches, upload URL form, local API turned off).

## Source reports
- Safe-fail: `docs/review/2026-12-v1/dishonest-code-audit/SAFE-FAIL-AUDIT.md`
- Mock/stub: `docs/review/2026-12-v1/dishonest-code-audit/MOCK-STUB-AUDIT.md`
- Machine-readable: `AGGREGATE.json` (this directory)
