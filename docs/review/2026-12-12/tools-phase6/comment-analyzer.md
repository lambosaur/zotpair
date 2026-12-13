# comment-analyzer (pr-review-toolkit, whole branch), 2026-12-13

Agent report, condensed to the rows with a verdict other than KEEP, plus the stale-term search.
Every changed comment and doc sentence was checked against the code
after the diff; 40 rows KEEP (true), listed in the agent transcript.

| Location (file:line)                        | Text                                                                                   | Problem                                                                                                                                             | Verdict                  |
| ------------------------------------------- | -------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------ |
| src/zotpair/auth.py:1                       | "The local key: authorization, storage and use: the key is asked for once and stored." | Two colons in one sentence; content true.                                                                                                           | FIX (style), deferred    |
| src/zotpair/auth.py:127                     | "Some backends (macOS) raise this for a refusal too"                                   | Verified by the executing agent in the installed backend source (keyring/backends/macOS/**init**.py:74-77, api.py:111-134).                         | KEEP                     |
| src/zotpair/engine.py:1139-1140             | fill-empty comment                                                                     | Corner: fresh with one snapshot side present, personal note unchanged and group text empty → conflict with one side empty. Practically unreachable. | KEEP (precision gap)     |
| src/zotpair/plan.py:87 and class docstrings | "(phase 3)", phases 1,2,3,6,8,9                                                        | Gaps are leftovers of the removed spec numbering. Not wrong.                                                                                        | KEEP (optional renumber) |
| src/zotpair/plan.py:1                       | "actions in the order of writes"                                                       | `Plan.actions` is not ordered; `Plan.ordered()` is; the applier now ignores `ordered()`. Pre-existing wording.                                      | KEEP (minor)             |
| README.md:40,46,49-50                       | install `@feat/v1`; "no release tag yet"                                               | True today; rots the day a tag exists (self-announced). `feat/v1` installs code without these fixes until the branch is merged.                     | KEEP                     |
| README.md:114                               | "A dry run prints the conflicts and exits with 2, but writes no file."                 | Imprecise next to the new AGENTS wording (a dry run writes the log). **Fixed in 07fcd48: "writes no conflicts file".**                              | FIX                      |
| tests/integration/README.md:13-14           | "(a dry run, nothing is written)"                                                      | Contradicts the new AGENTS wording. **Fixed in 07fcd48: "nothing is written to Zotero".**                                                           | FIX                      |
| docs/zotero-local-api.md:38                 | `Zotero-Write-Token` row "Used in apply.py"                                            | The branch moved the token to api.py. **Fixed in 07fcd48.** (Found by the code-review skill.)                                                       | FIX                      |

Acceptance case titles (spot-check 5, 7, 16, 18, 21): each matches what the test asserts.
Unnumbered tests between 10/11 and 12/13 are intentional (not spec cases).

README exit-4 cause list (152-161): still right after the auth.py message change.

## Stale-term search (README, CONTRIBUTING, AGENTS, docs/*.md, tests/integration/README.md, pixi.toml, Makefile)

`3.11`: 0.
`py313`: 0.
`--verbose` before the command: 0.
`read-only`: 1 (docs/zotero-local-api.md:5, manual GET checks on 2026-12-02; not the dry run).
`PreconditionFailed`: 0.
`WriteOutcomeUnknown`: 0.
`schema`: 2 (both Zotero's schema version).
`v0.1.0`: 1 (intentional).
`StrictLoader`: 0.
`count_open`: 0.
`Entry`: 0.
`write_token`: 0.
`pixi run format`: 0.
`py.typed`: 0.
`spec section`: 0 in docs and src.

Code-side note: `Plan.ordered()` and the `phase` ClassVars survive only
for the dry-run print (sync.py:135); the project has two write orders to keep in step.
