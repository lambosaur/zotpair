# Review round 2: comments and documentation accuracy

Scope: docstrings and comments in `src/zotpair/`, and `README.md`, `docs/design-notes.md`,
`docs/zotero-local-api.md`, `AGENTS.md`, `CONTRIBUTING.md`,
against the code on `feat/v1` at `6a8a750`.
Priority: text changed after round 1 (`git diff review/pre-v1..feat/v1`).
Line numbers are those of `6a8a750`.
No file other than this report was changed.

Counts: 2 major, 17 minor.

Checks made by running code (not only by reading):

- DOC-5: a scratch test against `tests/fake_zotero.py` (kept outside the repository).
  A standalone note that loses its tag
  while its group copy changed gives a `delete_vs_change` conflict.
  Choice `personal` moves the group copy to `00_to_remove`, not to the trash.
  Choice `group` creates a second personal note next to the untagged one.
- Out-of-scope note 1: `identifiers.compare` gives `match` for two book chapters with the same ISBN.
- DOC-16: `git tag -l` and `git ls-remote --tags origin` show no `v0.1.0` tag.

## Major

### DOC-1: the "no key, no terminal" message gives wrong advice to a job that uses `ZOTPAIR_KEY_STORE=file`

- Severity: major.
  The text is an error message, not a doc.
  A user who follows it makes the same error again.
- Text: `src/zotpair/auth.py:179-180`: "No local key is stored,
  and this run has no terminal to ask for one.
  Run `zotpair sync {pair} --execute` once in a terminal."
- Code it contradicts: `auth.py:46-53` (the store mode comes from the environment) and `auth.py:84-85`
  (in file mode, `get` reads only `local_key`).
  Also `README.md:153-163`, which says to set the variable for the run in the terminal too.
- What is wrong: a cron job runs with `ZOTPAIR_KEY_STORE=file`, and `local_key` holds no key.
  The user runs the command from the message in a terminal, without the variable.
  That run uses the key in the OS keyring
  (stored by `init`), so Zotero shows no dialog and `local_key` stays empty.
  The next job stops with the same message.
  The same loop starts after a rejected key in a job: `run_sync` deletes the key from the file
  (`sync.py:426-431`), and then this message appears.
  "No local key is stored" is also wrong when the keyring holds a key.
- Proposal: fix.
  `authorize` already has `store`.
  When `store.reason` is the environment variable, use: "No key is stored in `local_key`
  (ZOTPAIR_KEY_STORE=file), and this run has no terminal to ask for one.
  Run `ZOTPAIR_KEY_STORE=file zotpair sync {pair} --execute` once in a terminal."

### DOC-2: README says that a failed PDF upload is retried, but some failures are never retried

- Severity: major.
  A user who sees the warning, downloads the file,
  and waits for the next run never gets the PDF in the group.
- Text: `README.md:92`: "A failed upload
  (no file-edit right, full storage) is retried at the next runs, and each run says so."
  Also `src/zotpair/apply.py:473`: "No copy and no retry: no local file, or annotations remain".
- Code it contradicts: `apply.py:481-483` (no local file) and `apply.py:485-489`
  (`pikepdf.PdfError`, `OSError` or `ValueError` while zotpair removes the annotations).
  Both return `retry=False`, and `_push` deletes the pending entry (`apply.py:541-545`).
  The warning is given once only.
  The two examples in the README are open points:
  `docs/zotero-local-api.md:48-50` does not yet know if Zotero refuses such a file at upload time
  or later, when it syncs to zotero.org.
  If Zotero refuses the file later, zotpair has already deleted the pending entry.
- What is wrong: the README presents two unchecked cases as facts.
  It also leaves out the two cases that are never retried.
  The docstring gives "annotations remain" as the only strip failure.
  A damaged or encrypted PDF, and a disk error, also stop the push for good.
- Proposal: fix.
  README: "zotpair retries a failed upload at the next runs, and each run says so.
  A PDF without a local file, or a PDF whose annotations zotpair cannot remove, is never pushed:
  zotpair warns once.
  It is not checked yet what Zotero does without file-edit rights or with full storage:
  it can refuse the file at upload time, or later when it syncs
  (`docs/zotero-local-api.md`, Open points)."
  Docstring: "No copy and no retry: no local file, or the annotations cannot be removed
  (unreadable PDF, file error, annotations left).
  The PDF is then never pushed."

## Minor

### DOC-3: the `init` and `sync` help texts were not changed by the fixes of F061 and F100

- Severity: minor.
- Text: `src/zotpair/cli.py:82`: "Create the config of PAIR interactively.
  Writes nothing to Zotero."
  `cli.py:92`: "A dry run by default: it prints the plan and writes nothing."
- Code it contradicts: `commands.py:43-46`.
  `init` sends `POST local/authorize` (`api.py:235-246`), Zotero shows a dialog,
  and zotpair stores a key.
  A dry run writes a log (`sync.py:224`, `logs.py`).
- What is wrong: F061 (round 1) named this help text
  (then at `cli.py:77`), but only the docstring of `init_pair` was fixed.
  F100 named `cli.py:87` (now `cli.py:92`).
  `zotpair --help` shows both texts.
- Proposal: fix.
  `init`: "Create the config of PAIR interactively, and ask Zotero for a write key if none is stored.
  Writes nothing to the libraries."
  `sync`: "Sync PAIR.
  A dry run by default: it prints the plan and writes nothing to Zotero."

### DOC-4: `ItemSnap` and `FolderSnap` still say "at the end of the previous run" (F102 half fixed)

- Severity: minor.
- Text: `src/zotpair/state.py:36` and `state.py:49`:
  "The state of one item (folder) on one side at the end of the previous run."
- Code it contradicts: `sync.py:400-411`.
  The snapshot is written only after a clean `--execute`.
  A dry run, or a run that stops on conflicts or on an error, keeps the old snapshot.
  `engine.py:1376-1378`: an object that the run did not write keeps the state read for the plan.
- What is wrong: F102 fixed `docs/design-notes.md:15-19` but not these two docstrings.
- Proposal: fix.
  "The base of one item on one side: as read for the plan of the last clean `--execute` run,
  or as read after the write if that run wrote it." (The same text, with "folder", for `FolderSnap`.)

### DOC-5: a standalone note that lost its tag while its copy changed is not a `content` conflict

- Severity: minor.
- Text: `docs/design-notes.md:27-28`:
  "A shared note that lost its tag on one side
  while its copy changed on the other side is a `content` conflict."
  Also `README.md:97` (the copy goes to the trash).
- Code it contradicts: `engine.py:820-828`.
  A standalone note is an item match, so this case is a `delete_vs_change` conflict.
  Choice `personal` calls `review` (`engine.py:862-869`): the copy goes to the review folder,
  not to the trash.
  Choice `group` calls `restore`.
  That function sees the untagged note as private
  and creates a new personal note (`engine.py:879-886`), so the personal library then has two notes.
  The scratch test reproduces both results.
- What is wrong: the rule is true for child notes only (`engine.py:1113-1121`).
  For standalone notes, the conflict type and both results are different,
  and design-notes does not say so.
- Proposal: fix, after the owner decides between the two options. (a) Document it.
  Add to design-notes: "For a standalone note, this case is a `delete_vs_change` conflict.
  Choice `personal` moves the copy to the review folder.
  Choice `group` keeps your untagged note
  and creates a new shared copy next to it." (b) Change the code: for a note,
  apply choice `personal` through `remove_copy`, which moves the copy to the trash.
  This matches the owner decision "Notes that stop sharing".

### DOC-6: merges: the changes on the merging side do not cross, and two merge rulings are not documented

- Severity: minor.
- Text: `docs/design-notes.md:33-35`: "After a merge (`dc:replaces`),
  zotpair replaces the key in the match.
  The merge itself is not copied to the other library,
  but the other changes of the same interval still cross."
- Code it contradicts: `engine.py:783-788`.
  The kept item usually has no snapshot entry,
  so zotpair uses its current state as the base on the merging side.
  Edits on that side in the same interval are therefore absorbed: they do not cross.
  This was the known cost of the ruling of Task 14 (`05-execution-ledger.md:41`).
  The code also has two other merge rules that are not documented: `engine.py:671-689`
  (two matched personal items are merged: their group copies become duplicates in one match,
  with a warning).
  `engine.py:711-720` (a group item is merged into the copy of another match:
  the match keeps the merged-away key,
  so the personal item goes to the review folder with a "duplicates" warning;
  ruling at `05-execution-ledger.md:66`).
- What is wrong: "the other changes … still cross" is true only for the side that did not merge.
  A collaborator's merge in the group can move one of your items to `00_removed_in_group`.
  Neither README nor design-notes says this.
- Proposal: fix.
  "After a merge (`dc:replaces`), zotpair replaces the key in the match.
  The merge is not copied to the other library.
  The changes of the other side in the same interval still cross.
  The changes made on the merging side in that interval cross only when they change again.
  When two matched personal items are merged, their group copies stay in one match as duplicates,
  with a warning.
  When a group item is merged into the copy of another match,
  the first personal item goes to the review folder,
  with a warning that the two personal items are duplicates."

### DOC-7: design-notes, Writes: "the whole object" and "each create batch" are too broad

- Severity: minor.
- Text: `docs/design-notes.md:66-67`: "Each update sends the whole object as zotpair read it,
  … so the result is the same whether Zotero patches or replaces objects."
  `docs/zotero-local-api.md:43`: "zotpair sends whole objects anyway".
  `docs/design-notes.md:71`: "Before each create batch, `state.json` records what is sent".
- Code it contradicts: `apply.py:157-163` and `apply.py:290-294`.
  A folder update sends only `name`, `parentCollection`, `key` and `version`
  (ruling of Task 13: collection relations are not read).
  `apply.py:146-155`: an item or note update sends the object as read, without `dateModified`.
  The journal covers item creates (`apply.py:333`) and note creates (`apply.py:400`).
  It does not cover folder creates
  (`apply.py:265`; the next run matches the folder by name, `engine.py:366-379`)
  or the attachment item of a PDF push
  (`apply.py:519`; that one is found again by its file name, `apply.py:500-507`).
- What is wrong: the claim "safe with both semantics" is false for folders.
  This does not matter on Zotero 10.0.9, which patches objects (checked),
  but a reader learns a wrong rule.
  The text also leaves out the removal of `dateModified`, which is in the owner decision "Updates".
- Proposal: fix.
  "Each item or note update sends the whole object as zotpair read it, without `dateModified`,
  with the changes applied.
  The result is the same whether Zotero patches or replaces objects.
  A folder update sends only the name and the parent,
  because zotpair does not read the other fields of a collection.
  Zotero 10.0.9 patches objects, so those fields stay."
  "Before each batch of item or note creates, `state.json` records what is sent
  (the recovery journal).
  After a lost answer, the next run matches a new folder by its name and parent,
  and finds a new attachment item again by its file name."

### DOC-8: owner decision "a missing conflicts file restarts the session" is in no user or design doc

- Severity: minor.
- Text: missing from `README.md:104-118` (Conflicts) and `docs/design-notes.md:53-61`
  (Conflicts file and sessions).
- Code: `sync.py:284-288`.
  The run warns, plans again without the earlier choices, and writes a new file if conflicts remain.
- What is wrong: a user who deletes the file, or a developer who reads `conflicts.read`,
  cannot know this rule.
  `conflicts.py:275-279` still tells the user to restore the file (known #14, not reported again).
- Proposal: fix. design-notes: "A missing conflicts file is not an error.
  The next run warns and plans again without the earlier choices.
  If conflicts remain, it writes a new file.
  Only the choices are lost, because nothing was applied."
  README, Conflicts: "If the file is gone, the next run plans again and writes a new one."

### DOC-9: the `WriteGuard` docstring is narrower than the guard

- Severity: minor.
- Text: `src/zotpair/guard.py:19-23`: "Allow writes only to the trees, the review folders,
  and objects created in this run.
  Items: top-level items that may cross … Attachments: only those created in this run."
- Code it contradicts: `guard.py:49-56`.
  The guard allows every entry of `tree.items` except attachments,
  annotations and unshared standalone notes.
  That includes matched items outside the tree, in the trash
  or in other collections (`tree.py:114-121`), and items of types that `item_types` excludes:
  the guard does not check the type.
  `apply.py:605-607` allows the attachment of a pending push that an earlier run created.
  `apply.py:500-507` allows any group attachment under the parent item that has the same file name
  and no `md5`.
- What is wrong: a developer who trusts the docstring thinks that the guard protects these objects.
  It does not.
  Code reviewers: the file-name match can adopt an attachment that zotpair did not create.
- Proposal: fix.
  "Allow writes only to the trees, the review folders, matched items wherever they are,
  and objects created in this run.
  Items: top-level items except attachments and annotations (the guard does not check `item_types`).
  A standalone note is allowed only while it has the shared tag.
  Child notes: shared or paired notes.
  Attachments: those created in this run, and the attachment of a pending PDF push.
  That attachment was created by an earlier run, or found again by its file name."

### DOC-10: exit code 4 has more causes than the README lists

- Severity: minor.
- Text: `README.md:145`: "Zotero not reachable, no key and no terminal, key refused or rejected twice,
  or another Zotero database."
- Code it contradicts: `errors.py:62`
  (`WriteOutcomeUnknown`, raised at `api.py:91-96`, is a `ZoteroUnavailable`, exit 4).
  Also `auth.py:47-48`, `auth.py:88-92` and `auth.py:104-107`: a locked or unreadable keyring,
  or a wrong value of `ZOTPAIR_KEY_STORE`, raises `AuthorizationError`, exit 4.
  `api.py:249-251`: too many authorization requests also gives exit 4.
- What is wrong: a wrapper script or a cron user reads exit 4 as "Zotero is not running".
  For a lost answer, the right action is to run again.
  For a locked keyring, a new run does not help.
- Proposal: fix.
  "4 | Zotero not reachable, or the answer to a write was lost
  (run again);
  no key and no terminal, key refused or rejected twice, OS keyring locked or unreadable;
  or another Zotero database."

### DOC-11: the key-file warning also appears with `ZOTPAIR_KEY_STORE=file`

- Severity: minor.
- Text: `README.md:165-166`: "zotpair also uses it when no keyring backend exists,
  and then prints a warning at each run."
- Code it contradicts: `auth.py:139-148` and `auth.py:211-214`.
  Each run that reads the key from the file prints the warning,
  also when the user chose the file with the variable.
- What is wrong: the cron job of `README.md:162` prints this warning every hour.
  The README tells the user to expect it only when no keyring backend exists.
- Proposal: fix. "zotpair also uses the file when no keyring backend exists.
  Each run that reads the key from the file prints a warning."

### DOC-12: AGENTS.md says that private functions that take sync decisions have docstrings; many do not (F099)

- Severity: minor.
- Text: `AGENTS.md:36-38`: "… and so does each private function that takes a sync decision."
- Code it contradicts: these functions have no docstring: `engine.py:392` `_folder_conflict`
  (applies a folder choice: create again, or force the delete),
  `engine.py:466` `_plan_folder_deletions` (delete, or conflict), `engine.py:478` `_delete_folder`
  (a forced delete moves the kept subfolders up),
  `engine.py:556` `_recover_item` and `engine.py:592` `_recover_note`
  (journal matches, the 0.8 threshold, the base rule),
  `engine.py:752` `_changed`, `engine.py:1014` `_content_conflict`, `engine.py:1169` `_note_conflict`
  (a choice can trash a note or create it again).
- What is wrong: the ruling of Task 26 narrowed the rule to these functions,
  but the docstrings were not added.
- Proposal: fix.
  Add a one-line docstring to each function in the list.
  Each docstring says the decision, not the steps.

### DOC-13: AGENTS.md forbids writes to a real Zotero from a test, but `tests/integration/` writes to one

- Severity: minor.
- Text: `AGENTS.md:40`: "Never write to a real Zotero library from a test or an agent session."
- Code it contradicts: `tests/integration/test_real_zotero.py` creates,
  updates and deletes objects in a real test group.
  `CONTRIBUTING.md:43-45`, `docs/zotero-local-api.md:37-39`
  and `README.md:30-31` tell the reader to run these tests.
- What is wrong: an agent cannot see from AGENTS.md whether the opt-in tests are an exception.
  Other docs tell it to run them before the first real sync.
- Proposal: fix.
  "Never write to a real Zotero library from an agent session.
  Never run `pytest -m integration`: those tests write to a real test group,
  and only the owner runs them."

### DOC-14: docs/zotero-local-api.md: the source line and one row are stale

- Severity: minor.
- Text: `docs/zotero-local-api.md:5`: "and read-only requests to Zotero 10.0.9 … on 2026-12-02".
  Row `docs/zotero-local-api.md:33`
  (file upload flow) is in the section "From the documentation, not yet checked with a write".
- Code it contradicts: the same file says that the writes
  and the upload flow were checked on 2026-12-04
  (`docs/zotero-local-api.md:22`, `docs/zotero-local-api.md:47`).
  `tests/integration/test_real_zotero.py:115` (`test_upload_url_form`) checks the flow.
- What is wrong: the file contradicts itself about what was checked.
- Proposal: fix.
  Line 5: "… read-only requests to Zotero 10.0.9
  (schema 44) on macOS on 2026-12-02, and the write tests of `tests/integration/` on 2026-12-04."
  Move the upload row to the checked table.
  Keep "Only `imported_file` and `imported_url` attachments" marked as taken from the documentation.

### DOC-15: README understates what was checked, and asks users to run developer-only tests

- Severity: minor.
- Text: `README.md:29-31`: "Its reads were checked on Zotero 10.0.9.
  Its writes are checked by opt-in tests …; run them on a test group before your first real sync."
- Code it contradicts: `docs/zotero-local-api.md:22` (writes checked on Zotero 10.0.9 on 2026-12-04).
  The tests need a clone, pixi and a key (`tests/integration/README.md`).
  `README.md:54-55` says that a clone is for development.
- What is wrong: a user who installed zotpair with `uv tool install` cannot run the tests as written.
  The writes were already checked on the version that the README names.
- Proposal: fix.
  "Its reads and writes were checked on Zotero 10.0.9 (`docs/zotero-local-api.md`).
  On another Zotero version, a developer can run the opt-in tests on a test group
  (`tests/integration/README.md`, needs a clone)."

### DOC-16: the install commands name the tag `v0.1.0`, which does not exist

- Severity: minor.
- Text: `README.md:40` and `README.md:46`: `…/zotpair.git@v0.1.0`.
- Code it contradicts: `git tag -l` and `git ls-remote --tags origin` show only `review/pre-v1`.
- What is wrong: until the tag exists, both commands fail.
  The intent (00-intent.md, Installation) gives the command without a tag.
- Proposal: later.
  Create `v0.1.0` when the PR is merged (`CONTRIBUTING.md:58-63`).
  Until then, keep the PR in draft.

### DOC-17: comments name a "zotpair 0.1" that was never released, and an incomplete schema note

- Severity: minor.
- Text: `src/zotpair/auth.py:68`: "one key without server id: the format of zotpair 0.1".
  `src/zotpair/state.py:71`: "empty in state files of zotpair 0.1".
  `src/zotpair/state.py:13`: "SCHEMA = 2 # 2: pending_creates (recovery journal)".
- Code it contradicts: there is no released version (see DOC-16).
  The first release will be `v0.1.0`, and it writes the new formats.
  Schema 2 also holds `pending_uploads` (`state.py:121`; ruling of Task 16).
- What is wrong: after the release, a developer reads that 0.1 users have the old file format.
  They do not.
- Proposal: fix. "the format of development versions
  before v0.1.0". "empty in state files of development versions before v0.1.0".
  "SCHEMA = 2 # 2: pending_creates (recovery journal) and pending_uploads".

### DOC-18: the forced folder delete keeps subfolders; neither the user nor a developer is told

- Severity: minor.
- Text: missing from `docs/design-notes.md`
  (no folder section)
  and from the conflicts file header `src/zotpair/conflicts.py:35-37`
  ("folder … personal = apply the personal state on both sides").
  `README.md:83` says "deleted only when empty".
- Code: `engine.py:478-509` (ruling of Task 17).
  When a choice forces the delete of a folder that is not empty, the items leave the folder,
  and the subfolders that the user keeps move up to the nearest folder that stays.
- What is wrong: a user who chooses deletion can expect the subfolders to go too.
  A developer cannot find the rule.
  Known #11 (the move-up can differ between the sides) is not reported again.
- Proposal: fix. design-notes: "A folder conflict resolved by deletion takes the items out of the
  folder, moves the subfolders that stay up to the nearest folder that stays, and then deletes the
  folder."
  Conflicts header, `folder` entry: "(choosing deletion moves the items out,
  and the subfolders that stay up one level)".

### DOC-19: README says that a different ISBN always means two documents; an equal URL is compared first

- Severity: minor.
- Text: `README.md:100`: "Two different DOIs, ISBNs, arXiv IDs or PMIDs mean two documents;
  different URLs do not."
- Code it contradicts: `identifiers.py:16`
  (order DOI, URL, ISBN, arXiv ID, PMID) and `identifiers.py:164-172`.
  An equal URL returns `match` before zotpair compares the ISBN, arXiv ID or PMID.
  `docs/design-notes.md:44-47` gives the order correctly.
- What is wrong: two editions that share a catalogue URL, and have different ISBNs,
  are matched as one document.
- Proposal: fix.
  "Items match by the first identifier that both have, in this order: DOI, URL, ISBN, arXiv ID, PMID.
  A different DOI, ISBN, arXiv ID or PMID then means two documents.
  A different URL does not: zotpair goes on to the next identifier."

## Known items seen again, not reported

- F064: "spec section N" in module docstrings
  (`cli.py:1`, `errors.py:1`, `paths.py:1`, `plan.py:1`, …).
- F076: `plan.py:87` "(phases 3 to 5)".
- F067, F131: `plan.py:37` `CreateFolder.source`
  (None means the review folder), and `plan.py:14` `Ref`.
- Ledger #8: the comment at `sync.py:239`
  ("A stop on conflicts records its own last_run") is not true for open choices.
- Ledger #14: `conflicts.py:275-279`.

## Outside this aspect (for the code reviewers)

1. Two book chapters (`bookSection`) of one book share its ISBN,
   and `identifiers.compare` returns `match` (checked).
   If neither has a DOI, a personal chapter is matched with a different group chapter of the same
   book, or the second personal chapter becomes a "personal duplicate, not pushed"
   (`matching.py:276-280`).
   README and design-notes give the ISBN rule, but no note covers chapters.
2. `apply.py:500-507`: the file-name match can adopt a group attachment that zotpair did not create
   (see DOC-9).

## Not checked

- What real Zotero answers in the open points of `docs/zotero-local-api.md`.
- `tests/` docstrings, `scripts/`, `pixi.toml`, `.github/`.
