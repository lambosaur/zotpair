# ponytail-review: branch cleanup/round3 (c138db6..07fcd48), 2026-12-13

Reviewed by the executing agent after the six review agents and the fix pass.
Lists findings, changes no code.

What this change does: 24 commits that clean up zotpair without changing what `init`,
`sync` and `status` do.
They move the Python floor to 3.13, delete duplicate tests and dead code,
drop readers for file formats no release ever wrote, merge rules that were written twice,
fix seven wrong messages or missing warnings (each with a test), and make the docs match the code.
Load assumed: one person, one computer, one run at a time, a library of a few thousand items.

I read every changed file and the callers of every changed function,
ran `pixi run check` after each commit (291 tests), the integration tests on the test group
(8 passed),
and a dry run against the live PANORAMA pair (exit 0, 33 planned creates, nothing written).

## Must fix

None.
The one regression found by the review
(a `state.json` that is not UTF-8 came back as "Internal error" instead of a config error)
is fixed in commit 07fcd48 with a test.

## Should fix

1. **A refused key delete can be hidden by a locked keyring** (`src/zotpair/auth.py:124-132`)
   - **What this is:** After Zotero rejects the stored key, zotpair deletes it.
     On macOS the backend reports a refusal with the same error as "no such key",
     so the code reads the key back to tell them apart.
   - **Problem:** That read can itself fail with "The OS keyring cannot be read (locked)".
     The user then sees the locked-keyring message and nothing about the rejected key;
     `last_run` does say "error" with the rejection text, so `status` tells the story.
     Rare: the delete and the read hit the same keychain in the same second.
   - **Fix:** Catch `AuthorizationError` around `self.get()`
     and raise the "could not be removed ... by hand" message instead.
     Three lines.
   - **If we skip it:** One confusing message in a rare double failure; no data at risk.

2. **The message text is built twice over** (`src/zotpair/auth.py:119-132`)
   - **What this is:** The same error text is an f-string for the service name
     and then `.format(exc=exc)` for the error.
   - **Problem:** Two interpolation passes;
     a `{` in the server id would crash inside the error handler.
     Zotero server ids are 12 letters and digits, so this does not happen today.
   - **Fix:** One `except keyring.errors.KeyringError as exc:` block:
     `if isinstance(exc, PasswordDeleteError) and self.get() is None: return`,
     then one f-string raise.
     Removes the `message` variable and five lines.
   - **If we skip it:** Nothing today.

3. **One hand-written scan survived the lookup merge**
   (`src/zotpair/engine.py:1214` `_note_pair`, and `engine.py:1461`)
   - **What this is:** F-043 replaced the "find the pair of this key" loops with `state.counterpart`
     and `state.match_with`.
   - **Problem:** `_note_pair` is the same loop as `counterpart` over `plan.notes`;
     the loop at :1461 is `match_with` by hand.
     Two places to change when the rule changes.
   - **Fix:** Delete `_note_pair`, call `counterpart(self.plan.notes, side, key)` at its three sites;
     use `match_with(self.plan.items, "personal", pkey)` at :1461.
     About -8 lines.
   - **If we skip it:** The duplication the round set out to remove is still there in two spots.

4. **A folder already gone is now silent** (`src/zotpair/apply.py:488-495`)
   - **What this is:** When zotpair deletes a mirrored folder
     that someone deleted in Zotero during the run, Zotero answers 404.
   - **Problem:** Before this branch the log claimed a delete that did not happen (F-039).
     Now it logs nothing: the plan printed "delete folder X", the pair vanishes from state.json,
     and the log has no line for it.
   - **Fix:**
     `self.log.event("warning", message=f"folder {action.path} was already gone in Zotero; its pair is dropped")`
     in the `else` branch.
     One line, and one assertion in `test_folder_already_gone_is_not_logged_as_deleted`.
   - **If we skip it:** A reader of the log cannot see why a folder pair disappeared.

## Nice to have

5. **Two writes of the write order**
   (`src/zotpair/apply.py:219`, `src/zotpair/plan.py:212`):
   the applier's call sequence is the write order;
   `Plan.ordered()` and the `phase` numbers survive only for the printed plan.
   If the two drift, the plan prints one order and writes another.
   Print in the call order and delete `phase`/`ordered()` (-15 lines), or leave.

6. **Tests that overlap** (`tests/test_auth.py:95` vs `:104`;
   `tests/test_units.py:95-98` vs `test_render_parses_to_defaults`;
   `test_unreadable_state_says_cannot_read` vs `test_unreadable_files_are_config_errors`;
   `tests/test_recovery.py:231` vs `test_state_round_trip`;
   `tests/test_sessions.py:357 test_no_terminal_message_names_pair`):
   each pair pins one behaviour twice.
   Parametrize or fold; about -30 lines.

7. **Small leftovers**: `_record_created_item` and `_parent_of` in apply.py are one-call wrappers;
   `_write_token` in api.py is a one-liner with one caller; `d = Config` alias in config.py render();
   `actions_by_side` returns `dict[str, ...]` and `Config.review_folder(side: str)`
   where `Side` is meant; `_chunks(size=BATCH)` never gets a size.
   Each S.

8. **Two `run_end` lines under one run number after a rejected key** (`src/zotpair/sync.py:436-441`):
   the first attempt now records its failure (F-033), then the retry starts with the same run number.
   Pre-existing numbering; the log reader sees "error, run_end, run_start" for one run.

Verdict: Ship.
Fix 1 and 4 first if you want the messages complete; 2 and 3 are the lean leftovers.
Lean: -60 lines possible.
Not checked: whether Zotero's local API serializes `inPublications` for personal items
(F-052 added it to the ignore list either way);
the macOS keyring refusal path on a real locked keychain (fake keyring only); a real `--execute` run
(owner's call).
