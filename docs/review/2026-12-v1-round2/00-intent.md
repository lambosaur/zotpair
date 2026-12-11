# zotpair v1, review round 2: intent

This file states what the code on `feat/v1` is meant to do, for the reviewers of round 2.
There is no PR description that holds the design decisions:
they come from the specification and from the conversation with the owner.
This file lists them in one place.

## Target

- Branch `feat/v1`, commit `6a8a750` (draft PR #1 into `main`; `main` holds only the first commit).
- The whole package is in scope: `src/zotpair/`, `tests/`, `README.md`, `docs/`,
  the configuration files.
- Code written or changed after round 1 had one review only
  (the final review of the fix plan): `git diff review/pre-v1..feat/v1 -- src tests`.
- Out of scope: `docs/review/` (review reports).

## Sources of intent, in order of authority

1. The decisions below, taken by the owner in the conversation.
2. The rulings in `docs/review/2026-12-v1/05-execution-ledger.md`.
   The owner accepted them with the fix plan.
3. `zotpair — specification v1.md` in the repository root (untracked; read it, do not commit it).
4. `README.md` (user rules), `docs/design-notes.md`
   (decisions in the code), `docs/zotero-local-api.md` (facts checked on Zotero 10.0.9).
5. The commit messages: `git log main..feat/v1`.

## Decisions taken in the conversation

| Topic                   | Decision                                                                                                                                                                                                                                                 |
| ----------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Zotero version          | Zotero 10 or later. The first request checks the `Zotero-Server-ID` header; the run start log line records the Zotero version.                                                                                                                           |
| Item in several folders | An item can be in several tree folders. The other side gets the same set of tree folders. Collections outside the tree are never touched.                                                                                                                |
| Notes                   | Notes have no identifier. `state.json` holds the note matches. The `shared:` tag decides if a note is shared.                                                                                                                                            |
| Notes that stop sharing | A shared note (child or standalone) that loses its tag, or goes to the trash, sends its copy to the trash. zotpair never deletes a note.                                                                                                                 |
| Personal duplicates     | A personal item with the identifier of an already matched item: warn, do not push.                                                                                                                                                                       |
| PDF push                | Option, default `none`. Push only when zotpair creates the group item. A failed upload is retried on later runs (`pending_uploads`).                                                                                                                     |
| Lock                    | `flock`; Unix only (Linux, macOS). Windows is not a target.                                                                                                                                                                                              |
| Updates                 | Each update sends the whole object as read, minus `dateModified`, with the changes and the version.                                                                                                                                                      |
| Lost answers            | Before each create batch, `state.json` records what is sent (journal). The next run pairs the copies: same content, or for a note similarity at least 0.8 and `dateAdded` after the send. Similarity pairs have no base: different texts are a conflict. |
| Key storage             | OS keyring by default. `ZOTPAIR_KEY_STORE=file` stores the key in `local_key` (mode 0600), for cron and headless sessions.                                                                                                                               |
| Conflicts file          | A missing conflicts file restarts the session (the next run plans again).                                                                                                                                                                                |
| Installation            | Users: `uv tool install git+https://github.com/lambosaur/zotpair` (or `pipx`). Developers: pixi in a clone.                                                                                                                                              |
| Repository              | Public. A pair config, a key or a state file must never be tracked (`.gitignore`). The specification file stays untracked.                                                                                                                               |
| Licence                 | MIT.                                                                                                                                                                                                                                                     |

## Safety rules (from the specification and `AGENTS.md`)

- Never print or log the key.
- Requests go to `localhost` only.
- Never write outside the pair: every write passes `WriteGuard`.
- Items leave the tree into a review folder; zotpair does not delete items or notes.
- A run with an open conflict writes nothing.

## State of the code

- `pixi run check` passes: 221 tests, 10 integration tests deselected.
- The 10 integration tests pass on Zotero 10.0.9 against the test group PANORAMA-RBP (2026-12-04).
- Real use: the pair `panorama` synced 37 items into PANORAMA-RBP; the second run planned 0 writes.

## Known items that have no new decision yet

- Round 1 rows marked `defer` or `confirm` in `docs/review/2026-12-v1/03-findings.md`.
- The deferred minor findings #7 to #14 at the end of `05-execution-ledger.md`.
- The unchecked open points in `docs/zotero-local-api.md`.

A reviewer who finds one of these again names its ID
(for example "known: F070") and reports it only with new evidence (a reproduction, a real impact).
