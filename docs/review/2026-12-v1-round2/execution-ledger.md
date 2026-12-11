# Execution ledger of round 2

One line per fixed row, in commit order, with its test and the result of `pixi run check`;
then the rulings (choices that a row did not settle, with their cost if wrong),
and the new findings that have no row.
The fixes ran in seven batches: PDF removal, then A (matching), B
(recovery and state), C (notes), D (folders), E (errors and messages), F (docs and cleanups).
Each batch ran `pixi run check` after each commit; none failed.

"RED->GREEN": the test failed on the code before the fix. "mutant":
the row added a test for code that was already right; the test fails on the named mutant.

```text
PDF removal: done e366d96 - check: 201 passed (was 221)
Ruling (PDF removal): Attachment, Item.attachments and the attachment branch of read_tree removed (only the push read them) - cost if wrong: ~10 lines to restore
Ruling (PDF removal): Applier.warn/warnings removed (only the push used them); last_run after apply is ok - cost if wrong: R2-50 adds a warning count from plan.warnings
R2-05: done 953255b - test test_identifier_match_before_identity[None|same|different] RED->GREEN - check: 204 passed
R2-06: done 42335dd - test test_book_section_isbn_ignored RED->GREEN - check: 205 passed
R2-47: done 4ee5c59 - doc only - check: 205 passed
Ruling (R2-05): a personal item whose only title match was taken by an identifier match becomes a new item and is pushed (no identity conflict), as for a title match with an item matched in an earlier run - cost if wrong: that item gets a copy in the group
Ruling (R2-06): a bookSection gets an empty ISBN in Identifiers.of - cost if wrong: none (same effect as the decision)
R2-13: done fd663d2 - test test_interrupt_while_recording_creates_no_duplicate[item|note] RED->GREEN - check: 207 passed
R2-64: done 0b96f80 - test test_older_identical_item_not_adopted RED->GREEN - check: 208 passed
R2-12: done 1b4a3e4 - test test_lost_answer_on_create_again_no_duplicate[group|personal x doi|no_identifier] RED->GREEN (+ test_journal_entry_checked_on_load) - check: 213 passed
R2-15: done fd5b26f - test test_standalone_copy_edited_after_crash_pairs_by_similarity RED->GREEN - check: 214 passed
R2-14: done 4b80c89 - tests test_source_removed_after_lost_answer_copy_reviewed[leave|erase], test_source_note_erased_after_lost_answer_copy_trashed[personal|group], test_unrecovered_journal_entry_warns RED->GREEN - check: 220 passed
R2-16: done 1edd30d - tests test_folder_renamed_after_stopped_run_is_a_conflict, test_item_removed_after_stopped_run_follows_removal[personal|group] RED->GREEN - check: 223 passed
R2-18: done bc77d8a - test test_journal_on_disk_before_send; mutants journal_save, pending_reset killed - check: 224 passed
R2-19: done c1cee0d - 8 new tests, each kills its mutant (dateAdded filter and direction, personal side, candidate filters) - check: 231 passed
Ruling (R2-16): planner only; a pair with no snapshot and one copy out of the tree counts the live copy as unchanged (removal rules apply); a folder pair with no snapshot and different names or parents is a folder conflict - cost if wrong: a copy edited after the stopped run goes to review instead of delete_vs_change; a one-side folder rename asks instead of crossing
Ruling (R2-14): read_trees reads the source of each item journal entry by key, so it is in Tree.items and in the guard set like a matched item - cost if wrong: the guard allows writes to that source in that run (none planned)
Ruling (R2-14): a note copy whose source was deleted for good is paired with an exact base; sync_notes handles recovered pairs whose personal note is gone - cost if wrong: one more set in sync_notes
Ruling (R2-12): PendingCreate gets replaces and title (defaults, schema 2); side/kind typed, validate refuses other values - cost if wrong: a hand-edited journal stops the run with ConfigError
Ruling (R2-12): the snapshot stays the base of the source, ahead of the journal base - cost if wrong: an edge-case conflict where a one-side change would apply
Ruling (R2-19): a trashed or review-folder candidate is not pinned by a test - cost if wrong: a later change to that filter part passes the suite
New (no row, later): an exact note copy is paired with no dateAdded filter (only similarity has one; design-notes say so)
New (no row, later): a create-again whose source was in the review folder at the last snapshot, then deleted after a lost answer, gives delete_vs_change instead of removal (stale snapshot base)
R2-07: done 81f83d6 - tests test_shared_note_moved_to_another_item (4 cases), test_moved_note_whose_copy_changed_is_a_conflict RED->GREEN - check: 236 passed
R2-08: done d034892 - tests test_standalone_note_untagged_vs_edited (4 cases), test_guard_allows_a_private_standalone_note_only_if_matched RED->GREEN - check: 240 passed
R2-20: done ba4dbac596d43936fe2ef367d8fb26e4500598d8 - mutants merge_rebase_g, merge_rebase_p killed - check: 243 passed
R2-21: done a1360a7 - mutant standalone_trashed killed (4 trash cases) - check: 251 passed
R2-35: done bc7da1e - doc only - check: 251 passed
Ruling (R2-07): a child note removed on one side (trash, lost tag, moved) and changed on the other is a delete_vs_change conflict (was content); fingerprint delete_vs_change:<p>:<g>:note - cost if wrong: an open session asks such a choice again
Ruling (R2-07): a note counts as moved when it is paired, was not in this item's snapshot, and its copy is under another item - cost if wrong: after a stopped run, a duplicate copy (no crash)
Ruling (R2-07): note updates and trashes are written before note creates on each side; a note create replaces any old pair of its source - cost if wrong: in rare cases the old copy stays unpaired under its item in the review folder
Ruling (R2-07): choice group on a moved note keeps the edited old copy and creates its text as a new note under the old parent - cost if wrong: one extra note to trash by hand
Ruling (R2-08): WriteGuard takes item_matches and allows writes to a matched standalone note without the tag - cost if wrong: the guard no longer catches a planner bug on such a note
Ruling (R2-08): choice group overwrites the private text of the untagged note (owner rule); test_private_note_text_never_reaches_group_on_restore replaced - cost if wrong: the user loses private text after choosing the other side
Ruling (R2-08): standalone notes only; child notes still get a second copy - follow-up in batch D (owner: the rule applies to attached notes too)
R2-02: done b398322 - test test_subfolder_moved_out_then_parent_deleted[root|new folder|renamed] RED->GREEN - check: 254 passed
R2-03: done 74f9898 - tests test_item_kept_in_deleted_subfolder_holds_parent, test_forced_delete_keeps_the_planned_folders_of_an_item RED->GREEN - check: 256 passed
R2-04: done 1f75c03 - test test_nested_forced_deletes_move_a_subfolder_once RED->GREEN - check: 257 passed
R2-23: done 8e9b207 - dead code removed - check: 257 passed
R2-46: done 783163a - doc only - check: 257 passed
R2-08b: done 5333187 - test test_child_note_removed_vs_edited (8 cases; 4 RED->GREEN) - check: 265 passed
Ruling (R2-02): a subfolder counts as inside if walking up its planned parents reaches the folder; unknown parent or a loop counts as inside - cost if wrong: a rare false "not empty" conflict
Ruling (R2-03): a forced delete starts from the item's planned folders - cost if wrong: an item keeps folders that the plan added
Ruling (R2-03): fresh_pair keeping own-side folders that are being deleted now gives a "not empty" conflict on the parent - cost if wrong: one extra conflict on a rare path
Ruling (R2-04): the move-up uses the planned parent and edits the planned UpdateFolder (one update per folder) - cost if wrong: none found
Ruling (R2-08b): child note removed vs edited: choice for the edited side updates the removed note (restored from the trash if needed) with the edited text and shared: tags; moved or erased notes keep the R2-07 rule - cost if wrong: the private text of the untagged note is overwritten
Not covered: ledger minor #11 (nested forced deletes: the other side creates the subfolder at the root) - stays later
New (no row, later): a new match whose group copy sits only in a folder being deleted gets the tree root on the personal side (map_folders falls back to root); the copies keep different folders
R2-49: done 8b01f15 - tests test_refused_state_is_an_internal_error_that_names_the_log, test_failed_error_event_still_records_last_run RED->GREEN - check: 267 passed
R2-01: done 5200ef1 - tests test_job_without_key_names_the_file_store[no key|revoked key], test_job_without_key_keyring_store RED->GREEN - check: 270 passed
R2-22: done 52c8b38 - test test_second_401_exits_4 (new assert) RED->GREEN - check: 270 passed
R2-50: done d048aec - test test_plan_warnings_make_last_run_warnings RED->GREEN - check: 271 passed
R2-51: done 5f4cae4 - tests test_abort_at_key_prompt_is_an_interrupt, test_abort_at_init_choice_is_an_interrupt RED->GREEN - check: 273 passed
R2-52: done 3915909 - test test_stop_after_writes_counts_written[down|interrupt|bug] RED->GREEN - check: 276 passed
R2-53: done f809f82 - test test_internal_error_traceback_in_log_and_with_verbose[False|True] RED->GREEN - check: 278 passed
R2-59: done 123c1c9 - test test_malformed_url_warns_with_the_item_key[bad port|bad IPv6] RED->GREEN - check: 280 passed
R2-17: done 8944d00 - mutants (authorize answer logged at warning and debug) killed by test_new_key_from_authorize_never_printed_or_logged - check: 281 passed
Ruling (R2-49): only ValueError added; when validate refuses the in-memory state, last_run keeps its old value - cost if wrong: status shows the previous result after such a bug
Ruling (R2-01): the ZOTPAIR_KEY_STORE=file prefix is in the message whenever the store uses the file - cost if wrong: an unneeded but harmless prefix on machines with no keyring
Ruling (R2-22): the action is in the base KeyRejected message - cost if wrong: one extra sentence in a log event
Ruling (R2-50): only plan warnings count (not the stale-lock or missing-conflicts-file warnings); last_run gets warnings: M when M > 0; run_end always carries warnings - cost if wrong: small text changes
Ruling (R2-51): click.Abort becomes KeyboardInterrupt in cli._prompt: exit 1, "Interrupted. Log: ...", last_run error - cost if wrong: none known
Ruling (R2-52): the written count is an exception note on interrupts and internal errors; state.json is not named there (the save may have failed) - cost if wrong: wording
Ruling (R2-53): the traceback is a field of the error log event (internal errors only); --verbose prints it - cost if wrong: none known
Ruling (R2-59): warning for unmatched in-tree items whose URL has "://" but cannot be parsed; a URL without scheme stays silent - cost if wrong: a bare "www.x.org" gets no warning
R2-24: done 49d734f - cleanup, suite - check: 281 passed
R2-25: done 9896dcc - cleanup, suite (+ conflict event of an --execute run pinned) - check: 281 passed
R2-26: done e024b77 - cleanup, suite; test test_read_lost_after_connect_is_unavailable kills mutant `if connected:` - check: 282 passed
R2-27: done 4b8f749 - cleanup, suite - check: 282 passed
R2-28: done 83303a1 - cleanup, suite - check: 282 passed
R2-33: done d5ab1d8 - doc only - check: 282 passed
R2-34: done 4d3e773 - doc only - check: 282 passed
R2-36: done 9d7e4c6 - doc only - check: 282 passed
R2-37: done e979b5b - doc only, and the unreachable "not found" error removed from conflicts.read (ledger minor #14) - check: 282 passed
R2-38: done 23ce813 - doc only - check: 282 passed
R2-39: done 509c0d4 - doc only (9 causes of exit 4, each checked against a raise site) - check: 282 passed
R2-40: done 65efb2f - doc only - check: 282 passed
R2-41: done 6f1acb6 - doc only (17 docstrings in engine.py, 9 in apply.py) - check: 282 passed
R2-42: done 4c54a07 - doc only - check: 282 passed
R2-43: done cd140ac - doc only - check: 282 passed
R2-44: done 42b7e4c - doc only - check: 282 passed
R2-45: done 0cab764 - doc only - check: 282 passed
Ruling (R2-26): the one-by-one read in items_by_key keeps its own status handling (404 means skip) - cost if wrong: two repeated lines stay
Ruling (R2-37): a conflicts path that exists but is not a file now gives "Cannot read <path>: Is a directory" (exit 1) - cost if wrong: a named pipe at that path would block the read
Ruling (R2-43): the upload flow row is in the "Checked" table (tests now on archive/pdf-push) - cost if wrong: the owner may prefer to drop the upload rows
Ruling (R2-45): ConflictRecord.options comment says "older state files" - cost if wrong: none (comments)
Final: pixi run check -> 282 passed, 9 deselected (orchestrator, after batch F). pyright on src: 1 error (R2-65, skipped).
```
