# type-design-analyzer (pr-review-toolkit, whole branch), 2026-12-13

Agent report, saved verbatim.
Checks run: `pixi run mypy` clean
(41 files, strict);
`npx -y pyright@1.1 --pythonpath .pixi/envs/default/bin/python src` 0 errors
(default mode, no pyrightconfig).

| Type (file:line)                       | Change                          | Invariant check                                                                                                                                                                                                                              | Verdict    |
| -------------------------------------- | ------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------- |
| ItemSnap (state.py)                    | version, trashed removed        | Never read before (git grep at c138db6); write-only. test_sessions.py pins the remaining keys.                                                                                                                                               | fine       |
| FolderSnap                             | version removed                 | Never read.                                                                                                                                                                                                                                  | fine       |
| ConflictRecord                         | options required                | A record without options → TypeError → ConfigError in load. conflicts.read trusts record.options only: user cannot widen options by editing the file. Stronger.                                                                              | fine       |
| SCHEMA = 1                             | 2 → 1, READABLE_SCHEMAS gone    | Schema 2 refused (test_recovery.py:231). A pre-journal schema-1 file would pass the gate and fail at `ItemSnap(**v)` → "not valid". Unreleased, acceptable.                                                                                  | fine       |
| State.snapshot                         | dict[Side, SideSnap]            | Both keys everywhere: default_factory, from_dict (KeyError → ConfigError), build_snapshot iterate SIDES.                                                                                                                                     | fine       |
| match_with / counterpart / record_copy | new module functions            | "each key in one match": record_copy relies on State.validate before every save; at each call site the new key is fresh (Zotero-returned, or filtered by match_with is None, or checked in _identity_same). Cannot be persisted broken.      | fine (F2)  |
| Row (conflicts.py)                     | Entry → tuple                   | record.type/options duplicate conflict.type/options; write() reads type/options from the record and personal/group from the conflict, so a mismatched pair would write an inconsistent entry. The one call site builds record from conflict. | finding F1 |
| Library                                | side: Side                      | Constructed from literals. get_json raises on a non-list (stronger). post_objects(create=) owns the token.                                                                                                                                   | fine       |
| Event (logs.py)                        | tuple + runtime check → Literal | mypy strict covers both non-literal callers.                                                                                                                                                                                                 | fine       |
| Tree.note_parent                       | → Item \| None                  | Linear scan per call; O(written × items) in _remember. Not a type issue.                                                                                                                                                                     | fine       |
| errors.py                              | two classes removed             | Nothing ever caught them.                                                                                                                                                                                                                    | fine       |
| FOLDER_MODES / METADATA_UPDATES        | get_args(Literal)               | One source.                                                                                                                                                                                                                                  | fine       |
| pair_config, stamp(), iso()            | new; `moment` dropped           | Time no longer injectable; no caller passed one.                                                                                                                                                                                             | fine       |
| Planner                                | only run() public               | Module functions pure over (cfg, item).                                                                                                                                                                                                      | fine       |
| _chunks[T]                             | PEP 695                         | 3.13 floor.                                                                                                                                                                                                                                  | fine       |

## Findings

- F1 conflicts.py Row: low: type and options exist twice (record and conflict).
  Fix: read `conflict.type`/`conflict.options` in write(), use the record for `id` only.
- F2 state.py record_copy: low: side group drops only `replaces`;
  when `_restore` passes `keys[0]` and the match holds several gone keys, the others stay.
  Pre-existing (old engine.py was identical).
  UNVERIFIED that the planner removes them later.
- F3 state.py counterpart(): nit: getattr + str() bypasses the type checker on KeyPair.
  Fix: `pair.personal if side == "personal" else pair.group`.
- F4 pyproject.toml: info: no `[tool.pyright]`; "pyright clean" means default mode.

Not checked: no direct unit test of record_copy/match_with
(indirect via conftest and recovery tests); the test suite was not run by this agent.
