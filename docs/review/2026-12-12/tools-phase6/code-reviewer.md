# code-reviewer (pr-review-toolkit, whole branch), 2026-12-13

Agent report, saved verbatim.
Scope: `git diff c138db6...HEAD -- . ':!docs/review' ':!pixi.lock'` plus connected code.
Ran mypy (clean) and pytest (288 at review time).

## Findings

No Critical.
No Important.

- src/zotpair/auth.py:119-121: Minor: `message` mixes an f-string
  (`{SERVICE}`, `{self.server_id}`)
  with a later `.format(exc=exc)`;
  a brace in the server id would raise inside the except handler and surface as an internal error.
  Build the whole message with one f-string inside each except branch,
  or use `.replace("{exc}", str(exc))`.
- src/zotpair/state.py:36: Minor:
  `if key == match.personal if side == "personal" else key in match.group:` is correct
  (comparison binds before the conditional) but reads as a chained comparison.
  Parenthesize. (Fixed in 07fcd48.)
- src/zotpair/sync.py:436-441: Minor: after a 401 `_record_failure` saves `last_run = error`,
  so the retry in `run_sync` opens with "Last run: <just now>,
  error." right after "Zotero rejected the stored key".
  Consequence of F-033 the plan did not spell out;
  either accept or skip the "Last run" line on the retry.
- tests/fake_zotero.py:312-316: Minor: the 428 check
  (`Zotero-Server-ID` missing on a write)
  was removed as asked (Task 2, F-010), so the fake no longer refuses a write without that header;
  a regression that drops the header from `_write_headers` would pass the suite.
  Acceptable per plan; note the loss of fidelity in design-notes or keep a one-line check.
- tests/integration/test_real_zotero.py:42-43: Minor: `Real.get` now calls `api.client.get` directly,
  bypassing `_send` (no `Zotero-API-Version: 3` header, no transport-error mapping).
  (Fixed in 07fcd48: goes through `_send` with a status assert.)
- _typos.toml:4-12: Minor: the new exclude and the three words exist only for docs/review,
  which F-053 moves to a branch at merge.
  Add "drop the `_typos.toml` entries" to the plan's "At merge" list next to the `.rumdl.toml:8`
  exclude.

## Review Focus (plan), each checked

1. Other schema refused: `State.from_dict` raises `ValueError("schema 2, expected 1")`,
   `State.load` wraps it in `ConfigError`; `tests/test_recovery.py::test_state_other_schema_refused`.
   Verified.
2. One-token `local_key` line ignored: `_file_keys` keeps only `len(parts) == 2`;
   `tests/test_auth.py::test_single_token_line_is_ignored`.
   Verified.
3. `render()` round-trip: `tests/test_units.py::test_render_parses_to_defaults`.
   Verified.
4. Snapshot keys: `tests/test_sessions.py::test_snapshot_entry_keys`
   (subset at review time; `==` since 07fcd48).
   Verified.
5. `--verbose` placement: `tests/test_sessions.py::test_verbose_only_after_the_command`;
   `tests/test_auth.py::test_key_never_printed_or_logged` runs `sync PAIR --execute --verbose`
   and asserts DEBUG records.
   Verified.

## Merged rules, checked for drift

- F-021 `_sync_fields` fill branch: the 5 cases enumerated; old and new produce identical actions.
- F-043 `match_with`/`counterpart`/`record_copy`/`note_parent`: each former inline loop compared;
  semantics identical, including `replaces` handling
  and the `side == "group"` vs `ref.side` inversion in `item_key`.
- F-042 lifted helpers: bodies unchanged apart from `has_prefixed_tag`;
  `build_snapshot` no longer builds a Planner.
- KeyRejected via `_record_failure`: logs error + run_end, saves `last_run`
  (execute only),
  re-raises; `run_sync` deletes the key (raises on refusal, no retry) and retries once.
  No new partial-state risk.
- `KeyStore.delete`: refusal path covered by `test_refused_delete_is_reported`.
- Python 3.13 floor: pyproject, pixi.toml, ci.yml, CONTRIBUTING, README consistent;
  grep for `3.11|3.12|py311|typing_extensions|sys.version` outside docs/review and pixi.lock:
  zero hits.
- `get_json` list-only: all 7 callers take lists; the single dict caller
  (integration test) was rewritten.
- AGENTS.md: docstrings on new public functions; tests against the fake; only host is `BASE_URL`;
  `_send` logs method/path/status only.

## Declined to judge

- Whether macOS `keyring.get_password` inside the `PasswordDeleteError` handler can trigger a Keychain
  prompt or raise.
  UNVERIFIED.
- Format of the real `Zotero-Server-ID` (the brace concern).
  UNVERIFIED.
- Phase 6 live checks: not run by the reviewer.
- That no hook was bypassed: relied on the ledger's "pixi run check rc=0" per task.
- README install line `@feat/v1`: correct only once this branch is merged into feat/v1.

## Mergeable?

Yes.
Every finding is Minor; none changes behaviour the plan did not ask for;
the five Review Focus behaviours each have a test.
