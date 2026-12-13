# 01-map: zotpair (branch feat/v1, 2026-12-12)

Phase 1 of the cleanup review.
Read-only map, no judgement.
Paths are relative to the repository root.
Line counts are total lines.
Ignored: docs/review/, .pixi/, caches, src/zotpair.egg-info/, the untracked spec file.
Produced by the feature-dev code-explorer agent
(no shell: git refs read from `.git/refs`, importers from grep).

Context assumed for this review (the owner corrects it at the Phase 2 STOP):

- Repository: zotpair, branch `feat/v1` at `c138db6`.
- Minimum scope: `zotpair init|sync|status` against the Zotero 10 local API, as README.md describes.
- Out of scope: `docs/review/*` (earlier rounds), `tests/integration/` (writes to a real group).
- Check command: `pixi run check`.
- Spec: README.md.
  The spec file in the root is personal and untracked.

## 1. Modules (src/zotpair/, 24 files + py.typed)

Importer columns cite the first import line. "tests" means tests/ and tests/integration/.

| Module           | Lines | Public top-level symbols (line)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | Imported by (src)                                                                         | Imported by (tests)                                                                                                              |
| ---------------- | ----- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `__init__.py`    | 13    | `__version__` (6, 11, 13); `__all__` (3)                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | cli.py:13                                                                                 | none direct (package)                                                                                                            |
| `__main__.py`    | 5     | calls `main()` at import, no `__main__` guard (3-5)                                                                                                                                                                                                                                                                                                                                                                                                                                                                | none found (run as `python -m zotpair`)                                                   | none found                                                                                                                       |
| `_version.py`    | 24    | generated: `__version__` (21), `version_tuple` (22), `commit_id` (24)                                                                                                                                                                                                                                                                                                                                                                                                                                              | `__init__.py:6`                                                                           | none found                                                                                                                       |
| `api.py`         | 304   | `BASE_URL` 26, `BATCH` 27, `LOCAL_HOSTS` 28, `log` 30, `Library` 34 (`personal` 41, `group` 46), `WriteResult` 52, `write_token` 61, `LocalApi` 66 (`ping` 98, `get_json` 125, `groups` 151, `item_types` 156, `collections` 160, `collection_items` 165, `library_items` 172, `items_by_key` 177, `children` 203, `authorize` 212, `post_objects` 257, `delete_collection` 294)                                                                                                                                   | apply:13, guard:11, cli:14, commands:8, sync:13, tree:8, auth:16                          | test_api:13, test_acceptance:16, test_guard:9, test_sessions:318, test_auth:19, conftest:19, fake_zotero:21, test_real_zotero:18 |
| `apply.py`       | 512   | `RESERVED` 45, `NOTE_FIELDS` 46, `Applier` 54 (`folder_key` 92, `item_key` 97, `run` 216)                                                                                                                                                                                                                                                                                                                                                                                                                          | sync:14                                                                                   | test_api:87, test_guard:10, test_sessions:100                                                                                    |
| `auth.py`        | 218   | `SERVICE` 20, `APP_NAME` 21, `KEY_STORE_ENV` 24, `keyring_usable` 28, `KeyStore` 36 (`uses_file` 56, `get` 78, `set` 94, `delete` 110, `location` 132, `file_warning` 139), `notice` 151, `authorize` 164, `ensure_key` 201                                                                                                                                                                                                                                                                                        | commands:9, sync:15                                                                       | test_auth:20, test_real_zotero:19                                                                                                |
| `cli.py`         | 138   | `make_api` 20, `verbose_option` 74, `cli` 85, `init` 98, `sync` 111, `status_command` 123, `main` 128                                                                                                                                                                                                                                                                                                                                                                                                              | `__main__.py:3`                                                                           | test_acceptance:555, test_sessions:397, test_auth:143                                                                            |
| `commands.py`    | 97    | `Choose` 16, `init_pair` 19, `status` 55                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | cli:15                                                                                    | test_policies:177, test_acceptance:580, test_sessions:175, test_auth:169                                                         |
| `config.py`      | 173   | `FolderMode` 14, `MetadataUpdate` 15, `FOLDER_MODES` 17, `METADATA_UPDATES` 18, `Config` 37 (`review_folder` 52), `parse` 80, `load` 140, `render` 153                                                                                                                                                                                                                                                                                                                                                             | guard:12, engine:16, tree:9, sync:16, commands:7                                          | test_units:9, conftest:18, test_guard:11, test_real_zotero:139                                                                   |
| `conflicts.py`   | 144   | `HEADER` 17, `Entry` 55, `write` 63, `Choices` 84, `read` 91, `count_open` 142                                                                                                                                                                                                                                                                                                                                                                                                                                     | commands:7, sync:12                                                                       | test_units:9                                                                                                                     |
| `engine.py`      | 1614  | `Planner` 104 (`run` 137, `eligible` 161, `in_tree` 171, `fields_of` 175, `folder_ref` 191, `map_folders` 205, `same_place` 228, `paths` 235, `decide` 240, `update` 267, `set_folders` 276, `review` 288, `item_snap` 863, `remove_copy` 958, `delete_vs_change` 972, `restore` 1002, `sync_pair` 1049, `fresh_pair` 1073, `location_conflict` 1085, `sync_fields` 1109, `sync_tags` 1187, `sync_notes` 1230, `new_item_data` 1528, `create` 1539), `build_snapshot` 1567, `actions_by_side` 1606; `__all__` 1614 | sync:17                                                                                   | test_acceptance:416, test_sessions:13                                                                                            |
| `errors.py`      | 91    | `Exit` 8, `ZotpairError` 19, `ConfigError` 30, `WriteGuardError` 34, `ApiError` 38, `UnresolvedRef` 42, `PreconditionFailed` 46, `KeyRejected` 50, `ZoteroUnavailable` 56, `WriteOutcomeUnknown` 62, `AuthorizationError` 66, `LockedError` 72, `MissingError` 78, `InternalError` 84, `ConflictsOpen` 88                                                                                                                                                                                                          | api, apply, auth, cli, commands, config, conflicts, guard, lock, paths, state, sync, tree | many tests                                                                                                                       |
| `guard.py`       | 111   | `WriteGuard` 18 (`library` 74, `folder` 82, `item` 92, `membership` 100, `created_folder` 105, `created_item` 109)                                                                                                                                                                                                                                                                                                                                                                                                 | apply:15, sync:28                                                                         | test_guard:13, test_recovery:15                                                                                                  |
| `identifiers.py` | 179   | `Verdict` 12, `ORDER` 16, `STRONG` 17, `norm_doi` 29, `norm_url` 37, `norm_isbns` 68, `arxiv_id` 81, `pmid` 92, `doi` 101, `title_key` 116, `Identifiers` 134 (`of` 145), `compare` 168                                                                                                                                                                                                                                                                                                                            | engine:17, matching:8                                                                     | test_units:11                                                                                                                    |
| `lock.py`        | 100   | `PairLock` 35 (`acquire` 43, `release` 78)                                                                                                                                                                                                                                                                                                                                                                                                                                                                         | sync:29                                                                                   | test_lock:15                                                                                                                     |
| `logs.py`        | 45    | `EVENTS` 12, `RunLog` 15 (`event` 23), `prune` 34                                                                                                                                                                                                                                                                                                                                                                                                                                                                  | apply:16, sync:12, sync:30                                                                | test_api:88, test_units:9, test_sessions:13, test_guard:14                                                                       |
| `matching.py`    | 132   | `MatchResult` 56, `match_items` 68                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 | engine:18                                                                                 | test_units:12                                                                                                                    |
| `model.py`       | 223   | `Side` 12, `SIDES` 13, `GROUP_ROOT` 14, `NOT_METADATA` 17, `NEVER_CROSS` 39, `other` 44, `strip_citation_key` 49, `citation_key_lines` 54, `metadata` 59, `is_empty` 67, `tag_names` 72, `prefixed` 77, `merge_tags` 82, `note_hash` 88, `item_content_hash` 94, `plain` 103, `Folder` 110, `Note` 120, `Item` 139, `Tree` 176 (`path` 188, `depth` 200, `descendants` 209, `is_tree_folder` 221)                                                                                                                  | apply:17, state:11, guard:14, engine:19, plan:8, tree:11, sync:31                         | test_units:13, test_guard:15                                                                                                     |
| `paths.py`       | 74    | `DEFAULT_HOME` 13, `PAIR_NAME` 14, `DIR_MODE` 15, `FILE_MODE` 16, `home` 19, `pair_dir` 24, `ensure_dir` 34, `write_private` 51, `stamp` 67, `iso` 72                                                                                                                                                                                                                                                                                                                                                              | state:12, commands:11, conflicts:13, lock:17, logs:10, auth:18, sync:32                   | test_units:255, conftest:21, test_real_zotero:20                                                                                 |
| `plan.py`        | 214   | `Ref` 13, `Action` 21, `CreateFolder` 34, `UpdateFolder` 50, `CreateItem` 68, `UpdateItem` 86, `CreateNote` 107, `UpdateNote` 123, `TrashNote` 140, `ReviewItem` 156, `DeleteFolder` 173, `Conflict` 189, `Plan` 200 (`ordered` 212)                                                                                                                                                                                                                                                                               | apply:27, conflicts:14, engine:39, sync:33                                                | test_api:89, test_acceptance:18, test_guard:16, test_sessions:369                                                                |
| `state.py`       | 222   | `SCHEMA` 14, `READABLE_SCHEMAS` 15, `SIDES` 16, `ItemMatch` 20, `KeyPair` 28, `ItemSnap` 36, `FolderSnap` 49, `SideSnap` 58, `ConflictRecord` 66, `PendingCreate` 76, `Session` 90, `State` 100 (`to_json` 114, `save` 136, `load` 142, `from_dict` 156, `validate` 193)                                                                                                                                                                                                                                           | apply:41, guard:15, conflicts:15, engine:54, plan:9, commands:12, sync:34                 | test_units:14, test_merge_paths:10, test_sessions:15, test_recovery:16, conftest:22                                              |
| `sync.py`        | 441   | `Console` 39, `Pair` 48, `resolve_pair` 64, `read_trees` 99, `print_plan` 122, `run_sync` 432 (private: `_write_conflicts` 147, `_record_failure` 191, `_sync_once` 213, `_run` 277)                                                                                                                                                                                                                                                                                                                               | commands:13, cli:17                                                                       | test_acceptance:19, conftest:23, test_policies:179, test_sessions:176, test_real_zotero:142                                      |
| `tree.py`        | 154   | `KEY` 13, `collection_paths` 16, `resolve_collection` 32, `read_tree` 65                                                                                                                                                                                                                                                                                                                                                                                                                                           | commands:14, sync:35                                                                      | none found                                                                                                                       |
| `yamlio.py`      | 67    | `StrictLoader` 11, `FlowMap` 24, `FlowList` 28, `load` 50, `dump` 55                                                                                                                                                                                                                                                                                                                                                                                                                                               | conflicts:11, config:11, engine:55                                                        | none found                                                                                                                       |

### Zero-importer flags (outside own file)

Evidence is the import grep of src/ and tests/.

- Module `__main__.py`: none found (entry via `python -m`).
- Module `_version.py`: importer is `__init__.py:6` only.
  The file is gitignored (.gitignore:9) and generated.
- Modules `tree.py` and `yamlio.py`: none found in tests/.
  They are reached only through other modules.
- `state.SIDES` (state.py:16): none found outside state.py.
  It duplicates `model.SIDES` (model.py:13), and state.py:11 imports only `Side` from model.
- `config.parse` (config.py:80): none found outside config.py.
  Its only caller is `load` at config.py:150.
- `config.FolderMode`, `MetadataUpdate`, `FOLDER_MODES`, `METADATA_UPDATES` (config.py:14-18):
  none found outside config.py.
- `paths.DIR_MODE` (15) and `paths.PAIR_NAME` (14): none found outside paths.py.
- `paths.DEFAULT_HOME` (13): importer is tests/integration/test_real_zotero.py:20 only.
- `auth.SERVICE`, `APP_NAME`, `KEY_STORE_ENV`, `keyring_usable`, `notice` (auth.py:20-151):
  none found outside auth.py.
- `api.LOCAL_HOSTS` (28) and `api.log` (30): none found outside api.py.
- `api.BASE_URL` (26): importers outside api.py are tests only (test_api:13, fake_zotero:21).
- `identifiers.Verdict` (12), `STRONG` (17), `arxiv_id` (81), `pmid` (92), `doi` (101), `title_key`
  (116): none found outside identifiers.py.
- `identifiers.norm_doi`, `norm_url`, `norm_isbns`: importers are tests only (test_units:11).
- `matching.MatchResult` (56): none found outside matching.py. engine.py uses only the returned
  attributes (engine.py:1453-1501).
- `model.NOT_METADATA` (17): none found outside model.py (used at model.py:61).
- `tree.KEY` (13): none found outside tree.py.
- `yamlio.StrictLoader` (11) and `FlowList` (28): none found outside yamlio.py.
  FlowList is used by conflicts.py:74 as `yamlio.FlowList`.
- `conflicts.HEADER` (17): none found outside conflicts.py.
- Every class in errors.py has a non-test importer, checked by grep.
- Every `plan.py` Action subclass is imported by apply.py:27-40 and engine.py:39-52.

## 2. Entry points

- Console script: `zotpair = "zotpair.cli:main"` (pyproject.toml:22-23).
- `python -m zotpair`: `__main__.py:3-5` imports and calls `main()` unguarded.
- `python -m zotpair` is documented nowhere in README, CONTRIBUTING, or AGENTS.

| Command                        | Line           | Options and arguments                                                                   | Calls                                                                   |
| ------------------------------ | -------------- | --------------------------------------------------------------------------------------- | ----------------------------------------------------------------------- |
| group `cli`                    | cli.py:81-87   | `--help` (81), `--version` (82), `--verbose` (83, defined 74-78); stores `ctx.obj` (87) | none                                                                    |
| `init` (fn `init`)             | cli.py:94-103  | arg `PAIR` (95), `--verbose` (96)                                                       | `_run` (53) -> `commands.init_pair(pair, make_api(), c, _choose)` (103) |
| `sync` (fn `sync`)             | cli.py:106-116 | arg `PAIR` (107), `--execute` flag (108), `--verbose` (109)                             | `_run` -> `sync.run_sync(pair, execute, make_api(), c)` (116)           |
| `status` (fn `status_command`) | cli.py:119-125 | arg `PAIR` (120), `--verbose` (121)                                                     | `_run` -> `commands.status(pair, c)` (125)                              |

- `main(argv)` (cli.py:128-138) calls `cli.main(standalone_mode=False)`.
  It maps `UsageError`/`Abort` to exit 1 and otherwise `sys.exit(int(result or 0))`.
- `_run` (cli.py:53-71) maps exceptions to exit codes:
  - `ZotpairError` returns `exc.exit_code` (62-63).
  - `KeyboardInterrupt` returns 1 (64-66).
  - Any other `Exception` returns 1 (67-71).
- `_verbose` (cli.py:90) ORs the group flag and the command flag.
- `make_api` (cli.py:20) is the seam that tests replace
  (test_acceptance:557, test_sessions:430, test_auth:145).
- `_console` (cli.py:37-42) sets `interactive=sys.stdin.isatty()`.
- `_prompt` (cli.py:25-30) turns `click.Abort` into `KeyboardInterrupt`.

## 3. Data flow

### `zotpair sync [--execute]`

Types: `Config` (config.py:37), `State` (state.py:100), `Pair` (sync.py:48), `Tree` (model.py:176),
`Plan` (plan.py:200), `WriteResult` (api.py:52), `SideSnap` (state.py:58).

1. Entry.
   `cli.sync` (cli.py:111) calls `_run` (53),
   which calls `run_sync(name, execute, api, console)` (sync.py:432).
   The `api` is `LocalApi` (api.py:66).
   The `console` is `Console` (sync.py:39).
2. `run_sync` calls `_sync_once` (sync.py:213, called at 435).
   On `KeyRejected` it deletes the stored key (438), sets `api.key = None` (439), and retries
   once (441).
3. Setup in `_sync_once`:
   - `pair_dir(name)` (paths.py:24) returns a `Path`.
     A missing config.yaml raises `ConfigError` (sync.py:215-218).
   - `PairLock(folder/"state.lock")` is entered (219-220).
     It holds an fcntl lock (lock.py:49) and sets `lock.stale` (lock.py:66).
   - `load(config.yaml)` (sync.py:223) calls `yamlio.load` (config.py:145), then `parse`
     (config.py:80), and returns `Config`.
   - `State.load(state.json)` (sync.py:225; state.py:142) returns `State`.
     `from_dict` (156) and `validate` (193) run inside it.
   - `RunLog(folder/"logs", log_id, run)` (sync.py:233; logs.py:15).
     The id is the open session id or `stamp()` (231).
   - `api.ping()` (sync.py:235; api.py:98) returns the Zotero-Server-ID string.
   - `log.event("run_start", ...)` (sync.py:236).
   - The server id is compared with `state.zotero_server_id` (239-245).
     A mismatch raises `ZoteroUnavailable`.
4. `resolve_pair` (sync.py:246 -> 64-96) returns `Pair`:
   - It calls `api.collections` (68).
   - It calls `tree.resolve_collection` (69; tree.py:32).
   - It calls `api.groups` (73).
   - It builds `Library.personal()` and `Library.group(id)` (67, 79).
   - The group root defaults to `GROUP_ROOT` (88).
5. `_run` (sync.py:277), conflicts file (291-312):
   - If `state.session.conflicts_file` is set, `conflicts.read`
     (sync.py:300; conflicts.py:91) returns `Choices`.
   - Open entries raise `ConflictsOpen` (308).
   - `choices` is a `dict[str, str]` of fingerprint to choice (312).
6. Item-type check (sync.py:313-319): `api.item_types()` (api.py:156).
   An unknown type raises `ConfigError`.
7. `read_trees` (sync.py:320 -> 99) returns `dict[Side, Tree]`:
   - It builds the matched-key sets from `state.items` and `state.pending_creates` (101-108).
   - It calls `tree.read_tree` per side (tree.py:65).
   - `read_tree` calls `api.collections` (75), `_review_folder` (76),
     `api.library_items` (108) or `api.collection_items` (112), `api.items_by_key` (116),
     and `api.children` (120).
   - It builds `Tree`, `Folder`, `Item`, `Note` (tree.py:82, 89, 133, 146).
     `replaced_by` comes from `dc:replaces` (150-153).
8. Review-folder collision check (sync.py:321-327) raises `ConfigError`.
9. Plan: `Planner(cfg, state, personal, group, choices).run()`
   (sync.py:328; engine.py:104, 137) returns `Plan`.
   `run` calls these in order:
   - `_recover_pending` (engine.py:139 -> 632), which pairs lost creates from the journal.
   - `_plan_folders` (141 -> 312), only if `cfg.folders == "mirror"` (124).
   - `_plan_matched_items` (142 -> 786), which calls `_plan_match` (896), `sync_pair` (1049),
     `sync_fields` (1109), `sync_tags` (1187), and `sync_notes` (1230).
   - `_plan_unmatched_items` (143 -> 1414):
     - `Identifiers.of` (identifiers.py:145; engine.py:1425).
     - `match_items(free_p, free_g, known_p, known_g)`
       (engine.py:1451; matching.py:68) returns `MatchResult`.
     - Pairs become `ItemMatch` (state.py:20) in `plan.items` (engine.py:1454-1455).
     - New items go through `create` (1539) into a `CreateItem` action (plan.py:68).
     - Identity conflicts become `Conflict(type="identity")` (engine.py:1480).
   - `_plan_folder_deletions` (145 -> 543).
   - `_plan_review_folders` (146 -> 614).
   - Conflict handling: `decide(conflict)` (engine.py:240) looks up `choices`.
     A hit appends to `plan.applied`.
     A miss appends to `plan.conflicts`.
10. After the plan:
    - Stale choices are noted (sync.py:329-335).
    - Events `plan` and `warning` are logged (336-344).
    - `print_plan` (345; sync.py:122) uses `actions_by_side` (engine.py:1606)
      and `plan.ordered()` (plan.py:212).
11. Conflict branch (sync.py:347-373):
    - Events `conflict` are logged (349).
    - With `--execute`:
      - `_write_conflicts` (358 -> 147) calls `conflicts.write`
        (180; conflicts.py:63) and mutates `state.session`.
      - Then `state.save` (361), unlink of the old file (363), and `run_end` (364).
      - Raises `ConflictsOpen` (365, exit 2).
    - Dry run: logs `run_end` with `dry_run=True` (369)
      and raises `ConflictsOpen` without a file (370).
12. Dry run without conflicts: prints "Dry run: nothing was written" and returns `Exit.OK` (375-378).
13. Execute path:
    - `KeyStore(home(), server_id)` (sync.py:380; auth.py:36).
    - `ensure_key` (381; auth.py:201) calls `store.get`,
      or `authorize` (164) then `api.authorize` (api.py:212) and `store.set` (auth.py:94).
      It sets `api.key` (auth.py:217).
    - `WriteGuard(cfg, trees, plan.notes, plan.items)` (sync.py:383; guard.py:37).
    - `Applier(api, libraries, trees, plan, state, guard, log, save=...)` (sync.py:384; apply.py:57).
    - `applier.run()` (395; apply.py:216) first sets `state.items/folders/notes` from the plan,
      clears `pending_creates`, and saves (218-222).
    - It then applies in this order (apply.py:228-234):
      - `_create_folders` (237)
      - `_update_folders` (281)
      - `_create_items` (324)
      - `_update_items` (348)
      - `_notes` (387)
      - `_reviews` (467)
      - `_delete_folders` (497)
    - Every POST goes through `_post` (159):
      - `guard.library` (163).
      - `api.post_objects(lib, kind, objects, write_token())` (164; api.py:257) returns `WriteResult`.
      - The `written` counter is incremented (165).
    - Creates are journaled first (`_journal` 168-183, which saves `state.json`) and cleared
      when answered (`_answered` 185).
    - Each write is logged by `_logged` (213) as a `write` event.
    - Deletes use `api.delete_collection` (api.py:294).
    - `state.save` is called after each batch (apply.py:276, 305, 345, 384, 424, 464, 494, 512).
14. Finish (sync.py:396-417):
    - Logs `choice` events.
    - `read_trees` again (398).
    - `build_snapshot(cfg, state, trees, after, applier.written_keys)`
      (399; engine.py:1567) returns `dict[str, SideSnap]`.
      It builds a throwaway `Planner` (1580) to reuse `item_snap`.
    - `state.session = None` (404).
      `state.last_run` is set (408).
    - `state.save` (411; state.py:136 -> `validate`, then `paths.write_private` at paths.py:51).
    - The conflicts file is unlinked (413).
      `run_end` is logged (414).
      It prints `Done:` (416) and returns `Exit.OK`.
15. Error handling in `_sync_once` (sync.py:249-268):
    - `ConflictsOpen` and `KeyRejected` are re-raised after an `error` event.
    - `ZotpairError` goes through `_record_failure` (191).
    - `KeyboardInterrupt` and `Exception` become `InternalError` (260, 268).
    - `finally` runs `logs.prune(folder/"logs", cfg.logs_keep, protect=log.session)` (272),
      also on dry runs.
    - `_run` re-raises with the written-object count (sync.py:418-429).
16. The lock is released on `with` exit (lock.py:94-100).

Side effects of a dry run (no `--execute`), verified in source:

- It creates and removes `state.lock` (sync.py:219).
- It appends to `logs/<session>.jsonl` (sync.py:233, 236).
- It may prune old logs (272).
- It never reaches `KeyStore`, `WriteGuard`, or `Applier` (380 onward).
- It makes only GET requests (api calls in steps 3-7).

### `zotpair init PAIR` (commands.py:19-52)

- `pair_dir` (24), then an exists check that raises `ConfigError` (25).
- `api.ping` (29).
- `api.collections(Library.personal())` filtered by not deleted (30).
- `tree.collection_paths` (33; tree.py:16).
- `choose` callback `cli._choose` (cli.py:45) for the personal collection (35).
  It is called again for the group (40, after `api.groups` at 37).
- `config.render(...)` (42; config.py:153) returns the YAML text.
- `KeyStore.get()` (44).
  If none is stored, `authorize` (45; auth.py:164).
- `ensure_dir` (47), `write_private(config.yaml)` (48),
  `State(zotero_server_id=...).save(state.json)` (49).
- No lock and no log.
  Returns `Exit.OK` (52).

### `zotpair status PAIR` (commands.py:55-97)

- `pair_dir` (57), config.yaml existence check (58).
- `State.load` (62).
- If a session is open, `conflicts.count_open` (73; conflicts.py:142).
- Prints `last_run`, the match counts (86), and `KeyStore.get()` and `.location()` (88-93).
- It never touches the Zotero API, the lock, or the logs.
  It does read the keyring.

## 4. Config

### config.yaml keys (schema at config.py:22-32, required keys at 33)

| Key                                                   | Parsed at | Default                                | `Config` field             | Used downstream                                                        |
| ----------------------------------------------------- | --------- | -------------------------------------- | -------------------------- | ---------------------------------------------------------------------- |
| `personal.collection` (required; str or int)          | 126       | none                                   | `personal_collection` (40) | sync.py:70                                                             |
| `group.id` (required)                                 | 127       | none                                   | `group_id` (41)            | sync.py:74, 79-80; guard.py:44                                         |
| `group.collection`                                    | 123, 128  | `None` (42)                            | `group_collection`         | sync.py:81-84                                                          |
| `review_folders.personal`                             | 101-105   | `00_removed_in_group` (43)             | `review_personal`          | `review_folder()` config.py:52; tree.py:76; engine.py:619; sync.py:325 |
| `review_folders.group`                                | 101-105   | `00_to_remove` (44)                    | `review_group`             | same                                                                   |
| `folders` (`mirror` or `ignore`)                      | 131       | `mirror` (45)                          | `folders`                  | engine.py:124 (`self.mirror`)                                          |
| `tags.prefix`                                         | 113       | `shared:` (46)                         | `tag_prefix`               | engine.py:153                                                          |
| `notes.tag_prefix`                                    | 114       | `shared:` (47)                         | `note_tag_prefix`          | engine.py:153, 158, 168, 728, 891, 1034, 1222, 1329, 1337; guard.py:48 |
| `metadata_update` (`none`, `fill_empty`, `overwrite`) | 134       | `fill_empty` (48)                      | `metadata_update`          | engine.py:1117                                                         |
| `item_types` (`all` or list)                          | 90-100    | `None` = all (49)                      | `item_types`               | engine.py:165; sync.py:313-314                                         |
| `logs.keep`                                           | 120       | 30 (50, 120); must be at least 1 (121) | `logs_keep`                | sync.py:272                                                            |

- Config keys read but never used downstream: none found.
  Every `Config` field has a consumer (grep of `cfg.`/`.cfg.`).
- `render()` (config.py:153-173) hard-codes the defaults a second time.
  The values (`00_removed_in_group`, `00_to_remove`, `shared:`, `30`) are repeated from the `Config`
  dataclass.
- Unknown keys raise `ConfigError` (config.py:60-61).

### Environment variables (grep of `os.environ|getenv`)

| Variable                | Read at                     | Effect                                                                             |
| ----------------------- | --------------------------- | ---------------------------------------------------------------------------------- |
| `ZOTPAIR_HOME`          | paths.py:21                 | Root folder; default `~/.config/zotpair` (paths.py:13)                             |
| `ZOTPAIR_KEY_STORE`     | auth.py:46 (name at 24)     | `keyring` (default) or `file`; any other value raises `AuthorizationError` (47-48) |
| `ZOTPAIR_IT_GROUP`      | test_real_zotero.py:49, 144 | Test group id for integration tests                                                |
| `ZOTPAIR_IT_KEY`        | test_real_zotero.py:55      | Optional key override                                                              |
| `ZOTPAIR_IT_COLLECTION` | test_real_zotero.py:145     | Test collection for `test_dry_run_reads_real_trees`                                |

- `ZOTPAIR_IT_COLLECTION`: documented in README, CONTRIBUTING, docs, and integration README?
  none found.
- `ZOTPAIR_IT_KEY` is documented only at tests/integration/README.md:12.
- `trust_env=False` (api.py:71) makes httpx ignore proxy environment variables.

### Locations (paths.py)

- `home()` (19), then `pair_dir` -> `<home>/pairs/<name>` (31).
  Names must match `PAIR_NAME` (14).
- Files:
  - `config.yaml` (sync.py:215)
  - `state.json` (sync.py:224)
  - `state.lock` (sync.py:219)
  - `logs/<session>.jsonl` (logs.py:19)
  - `conflicts_<stamp>[-n].yaml` (sync.py:173-179)
  - `<home>/local_key` (auth.py:44)
- Modes: directories 0700, files 0600 (paths.py:15-16).
  Writes are atomic via temp file and `os.replace` (paths.py:51-64).

### CLI flags

- `--verbose` (cli.py:74): read at 55 and 60.
  It sets DEBUG logging and prints tracebacks.
- `--execute` (cli.py:108): passed to `run_sync` (116), used at sync.py:357, 375, 383.
- `--version` (cli.py:82) and `--help` (cli.py:81).
- Flags read but not used: none found.

## 5. Dependencies

### Runtime (pyproject.toml:14)

| Dep           | Import sites in src                      | Also in tests                                                              |
| ------------- | ---------------------------------------- | -------------------------------------------------------------------------- |
| `click>=8.1`  | cli.py:11                                | test_sessions:395, test_auth:220                                           |
| `httpx>=0.27` | api.py:15                                | test_api:9, test_recovery:8, test_sessions:7, test_auth:13, fake_zotero:19 |
| `keyring>=25` | auth.py:12-14                            | conftest:11-15                                                             |
| `pyyaml>=6`   | yamlio.py:8, conflicts.py:9, config.py:9 | none found                                                                 |

- Dependency with no import: none found.
- pixi.toml:9-12 repeats the same four runtime packages (comment at 8).
- Build backend: setuptools>=77, setuptools-scm>=8 (pyproject.toml:2).
  The version comes from `_version.py` (pyproject.toml:33), and `tag.strict = true` (36).

### Dev tools (pixi.toml)

| Tool               | Pin (line)    | Used by                                                                                                                                          |
| ------------------ | ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| `ruff`             | ==0.17.4 (17) | hooks ruff-check and ruff-format (.pre-commit-config.yaml:13-22); `[tool.ruff*]` pyproject.toml:45-67; .vscode/settings.shared.json:4            |
| `rumdl`            | ==0.3.2 (16)  | hooks rumdl-fmt and rumdl-check (:23-32); .rumdl.toml; .vscode/settings.shared.json:9, 11                                                        |
| `taplo`            | ==0.10.0 (18) | hooks taplo-format and taplo-lint (:39-48); .taplo.toml                                                                                          |
| `typos`            | ==1.52.0 (19) | hook typos (:33-38); _typos.toml                                                                                                                 |
| `typos-lsp`        | ==0.1.58 (20) | .vscode/settings.shared.json:12 only                                                                                                             |
| `pre-commit-hooks` | ==6.0.0 (15)  | hooks trailing-whitespace-fixer, end-of-file-fixer, mixed-line-ending, check-added-large-files, check-case-conflict, detect-private-key (:64-94) |
| `actionlint`       | ==1.7.12 (23) | hook actionlint (:59-63), `files: ^\.github/workflows/`                                                                                          |
| `mypy`             | `*` (24)      | task `types` (pixi.toml:49); `[tool.mypy]` pyproject.toml:69-72                                                                                  |
| `pre-commit`       | `*` (25)      | tasks `setup-hooks` (46) and `hooks` (47)                                                                                                        |
| `pytest`           | `*` (26)      | task `test` (50); `[tool.pytest.ini_options]` pyproject.toml:38-43                                                                               |
| `shellcheck`       | `*` (27)      | hook shellcheck (:54-58) over scripts/*.sh                                                                                                       |
| `types-pyyaml`     | `*` (28)      | mypy stubs, no explicit reference                                                                                                                |
| `yamllint`         | `*` (29)      | hook yamllint (:49-53); .yamllint.yaml                                                                                                           |

- Dev tool with no consumer: none found.
- Environments: `default` = py311 (pixi.toml:42), `py313` (43).
  `zotpair` is installed editable (32).

## 6. Scripts

| Script            | Lines | What it does                                                                                                                                                                                                                          | Called by                                                                                                             |
| ----------------- | ----- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| scripts/setup.sh  | 18    | Checks git and pixi (6-12), runs `pixi install` (14) and `pixi run setup-hooks` (15), then `bash scripts/doctor.sh \|\| true` (18)                                                                                                    | Makefile:8-9 (`make setup`); CONTRIBUTING.md:15; .pre-commit-config.yaml:2 comment; scripts/doctor.sh:30, 52 messages |
| scripts/doctor.sh | 66    | Prints OK/WARN/FAIL for git, pixi, `.pixi/envs/default` (27), `pixi.lock` (32), `pixi run --frozen zotpair --version` (39), git hooks pre-commit and pre-push (48-54), Zotero API via curl on :23119 (57-63). Exit 1 on any FAIL (66) | Makefile:11-12 (`make doctor`); scripts/setup.sh:18                                                                   |

- CI calls neither script (ci.yml:21-29).
- `make doctor` is referenced in README, CONTRIBUTING, AGENTS, or docs?
  none found.
- Makefile targets: `help`, `setup`, `doctor` (Makefile:2).

## 7. CI and hooks

### .github/workflows/ci.yml (29 lines; only workflow file)

- Triggers: push to main, pull_request (4-6).
  Concurrency group cancels in-progress runs (8-10).
- Job `check` (13): matrix ubuntu-latest and macos-latest (19), `timeout-minutes: 20` (15).
  Steps:
  1. `actions/checkout@v4`, `fetch-depth: 0` (21-24).
  2. `prefix-dev/setup-pixi@v0.9.1` with `environments: default py313` (25-27).
  3. `pixi run check` (28).
  4. `pixi run -e py313 test` (29).

### pixi.toml tasks (45-51)

- `setup-hooks` = `pre-commit install`
- `hooks` = `pre-commit run --all-files`
- `format` = depends on `hooks`
- `types` = `mypy`
- `test` = `pytest`
- `check` = depends on `hooks`, `types`, `test`

### .pre-commit-config.yaml (103 lines)

- All hooks are `repo: local`, `language: system`, running `pixi run <tool>`.
- Header settings (:4-7):
  - Install types: pre-commit and pre-push.
  - Default stage: pre-commit.
  - `exclude: ^\.pixi/`.
- Pre-commit stage:
  - ruff-check, ruff-format (python)
  - rumdl-fmt, rumdl-check (markdown)
  - typos (text; excludes `^tests/data/` and `pixi.lock`, :38)
  - taplo-format, taplo-lint (toml)
  - yamllint (yaml)
  - shellcheck -x (shell)
  - actionlint (workflows)
  - trailing-whitespace, end-of-file, mixed-line-ending
  - large-files at 1000 KB
  - case-conflict, private-key
- Pre-push stage: `check-all` runs `pixi run check` with `always_run` (:97-103).
- mypy and pytest are not hooks.
  They run only through the pre-push `check-all` and CI.
- `tests/data/` exists?
  none found (referenced at .pre-commit-config.yaml:38 and _typos.toml:4).

### Tool config files

| File                           | Lines | Read by                                                                                                                               |
| ------------------------------ | ----- | ------------------------------------------------------------------------------------------------------------------------------------- |
| `.rumdl.toml`                  | 39    | rumdl hooks and VS Code (.vscode/settings.shared.json:11). Excludes `docs/review/*/dishonest-code-audit/**` (:8)                      |
| `.taplo.toml`                  | 9     | taplo hooks. Includes `**/*.toml`, excludes `.pixi/**` (:1-2)                                                                         |
| `.yamllint.yaml`               | 12    | yamllint hook (auto-discovered)                                                                                                       |
| `_typos.toml`                  | 4     | typos hook and typos-lsp. Its header comment (:1) says "Allowed words", but it has no word entries (:3-4 holds `extend-exclude` only) |
| `.editorconfig`                | 15    | no tool in pixi.toml or hooks reads it; only the editor extension `editorconfig.editorconfig` (.vscode/extensions.json:11)            |
| `.vscode/settings.shared.json` | 14    | tracked (.gitignore:30); merged by the Workspace Config+ extension (extensions.json:10)                                               |
| `.vscode/settings.json`        | 17    | gitignored (.gitignore:29), generated; content duplicates settings.shared.json                                                        |
| `.vscode/extensions.json`      | 17    | recommendations only                                                                                                                  |
| `.gitignore`                   | 44    | ignores `_version.py` (:9), caches (:12-15), `.pixi/`, `.vscode/*` except two files, `.superpowers/` (:44)                            |

- `.ruff_cache`, `.mypy_cache`, `.pytest_cache`, `.rumdl_cache`,
  `.superpowers/sdd/.gitignore` exist locally and are ignored.
- Local refs (.git/refs): heads main, feat/v1, archive/pdf-push; tags `review/pre-v1` only.
  No other tag found.

## 8. Tests

pytest config (pyproject.toml:38-43):

- `addopts = "-ra -m 'not integration'"`
- `testpaths = ["tests"]`
- one marker, `integration` (41), applied at tests/integration/test_real_zotero.py:22
- `filterwarnings = ["error"]`

Counts are `def test_` per file; parametrized tests count once.
Total 233.

| File                                             | Lines    | Tests | Covers                                                                                                                 |
| ------------------------------------------------ | -------- | ----- | ---------------------------------------------------------------------------------------------------------------------- |
| tests/test_smoke.py                              | 14       | 1     | first run creates items (docstring none)                                                                               |
| tests/test_acceptance.py                         | 605      | 31    | "acceptance cases of spec section 10", one test per case (:1). Includes CLI exit codes (552), status (578), init (587) |
| tests/test_policies.py                           | 249      | 16    | folder policies, removals, config policies (metadata_update, folders ignore, item_types), standalone notes             |
| tests/test_paths.py                              | 320      | 22    | "Planner paths for folders and items" (:1). Not tests of src/zotpair/paths.py                                          |
| tests/test_merge_paths.py                        | 351      | 24    | planner paths for notes, fields, tags, merges, moved notes                                                             |
| tests/test_recovery.py                           | 769      | 42    | lost answers, journal recovery, interrupted runs, duplicates                                                           |
| tests/test_sessions.py                           | 466      | 29    | logs, messages, exit codes, session, prune failure, `--verbose`                                                        |
| tests/test_auth.py                               | 253      | 14    | key storage, keyring vs file, no leak, authorize flow                                                                  |
| tests/test_guard.py                              | 129      | 8     | `WriteGuard` and `Applier` refusals                                                                                    |
| tests/test_api.py                                | 109      | 10    | error mapping of `LocalApi`                                                                                            |
| tests/test_lock.py                               | 87       | 4     | `PairLock`, multi-process                                                                                              |
| tests/test_units.py                              | 276      | 18    | identifiers, matching, config, conflicts file, logs prune, state, paths modes                                          |
| tests/test_fake.py                               | 75       | 5     | the fake itself                                                                                                        |
| tests/integration/test_real_zotero.py            | 179      | 9     | real Zotero 10; skipped without `ZOTPAIR_IT_GROUP` (:49-51)                                                            |
| tests/conftest.py                                | 169      | 0     | fixtures                                                                                                               |
| tests/fake_zotero.py                             | 441      | 0     | fake local API                                                                                                         |
| tests/**init**.py, tests/integration/**init**.py | not read | 0     | packages                                                                                                               |

### conftest fixtures

- `env` (conftest.py:153-169): sets `ZOTPAIR_HOME` (156), builds `FakeZotero`,
  writes config and `local_key`, returns `Env` (31).
- `no_keyring` (autouse, 144): replaces the keyring with `fail.Keyring`.
- `memory_keyring` (136): returns `MemoryKeyring` (107).
- `Env` helpers: `configure` (47), `state` (54), `sync` (57), `conflicts_file` (68), `choose` (73),
  `log_events` (86), `group_item` (92), `personal_item` (99).
- `lock_path` fixture (test_lock.py:50).
- `real` fixture (test_real_zotero.py:47).

### tests/fake_zotero.py (441 lines)

- Constants: `ALPHABET` 23, `SERVER_ID` 24, `GROUP_ID` 25, `COMMON_FIELDS` 27, `TYPE_FIELDS` 28.
- `FakeLibrary` (50).
- `FakeZotero` (59), with these methods:
  - `new_key` 86, `lib` 95, `add_collection` 103, `add_item` 133, `add_note` 145, `add_pdf` 155
  - `edit` 167, `trash` 173, `erase` 177, `merge` 183, `tags` 193
  - `top_items` 197, `children` 205, `collection_by_name` 213
  - `client` 221, `handle` 241
- Failure-injection attributes (:62-81): `down`, `lose_response_at`, `fail_at`, `before_write`,
  `reject`, `local_api_enabled`, `replace_on_update`, `authorize_answers`, `api_keys`.

### Src modules with no dedicated test file

A dedicated file means one named for the module.
Modules with one: `api` (test_api), `auth` (test_auth), `guard` (test_guard), `lock` (test_lock).

- Covered only inside multi-module files (mostly test_units):
  - `identifiers`, `matching`, `config`, `conflicts`, `logs`, `state` (test_units:11-14)
  - `paths` (test_units:255, 254-276)
- Covered through other files:
  - `apply` (test_guard, test_sessions)
  - `engine` (acceptance-level)
  - `sync`, `cli`, `commands`
- No direct import in tests/: `tree`, `yamlio`, `model`
  (only `strip_citation_key` at test_units:13 and the types at test_guard:15),
  `errors` (imported for `Exit` and exceptions).
- `test_paths.py` is named like `paths.py` but tests the planner (test_paths.py:1).

## 9. Agent rule files and docs

Line counts: CLAUDE.md 1, AGENTS.md 48, CONTRIBUTING.md 74, README.md 207, docs/design-notes.md 148,
docs/zotero-local-api.md 64, tests/integration/README.md 22.

### CLAUDE.md

- `@AGENTS.md` (:1): AGENTS.md exists.
  AGENTS.md:5 says CLAUDE.md only imports it.
  OK.

### AGENTS.md

| Claim (line)                                                                                  | Target                                | Exists?                                                                                                               |
| --------------------------------------------------------------------------------------------- | ------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| Read first: README.md, CONTRIBUTING.md, docs/zotero-local-api.md, docs/design-notes.md (9-12) | files                                 | all exist                                                                                                             |
| Code map lists 21 modules (16-28)                                                             | src/zotpair/*.py                      | all exist. Not listed: `__init__.py`, `__main__.py`, `_version.py`                                                    |
| `engine.py`, `plan.py` "Reads only" (25)                                                      | engine.py:3 "never writes"            | consistent                                                                                                            |
| `cli.py` "maps errors to exit codes" (18)                                                     | cli.py:59-71                          | yes                                                                                                                   |
| `pixi run check` (34)                                                                         | pixi.toml:51                          | yes                                                                                                                   |
| mypy strict (35)                                                                              | pyproject.toml:70                     | yes                                                                                                                   |
| "public function has a docstring (Google; ruff checks it)" (36-37)                            | pyproject.toml:55, 64 (`D`, `google`) | yes for public. The clause "each private function that takes a sync decision" has no config enforcing it (none found) |
| tests against `tests/fake_zotero.py` (38)                                                     | file                                  | exists                                                                                                                |
| `zotpair sync` without `--execute` is "read-only" (40)                                        | sync.py:375                           | writes no Zotero data. It does write the lock file and log, and may prune logs (sync.py:219, 233, 272)                |
| `tests/integration/`, `pytest -m integration`, `ZOTPAIR_IT_GROUP` (41-43)                     | test_real_zotero.py:22, 49            | yes                                                                                                                   |
| localhost only (44)                                                                           | api.py:26, 71, 147                    | yes (`LOCAL_HOSTS` guards only next-page links)                                                                       |
| never print or log the key (46)                                                               | auth.py:3                             | stated; `log.debug` at api.py:95 logs method, path, status only                                                       |
| specification file in repo root, untracked (47-48)                                            | spec file                             | exists. Not listed in .gitignore (none found)                                                                         |
| `--no-verify` ban (32)                                                                        | .pre-commit-config.yaml:3             | repeated there                                                                                                        |

### CONTRIBUTING.md

| Claim (line)                                                             | Target                                                   | Exists?                                              |
| ------------------------------------------------------------------------ | -------------------------------------------------------- | ---------------------------------------------------- |
| `make setup` (8, 15)                                                     | Makefile:8                                               | yes                                                  |
| "needs only git and pixi" (19)                                           | setup.sh:6-12                                            | yes                                                  |
| `pixi run zotpair ...` (22)                                              | pyproject.toml:23 plus editable install (pixi.toml:32)   | yes                                                  |
| `pixi run check`, `pixi run -e py313 test` (30-31)                       | pixi.toml:51, 43, 50; ci.yml:28-29                       | yes                                                  |
| "fast checks on each commit, full check on each push" (26-27)            | .pre-commit-config.yaml:97-103                           | yes                                                  |
| CI on Linux and macOS (27)                                               | ci.yml:19                                                | yes                                                  |
| `tests/test_acceptance.py`, one test per acceptance case (42)            | file; 31 tests; "spec section 10" (test_acceptance.py:1) | file yes. Case count not checkable (spec ignored)    |
| `tests/integration/`, `ZOTPAIR_IT_GROUP` (43-45)                         | yes                                                      | yes                                                  |
| `docs/zotero-local-api.md` points to tick (48)                           | docs/zotero-local-api.md:49-64                           | yes                                                  |
| `tests/integration/README.md` (49)                                       | file                                                     | yes                                                  |
| `ZOTPAIR_HOME=/tmp/zotpair-test pixi run zotpair init/sync test` (54-55) | paths.py:21; cli.py:94, 106                              | yes                                                  |
| setuptools-scm tag version (69)                                          | pyproject.toml:32-36                                     | yes                                                  |
| `uv tool install ...@vX.Y.Z` (7)                                         | tag                                                      | no `v*` tag in .git/refs/tags (only `review/pre-v1`) |
| `make doctor`                                                            | none found in CONTRIBUTING                               | n/a                                                  |

### README.md

| Claim (line)                                                                                | Target                                                                 | Exists?                                             |
| ------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------- | --------------------------------------------------- |
| `http://localhost:23119/api/` (16)                                                          | api.py:26                                                              | yes                                                 |
| `docs/zotero-local-api.md` (31)                                                             | file                                                                   | yes                                                 |
| `CONTRIBUTING.md` (55, 194)                                                                 | file                                                                   | yes                                                 |
| install `...@v0.1.0` (40, 46)                                                               | git tag v0.1.0                                                         | none found in .git/refs/tags (only `review/pre-v1`) |
| `LICENSE` (203)                                                                             | LICENSE:1                                                              | yes                                                 |
| commands `init`, `sync`, `status`, `--execute` (59-63)                                      | cli.py:98, 111, 119, 108                                               | yes                                                 |
| `shared:` prefix (10, 81-82)                                                                | config.py:46-47                                                        | yes                                                 |
| review folders `00_to_remove`, `00_removed_in_group` (84)                                   | config.py:43-44                                                        | yes                                                 |
| conflict types location, delete_vs_change, folder, content, identity (114-120)              | engine.py:1088, 978, 434, 1175, 1481                                   | yes                                                 |
| options `personal`, `group`; `same`, `different`                                            | engine.py:1485 (identity). Others not individually checked             | partly                                              |
| identifier order DOI, URL, ISBN, arXiv, PMID (96)                                           | identifiers.py:16                                                      | yes                                                 |
| `bookSection` ISBN skipped (99)                                                             | identifiers.py:154                                                     | yes                                                 |
| `conflicts_<time>.yaml` (108, 131)                                                          | sync.py:173                                                            | yes                                                 |
| dry run: conflicts exit 2, no file (112)                                                    | sync.py:369-373                                                        | yes                                                 |
| exit codes 0-5 (141-148)                                                                    | errors.py:11-16                                                        | yes                                                 |
| files: local_key, state.json, state.lock, logs/*.jsonl (124-133)                            | auth.py:44; sync.py:219, 224; logs.py:19                               | yes                                                 |
| config options list (135-137)                                                               | config.py:22-32                                                        | yes                                                 |
| `ZOTPAIR_HOME` (125)                                                                        | paths.py:21                                                            | yes                                                 |
| `ZOTPAIR_KEY_STORE` `keyring` or `file`, other value gives exit 4 (126, 161, 171, 175, 190) | auth.py:46-48                                                          | yes                                                 |
| "Too many authorization requests" (158)                                                     | api.py:226-228                                                         | yes                                                 |
| "Zotero rejected the stored key, then the new key of the same run" (159)                    | sync.py:436-441; api.py:244-248                                        | yes                                                 |
| `Done: <n> objects written, <m> warnings.` (185)                                            | sync.py:416                                                            | yes                                                 |
| `status` shows result `warnings` (186)                                                      | sync.py:407; commands.py:83                                            | yes                                                 |
| section `Scheduling` (referenced by auth.py:25)                                             | README.md:163                                                          | yes                                                 |
| "Each log records the Zotero version and the schema version" (32)                           | sync.py:236; api.py:119-122                                            | yes                                                 |
| "never deletes an item" (89)                                                                | no item delete call in apply.py (only `delete_collection`, api.py:294) | consistent                                          |

### docs/design-notes.md

| Claim                                                                                   | Target                                          | Exists? |
| --------------------------------------------------------------------------------------- | ----------------------------------------------- | ------- |
| `README.md` (4)                                                                         | file                                            | yes     |
| branch `archive/pdf-push` (21)                                                          | .git/refs/heads/archive/pdf-push                | yes     |
| `docs/zotero-local-api.md` (127)                                                        | file                                            | yes     |
| `metadata_update: none` (28)                                                            | config.py:18                                    | yes     |
| `logs.keep` (147)                                                                       | config.py:31                                    | yes     |
| `dc:replaces` (58)                                                                      | tree.py:150                                     | yes     |
| similarity at least 0.8 (133)                                                           | engine.py:71                                    | yes     |
| "applier saves `state.json` after each batch" (146)                                     | apply.py:276, 305, 345, 384, 424, 464, 494, 512 | yes     |
| journal before each batch of creates (130)                                              | apply.py:168-183, 324-345                       | yes     |
| "A dry run with conflicts prints them and exits with 2, without writing the file" (117) | sync.py:369-373                                 | yes     |
| folder update sends only name and parent (126)                                          | apply.py:148-155                                | yes     |
| write guard allows standalone note only while matched (36)                              | guard.py:68                                     | yes     |

### docs/zotero-local-api.md

| Claim                                                                  | Target                                                         | Exists?                    |
| ---------------------------------------------------------------------- | -------------------------------------------------------------- | -------------------------- |
| "Used in" column: `api.py`, `auth.py`, `engine.py`, `apply.py` (34-38) | files                                                          | exist                      |
| `Zotero-Server-ID` else 428 (34)                                       | api.py:240-241 sends the headers. No 428 handling (none found) | header yes, 428 none found |
| `Zotero-API-Key` else 401 (34)                                         | api.py:244-248                                                 | yes                        |
| 429 on authorize (35)                                                  | api.py:226                                                     | yes                        |
| `Zotero-Write-Token` (38)                                              | apply.py:164; api.py:271                                       | yes                        |
| `tests/integration/test_real_zotero.py`, `ZOTPAIR_IT_GROUP` (43-44)    | file; test_real_zotero.py:49                                   | yes                        |
| `AGENTS.md` (46)                                                       | file                                                           | yes                        |
| branch `archive/pdf-push` (24)                                         | .git/refs/heads                                                | yes                        |
| "includeTrashed" reads (14, 22)                                        | api.py:206 and others                                          | yes                        |
| open point "trashed collection" (62)                                   | tree.py:36, 58 read `data.deleted` on collections              | open point still unchecked |

### tests/integration/README.md

| Claim                                                                                       | Target                                                                              | Exists?                      |
| ------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------- | ---------------------------- |
| `docs/zotero-local-api.md` (3)                                                              | file                                                                                | yes                          |
| `pixi run check` and CI never run them (5)                                                  | pyproject.toml:39; ci.yml                                                           | yes (`-m 'not integration'`) |
| `pixi run zotpair init <any pair>` (11)                                                     | cli.py:94                                                                           | yes                          |
| `ZOTPAIR_IT_KEY` (12)                                                                       | test_real_zotero.py:55                                                              | yes                          |
| `ZOTPAIR_IT_GROUP`, `pixi run pytest -m integration` (17)                                   | test_real_zotero.py:49; pyproject.toml:39-41                                        | yes                          |
| "They move the items they create to the trash, and delete the collections they create" (21) | test_real_zotero.py:114 `test_collection_delete_cascade`. Per-test cleanup not read | not verified                 |
| `ZOTPAIR_IT_COLLECTION` (used at test_real_zotero.py:145)                                   | none found in any doc                                                               |                              |

Not checked: the body of tests/test_acceptance.py against spec section 10
(spec ignored),
and per-function cleanup in the integration fixture (tests/integration/test_real_zotero.py:47-70).
