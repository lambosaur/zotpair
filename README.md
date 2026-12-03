# zotpair

## What this is

zotpair keeps one collection of your personal Zotero library in two-way sync with one Zotero group
library.
You run it on your own machine.
The other members of the group need no set-up and no special Zotero version.

zotpair shares citations, the folder structure, tags with the `shared:` prefix,
notes with a `shared:` tag, and, if you turn it on, a copy of each PDF without annotations.
Your PDFs, annotations, other tags and other notes stay in your personal library.

zotpair talks only to the Zotero app on your computer, through its local API
(`http://localhost:23119/api/`).
It needs no zotero.org API key and sends nothing to the network.
Zotero's own sync moves the changes to and from zotero.org.

## Requirements

| Requirement    | Detail                                                                                    |
| -------------- | ----------------------------------------------------------------------------------------- |
| Zotero desktop | Version 10 or later, running, with data sync on.                                          |
| Local API      | Zotero > Settings > Advanced: "Allow other applications on this computer to communicate". |
| Group          | It exists, and you can edit its items and files. Create it on zotero.org.                 |
| System         | macOS or Linux. Python 3.11 or later (uv or pipx installs it for you).                    |

zotpair supports Zotero 10 and later, through version 3 of the local API.
Its reads were checked on Zotero 10.0.9.
Its writes are checked by opt-in tests against a real Zotero (`tests/integration/README.md`);
run them on a test group before your first real sync.
Each log records the Zotero version and the schema version of the run.

## Installation

Install zotpair as a tool: it gets its own environment, and the `zotpair` command goes on your `PATH`.
With [uv](https://docs.astral.sh/uv/) (recommended):

```sh
uv tool install git+https://github.com/lambosaur/zotpair.git@v0.1.0
```

Or with [pipx](https://pipx.pypa.io/):

```sh
pipx install git+https://github.com/lambosaur/zotpair.git@v0.1.0
```

Both put the command in `~/.local/bin`.
To update, install the new tag with `--force`; to remove,
run `uv tool uninstall zotpair` or `pipx uninstall zotpair`.
Once zotpair is on PyPI, `uv tool install zotpair` will be enough.

Do not run your real syncs from a clone of this repository.
A clone is for development: see `CONTRIBUTING.md`.

## Quick start

```sh
zotpair init panorama                 # choose the personal collection and the group
zotpair sync panorama                 # dry run: print the plan, write nothing
zotpair sync panorama --execute       # apply the plan
zotpair status panorama               # open conflicts, last run, matches, key, logs
```

The first `sync --execute` asks Zotero for a write key.
Zotero shows a dialog: click **Always Allow**.
The key permits writes in every library that you can edit,
so zotpair checks each write against the pair first.
To revoke it: Zotero > Settings > Advanced > Clear Write Authorizations.

Test on a test group and a test collection first.

## What crosses

| Object                        | Personal → group                                    | Group → personal                             |
| ----------------------------- | --------------------------------------------------- | -------------------------------------------- |
| New item in the tree          | Created in the matching folder; PDFs if turned on   | Created in the matching folder, no PDF       |
| Metadata fields (default)     | Copied into fields that are empty on the other side | Same                                         |
| Citation key                  | Never                                               | Never                                        |
| Tags                          | Only tags that start with `shared:`                 | Same                                         |
| Notes                         | Only notes with a tag that starts with `shared:`    | Same                                         |
| Folders                       | Created, renamed, moved; deleted only when empty    | Same                                         |
| Item removed from the tree    | Group copy moved to `00_to_remove`                  | Personal copy moved to `00_removed_in_group` |
| Annotations, other PDFs later | Never                                               | Never                                        |

PDF push is off by default (`attachments: push: none`).
With `push: stripped_pdf_on_create`,
zotpair uploads a copy of each PDF without annotations when it creates the group copy of an item.
Items synced before you turn it on get no PDF.
A failed upload (no file-edit right, full storage) is retried at the next runs, and each run says so.
Group files count against the zotero.org storage of the group owner.

zotpair never deletes an item.
It moves removed items to a review folder, where you or the group decide what to do.

Items match by DOI, URL, ISBN, arXiv ID or PMID.
Two items with the same title, year and first author but no shared identifier are a conflict:
you decide.

## Conflicts

When the same object changed on both sides,
`sync --execute` writes nothing and stops with exit code 2.
It writes `conflicts_<time>.yaml` in the folder of the pair.
Set each `choice` in that file, then run `zotpair sync <pair> --execute` again.

## Files

```text
~/.config/zotpair/            # or $ZOTPAIR_HOME
  local_key                   # only if no OS keyring is available
  pairs/<pair>/
    config.yaml               # yours: written by `zotpair init`, edited by you
    state.json                # zotpair's: matches and snapshot; do not edit
    conflicts_<time>.yaml     # only while a sync is stopped on conflicts
    logs/<session>.jsonl      # one log per session or clean run
```

`config.yaml` holds the options: whole group library or one group collection, review folder names,
folder mirroring, tag and note prefixes, metadata policy
(`none`, `fill_empty`, `overwrite`), PDF push, item types, and the number of logs to keep.

## Exit codes

| Code | Meaning                                                                   |
| ---- | ------------------------------------------------------------------------- |
| 0    | Run finished (dry run: plan printed).                                     |
| 1    | Error: config, write guard, unexpected Zotero response.                   |
| 2    | Stopped on conflicts. The conflicts file lists the choices to make.       |
| 3    | Another run holds the lock.                                               |
| 4    | Zotero not reachable, authorization denied, or another Zotero database.   |
| 5    | Personal collection or group missing.                                     |

## Scheduling

zotpair has no scheduler.
Run `zotpair sync <pair> --execute` from cron, launchd or a systemd timer.

A job without a desktop session often cannot open the OS keyring.
For such a job, keep the key in the file `local_key`
(mode 0600)
instead: set `ZOTPAIR_KEY_STORE=file` for the first run in a terminal, which asks Zotero for the key,
and in the job.

```sh
ZOTPAIR_KEY_STORE=file zotpair sync panorama --execute     # once, in a terminal
# crontab:
0 * * * * ZOTPAIR_KEY_STORE=file /home/me/.local/bin/zotpair sync panorama --execute
```

The file holds one line per Zotero database. zotpair also uses it when no keyring backend exists,
and then prints a warning at each run.

## Development

See `CONTRIBUTING.md`.

## People

Lambert Moyon (GitHub: `lambosaur`).

## Licence

MIT.
See `LICENSE`.

## How to cite

Not needed.
