# Contributing

## Two ways to have zotpair on a machine

| Use                     | Command                           | Where the code comes from                                    |
| ----------------------- | --------------------------------- | ------------------------------------------------------------ |
| Real syncs (also yours) | `uv tool install ...@vX.Y.Z`      | A release tag (none yet, see README), in its own environment |
| Development and tests   | `make setup`, then `pixi run ...` | This working tree, installed in editable mode                |

Keep them apart.
A scheduled sync must not run half-finished code from your working tree.

## Setup

```sh
make setup
```

This command needs only git and pixi.
It installs the development environment, with zotpair in editable mode, and the git hooks.
You can run it again at any time.
Run the development version with `pixi run zotpair ...`.
`make doctor` checks the machine and the hooks; `make setup` fails when a check fails.

## Checks

Fast checks and formatters run on each commit.
The full check runs on each push, and in CI on Linux and macOS:

```sh
pixi run check                 # hooks on all files, mypy, pytest (Python 3.13)
```

Do not use `--no-verify`.
If a hook fails, fix the cause.
If a formatter stops a commit, run `git add` and repeat the commit.

## Tests

- `tests/fake_zotero.py` is a fake of the local API that keeps libraries in memory.
  The tests never reach a real Zotero.
- `tests/test_acceptance.py` holds one test for each acceptance case of the specification.
- `tests/integration/` checks the open points of the local API against a real Zotero 10.
  These tests run only on request: `ZOTPAIR_IT_GROUP=<test group id> pixi run pytest -m integration`.
  They write to the group named in `ZOTPAIR_IT_GROUP`: use a test group that holds nothing you need,
  never a library in real use.
  An agent runs them only when the owner asks (`AGENTS.md`).
  Run them before the first real sync, then tick the points that pass in `docs/zotero-local-api.md`.
  See `tests/integration/README.md`.
- To try a whole sync by hand, use a test group, a test collection, and a separate `ZOTPAIR_HOME`,
  so that the test pair does not mix with your real pairs:

  ```sh
  ZOTPAIR_HOME=/tmp/zotpair-test pixi run zotpair init test
  ZOTPAIR_HOME=/tmp/zotpair-test pixi run zotpair sync test
  ```

## Branches and releases

- `main` holds the released history.
  Work on a branch, and merge it into `main` through a pull request.
- Tag a release with an annotated tag, then push it:

  ```sh
  git tag -a vX.Y.Z -m "<what changed>"
  git push --follow-tags
  ```

- The tag is the package version (setuptools-scm).
  Users install a tag, so a commit on `main` without a tag reaches nobody.

## Conventions

See `AGENTS.md`.
