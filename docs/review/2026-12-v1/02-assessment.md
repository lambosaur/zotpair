# zotpair v1: strict assessment against the specification

Code at commit `8427685` (branch state of 2026-12-03), specification `zotpair — specification v1.md`.
Section numbers ("§") refer to the specification.

## Safety rules

| #   | Rule                                                                            | Verdict  | Evidence                                                                                                                                                                                                                                                                                                                                                                       |
| --- | ------------------------------------------------------------------------------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1   | No writes to personal PDFs or annotations (files and attachment items)          | violated | Files: `pdf.py:40` opens the PDF read-only, `pdf.py:60` saves the copy in a temporary folder (holds). Annotation items: `tree.py:127` never reads them (holds). Attachment items: `engine.py:426-438` and `engine.py:456-467` plan writes to personal standalone attachments, and `guard.py:35` allows writes to every attachment of the tree (A3).                            |
| 2   | zotpair never creates a group                                                   | holds    | The only write endpoints are `items`, `collections`, collection `DELETE` and file upload (`api.py:219-297`). `sync.py:71-76` stops with exit 5 when the group is missing. `commands.py` (`init`) writes nothing to Zotero.                                                                                                                                                     |
| 3   | Tags without the prefix and notes without a `shared:` tag stay private          | violated | Holds on item creation (`engine.py:1032-1041`), tag updates (`model.py:76-79`) and child notes (`engine.py:127-130`, `engine.py:820-829`, `engine.py:839-842`). Violated: the text of a standalone note made private is written to the group after a `delete_vs_change` choice (A2). An empty prefix is accepted and shares every tag and every tagged note (A8).              |
| 4   | Any open conflict puts the whole pair on hold; no partial apply                 | holds    | `sync.py:266-281` raises before `ensure_key` and before the `Applier` when `plan.conflicts` is not empty. The planner only reads. Items held by an identity choice are not written, but they are held silently (A17).                                                                                                                                                          |
| 5   | Removals go to the review folders; zotpair never deletes an item                | holds    | Removals: `apply.py:341-357`. The only `DELETE` is on collections (`api.py:256-260`). Shared child notes go to the trash (`apply.py:289`), which §7 allows ("remove"). Related defects: spurious note trashing (A6), collection delete cascade (A15), unverified write semantics (A7).                                                                                         |
| 6   | The lock prevents parallel runs, including races and stale locks                | violated | `lock.py:37` (`O_CREAT \| O_EXCL`) holds for two runs that start apart. Races: an empty lock file counts as stale (`lock.py:37-42`, `lock.py:50-60`, A4); stale-lock removal and release are not atomic and do not check ownership (`lock.py:56-60`, `lock.py:62-66`, A5).                                                                                                     |
| 7   | Write key: keyring, fallback file 0600, never printed or logged, only localhost | violated | Keyring service `zotpair`, user = Server-ID (`auth.py:43`, `auth.py:56`); fallback file 0600 (`paths.py:44-46`); warning at each run (`auth.py:143-144`); not in output or `--verbose` logs (checked). Violated: `api.py:71` builds the `httpx` client with the default `trust_env=True`, so every request, with `Zotero-API-Key`, goes to an HTTP proxy when one is set (A1). |

## Findings

Severity: critical = can lose or expose data, write outside the pair, or break a safety rule;
major = spec behaviour wrong or missing, or a likely bug; minor = the rest.
"Verified" means reproduced with a throwaway test against `tests/fake_zotero.py`
(kept outside the repository), or with a direct check of a library behaviour.

### Critical

#### A1 (critical): the write key goes to an HTTP proxy

- **Where:** `src/zotpair/api.py:71`
- **Observed:** `httpx.Client(base_url=BASE_URL, timeout=60.0)` uses the default `trust_env=True`.
  `httpx` reads `HTTP_PROXY`/`ALL_PROXY` and, on macOS, the system proxy settings
  (`urllib.request.getproxies()`), and it has no automatic exception for `localhost`.
  With `HTTP_PROXY` set and no `NO_PROXY=localhost`,
  the transport for `http://localhost:23119/api/` is the proxy, so every read,
  every write with `Zotero-API-Key`,
  and the authorization answer with the new key go to the proxy host.
- **Expected:** §3 "sends nothing to the network";
  §3.2 "never ... sends the key anywhere other than `localhost`"; §9 key exposure.
  Build the client with `trust_env=False` (or explicit `proxy=None`, `mounts` for localhost only).
- **Documented deviation:** no.
- **Verification:** verified (httpx 0.29: with `HTTP_PROXY=http://proxy.example.org:3128`,
  `_transport_for_url("http://localhost:23119/api/...")` resolves to the proxy).
  The macOS system-proxy path is by code reading of `httpx._utils.get_environment_proxies`.

#### A2 (critical): the private text of an unshared standalone note crosses to the group

- **Where:** `src/zotpair/engine.py:611-619`, `engine.py:621-648`, `engine.py:650-663`,
  `engine.py:762-763`
- **Observed:** a shared standalone note loses its `shared:` tag and gets new text;
  a collaborator changes the group copy (for example, files it in a subfolder).
  The planner treats the untagged note as "removed"
  (`in_tree` is false because `eligible` is false) and raises `delete_vs_change`.
  The conflict entry shows the note with its folder and no "removed" state (`engine.py:217-230`).
  With choice `group`, `restore("personal", ...)` runs `sync_pair` on the untagged note;
  `sync_fields` writes the new private text to the group copy (`set note`) and removes the group tag.
  Nothing re-checks eligibility on this path.
- **Expected:** §2 and §7 Notes: only notes with a `shared:` tag cross;
  §1 "private notes stay in the personal library".
- **Documented deviation:** no.
- **Verification:** verified: the group note held `<p>PRIVATE salary figures</p>` after the run.

#### A3 (critical): a forced folder deletion writes personal attachment items

- **Where:** `src/zotpair/engine.py:419-438` (`_folder_empty_after`), `engine.py:453-467`
  (`_delete_folder(force=True)`), `src/zotpair/guard.py:31-36`
- **Observed:** `tree.items` holds every top-level item of a tree folder,
  including standalone attachments and items that never cross.
  When a mirrored folder is deleted on the group side and the personal folder holds a standalone PDF,
  the run stops with a `folder` conflict.
  With choice `group`, `_delete_folder(force=True)` plans an `UpdateItem` on the personal attachment
  item (new `collections`) before the `DeleteFolder`.
  The write guard does not stop it:
  `guard.py:35` adds the key of every attachment of the tree to the allowed items.
  The same path rewrites unshared standalone notes and items excluded by `item_types`.
- **Expected:** rule 1 (attachment items are never modified);
  §7 "Anything not listed ... never crosses".
- **Documented deviation:** no.
- **Verification:** verified: the attachment item went from version 6 to 7,
  its collection from the folder to the tree root.

#### A4 (critical): an empty lock file counts as stale; two runs can hold the lock

- **Where:** `src/zotpair/lock.py:37-42`, `lock.py:47-60`
- **Observed:** run A creates `state.lock` with `O_EXCL`, then writes its PID.
  Run B that reads the file between the two steps gets an empty file, `json.loads` fails,
  the PID becomes `-1`, and B removes the lock as stale and takes it.
  A and B then run in parallel; A's `release` later removes B's lock.
- **Expected:** §4.3 "A second run stops with exit code 3"; §9 "Two runs at the same time: lock file".
  Write the content to a temporary file and `link`/`rename` it into place,
  or use `fcntl.flock` on an open descriptor; treat an unreadable lock as held, not stale.
- **Documented deviation:** no.
- **Verification:** verified: an empty `state.lock` gives "Removed a stale lock" and exit 0.

#### A5 (critical): stale-lock removal is not atomic, and release does not check ownership

- **Where:** `src/zotpair/lock.py:56-60`, `lock.py:62-66`
- **Observed:** two runs that start after a crash both read the stale lock.
  The first removes it and creates its own lock;
  the second then calls `self.path.unlink()` on the new lock and creates another one.
  Both runs hold the lock.
  `release()` removes whatever file is at the path, also a lock of another run.
- **Expected:** §4.3, §9 (as A4).
- **Documented deviation:** no.
- **Verification:** verified with two `PairLock` objects
  (interleaving forced at `json.loads`): both ended with `_held = True`.

#### A6 (critical): a restore trashes the shared notes of the other side, including personal notes

- **Where:** `src/zotpair/tree.py:119-122`, `tree.py:141-149`, `src/zotpair/engine.py:650-663`,
  `engine.py:868-883`
- **Observed:** a matched item outside the tree
  (other collection, trash)
  is read with `items_by_key`, which returns no child items, so its `notes` are empty.
  When a `delete_vs_change` choice restores that item,
  `sync_notes` sees the note pair with the note "gone" on the restored side,
  and plans `TrashNote` for the live note on the other side.
  Default config (whole group library): personal item misfiled, group copy edited, choice `group`:
  the group's shared note goes to the trash.
  Pair with `group.collection`: group copy filed outside the group tree, personal item edited,
  choice `personal`: the **user's own personal note** goes to the trash.
  The next run creates a new copy from the other side, under a new key.
- **Expected:** §6.1 step 5 (read child notes of the items); §7 Notes
  (remove a note only when it is removed on the other side).
  Zotero empties the trash after 30 days by default, so the original note can be lost.
- **Documented deviation:** no.
- **Verification:** verified in both configurations.

#### A7 (critical, unverified): updates rely on unverified PATCH semantics of multi-object POST

- **Where:** `src/zotpair/apply.py:235-247`, `apply.py:282-290`, `apply.py:353`, `apply.py:182-189`;
  `src/zotpair/api.py:219-254`
- **Observed:** every update sends a partial object
  (`key`, `version` and only the changed fields, for example only `collections`)
  to `POST <prefix>/items` or `/collections`.
  `docs/zotero-local-api.md` lists "Multi-object POST of partial objects ... updates them
  (PATCH semantics)"
  as an open point, together with `"deleted": 0`, 412 in `failed`, collection `DELETE`,
  and the upload flow.
  No write was ever made against a real Zotero 10.
  If the local API replaces whole objects,
  each review move or tag update erases the other fields of personal items.
- **Expected:** §11 "Verify each one against Zotero 10 before the code that depends on it";
  §10 integration tests.
- **Documented deviation:** no (the open point is documented, the dependence is not resolved).
- **Verification:** unverified (needs a write to a test group and a test personal collection).

### Major

#### A8 (major): an empty tag or note prefix is accepted

- **Where:** `src/zotpair/config.py:23-34`, `config.py:60-80`
- **Observed:** `tags.prefix: ""` and `notes.tag_prefix: ""` pass validation.
  Every tag starts with `""`, so `red` and every other private tag cross,
  and every note with any tag crosses.
- **Expected:** §4.1 "An unknown key or value stops the run"; rule 3.
  Reject an empty or whitespace-only prefix.
- **Documented deviation:** no.
- **Verification:** verified: `red` reached the group item.

#### A9 (major): the write guard is broader than §3.3, and its library check is a no-op

- **Where:** `src/zotpair/guard.py:29-38`, `guard.py:40-46`; `src/zotpair/apply.py:111-112`
- **Observed:** allowed items are all of `tree.items`
  (tree, review folder, and every matched item found by key anywhere in the library,
  also in other collections and in the trash),
  plus every child note and every attachment of these items.
  `guard.library(side, lib)` compares `self.libs[side]` with the same object
  that the guard got from `pair.libraries`; it can never fail.
  The guard does not check the item type (attachment, annotation) or whether a note is shared.
- **Expected:** §3.3 "A write is allowed only if its target is in the personal tree, the group tree,
  a review folder of the pair, or an object that the same run created there."
- **Documented deviation:** no.
- **Verification:** verified by reading;
  `tests/test_policies.py:86-97` passes with a write to a personal item outside the tree.

#### A10 (major): a partly failed batch loses the objects that Zotero saved

- **Where:** `src/zotpair/api.py:233-245`; `src/zotpair/apply.py:219-226`, `apply.py:264-276`
- **Observed:** `post_objects` raises on the first entry in `failed` before it returns `successful`.
  On the web API, a multi-object write is not atomic: the other objects of the batch are saved.
  Their keys never reach `state.json`.
  The next run creates items without an identifier and without title, year and creator again,
  and creates notes again.
  `tests/fake_zotero.py:376-377` rejects a whole batch when one object fails,
  so the tests cannot show this.
- **Expected:** §9 crash and 412 rows
  ("`state.json` keeps the batches already applied"); acceptance case 22.
  Record `successful` before raising.
- **Documented deviation:** no.
- **Verification:** verified with a non-atomic fake: 3 personal items gave 5 group items.
  Partial-success behaviour of the Zotero 10 local API: unverified.

#### A11 (major): a lost response during a note batch duplicates the notes

- **Where:** `src/zotpair/apply.py:257-276`
- **Observed:** notes have no identifier,
  so a note created by Zotero whose answer never reaches zotpair has no pair in `state.json`.
  The next run creates it again.
- **Expected:** §9 "Crash during apply ... creates no duplicate"; acceptance case 22.
- **Documented deviation:** no.
- **Verification:** verified: the group item had two copies of the note.

#### A12 (major): the `Zotero-Write-Token` cannot prevent a duplicate

- **Where:** `src/zotpair/apply.py:113`, `src/zotpair/api.py:62-64`, `api.py:228-229`
- **Observed:** each create request gets a new random token,
  which is never stored and never sent again; zotpair never retries a batch.
  The token therefore protects nothing.
  A reused token would come back as 412 and be reported as "the object changed in Zotero".
- **Expected:** §9 "`Zotero-Write-Token` on each create,
  so a retry of the same batch in the same Zotero session creates no duplicate"; §6.1 step 12.
  Store the token with the batch in `state.json` before the write and reuse it on retry.
- **Documented deviation:** no.
- **Verification:** verified by reading.

#### A13 (major): match removals are saved before the writes that justify them

- **Where:** `src/zotpair/apply.py:120-125`; `src/zotpair/engine.py:853`, `engine.py:883`,
  `engine.py:942-944`, `engine.py:477-478`
- **Observed:** the planner removes note pairs (for `TrashNote`) and folder pairs
  (for `DeleteFolder`)
  from `plan.notes`/`plan.folders`,
  and `Applier.run` saves them to `state.json` before the first write.
  A 412 or a crash before phase 6 or 9 leaves the pair deleted and the object alive.
  The next run sees an unpaired shared note or folder and creates it again on the other side.
  Example: the user removes `shared:` from a note; a 412 on an earlier write;
  the next run copies the group note back into the personal item,
  and the note stays shared in the group.
  Example: a collaborator deletes an empty group folder; after a 412,
  the next run creates the folder again in the group.
- **Expected:** §9 crash and 412 rows; §7 Notes and Folders.
- **Documented deviation:** no.
- **Verification:** verified for both examples.

#### A14 (major): a merge run absorbs the changes of the other side

- **Where:** `src/zotpair/engine.py:512-516`, `engine.py:518-551`, `engine.py:1081-1105`
- **Observed:** when a merge is found, `_plan_matched_items` plans nothing for the item,
  and the end of the run saves a snapshot of both sides.
  A move, tag change or field change made on the personal side
  since the previous run becomes part of the snapshot and never crosses.
- **Expected:** §6 "A change on one side only is applied to the other side"; §7 Group items merged
  ("Replace the key in the match").
  Follow the merge, then plan the item with the old snapshot of the personal side.
- **Documented deviation:** partly:
  `docs/design-notes.md` says "plans nothing for that item in that run";
  the loss of the changes is not documented.
- **Verification:** verified: personal item in `models` with `shared:new`,
  group copy in the root without the tag, and the next run plans 0 writes.

#### A15 (major): deleting a parent folder deletes a subfolder that the user chose to keep

- **Where:** `src/zotpair/engine.py:419-424`, `engine.py:453-478`
- **Observed:** a group collaborator deletes `models` and its subfolder `transformers`;
  both personal folders are not empty, so two `folder` conflicts.
  Choices: `personal` for `transformers` (keep), `group` for `models` (delete).
  `_folder_empty_after` returns the sentinel `Item("(subfolder)")`,
  which `_delete_folder(force=True)` filters out, so the `DeleteFolder` of `models` is planned;
  deleting a collection deletes its subcollections, so the personal `transformers` is gone.
  The group copy of `transformers` is created at the group root,
  although the plan prints `PANORAMA/models/transformers`.
- **Expected:** §8.1 "`personal` applies the personal state on both sides"; §7 Folders.
- **Documented deviation:** no.
- **Verification:** verified with the fake, which deletes subcollections like Zotero;
  the cascade in the Zotero 10 local API itself is unverified.

#### A16 (major, unverified): a relative upload address is sent to `/api/api/...`

- **Where:** `src/zotpair/api.py:279-291`
- **Observed:** `docs/zotero-local-api.md` describes the upload target
  as "the returned `/api/local/uploads/<key>`".
  `httpx` joins a relative URL to the base URL `http://localhost:23119/api/`,
  which gives `http://localhost:23119/api/api/local/uploads/<key>`.
  The fake returns an absolute URL (`tests/fake_zotero.py:438`), so tests pass.
  The host check accepts any value that starts with `/`, also `//host/x`.
- **Expected:** §7.1 step 4 (upload with the local API upload flow).
- **Documented deviation:** no.
- **Verification:** `httpx` join verified (`_merge_url("/api/local/uploads/X")`);
  the form of the Zotero answer is unverified.

#### A17 (major): an identity choice `same` for two candidates creates a duplicate later

- **Where:** `src/zotpair/engine.py:1002-1023`, `src/zotpair/matching.py:113-121`
- **Observed:** one personal item, two group items with the same title, year and creator:
  two `identity` conflicts.
  With `same` for both, the first is matched and the second is "held" without a message.
  After the session closes, the second group item is a free item;
  `match_items` ignores "maybe" verdicts for group items,
  so it is created in the personal library as a new item.
- **Expected:** §8.1 "`same` records a match and creates no copy"; §6.3
  (one personal item can match several group items).
- **Documented deviation:** no.
- **Verification:** verified: two personal items after the session.

#### A18 (major): no integration test against Zotero 10; the fake differs from it

- **Where:** `tests/` (no integration tests); `.github/workflows/ci.yml`;
  `tests/fake_zotero.py:349-400`, `fake_zotero.py:402-424`, `fake_zotero.py:438`
- **Observed:** all 23 acceptance cases run only against a hand-written fake.
  The fake assumes the open points of `docs/zotero-local-api.md`: atomic batches, PATCH semantics,
  `"deleted": 0` restores, absolute upload URL, collection versions unchanged by item moves,
  and subcollection cascade on `DELETE`. §10 also asks for recorded JSON responses;
  the fake builds its own.
- **Expected:** §10 "Integration tests use a real Zotero 10,
  a test group and a test personal collection"; §11.
- **Documented deviation:** no.
- **Verification:** verified by reading.

#### A19 (major): acceptance case 22 does not prove "no duplicate after a crash"

- **Where:** `tests/test_acceptance.py:442-459`
- **Observed:** all 60 items have a DOI, so identifier matching repairs the lost batch.
  The test has no item without identifier, no note, and an atomic fake; A10 and A11 pass unseen.
- **Expected:** §10 case 22.
- **Documented deviation:** no.
- **Verification:** verified (A10 and A11 reproduce the duplicates).

#### A20 (major): acceptance case 17 does not test a concurrent run

- **Where:** `tests/test_acceptance.py:353-366`
- **Observed:** the test writes lock files by hand (own PID, dead PID).
  No second process runs, and the races of A4 and A5 are not tested.
- **Expected:** §10 case 17, §4.3.
- **Documented deviation:** no.
- **Verification:** verified (A4 and A5 reproduce).

### Minor

#### A21 (minor): acceptance case 12 does not prove "a choice causes a new conflict"

- **Where:** `tests/test_acceptance.py:242-272`
- **Observed:** the second conflict comes from edits made between the runs, not from a choice.
  The test does not check that the new file has a new time stamp.
- **Expected:** §10 case 12; §8.3 "writes a new file with a new timestamp in the same session".
- **Documented deviation:** no.

#### A22 (minor): acceptance case 8 checks the PDF with PDF push off

- **Where:** `tests/test_acceptance.py:174-187`
- **Observed:** since commit `8427685` the default is `push: none`;
  `assert zot.uploaded == {}` is true whatever the matching does.
- **Expected:** §10 case 8 with `stripped_pdf_on_create`, to show that a match uploads nothing.
- **Documented deviation:** no.

#### A23 (minor): acceptance case 3 tests one direction only

- **Where:** `tests/test_acceptance.py:104-111`
- **Observed:** only a personal move is tested; a group move is not.
- **Expected:** §10 case 3 "Item moved between folders on one side"; §7 (both directions).
- **Documented deviation:** no.

#### A24 (minor): acceptance case 14 does not test a personal tag removal

- **Where:** `tests/test_acceptance.py:309-322`
- **Observed:** tested: personal add, group remove, group add.
  Not tested: personal remove.
- **Expected:** §10 case 14 "add and remove cross both ways".
- **Documented deviation:** no.

#### A25 (minor): acceptance case 21 does not check the conflicts file

- **Where:** `tests/test_acceptance.py:425-438`
- **Observed:** the dry run is checked for library versions and `state.json`,
  not for a conflicts file.
- **Expected:** §5 and §9 "writes nothing to Zotero, `state.json` or the conflicts file".
- **Documented deviation:** no.

#### A26 (minor): a trashed copy is restored instead of created again

- **Where:** `src/zotpair/engine.py:650-665`, `src/zotpair/apply.py:245-246`
- **Observed:** an item moved back into the tree untrashes the other copy
  (`"deleted": 0`), also when a collaborator trashed it on purpose.
  `"deleted": 0` is an open point of `docs/zotero-local-api.md`.
- **Expected:** §7 last row "If the other copy is gone: create it again".
- **Documented deviation:** no.

#### A27 (minor): a failed upload leaves a group attachment without a file

- **Where:** `src/zotpair/apply.py:323-339`, `src/zotpair/engine.py:1066-1078`
- **Observed:** the attachment item is created, then `upload_file` fails
  (for example without file-edit rights) and the run stops with exit 1.
  The empty attachment stays; the upload is never tried again,
  because `UploadPdf` is planned only when the item is created.
- **Expected:** §7.1 step 3 ("continue with the metadata"); §11 open point on file-edit rights.
- **Documented deviation:** no.

#### A28 (minor): old logs are removed only after a successful `--execute`

- **Where:** `src/zotpair/sync.py:203-205`, `sync.py:315`
- **Observed:** each dry run, conflict run or failed run without an open session makes a new log file,
  and `logs.prune` runs only at the end of a clean `--execute`.
  A scheduled dry run grows the log folder without limit.
- **Expected:** §4.4 "After each run, zotpair deletes the oldest log files beyond `logs.keep`".
- **Documented deviation:** no.

#### A29 (minor): `sync` does not print the time of the last run

- **Where:** `src/zotpair/sync.py:181-317`
- **Observed:** only `status` prints it.
- **Expected:** §9 last row "`status` and each run print the time of the last run".
- **Documented deviation:** no.

#### A30 (minor): `pairs/` and `$ZOTPAIR_HOME` can get mode 0755

- **Where:** `src/zotpair/paths.py:34-38`
- **Observed:** `Path.mkdir(mode=..., parents=True)` applies the mode only to the last folder;
  the parents get the umask mode.
  After `init`, `pairs/` is 0755; `$ZOTPAIR_HOME` stays 0755 when the key is in the keyring.
- **Expected:** §4 "Folders have mode 0700".
- **Documented deviation:** no.
- **Verification:** verified (`pairs` 0o755 after `init`).

#### A31 (minor): a dry run with conflicts does not log them

- **Where:** `src/zotpair/sync.py:277-281`
- **Observed:** only the count goes to the `plan` event;
  `conflict` events are logged only with `--execute` (`sync.py:161-167`).
- **Expected:** §6.1 step 10 "log them" (the file only with `--execute`).
- **Documented deviation:** no.

#### A32 (minor): unexpected errors escape as tracebacks; 404 always means "missing"

- **Where:** `src/zotpair/api.py:115-121`, `api.py:198`, `api.py:232`, `api.py:264`;
  `src/zotpair/apply.py:163`, `apply.py:221`, `apply.py:266`, `apply.py:333`
- **Observed:** `response.json()` on a non-JSON answer,
  `done[index]` when an object is missing from `successful`,
  and `OSError` from `read_bytes` are not `ZotpairError`.
  They end the run with a traceback, without an `error` log event and without `last_run`.
  Any 404 on a read (for example a folder deleted during the run) becomes exit 5 with "Not found in
  Zotero: <path>." and no action.
- **Expected:** §5.1 exit 1 for an unexpected API response; §9.1 (cause, object, action).
- **Documented deviation:** no.

#### A33 (minor): a lost conflicts file blocks the pair

- **Where:** `src/zotpair/conflicts.py:92-96`, `src/zotpair/sync.py:232-234`
- **Observed:** with an open session and no file, every run stops with exit 1,
  and the message points to `status`, which cannot repair it.
  The only way out is to edit `state.json`, which zotpair says not to edit.
- **Expected:** §9.1 (an action the user can take).
- **Documented deviation:** no.

#### A34 (minor): item types and review folder names are not validated

- **Where:** `src/zotpair/config.py:93-104`
- **Observed:** an unknown item type
  (for example `notAType`, a misspelt type name) is accepted and syncs nothing.
  A review folder name may be empty or equal to a tree folder, which then counts as the review folder:
  its items look removed.
- **Expected:** §4.1 "An unknown key or value stops the run with an error that names the key."
- **Documented deviation:** no.

#### A35 (minor): a reused PID keeps a stale lock alive

- **Where:** `src/zotpair/lock.py:14-21`, `lock.py:54`
- **Observed:** after a crash and a reboot, another process can have the PID of the lock;
  every run then stops with exit 3 until that process ends.
  The start time in the lock is not compared.
- **Expected:** §4.3 "If the process ID no longer runs, zotpair reports a stale lock".
- **Documented deviation:** no.

#### A36 (minor): the fallback key file outlives a keyring, and its mode is not checked

- **Where:** `src/zotpair/auth.py:39-50`, `auth.py:70-72`, `auth.py:143-144`
- **Observed:** when a keyring becomes available,
  the key stays in the plain file and is used from there; it is never moved.
  When the key is in the keyring and an old file exists, the warning and `status` name the file.
  A key file with a wider mode (for example 0644 after a restore) is read without a warning.
- **Expected:** §3.2 step 4; §9 "Key exposure".
- **Documented deviation:** no.

#### A37 (minor): annotation removal opens the personal PDF directly; file name not sanitized

- **Where:** `src/zotpair/pdf.py:40`; `src/zotpair/apply.py:311-312`
- **Observed:** the personal PDF is opened by `pikepdf` in place, not copied first.
  The output path is `Path(tmp) / action.filename`, with the `filename` field of the attachment;
  an absolute or `..` name would put the output outside the temporary folder.
- **Expected:** §7.1 step 1 "Copy the PDF to a temporary file".
- **Documented deviation:** no.

#### A38 (minor): conflicts file format and content

- **Where:** `src/zotpair/conflicts.py:68`; `src/zotpair/engine.py:217-230`
- **Observed:** `options` is written as a block list, not `[personal, group]`.
  An item that is "removed" because it lost its `shared:` tag
  (standalone note)
  or its type was excluded shows no state,
  so the user cannot see why it is in a `delete_vs_change` conflict.
- **Expected:** §8.2 example.
- **Documented deviation:** no.

#### A39 (minor): `init` cannot be run again after a failed authorization

- **Where:** `src/zotpair/commands.py:40-45`
- **Observed:** `config.yaml` is written before the authorization;
  if the user denies or there is no terminal,
  the pair folder exists and `init` stops with "already exists".
- **Expected:** §5 `init` (a usable retry path; `sync --execute` can authorize, but nothing says so).
- **Documented deviation:** no.

#### A40 (minor): standalone notes are removed through the review folders

- **Where:** `src/zotpair/engine.py:132-140`, `engine.py:602-619`
- **Observed:** a standalone note that loses its tag
  or goes to the trash sends its copy to the review folder, like an item;
  child notes go to the trash (`apply.py:289`).
- **Expected:** §7 Notes "Create, update, remove child or standalone notes".
- **Documented deviation:** no (`docs/design-notes.md` describes only child notes).

#### A41 (minor): dead code

- **Where:** `src/zotpair/plan.py:196`
  (`DeleteFolder.detach`, never read by `apply.py`);
  `src/zotpair/sync.py:42` (`Console.lines`); `sync.py:56-59`
  (`Pair.config_path`, recomputed in `resolve_pair`);
  `sync.py:116` (`print_plan` parameter `execute`); `src/zotpair/conflicts.py:82`,
  `conflicts.py:123` (`Choices.by_id`); `src/zotpair/api.py:58-59`
  (`WriteResult.unchanged`, `library_version`);
  `src/zotpair/model.py:190`, `src/zotpair/tree.py:105-109` (`Tree.other_collections`);
  `src/zotpair/state.py:37`, `state.py:39`, `state.py:52`
  (snapshot `version` and `trashed`, never read by the planner).
- **Expected:** no unused fields.
- **Documented deviation:** no.

#### A42 (minor): duplicated logic

- **Where:** citation key lines: `src/zotpair/model.py:39-50`
  (regex, allows `Citation Key :`)
  and `src/zotpair/engine.py:69-70`
  (prefix test, does not); the target keeps a line that the source strips.
  Outside collections: `engine.py:246-250` and `engine.py:259-263`.
  Folder counterpart: `engine.py:153-160` and `src/zotpair/apply.py:74-80`.
  `SIDES`: `model.py:12` and `state.py:14`.
  Pair-exists check: `src/zotpair/commands.py` (`status`) and `sync.py:183-186`.
  Open-choice counting: `commands.py:71-73` and `conflicts.py:118-121`.
- **Expected:** one place for each rule.
- **Documented deviation:** no.

#### A43 (minor): wrong abstractions

- **Where:** `src/zotpair/engine.py:424`
  (a fake `Item("(subfolder)")` as a signal, see A15);
  `engine.py:1083-1104` (`build_snapshot` builds a `Planner` to call its private `_tag_prefix` and
  `_note_hashes`); `src/zotpair/plan.py:12-16` (`Ref` means "this object" or "the match of this
  object" depending on the side of the action); `src/zotpair/guard.py:40-46` (see A9).
- **Expected:** explicit types for "subfolder left" and for snapshot rules.
- **Documented deviation:** no.

#### A44 (minor): merges are detected with `dc:replaces` on the kept item

- **Where:** `src/zotpair/tree.py:150-156`, `src/zotpair/engine.py:497-551`
- **Observed:** the map of merged keys comes from `dc:replaces` on live items;
  `dc:isReplacedBy` is not read.
  Personal merges are followed too.
- **Expected:** §6.2 "Item in trash, with a `dc:isReplacedBy` relation".
- **Documented deviation:** yes (`docs/zotero-local-api.md`, checked on Zotero 10.0.9;
  the code matches the documented fact).

#### A45 (minor): a different URL does not stop the identifier comparison

- **Where:** `src/zotpair/identifiers.py:160-171`
- **Observed:** two items with different URLs are compared further (ISBN, arXiv, PMID, title).
- **Expected:** §6.3 "stops at the first one that both items have"
  (the §8.2 example implies the code's reading).
- **Documented deviation:** yes (`docs/design-notes.md`, Matching).

#### A46 (minor): PDF push is off by default

- **Where:** `src/zotpair/config.py:51`, `config.py:155`
- **Observed:** default `attachments.push: none`.
- **Expected:** §4.1 default `stripped_pdf_on_create`; §1 and §7 PDF row.
- **Documented deviation:** yes (`README.md`, commit `8427685`; not in `docs/design-notes.md`).

#### A47 (minor): object versions replace `If-Unmodified-Since-Version`; creates have no precondition

- **Where:** `src/zotpair/apply.py:182`, `apply.py:235`, `apply.py:285`, `apply.py:353`;
  `src/zotpair/api.py:219-230`
- **Observed:** updates carry `version` in each object;
  the header is sent only on a collection `DELETE`.
  Creates carry no version, so an item added in the group between read and write gives a duplicate.
- **Expected:** §6.1 step 12 and §9 "`If-Unmodified-Since-Version` on each write".
- **Documented deviation:** yes (`docs/design-notes.md`, Writes).

#### A48 (minor): phases 3 to 5 are one write

- **Where:** `src/zotpair/apply.py:228-251`
- **Observed:** fields, folders, tags and restore of an item go in one request.
- **Expected:** §6.4 steps 3, 4, 5 in this order.
- **Documented deviation:** yes (`docs/design-notes.md`, Writes).

#### A49 (minor): a new match in different folders goes to both sets of folders

- **Where:** `src/zotpair/engine.py:691-701`
- **Observed:** no `location` conflict; each copy is added to the folders of the other side.
- **Expected:** §8.1 `location` (the spec does not define the case without snapshot).
- **Documented deviation:** yes (`docs/design-notes.md`, commit `39db217`).

#### A50 (minor): `fill_empty` copies only values that changed since the snapshot

- **Where:** `src/zotpair/engine.py:744-753`
- **Observed:** a field that the other side empties is not filled again from an unchanged source.
- **Expected:** §7 "copy a value only into a field that is empty on the target".
- **Documented deviation:** yes (`docs/design-notes.md`, "A change is a difference from the
  snapshot").

## Acceptance cases of §10 and `tests/test_acceptance.py`

| #   | Test (line)                                    | Proven? | Gap                                                                                       |
| --- | ---------------------------------------------- | ------- | ----------------------------------------------------------------------------------------- |
| 1   | `test_first_run_pushes_items_folders_pdfs` 42  | partly  | Push turned on by the test; no Zotero annotation items, no standalone note.               |
| 2   | `test_collaborator_item_in_group_subfolder` 90 | yes     |                                                                                           |
| 3   | `test_move_inside_tree` 104                    | partly  | Personal move only (A23).                                                                 |
| 4   | `test_personal_item_leaves_tree` 115           | yes     |                                                                                           |
| 5   | `test_group_item_trashed` 127                  | yes     |                                                                                           |
| 6   | `test_group_duplicates_merged` 141             | yes     | Changes on the other side in the merge run are lost (A14), not tested.                    |
| 7   | `test_one_group_duplicate_trashed` 158         | yes     |                                                                                           |
| 8   | `test_same_doi_added_on_both_sides` 174        | partly  | PDF assertion vacuous with push off (A22).                                                |
| 9   | `test_same_url_with_utm` 191                   | yes     |                                                                                           |
| 10  | `test_identity_conflict` 202                   | yes     | Two candidates not tested (A17).                                                          |
| 11  | `test_location_conflict_and_choice` 219        | yes     |                                                                                           |
| 12  | `test_new_conflict_in_open_session` 242        | no      | The new conflict does not come from a choice; time stamp not checked (A21).               |
| 13  | `test_shared_and_private_notes` 276            | partly  | Child notes only; the standalone-note leak (A2) and spurious trash (A6) are not tested.   |
| 14  | `test_prefixed_tags_only` 309                  | partly  | Personal removal not tested (A24).                                                        |
| 15  | `test_fill_empty` 326                          | yes     |                                                                                           |
| 16  | `test_citation_key_line_not_copied` 341        | partly  | On create only; the update path (`engine.py:718-724`) is not tested.                      |
| 17  | `test_lock` 353                                | partly  | No concurrent run; races fail (A4, A5, A20).                                              |
| 18  | `test_zotero_not_running` 370                  | yes     |                                                                                           |
| 19  | `test_write_guard` 379                         | yes     | Only an unmatched item outside the tree; matched items anywhere are allowed (A9).         |
| 20  | `test_concurrent_edit_412` 403                 | yes     | Fake rejects whole batches; real partial batches untested (A10).                          |
| 21  | `test_dry_run_writes_nothing` 425              | partly  | Conflicts file not checked (A25).                                                         |
| 22  | `test_crash_after_first_batch` 442             | partly  | Only items with a DOI; notes and items without identifier are duplicated (A10, A11, A19). |
| 23  | `test_fallback_key_file_and_revoked_key` 463   | yes     | Against the fake and the `fail` keyring only.                                             |

## Method

- Read every module of `src/zotpair/`, the tests, `docs/design-notes.md`, `docs/zotero-local-api.md`,
  `README.md` and `git log`.
- `pixi run pytest -q`: 58 passed.
- Reproduced A1, A2, A3, A4, A5, A6, A8, A10, A11, A13, A14, A15, A17,
  A30 with throwaway tests in the session scratch folder
  (not in the repository), against `tests/fake_zotero.py`.
- No write to a real Zotero library.

## Counts

| Severity | Findings  | IDs       |
| -------- | --------- | --------- |
| Critical | 7         | A1-A7     |
| Major    | 13        | A8-A20    |
| Minor    | 30        | A21-A50   |
| Total    | 50        |           |

Of these, 7 are documented deviations (A44-A50) and A14 is partly documented.
