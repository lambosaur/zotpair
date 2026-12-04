# Execution ledger of the fix plan

Written by the executing agent: one line per task, its rulings
(decisions that depart from or complete `04-plan.md`),
the final review fixes, and the deferred minor findings.

```text
# SDD ledger — plan: docs/review/2026-12-v1/04-plan.md
Setup: Ruling: no separate worktree; work on feat/v1 in the main checkout — the owner asked for commits on feat/v1 only; it is not main — cost if wrong: none (branch is isolated, rollback tag review/pre-v1).
Spec: "zotpair — specification v1.md" (untracked) + docs/review/2026-12-v1/03-findings.md.
Pre-flight:
- T1 -> T5..T22: fake attributes (reject, relative_upload_url, local_api_enabled, upload_status, children, itemTypes) consumed by later tests — consistent.
- T4 -> T12: WriteGuard signature changes in T12; T12 updates T4 tests (plan says so) — ok.
- T9 -> T10, T13: WriteResult.failed/successful + Applier._post returns WriteResult; T10 journal and T13 versions consume it — consistent.
- T10 -> T16: SCHEMA=2 introduced in T10; T16 adds pending_uploads with default [] — consistent.
- T8 -> T17: DeleteFolder.pair (T8) and DeleteFolder.depth (T17) both added — consistent.
- T13 -> T15: Applier.versions (T13) and Applier.written_keys (T15) — independent fields.
- T9 -> T24: WriteResult.unchanged kept (used by T9 coverage check) — plan already excludes it from removal.
Task 1: complete (commits 0622857..53231bc, tests: pixi run check → ============================== 65 passed in 0.40s ==============================)
Task 2: note: characterization tests passed on first run, as the plan expects (no xfail needed).
Task 2: complete (commits 53231bc..9c90b41, tests: pixi run check → ============================== 79 passed in 0.52s ==============================)
Task 3: complete (commits 9c90b41..e3352ea, tests: pixi run check → ============================== 88 passed in 0.60s ==============================)
Task 4: complete (commits e3352ea..bcaed04, tests: pixi run check → ============================== 98 passed in 0.62s ==============================)
Task 5: complete (commits bcaed04..70b2e55, tests: pixi run check → ============================== 99 passed in 0.62s ==============================)
Task 6: complete (commits 70b2e55..71b36e3, tests: pixi run check → ============================= 103 passed in 0.68s ==============================)
Task 7: Ruling: status catches AuthorizationError from KeyStore.get and prints it on the Key line — needed once get() raises on a locked keyring (F014); added test_status_with_locked_keyring — cost if wrong: none.
Task 7: complete (commits 71b36e3..f1dcd9e, tests: pixi run check → ============================= 114 passed in 0.76s ==============================)
Task 8: Ruling: no CreateFolder.replaces — dropping the stale pair at plan time when a folder is re-created is safe (a stop before the create makes the next run re-create it anyway); keeping it would make phase-1 parent resolution pick the deleted folder — cost if wrong: none found.
Task 8: complete (commits f1dcd9e..ef09da5, tests: pixi run check → ============================= 118 passed in 0.74s ==============================)
Task 9: Ruling: F053 covered by a new test_412_in_second_batch_keeps_first (test_recovery.py) next to case 20, not by rewriting case 20 — case 20 keeps the spec's one-item scenario — cost if wrong: none.
Task 9: complete (commits ef09da5..76764ee, tests: pixi run check → ============================= 123 passed in 0.83s ==============================)
Task 10: Ruling: content hash is model.item_content_hash (module function), not Planner.content_hash — the applier needs it without a planner — cost if wrong: none. Ruling: the sent content is the base of both sides for exact and similarity pairing (plan said similarity pairs have no base) — the copy was created from the sent content, so an edit on one side flows, edits on both sides conflict — cost if wrong: a wrong similarity pair could overwrite a note; mitigated by same parent, dateAdded >= sent_at, ratio >= 0.8. Ruling: fake objects get dateAdded = now (was a fixed date) so the dateAdded filter can be tested.
Task 10: complete (commits 76764ee..e03c6c5, tests: pixi run check → ============================= 131 passed in 0.89s ==============================)
Task 11: complete (commits e03c6c5..a2e8961, tests: pixi run check → ============================= 136 passed in 0.96s ==============================)
Task 12: Ruling: WriteGuard(cfg, trees, note_pairs) without `matches` (plan said cfg, trees, matches) — matched items that exist are already in tree.items (read by key), and shared/paired notes need the note pairs — cost if wrong: none.
Task 12: Ruling: UpdateNote.data may carry only `note` and `tags` (plan listed `tags` as reserved for notes too) — note updates carry prefixed tags by design — cost if wrong: none.
Task 12: Ruling: restore() of a private copy plans create(side, source, replaces=target) instead of dropping the match — dropping it would let unmatched matching plan a second copy — cost if wrong: the private item stays unmatched (intended).
Task 12: complete (commits a2e8961..a4c80b7, tests: pixi run check → ============================= 147 passed in 0.98s ==============================)
Task 13: Ruling: full objects omit dateModified (Zotero sets it), and folder updates always send name and parentCollection (relations of collections are not read, so a replace would drop them) — cost if wrong: collection relations lost under replace semantics (rare).
Task 13: complete (commits a4c80b7..7b43512, tests: pixi run check → ============================= 149 passed in 1.06s ==============================)
Task 14: Ruling: when the kept key has no snapshot, the merged side is rebased to its current state (plan said: use the replaced key's snapshot) — that keeps spec case 6 (no change in the personal library from a merge) while the other side's changes still cross — cost if wrong: a real edit made on the merged side in the same interval is absorbed. Also added Planner.item_snap(), now used by build_snapshot (removes the private calls flagged by pyright).
Task 14: complete (commits 7b43512..7fae232, tests: pixi run check → ============================= 151 passed in 1.07s ==============================)
Task 15: complete (commits 7fae232..60be28d, tests: pixi run check → ============================= 152 passed in 1.09s ==============================)
Task 16: Ruling: pending_uploads is a field of state schema 2 (read as empty when missing), no schema 3 — schema 2 is not released yet — cost if wrong: none. Ruling: a failed file-address read (ApiError) warns and skips the PDF without creating an attachment (no pending entry: nothing to retry into) — cost if wrong: that PDF is never pushed (spec: push on create only).
Task 16: complete (commits 60be28d..079d8ca, tests: pixi run check → ============================= 165 passed in 1.18s ==============================)
Task 17: Ruling: a forced delete moves kept subfolders up to the nearest surviving ancestor instead of deleting them (plan said: also delete the subfolders) — the finding is that the user chose to keep them; moving keeps their items in the tree and matches the group side, where the new subfolder lands at the root — cost if wrong: a subfolder the user wanted gone survives one level up.
Task 17: complete (commits 079d8ca..3d4c83e, tests: pixi run check → ============================= 168 passed in 1.18s ==============================)
Task 18: Ruling: the missing-field warning fires only for pairs with a snapshot, not for new matches — a new match of two types would warn for every field of one type — cost if wrong: a change lost at first match goes unreported.
Task 18: complete (commits 3d4c83e..917a487, tests: pixi run check → ============================= 173 passed in 1.22s ==============================)
Task 19: Ruling: a review name equal to a tree folder is detected when that folder is a synced (paired) folder — on the very first run nothing is paired yet, so it is not detected then — cost if wrong: a first run with a bad name treats that folder as the review folder.
Task 19: complete (commits 917a487..bd0a329, tests: pixi run check → ============================= 180 passed in 1.25s ==============================)
Task 20: complete (commits bd0a329..00f62dd, tests: pixi run check → ============================= 188 passed in 1.30s ==============================)
Task 21: Ruling: run_start is logged after the ping (it carries the Zotero versions); a run that fails at the ping logs error and run_end without run_start — cost if wrong: none. Unexpected exceptions become InternalError (a ZotpairError, exit 1) whose message names the log.
Task 21: complete (commits 00f62dd..fafc800, tests: pixi run check → ============================= 193 passed in 1.32s ==============================)
Task 22: Ruling: F046 is covered by a new spec-literal test_choice_causes_new_conflict (delete_vs_change choice group, then a content conflict) next to the existing test 12, which stays — cost if wrong: none.
Task 22: complete (commits fafc800..663b398, tests: pixi run check → ============================= 204 passed in 1.47s ==============================)
Task 23: Ruling: the exit_code argument of ZotpairError stays (plan said remove it as unused) — Task 21 now uses it to re-raise with the written count — cost if wrong: none. Ruling: init also writes state.json with the Zotero-Server-ID, so status can show the key after init (F094).
Task 23: complete (commits 663b398..b8d158d, tests: pixi run check → ============================= 211 passed in 1.61s ==============================)
Task 24: Ruling: CreateFolder.source stays Ref | None (None means the review folder) but is required — cost if wrong: none.
Task 24: complete (commits b8d158d..bdbc8b3, tests: pixi run check → ============================= 211 passed in 1.47s ==============================)
Task 25: Ruling: pyproject gets tag.strict = true for setuptools-scm — the rollback tag review/pre-v1 broke the editable build once pyproject changed — cost if wrong: none (only vX.Y.Z tags are versions). The integration tests were written but not run: they need a stored key (Always Allow) and a test group.
Task 25: complete (commits bdbc8b3..3f1dc4e, tests: pixi run check → ====================== 211 passed, 7 deselected in 1.49s =======================)
Task 26: Ruling: F099 resolved by aligning the AGENTS.md rule with what ruff enforces (public functions) plus docstrings on the private functions that take sync decisions, not 65 new docstrings — cost if wrong: some private helpers stay undocumented.
Task 26: complete (commits 3f1dc4e..93a8249, tests: pixi run check → ====================== 211 passed, 7 deselected in 1.52s =======================)
Final: fixed #1 (merge of two separately matched items made state.json unloadable) — test_merge_of_two_matched_personal_items_keeps_state_loadable, test_merge_of_two_matched_group_items_keeps_state_loadable, test_state_never_saved_invalid RED→GREEN, suite 214/214
Final: Ruling: a group merge into another match's copy keeps the merged-away key (the personal item goes to the review folder with a duplicate warning) instead of dropping the match — dropping it re-pushed the item and undid the collaborator's merge — cost if wrong: the user must merge the personal duplicates by hand (the warning says so).
Final: fixed #2 (lost upload answer left an attachment without file, no retry) — test_lost_upload_answer_keeps_pending, test_lost_attachment_create_adopts_existing RED→GREEN, suite 220/220
Final: fixed #3 (retries skipped the tree check, missing from the plan, warned forever) — test_retry_dropped_when_item_left_tree, test_retry_dropped_when_attachment_removed, test_dry_run_lists_pending_uploads RED→GREEN, suite 220/220
Final: fixed #4 (a refused attachment create stopped the run, never retried) — test_attachment_create_failure_continues RED→GREEN, suite 220/220
Final: fixed #5 (similarity-paired notes could overwrite a personal note silently; reverts the second half of Task 10's ruling) — test_copy_edited_after_crash_pairs_by_similarity RED→GREEN, suite 220/220
Final: Ruling: #6 (integration suite did not check the full-object update shape) — added test_full_object_update_accepted and test_collection_update_name_and_parent; they cannot fail first here (no real Zotero key), so they are written but not run — cost if wrong: an update shape Zotero refuses is found only when the owner runs `pytest -m integration`.
Final: minor (deferred): #7 journal entries kept after a refused or unsent create batch give spurious "not found after a lost answer" warnings.
Final: minor (deferred): #8 the stop on open choices logs error but no run_end/last_run; on conflict paths error is logged after run_end.
Final: minor (deferred): #9 the guard allows writes to paired notes that are no longer shared (no planner path uses it).
Final: minor (deferred): #10 _full() sends fields as read; a second write to the same item in one run would revert the first (latent: only collections change today).
Final: minor (deferred): #11 kept-subfolder move-up can differ across sides for nested deletes (A/F/S).
Final: minor (deferred): #12 wrong label in retry warnings (fixed in passing by the upload rework: labels now use the personal parent).
Final: minor (deferred): #13 one children request per matched item outside the tree, every run (performance).
Final: minor (deferred): #14 the "conflicts file not found" message in conflicts.read is no longer reachable from sync.
```
