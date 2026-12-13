# pr-test-analyzer (pr-review-toolkit, whole branch), 2026-12-13

Agent report, saved verbatim.
Method: mutation runs in a scratch worktree of HEAD
(removed afterwards); each src change reverted or broken one at a time, `pytest -q` (288 baseline).
"Survives" = no test fails.
Items 1 to 4 were fixed in commit 07fcd48 (see 04-result.md).

## Findings, most severe first

1. `src/zotpair/state.py:49` (record_copy): HIGH (6): `replaces` ignored survives.
   A create-again leaves the gone group key in `match.group`;
   no test reads the match after a create again.
   Suggested: assert the match holds one live key in `test_lost_answer_on_create_again_no_duplicate`.
   (Fixed.)
2. `src/zotpair/engine.py:1138`: HIGH (6):
   the F-021 merged branch's `fresh` clause for non-text fields is unpinned:
   `if (policy == "fill_empty" and not text) or (fresh and text)` survives.
   Suggested: a fresh identifier-matched pair under `overwrite` with a field on one side only is
   filled. (Fixed for `overwrite`; the `none` variant the agent proposed asserts a behaviour that
   never existed: design-notes says `none` copies nothing, also on a new match.)
3. `src/zotpair/engine.py:1125`: MEDIUM (5): `if policy == "none":`
   (drops `and not text`)
   survives: under `metadata_update: none` a standalone note's text edit would stop crossing.
   Suggested: `test_metadata_none_still_syncs_note_text`. (Fixed.)
4. `src/zotpair/state.py:63` + `tests/test_sessions.py:472`: MEDIUM (4):
   `test_snapshot_entry_keys` uses `<=`; re-adding `version`/`trashed` survives.
   Suggested: `==`. (Fixed.)
5. `src/zotpair/state.py:14` / from_dict: MEDIUM (4), UNVERIFIED impact:
   a state.json written by pre-branch code is refused
   (schema 2; and, if patched by hand, the extra snapshot keys raise TypeError → "not valid").
   Intentional per F-012/F-044; the owner's live pair was converted (04-result.md).
6. `src/zotpair/api.py:267`: LOW (3): no `Zotero-Write-Token` on create survives;
   the fake dropped its token check in the same branch.
   Suggested: `test_create_carries_a_write_token`. (Fixed.)
7. `src/zotpair/config.py:120`: LOW (3): `get("keep", 7)` survives:
   `logs.keep` default when the `logs` section is absent is not pinned.
   Suggested: `assert config.load(BASE).logs_keep == 30`.
8. `src/zotpair/engine.py:86`: LOW (3): `_folder_fingerprint` with swapped order survives.
   Suggested: assert `state.session.conflicts[0].fingerprint == f"folder:{pkey}:{gkey}"` in a
   folder-conflict test.
9. `src/zotpair/paths.py:39`: LOW (3): no test for "Pair ... not found" at all.
   Suggested: `test_unknown_pair_exits_config`.
10. `src/zotpair/api.py:147`: LOW (2): `return data` instead of raising on a non-list GET survives.
    Suggested: `api_with(answer(200, key="x")).get_json(...)` raises `ApiError, match="not a list"`.
11. `src/zotpair/conflicts.py:123`: LOW (2): options fallback revert survives (options now required).
12. `src/zotpair/yamlio.py:38`: LOW (2): StrictLoader revert survives;
    behaviour preserved because config.py:74 rejects bool explicitly.
13. `src/zotpair/logs.py:23`: INFO: runtime ValueError replaced by a `Literal` type (mypy only).

## (a) Pinned by a failing test on revert (verified)

KeyRejected through `_record_failure` → `test_second_401_exits_4` last_run assert;
auth refusal → `test_refused_delete_is_reported`; `command` in authorize → `test_job_without_key_*`,
`test_init_without_terminal_names_init`;
"stopped answering" → `test_read_lost_after_connect_says_stopped_answering`;
`done` without unchanged → `test_unchanged_not_counted_as_written`;
gone-folder log → `test_folder_already_gone_is_not_logged_as_deleted`;
status "none" → `test_status_session_without_a_file_name`;
`_field_missing` on choice → `test_content_choice_without_the_field_warns`;
inPublications → `test_in_publications_is_not_content`;
render defaults → `test_render_parses_to_defaults`;
`Tree.note_parent` → `test_shared_and_private_notes`; single-token line, OSError "Cannot read",
schema 2 refused, `--verbose` placement: own tests.

## (b) Removed tests

- test_smoke → covered by `test_first_run_pushes_items_folders_not_pdfs`.
- test_policies::test_pdf_never_crosses → test_acceptance.py:73 and :175.
- test_fake `localized` → src never reads it.
  `local_api_disabled` → the flag is still used by test_sessions.py:76,137.
- test_units attachments key → generic unknown-key path covered by `folder: mirror`.
- test_state_ignores_pending_uploads → a state with `pending_uploads` still loads
  (unknown top-level keys ignored); compat intentionally dropped.
- test_state_schema_1_loads → replaced by the schema-2 refusal.
- test_single_token_file_migrates → inverted to `test_single_token_line_is_ignored`.

## (c) New tests: real behaviour vs fake

- `test_refused_delete_is_reported`: `MemoryKeyring.refuse_delete` simulates the macOS claim;
  the src branch is real.
  Claim about macOS: verified in the installed backend source by the executing agent
  (keyring/backends/macOS/**init**.py:74-77).
- `test_folder_already_gone_is_not_logged_as_deleted`:
  relies on the fake answering 404 for a missing collection;
  real Zotero behaviour on DELETE of a missing collection: UNVERIFIED.
- Others: real behaviour, no fake dependency.

## (d) F-021 `_sync_fields` coverage

| case                                         | pinned by                                                                                                |
| -------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| fresh + text (both set → conflict)           | tests/test_recovery.py::test_standalone_copy_edited_after_crash_pairs_by_similarity                      |
| fresh + text, one side empty (fill)          | none found, UNVERIFIED                                                                                   |
| fresh + not text (fill under overwrite)      | tests/test_policies.py::test_fresh_match_fills_empty_fields_under_overwrite (added 07fcd48)              |
| fill_empty (not fresh)                       | tests/test_acceptance.py::test_fill_empty                                                                |
| overwrite p→g                                | tests/test_merge_paths.py::test_overwrite_personal_to_group                                              |
| overwrite g→p                                | tests/test_merge_paths.py::test_new_empty_field_no_false_conflict                                        |
| overwrite both changed → conflict + choice   | tests/test_acceptance.py::test_choice_causes_new_conflict, tests/test_policies.py::test_overwrite_policy |
| none (non-text skipped)                      | tests/test_policies.py::test_metadata_none                                                               |
| none + text (note text still syncs)          | tests/test_policies.py::test_metadata_none_still_syncs_note_text (added 07fcd48)                         |
| not fresh, target type lacks field → warning | tests/test_merge_paths.py::test_field_missing_on_other_type_warns                                        |

Skipped: integration tests; real-Zotero facts (404 on missing collection delete).
