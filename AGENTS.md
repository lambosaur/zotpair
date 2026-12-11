# zotpair: agent instructions

zotpair is a Python CLI that syncs one personal Zotero collection with one Zotero group library,
through the local API of Zotero 10.
`CLAUDE.md` only imports this file.

## Read first

- `README.md`: what zotpair does, for its users.
- `CONTRIBUTING.md`: set-up, checks, tests, releases.
- `docs/zotero-local-api.md`: what the local API does, which facts were checked, and the open points.
- `docs/design-notes.md`: decisions that the code makes beyond the README.

## Code map

| Module                                                        | Role                                                           |
| ------------------------------------------------------------- | -------------------------------------------------------------- |
| `cli.py`                                                      | The click commands; maps errors to exit codes                  |
| `commands.py`                                                 | `init` and `status`                                            |
| `errors.py`                                                   | The errors and their exit codes                                |
| `paths.py`, `yamlio.py`                                       | File locations, private atomic writes; strict YAML             |
| `sync.py`                                                     | The steps of `zotpair sync`                                    |
| `tree.py`, `model.py`                                         | Read each side into a `Tree`                                   |
| `identifiers.py`, `matching.py`                               | Match unmatched items                                          |
| `engine.py`, `plan.py`                                        | Build the plan: actions, conflicts, match changes. Reads only. |
| `apply.py`, `guard.py`                                        | Write the plan; check each write against the pair              |
| `api.py`, `auth.py`                                           | Local API client; the local key                                |
| `state.py`, `conflicts.py`, `config.py`, `lock.py`, `logs.py` | The files of a pair                                            |

## Rules

- Never use `--no-verify`.
  If a hook fails, fix the cause.
- Run `pixi run check` before you say that a change is complete.
- Every function has type annotations (mypy strict).
  Every public function has a docstring
  (Google style; ruff checks it), and so does each private function that takes a sync decision.
- A change of sync behaviour needs a test in `tests/`, against `tests/fake_zotero.py`.
- Never write to a real Zotero library from a test or an agent session.
  A dry run (`zotpair sync`, without `--execute`) is read-only and is safe.
  One exception: the tests in `tests/integration/` write to a test group.
  An agent may run `pytest -m integration` only when the owner asks,
  and only on the test group named in `ZOTPAIR_IT_GROUP`; never against a library in real use.
- zotpair sends requests to `localhost` only.
  Do not add another host.
- Never print or log the local key.
- The specification file in the repository root is personal and untracked.
  Do not add it to git.
