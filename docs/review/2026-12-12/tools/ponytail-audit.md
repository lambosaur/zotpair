# ponytail-audit: zotpair (feat/v1 at c138db6), 2026-12-12

One-shot report.
Nothing changed.
Paths relative to the repository root.

What this repo does: zotpair is a command-line tool
that keeps one collection of a personal Zotero library and one Zotero group library the same,
in both directions.
It talks only to the Zotero app on the same computer
(the "local API" on localhost:23119),
plans the writes, asks the user on conflicts through a YAML file,
and remembers the matches in `state.json`.
Load assumed: one person, one computer, one run at a time
(the lock makes that sure), a library of a few thousand items.
Every HTTP request goes to the local machine.

I read every file in `src/zotpair/`
(5295 lines), the test fixtures, the scripts, the tool configs, the hooks, CI, and the prose files.
I did not run a real sync; I ran `ruff`, `mypy` and `pyright`
(all clean except three pyright type notes, see tools/pyright.md)
and collected the tests (282 + 9 integration).

## Must fix

None found.
I found no wrong result, no lost write, no security hole,
and nothing that breaks at the expected load.
The write path is guarded (guard.py), journaled before each batch (apply.py:168-183),
and saved after each batch (apply.py:276 and seven more sites).
The lock uses `flock` (lock.py:49).

## Should fix

1. **`init` without a terminal sends the user to a command that cannot work**
   (`src/zotpair/auth.py:177-183`, called from `src/zotpair/commands.py:273-274`)
   - **What this is:** When no key is stored and there is no terminal,
     zotpair stops and prints the command to run by hand.
   - **Problem:** The message always says `zotpair sync <pair> --execute`.
     From `init`, the pair folder does not exist yet
     (it is written at commands.py:276-278, after the key), so that command answers "Pair not found.
     Create it with `zotpair init <pair>`".
     Two messages point at each other.
   - **Fix:** Let the caller pass the command to repeat: `init` passes `zotpair init <pair>`,
     `ensure_key` passes `zotpair sync <pair> --execute`.
     One parameter, two call sites.
   - **If we skip it:** A user who scripts `init` (or pipes its input) loops between two errors.

2. **`status` says the last run was fine after Zotero rejected the key twice**
   (`src/zotpair/sync.py:249-252`, `src/zotpair/sync.py:432-441`)
   - **What this is:** When Zotero answers 401, the run stops with exit 4;
     `run_sync` deletes the key and tries once more.
   - **Problem:** `KeyRejected` is handled with `ConflictsOpen`: an `error` event is logged,
     but `_record_failure` is not called,
     so `last_run` keeps the earlier "ok" and the session log has no `run_end`.
     After the second 401, `zotpair status` still shows "Last run: ..., ok".
     No test reads `last_run` after a 401 (tests/test_auth.py:123 checks exit and message only).
   - **Fix:** Move `KeyRejected` out of the `(ConflictsOpen, KeyRejected)` branch,
     so it goes through the `ZotpairError` branch at sync.py:253-255.
     A retry that succeeds then overwrites `last_run` anyway.
   - **If we skip it:** A scheduled sync that dies on a revoked key looks healthy in `status`.

3. **A state file that cannot be read is called "not valid", with advice that loses the state**
   (`src/zotpair/state.py:146-153`)
   - **What this is:** `State.load` reads `state.json`.
   - **Problem:** `OSError` (permission denied, a folder in place of the file) is caught with the
     parse errors and reported as "State file ... is not valid (...).
     Restore it from a backup, or move it away".
     The file is fine; moving it away starts the pair from zero. config.py:146-149
     and conflicts.py:100-103 already split the two cases.
   - **Fix:** Catch `OSError` first and say "Cannot read {path}: {exc}", as config.py:148 does.
     Four lines.
   - **If we skip it:** A permissions slip turns into a lost sync history.

4. **The folder conflict fingerprint is built in two places**
   (`src/zotpair/engine.py:330`, `src/zotpair/engine.py:435`)
   - **What this is:** A conflict fingerprint is the key under which the user's choice is stored
     and read back.
   - **Problem:** `f"folder:{pair.personal}:{pair.group}"` is typed twice.
     If one copy changes, the choice at :330 silently stops matching
     and the folder conflict is asked again forever.
   - **Fix:** Build it once (a one-line helper or build the `Conflict` first and read
     `conflict.fingerprint` at :330).
   - **If we skip it:** A future edit creates a silent loop that no test catches.

5. **Compat code for formats that no release ever wrote**
   (`src/zotpair/state.py:15`, `src/zotpair/state.py:72`, `src/zotpair/conflicts.py:127`,
   `src/zotpair/auth.py:68-69`, `src/zotpair/state.py:188`, `tests/test_units.py:116-119`,
   `tests/test_units.py:178`, `tests/test_auth.py:88`, `tests/test_recovery.py:231`)
   - **What this is:** Readers for `state.json` schema 1, for a conflicts record without `options`,
     for a one-column `local_key` file, and a test that a `pending_uploads` key (PDF push) is ignored.
   - **Problem:** There is no release tag
     (`git tag` shows only `review/pre-v1`), so no user has these files.
     The owner's key is in the macOS Keychain, not in the file.
     The one-column key format is kept alive only because `tests/conftest.py:168` writes it
     for every test. conflicts.py:127 also trusts an `options` list from the user-editable file
     when the record has none.
   - **Fix:** Delete the branches and the tests; write the two-column form at conftest.py:168.
     About 15 lines go.
   - **If we skip it:** Every future reader asks what "older format" means,
     and the conflicts file keeps a path where edited options pass.

6. **Four tests repeat other tests**
   (`tests/test_smoke.py`, `tests/test_policies.py:157`, `tests/test_fake.py:64`,
   `tests/test_fake.py:71`)
   - **What this is:** Tests of the first run, of "PDFs never cross", and of fake details.
   - **Problem:** `test_smoke.py` is a subset of `tests/test_acceptance.py:41`.
     `test_pdf_never_crosses` repeats the assertion of test_acceptance.py:73. test_fake.py:64 asserts
     a `localized` field that zotpair never reads (api.py:158); test_fake.py:71 repeats
     test_sessions.py:133.
   - **Fix:** Delete the four tests (one file and three functions).
   - **If we skip it:** 30 lines more to maintain, and a false sense of coverage.

7. **The fill-empty branch in `sync_fields` is written twice** (`src/zotpair/engine.py:1138-1152`)
   - **What this is:** The rule that copies a value only into an empty field.
   - **Problem:** Two branches do the same `fill_g`/`fill_p` writes;
     the condition `policy == "fill_empty" and not text or fresh and not text` mixes `and`/`or`
     without brackets.
   - **Fix:** `if fresh or (policy == "fill_empty" and not text):` then the two fills,
     `elif fresh and text:` the conflict.
     Same behaviour by case analysis; the tests in test_merge_paths.py pin it.
   - **If we skip it:** The next reader has to prove the two branches equal by hand.

8. **One conflict, two record types**
   (`src/zotpair/state.py:66` `ConflictRecord`, `src/zotpair/conflicts.py:55` `Entry`,
   built side by side at `src/zotpair/sync.py:157-166`)
   - **What this is:** The record of a conflict in `state.json`, and the entry of the conflicts file.
   - **Problem:** Both are built from the same `Conflict` in the same loop and kept in step by hand.
     `options` is a `list[str]` in one and a `tuple[str, str]` in the other.
   - **Fix:** Let `conflicts.write` take `(ConflictRecord, Conflict, choice)` tuples,
     or give `Entry` a `.record` property; drop one type.
   - **If we skip it:** The two can drift; nothing checks them against each other.

9. **The same lookups live in the planner and in the applier**
   (`src/zotpair/apply.py:84-90` and `src/zotpair/engine.py:182-189`;
   `apply.py:97-106` and `engine.py:640-646`; `apply.py:308-322` and `engine.py:681-690`;
   note-parent scans at `apply.py:135`, `apply.py:142-144`, `engine.py:1319-1320`, `engine.py:1408`)
   - **What this is:** "Which folder matches this one", "which match holds this key",
     "which item holds this note", "put the new copy into the match".
   - **Problem:** Each rule is written twice, once per class;
     engine.py:687 even says "as in the applier".
     A change in one must be repeated in the other.
   - **Fix:** One function each on the match lists (state.py) and one `Tree.note_parent(key)`;
     both classes call them.
   - **If we skip it:** A rule fixed on one side and not the other,
     which the acceptance tests may or may not catch.

10. **Snapshot fields that are written and never read**
    (`src/zotpair/state.py:39` `ItemSnap.version`, `:41` `ItemSnap.trashed`,
    `:54` `FolderSnap.version`)
    - **What this is:** The snapshot in `state.json` records what each matched item looked like at the
      end of the last run.
    - **Problem:** `version` and `trashed` are written
      (engine.py:695-697, 866-868, 1600)
      and read nowhere (`grep` of `.version`/`.trashed` on snapshot objects: none found).
      The planner compares folders, fields, tags and note hashes only.
    - **Fix:** Drop the three fields and let `from_dict` ignore unknown keys
      (`ItemSnap(**v)` at state.py:163 would otherwise fail on an existing file).
      This changes the file format: do it with the schema-1 cleanup (finding 5), or not at all.
    - **If we skip it:** Dead data in every state file; harmless otherwise.

11. **Config defaults are written three times**
    (`src/zotpair/config.py:43-50`, `config.py:120` (`30`), `config.py:155-173` `render()`;
    plus `config.py:14-18` where two tuples restate two `Literal` types)
    - **What this is:** The default values of `config.yaml`, and the allowed values of two keys.
    - **Problem:** `Config` holds the defaults; `parse` repeats `30`;
      `render` repeats all of them as text.
      `FOLDER_MODES` and `METADATA_UPDATES` repeat `FolderMode` and `MetadataUpdate`.
    - **Fix:** `keep = ... .get("keep", Config.logs_keep)`; build `render()` from `Config.*`;
      `FOLDER_MODES = get_args(FolderMode)`.
    - **If we skip it:** A default changed in one place and not the others.

12. **`Side` is declared, then re-declared as `str`**
    (`src/zotpair/api.py:37` `Library.side: str`, `src/zotpair/state.py:16` `SIDES`,
    `src/zotpair/state.py:107` snapshot keyed `str`, `src/zotpair/engine.py:691-694`)
    - **What this is:** `Side = Literal["personal", "group"]` (model.py:12) is the type
      for "which library".
    - **Problem:** `Library.side` is a `str`, so tree.py:74 narrows it back with a ternary.
      `state.SIDES` duplicates `model.SIDES`.
      The snapshot dict is keyed by `str`. engine.py:691 joins two tuples and widens `Side` to `str`;
      pyright reports it at :694 (mypy does not).
    - **Fix:** Type `Library.side: Side`, delete `state.SIDES`, key the snapshot by `Side`,
      annotate the pairs tuple at engine.py:691.
    - **If we skip it:** One more place where "personal"/"group" is a free string.

13. **Documents that point at things that do not exist**
    (`README.md:40`, `README.md:46`, `CONTRIBUTING.md:7` tag `v0.1.0`/`vX.Y.Z`;
    `AGENTS.md:40` "a dry run is read-only"; `AGENTS.md:36-37`;
    `.pre-commit-config.yaml:38` and `_typos.toml:4` `tests/data/`; `_typos.toml:1`;
    `docs/zotero-local-api.md:37`, `:56-61`; `docs/design-notes.md:21` branch `archive/pdf-push`;
    `tests/integration/README.md` lacks `ZOTPAIR_IT_COLLECTION`; `src/zotpair/errors.py:43`;
    `src/zotpair/lock.py:23`; `src/zotpair/plan.py:87`; `src/zotpair/sync.py:405`;
    24 docstrings and 23 test comments that cite sections of the untracked spec)
    - **What this is:** Install instructions, agent rules, tool excludes,
      and references in docstrings.
    - **Problem:** No `v*` tag exists; a dry run writes the lock and the log
      (sync.py:219, 233, 272);
      `tests/data/` does not exist; `archive/pdf-push` is a local branch; the spec is untracked,
      so "spec section 6.1" means nothing to a clone; `UnresolvedRef` is raised
      for folders only (apply.py:90); `_describe` also returns "unreadable content" (lock.py:32);
      `UpdateItem` has phase 3 only.
      Details: tools/comment-analyzer.md.
    - **Fix:** One documentation commit: tag or reword the install lines, fix the dry-run sentence,
      delete the dead excludes, add the env var, fix the four docstrings.
      Decide whether to track the spec or drop its section numbers.
    - **If we skip it:** A new contributor follows an install command that fails,
      and an agent believes a dry run writes nothing.

14. **Two error classes that nothing distinguishes**
    (`src/zotpair/errors.py:46` `PreconditionFailed`, `errors.py:62` `WriteOutcomeUnknown`)
    - **What this is:** Subclasses of `ApiError` and `ZoteroUnavailable`.
    - **Problem:** No `except` catches them
      (grep of src and tests: none found); they carry the same exit code as their parents.
      The message already names the case.
    - **Fix:** Raise the parent class with the same message; update tests/test_api.py:30.
      Two classes fewer out of fifteen.
    - **If we skip it:** Readers look for a handling path that does not exist.

15. **Dead parameters and branches**
    (`src/zotpair/engine.py:1051` `sync_pair(match)` never read;
    `src/zotpair/apply.py:244` and `src/zotpair/engine.py:495` test `CreateFolder.parent` for `None`
    though it is typed `Ref` and built from a `Ref` at engine.py:407, 458, 621;
    `engine.py:636-638` pass `entry.side` as a second argument;
    `src/zotpair/paths.py:67,72` `moment` never passed;
    `src/zotpair/auth.py:170,207` default `pair="<pair>"` never used;
    `tests/conftest.py:41` `Env.answers`; `tests/fake_zotero.py:72,247` `requests` never read,
    `:71,344-348` token-reuse branch never hit, `:197` `live=` never passed,
    `:225` `_obj(lib)` unused, `:44-45` two item types never used,
    `:307,318-319` paths zotpair never requests)
    - **What this is:** Arguments, defaults, fields and branches with no caller.
    - **Problem:** Each is a few lines that a reader must understand
      and a test cannot reach. ruff's `ARG` rules are off, so nothing reports them.
    - **Fix:** Delete them.
      About 40 lines.
    - **If we skip it:** Noise, no risk.

16. **`--verbose` is declared on the group and on every command**
    (`src/zotpair/cli.py:74-91`, `:96`, `:109`, `:121`)
    - **What this is:** The flag that prints requests and tracebacks.
    - **Problem:** It exists in two positions, with `ctx.obj` and `_verbose` to merge them.
      Tests and docs use the per-command form only (none found for `zotpair --verbose sync`).
    - **Fix:** Keep the per-command option; drop the group option, `ctx.obj`, `_verbose`.
      About 10 lines.
    - **If we skip it:** Two ways to say one thing.

17. **A GET that times out is reported as "Zotero is not reachable, start the app"**
    (`src/zotpair/api.py:82-94`)
    - **What this is:** The one place where transport errors become messages.
    - **Problem:** For a write, the code already tells "connected, answer lost" from "not connected"
      (`connected` at :83).
      For a GET, every transport error gets the "start Zotero" advice,
      including a 60 s read timeout on a large library. tests/test_api.py:60 pins the wrong wording.
    - **Fix:** Use `connected` for GET too:
      "Zotero accepted the connection but did not answer within 60 s.
      Run again."
      Change the test.
    - **If we skip it:** A user with a big library restarts Zotero for nothing.

## Nice to have

18. **`build_snapshot` builds a whole `Planner` to call one method** (`src/zotpair/engine.py:1580`).
    `item_snap` and its helpers depend on `cfg` only.
    Move them to module functions; `build_snapshot` then needs no `Planner`.
    Also: 22 of the 24 public `Planner` methods have no caller outside engine.py; make them private,
    or leave them.

19. **`get_json` returns `Any` for a dict case nobody uses** (`src/zotpair/api.py:125-149`).
    All seven callers want a list;
    return `list[dict]` and drop the `result: list[...] = ...; return result` lines in five wrappers.
    Same family: `write_token()` (api.py:61) is called from one place (apply.py:164)
    and could live inside `post_objects(create=...)`.

20. **Small things**: `pixi.toml:48` task `format` is an alias nobody calls
    (none found);
    `Plan.ordered()` at apply.py:223 is a no-op before a per-type filter;
    `logs.EVENTS` (logs.py:12) checks at run time what a `Literal` type would check at `mypy` time;
    `apply.py:505-511` logs `delete_folder` and counts a write when the folder was already gone (404);
    `commands.py:69` prints the pair folder as "Conflicts file" when a session has no file name;
    `tests/test_paths.py` is named like `src/zotpair/paths.py` but tests the planner;
    20 `noqa` comments (10 `S101`, 10 `ANN401`) exist only because ruff's `S`
    and `ANN401` rules are on.

Left out: 12 smaller rows (unused return values, redundant cycle guards, pair-orientation one-liners,
docstrings that restate the signature).
They are in 02-audit.md.

Verdict: healthy at its core.
Fix 1 to 4 first (four small bugs in messages and state),
then clear the unreleased compat code and the duplicate tests.
Lean: -250 lines, -1 dependencies possible
(`typos-lsp` is an editor server that CI installs; owner's call).
Not checked: a real Zotero run; whether Zotero's local API returns `inPublications` for personal items
(if it does, `item_content_hash` differs between a group source and its personal copy and a
lost-answer recovery creates a second copy: model.py:17 vs engine.py:68, UNVERIFIED); the body of
every test in test_recovery, test_paths and test_merge_paths; `docs/review/*` and
`tests/integration/*` as agreed.
