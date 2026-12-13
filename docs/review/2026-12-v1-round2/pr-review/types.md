# Round 2, type design review

Target: `feat/v1` at `6a8a750`.
Focus: the types that were added or changed after round 1 (`git diff review/pre-v1..feat/v1 -- src`).
These types are in `state.py`, `plan.py`, `model.py`, `apply.py`
(`WriteResult` in `api.py`, the `Applier` fields) and `config.py`.

Counts: 0 critical, 1 major, 1 minor.

## Ratings

Scale 1 to 10: encapsulation / invariant expression / usefulness / enforcement.

| Type                             | Ratings       | Note                                                                                                                                                                                                                                                                                                                                                                                              |
| -------------------------------- | ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `State`                          | 5 / 6 / 8 / 7 | `validate()` now runs at load and at every save, so an invalid match list never reaches the disk. Good. During apply, the match lists are the same objects as `Plan`'s (`apply.py:219-221`). `_delete_folders` rebinds `state.folders` (`apply.py:649`), so that link breaks. Nothing reads `plan.folders` after that, so it does no harm today.                                                  |
| `ItemMatch`, `KeyPair`           | 4 / 5 / 8 / 6 | The non-empty and unique-key rules are checked at save. `group[0]` is the primary copy only by convention (known: F118).                                                                                                                                                                                                                                                                          |
| `PendingCreate` (new)            | 4 / 4 / 8 / 3 | `side` and `kind` are free `str`. `engine.py:542` turns any value other than `"personal"` into `"group"`, and `_recover_pending` treats any `kind` other than `"item"` as a note. Nothing enforces that `parent` is set if and only if `kind == "note"`. Only a hand-edited file can break these rules, so this is the known F119 pattern. The entry also does not record `replaces`: see TYPE-1. |
| `PendingUpload` (new)            | 4 / 5 / 8 / 5 | It is recorded before any write and checked again before each retry. The empty string is the "not set" value in `group_attachment`, and `""` is the default of both parent fields (kept so that development state files still load). An entry without parents is dropped with the wrong reason ("no longer in the tree"). That is safe.                                                           |
| `ConflictRecord`, `Session`      | -             | Known: F126 (`options` is a list here and a tuple in `Conflict`), F127.                                                                                                                                                                                                                                                                                                                           |
| `Ref`                            | 7 / 5 / 7 / 6 | Frozen. What it points at depends on the side (known: F131).                                                                                                                                                                                                                                                                                                                                      |
| `Action` and subclasses          | 4 / 7 / 8 / 6 | Clearly better than round 1: `kw_only` and required fields remove the `"?"` placeholders and the `None` sources. The objects are mutable on purpose (`Planner.update()` fills one `UpdateItem` step by step), so a frozen `Action` is not an option. Leftover: `apply.py:247` still checks `if action.parent`, but `CreateFolder.parent` is now always set. Dispatch is known: F129.              |
| `UploadPdf`                      | 4 / 7 / 7 / 5 | `side: Literal["group"]` overrides `Action.side`. See the pyright section below.                                                                                                                                                                                                                                                                                                                  |
| `DeleteFolder`                   | 4 / 5 / 6 / 6 | `pair` is set but never read: see TYPE-2.                                                                                                                                                                                                                                                                                                                                                         |
| `Plan`                           | 3 / 5 / 8 / 4 | Its lists are public and mutable. The planner and the applier change them in place.                                                                                                                                                                                                                                                                                                               |
| `WriteResult`                    | 5 / 6 / 9 / 8 | `post_objects` raises if any index of the batch has no result (`api.py:305-311`). It does not check that an index appears in only one of the three maps. That is harmless: the code reads `failed` and `successful` separately.                                                                                                                                                                   |
| `Applier` fields                 | 4 / 6 / 8 / 6 | `versions` and `written_keys` are keyed by side and key (`versions` by the `(Side, key)` pair). `retry` is a copy of the list taken when the applier is built, so an upload added in this run is not retried twice. Good.                                                                                                                                                                         |
| `Config`                         | 8 / 8 / 9 / 8 | Frozen, with `Literal` fields. `parse` now also checks the review folder names and the tag prefixes. Known: F119 (`review_folder(side: str)`), F121.                                                                                                                                                                                                                                              |
| `Folder`, `Note`, `Item`, `Tree` | 4 / 6 / 8 / 5 | Removing `Tree.side` and `Tree.other_collections` loses nothing (the trees are keyed by side). The Zotero data is `dict[str, Any]` (known: F112).                                                                                                                                                                                                                                                 |

## Pyright errors (pyright 1.1.x; `pixi run types` runs mypy, which passes)

- `engine.py:581`, `tuple[str, str]` vs `tuple[Side, str]`:
  this is a limit of pyright's type inference, not a design problem.
  When pyright infers the type of a loop variable over a nested tuple literal,
  it widens the literal types.
  Reproduction (in the scratch folder, `p581.py`):
  `side` and `src` are both `Literal['personal', 'group']`,
  but `b` in `for x, b in ((1, side), (2, src))` is `str`.
  With the annotation `pairs: tuple[tuple[int, Side], ...]`, the error goes away.
  At run time, the value is always a `Side`.
  Change it only if the project adopts pyright: annotate the pairs,
  or write the two assignments without the loop.
- `plan.py:158`, `UploadPdf.side: Literal["group"]` overrides `Action.side: Side`:
  no real design problem.
  Pyright's point holds in theory: a mutable field cannot be narrowed,
  because `action.side = "personal"` through the type `Action` is legal.
  No code writes `side` after the action is built.
  The applier ignores `UploadPdf.side` and always uses `"group"` (`apply.py:563-572`).
  The planner already passes `side="group"` (`engine.py:1357-1358`).
  The narrowed type only makes the printed plan and the counts by side
  (`sync.py:131`, `engine.py:1410`) consistent.
  A frozen `Action` would make the override legal
  (checked in scratch), but `UpdateItem` is changed after it is built, so that is not possible.
  Proposal: skip.
  If pyright must be clean, delete line 158.
  Nothing changes at run time, because the applier never reads `UploadPdf.side`.

## Findings

### TYPE-1: the create journal does not record `replaces`, so a lost answer on a re-create is never recovered and the item is duplicated

- Severity: major.
- Where: `state.py:74-83` (`PendingCreate`), `apply.py:333-337`
  (the journal entry of a `CreateItem` drops `action.replaces`),
  `engine.py:559` (recovery skip), `apply.py:222` (journal cleared).
- What happens:
  - When the copy of a matched item is gone,
    the planner creates it again with `CreateItem(replaces=<gone key>)`.
    Three paths do this:
    - `restore()` after the copy was erased (`engine.py:896`);
    - a private copy (`engine.py:885`);
    - the "keep" choice of a `delete_vs_change` conflict, through `restore()`.
  - The match must keep the gone key until the new key arrives,
    because `ItemMatch.group` may not be empty (`State.validate`).
  - The journal entry records the source, the hash and the time, but not `replaces`.
  - If Zotero's answer is lost, the next run calls `_recover_item`.
    It returns at once because "the source is already matched" (`engine.py:559`).
    The match still holds the gone key.
  - That return gives no warning.
    The applier then clears the journal (`apply.py:222`), and the planner plans the create again.
- Result:
  - The copy written before the lost answer stays in the target tree with no match.
  - If the item has an identifier, the run gives a warning about group duplicates.
    The group then holds two copies of one personal item, and the user must merge them by hand.
  - If the item has no identifier,
    the same run pushes the orphan copy back to the other side as a new item.
    The personal library and the group then each hold two copies, matched as two separate documents.
    There is no warning.
- Evidence: scratch test `test_replace_lost.py`
  (in the scratch folder `r2/types/`), with the fixtures of `tests/conftest.py`.
  - Steps:
    1. Sync item `Alpha`.
    2. Trash the group copy and sync.
       The personal item goes to the review folder.
    3. Erase the group copy.
    4. Move the personal item back into the tree.
    5. Sync with `lose_response_at=1`.
       The result is exit 4, and the journal holds one
       `PendingCreate(side='group', kind='item', source=<p>)`.
    6. Sync again.
  - With a DOI: `group copies: ['2222222D', '2222222E']`,
    `matches: [ItemMatch(personal='22222228', group=['2222222E', '2222222D'])]`,
    and the warning "Group item 2222222D is a duplicate…".
  - Without an identifier:
    `group copies: ['2222222D', '2222222F'] personal copies: ['22222228', '2222222E']`, with the run
    output `personal create item from 2222222D "Alpha"`.
    There is no warning.
  - No test in `tests/` covers a lost answer on a create that has `replaces`.
- Why this is a type problem: the journal entry cannot say which match the create belongs to.
  The recovery code then reads "the source is matched" as "nothing to recover".
  That rule is wrong exactly for the creates that `replaces` exists for.
- Proposal: fix.
  1. Add `replaces: str | None = None` to `PendingCreate`.
     Schema 2 is not released, and the default keeps existing files loadable.
  2. Record `action.replaces` in `_create_items`.
  3. In `_recover_item`, accept a matched source
     when its match still holds `entry.replaces` on `side`.
     Then swap that key for the copy's key, as `Applier._record_created_item` does.
     One helper could serve both.
  4. Optional, in the same change: type `side: Side` and `kind: Literal["item", "note"]`,
     and check them in `State.validate`.
     Then `engine.py:542` can go.
  5. Make the scratch test a regression test in `tests/test_recovery.py`.

### TYPE-2: `DeleteFolder.pair` is set by the planner and never read

- Severity: minor.
- Where: `plan.py:195`; set at `engine.py:517`; `apply.py:649-651` drops folder pairs by key instead.
- What happens: the comment says "dropped from the folder matches once the folder is deleted".
  The applier does drop the pair, but it finds it by key
  (`getattr(p, action.side) != action.key`), not through `action.pair`.
  The field is optional, the planner always sets it, and nothing reads it.
  - `TrashNote.pair` has the same shape, but there `None` has a meaning
    (a standalone note has no note pair) and the applier reads it (`apply.py:459-460`).
    The two look alike but behave differently.
  - `State.validate` keeps keys unique, so dropping by key gives the same result today.
    A later change to the applier
    that relies on `action.pair` would get a field with no tests behind it.
- Evidence: `rg '\.pair\b' src` returns `apply.py:459-460` (TrashNote)
  and `engine.py:470,475` (`_Pending`), but no read of `DeleteFolder.pair`.
- Proposal: later.
  Either drop the field (plan.py, engine.py:517; `tests/test_guard.py:62` does not pass it),
  or use it in `_delete_folders` the way `TrashNote` does.
  It does not change behavior.

## Checked, nothing to report

- Is `WriteResult` complete for a create batch?
  Yes: a missing index raises before any record, and the journal entries stay on disk.
- `PendingCreate` equality in `_answered`: entries come from one run only
  (`pending_creates = []` at the start of `Applier.run`), and each batch has distinct sources.
- `CreateNote.parent` is always a reference on the source side (`engine.py:1163`).
  This matches the parent lookup in `_recover_note` (`_match_with(src, entry.parent)`).
- `TrashNote.pair is None` happens only for standalone notes (`engine.py:839`).
  The item match stays, and the next run restores the copy if the source is shared again.
  Notes are not trashed back and forth.
- `UpdateFolder` with both `name` and `parent` set to `None`: no planner path builds one.
