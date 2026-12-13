# 04-result: cleanup round 3, branch `cleanup/round3` (2026-12-13)

Phase 6 of the cleanup review.
Base `c138db6` (feat/v1), head `07fcd48` plus this report.
24 code commits, one commit per plan task, `pixi run check` green after each
(logs were in the plan workspace; the final run is below).

## Checks run

| Check                                                                                                                                                               | Result                                                                                                                                                                                               |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `pixi run check` (hooks, mypy strict, pytest)                                                                                                                       | rc 0; 291 passed, 9 integration tests deselected                                                                                                                                                     |
| `npx -y pyright@1.1 --pythonpath .pixi/envs/default/bin/python src`                                                                                                 | 0 errors (was 1 at c138db6)                                                                                                                                                                          |
| `pixi run zotpair sync panorama` (live dry run, Zotero 10.0.10, reads only)                                                                                         | exit 0; plan: 33 create item to the group (items added to PANORAMA since 2026-12-04), 1 merge note, 1 warning (`PMCID` field of one item changed, the group copy has no such field); nothing written |
| `ZOTPAIR_IT_GROUP=6786852 pixi run pytest -m integration` on the test group, key passed through `ZOTPAIR_IT_KEY`                                                    | 8 passed, 1 skipped (`ZOTPAIR_IT_COLLECTION` unset); run twice, before and after the fix pass                                                                                                        |
| ponytail-debt (`grep shortcut:` over src, tests, scripts, configs, docs)                                                                                            | no `shortcut:` or `ponytail:` comment exists: empty ledger                                                                                                                                           |
| Review agents (code-reviewer, pr-test-analyzer, silent-failure-hunter, type-design-analyzer, comment-analyzer, code-simplifier), code-review skill, ponytail-review | reports in `tools-phase6/`                                                                                                                                                                           |

Live files touched on the owner's machine, with backups in the session scratchpad:
`~/.config/zotpair/pairs/panorama/state.json` converted to schema 1
(the plan's one-liner: `"schema": 1`, the three dropped snapshot fields removed);
`~/.config/zotpair/pairs/panorama/config.yaml` lost its obsolete `attachments:` block
(PDF push, removed in round 2; the round-2 note asked for this before the next build).
No Zotero library was written.

## Findings closed

| Finding                     | Commit  | What changed                                                                                                                                                                                                                                                                                                                                                      |
| --------------------------- | ------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Task 0 (owner amendment)    | 9ac3e84 | Python 3.13 floor; one pixi environment; CI without the py313 step; `_chunks[T]`                                                                                                                                                                                                                                                                                  |
| F-001, F-002, F-003, F-004  | aa320ef | four duplicate tests deleted (282 → 281 tests after the two Phase 4 pins)                                                                                                                                                                                                                                                                                         |
| F-005, F-006, F-007, F-010  | 17100c0 | `state.SIDES`, `sync_pair(match)`, two `None` checks on a non-optional field, `_recover_*` side argument, `stamp()/iso()` parameter, `pair` default, `Env.answers`, fake leftovers                                                                                                                                                                                |
| F-008, F-011, F-013         | 7694a15 | pixi `format` alias, `__version__` fallback, `py.typed`                                                                                                                                                                                                                                                                                                           |
| F-012, F-044                | 6eb5807 | schema `1` is the only state format (old `1` and `2` refused); one-column `local_key` line, options fallback, `pending_uploads` test gone; `ItemSnap.version/trashed`, `FolderSnap.version` dropped                                                                                                                                                               |
| F-045                       | a264c26 | `PreconditionFailed` → `ApiError`, `WriteOutcomeUnknown` → `ZoteroUnavailable`                                                                                                                                                                                                                                                                                    |
| F-051                       | f60a306 | `yaml.safe_load`, `StrictLoader` gone                                                                                                                                                                                                                                                                                                                             |
| F-020, F-021, F-022, F-023  | c7e1b60 | `_folder_fingerprint`, one fill-empty branch, `_outside_tree`, `has_prefixed_tag`                                                                                                                                                                                                                                                                                 |
| F-025                       | 316ef0a | `Library.side: Side`, snapshot keyed by `Side`, engine tuple annotated; pyright clean                                                                                                                                                                                                                                                                             |
| F-024, F-027, F-028         | bc68074 | config defaults from `Config`, `get_args` for the two literals, `paths.pair_config`, `count_open` inlined                                                                                                                                                                                                                                                         |
| F-026                       | c363df6 | `--verbose` on the commands only (`zotpair --verbose sync x` is a usage error)                                                                                                                                                                                                                                                                                    |
| F-032                       | 647d81c | `conflicts.Entry` gone; `conflicts.write` takes `(record, conflict, choice)` rows                                                                                                                                                                                                                                                                                 |
| F-029, F-030, F-031         | 653fec5 | `get_json` returns a list or raises; token inside `post_objects(create=)`; no sort before the type filter; `logs.Event` literal                                                                                                                                                                                                                                   |
| F-034, F-035                | 1803e21 | refused keyring delete reported; no-terminal message names the command of the caller (`init` or `sync`)                                                                                                                                                                                                                                                           |
| F-033, F-037, F-038         | 407c087 | rejected key recorded in `last_run`; "Cannot read" for an OSError on state.json; "stopped answering" for a slow GET                                                                                                                                                                                                                                               |
| F-036, F-039                | f580516 | warning when a content choice has no field on the target; 404 on a folder delete not logged as a delete; `status` without a conflicts file                                                                                                                                                                                                                        |
| F-052                       | 1548f1e | `inPublications` in `NOT_METADATA`                                                                                                                                                                                                                                                                                                                                |
| F-042                       | b7c38f1 | `item_snap` and six helpers as module functions; `Planner.run` the only public method; `build_snapshot` without a Planner                                                                                                                                                                                                                                         |
| F-043                       | 2a964e0 | `state.match_with`, `state.counterpart`, `state.record_copy`, `Tree.note_parent` replace eight scans                                                                                                                                                                                                                                                              |
| F-040 (code), F-041, F-050  | dc659ac | spec numbers out of 24 docstrings; `# n: title` acceptance cases; `tests/test_planner_paths.py`; spec file in `.gitignore`; four docstrings fixed                                                                                                                                                                                                                 |
| F-040 (prose), F-048, F-049 | f794afe | AGENTS.md dry-run and docstring rules; README installs `feat/v1` until a tag exists; `make doctor` in CONTRIBUTING and `make setup` fails on a FAIL; local-API notes; `ZOTPAIR_IT_COLLECTION` documented; `archive/pdf-push` pushed to origin                                                                                                                     |
| Review fix pass             | 07fcd48 | `UnicodeDecodeError` on state.json is a config error again (regression of F-037); tests pin the fresh-pair fill under `overwrite`, note text under `none`, the match after a create again, the exact snapshot keys, the write token on creates; shadowed `counterpart` local renamed; `match_with` bracketed; three doc lines; integration getter through `_send` |

Rejected by the owner (unchanged): F-046 (ruff `S101`/`ANN401` stay), F-047 (`typos-lsp` stays).

## Findings deferred

From the Phase 6 reviews (details in `tools-phase6/`), none blocks the merge:

1. `auth.py` `KeyStore.delete`: `self.get()` inside the handler can raise the locked-keyring error
   and hide the rejection; the message is built with an f-string then `.format`.
   One `except KeyringError` block fixes both (ponytail-review 1 and 2).
2. `apply.py` `_delete_folders`: a folder already gone (404) leaves no log line at all now;
   a `warning` event would say why the pair vanished (ponytail-review 4).
3. `engine.py` `_note_pair` and the scan at :1461 are the two lookups F-043 missed;
   `__all__` still lists `item_snap`; `_record_created_item`, `_parent_of`, `_write_token`,
   guard's nested `shared()`, `d = Config`, `_chunks(size=)` are one-call wrappers
   or aliases (simplifier).
4. `Plan.ordered()` and the `phase` numbers survive only for the printed plan:
   two write orders to keep in step (three reviewers).
5. The fake no longer refuses a write without `Zotero-Server-ID`
   (428 branch removed, F-007):
   a dropped header would pass the suite (code-review skill, code-reviewer).
6. After a rejected key, the retry appends `run_start` under the run number that already has `run_end`
   (two reviewers).
7. Test overlaps: `test_refused_delete_is_reported` vs `test_failed_delete_stops_retry`;
   `test_render_parses_to_defaults` vs the first lines of `test_config_defaults_and_errors`;
   `test_unreadable_state_says_cannot_read` vs `test_unreadable_files_are_config_errors`;
   `test_state_other_schema_refused` vs `test_state_round_trip`;
   `test_no_terminal_message_names_pair` (pre-existing) vs
   `test_job_without_key_names_the_file_store`; `test_verbose_only_after_the_command` (low value);
   local imports in two `test_sessions` tests now shadow top-level ones (simplifier).
8. Acceptance case titles repeat the test names
   (owner's call per F-050);
   phase numbers have gaps; `conflicts.Row` duplicates `type`/`options` of the `Conflict`;
   `actions_by_side` and `Config.review_folder` are not typed `Side`;
   `_typos.toml` entries exist only for `docs/review`.
9. Not pinned by a test: `logs.keep` default, the folder fingerprint format, "Pair not found",
   `get_json` on a non-list body (test analyzer, LOW).
10. UNVERIFIED facts: Zotero's answer to `DELETE` of a missing collection
    (the fake says 404); the `inPublications` serialization (now harmless).

Rulings taken during execution (also in the ledger that was in the plan workspace):

- Task 1: `test_item_types_endpoint` kept, only its `localized` assert removed.
- Task 2: the snapshot dict was retyped `dict[Side, SideSnap]` early
  (part of F-025) because importing `model.SIDES` made mypy reject `dict[str, ...]`.
- Tasks 5, 6, 7, 11, 17: no RED possible for a pure removal, rename or behaviour-preserving merge;
  the suite is the guard.
- Task 9: `Pair.config_path` kept
  (two users); `resolve_pair` takes the config path; `paths.pair_config` owns the not-found message.
- Task 12: `tests/integration/test_real_zotero.py:42` used the dict path of `get_json`
  (the audit said none found); rewritten, now through `_send` with a status assert.
- Task 18: `Tree.note_parent` returns the `Item`, not the key (both callers need the item).
- Task 19: acceptance titles derived from the test names; the numbers stay for the owner's spec.
- Fix pass: the test analyzer's `none` variant of the fresh-fill test asserted a behaviour
  that never existed (design-notes: `none` copies nothing, also on a new match); dropped.

## Diff

`git diff --stat c138db6...HEAD -- . ':!docs/review' ':!pixi.lock'`: 49 files changed, 764
insertions(+), 703 deletions(-).
`git diff --stat c138db6...HEAD`: 63 files changed, 3472 insertions(+), 1272 deletions(-)
(the rest is `docs/review/2026-12-12/` and the regenerated `pixi.lock`).
`git diff --stat main...HEAD`: 104 files changed, 22838 insertions(+)
(`main` holds no `src/`; the whole v1 lands at the merge).

src/zotpair: 5295 → 5271 lines; tests: 4313 → 4403 lines
(14 new tests, 7 removed); 282 → 291 unit tests.
The removals (about 190 lines of src and tests) are offset by the lifted helpers with their docstrings
and by the new tests; the net gain is in fewer rules written twice, not in line count.

## New problems found during execution (not in the code)

- The owner's live `config.yaml` still had the `attachments:` block of the removed PDF push
  (round-2 note); removed with a backup.
- `uvx` is blocked by the sandbox classifier, so vulture never ran;
  dead code was found by grep and by the review agents.
- The dishonest-code-audit aggregator glues the LOW
  and FALSE-POSITIVE sections of its source reports into the Confidence line of the last MEDIUM
  finding (`dishonest-code-audit/DISHONEST-CODE-AUDIT.md`); the source reports are complete.
- The code-review skill, given a commit hash as its target, reviews that single commit;
  it needs the branch name.

## At merge (owner)

- Merge `cleanup/round3` into `feat/v1`
  (or straight into `main` with it), then reinstall the tool:
  `uv tool install --force git+https://github.com/lambosaur/zotpair.git@feat/v1`.
  The live `state.json` is already converted; run `zotpair sync panorama`
  (dry run) once, then your `--execute`.
- F-053: move `docs/review/` to a branch,
  drop the `.rumdl.toml:8` exclude and the `_typos.toml` entries added for the reports.
- Tag `v0.1.0` when ready, then restore the `@v0.1.0` install lines in README.md.
- Delete the backups in the session scratchpad once the first real sync is clean.

STOP.
Decide on the merge.
