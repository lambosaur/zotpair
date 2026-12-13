# zotpair

## What this is

zotpair keeps one collection of your personal Zotero library in two-way sync with one Zotero group
library.
You run it on your own machine.
The other members of the group need no set-up and no special Zotero version.

zotpair shares citations, the folder structure, tags with the `shared:` prefix,
and notes with a `shared:` tag.
PDFs and other attachments never cross, in either direction.
Your annotations, other tags and other notes stay in your personal library.

zotpair talks only to the Zotero app on your computer, through its local API
(`http://localhost:23119/api/`).
It needs no zotero.org API key and sends nothing to the network.
Zotero's own sync moves the changes to and from zotero.org.

## Requirements

| Requirement    | Detail                                                                                    |
| -------------- | ----------------------------------------------------------------------------------------- |
| Zotero desktop | Version 10 or later, running, with data sync on.                                          |
| Local API      | Zotero > Settings > Advanced: "Allow other applications on this computer to communicate". |
| Group          | It exists, and you can edit its items. Create it on zotero.org.                           |
| System         | macOS or Linux, Python 3.13 or later. uv can install Python for you; pipx uses yours.     |

zotpair supports Zotero 10 and later, through version 3 of the local API.
Its reads and writes were checked on Zotero 10.0.9 (macOS), on a test group
(`docs/zotero-local-api.md`).
Each log records the Zotero version and the schema version of the run.

## Installation

Install zotpair as a tool: it gets its own environment, and the `zotpair` command goes on your `PATH`.
With [uv](https://docs.astral.sh/uv/) (recommended):

```sh
uv tool install git+https://github.com/lambosaur/zotpair.git@feat/v1
```

Or with [pipx](https://pipx.pypa.io/):

```sh
pipx install git+https://github.com/lambosaur/zotpair.git@feat/v1
```

There is no release tag yet: `feat/v1` is the branch to install.
Once `v0.1.0` exists, install that tag instead.
Both put the command in `~/.local/bin`.
To update, install again with `--force`; to remove,
run `uv tool uninstall zotpair` or `pipx uninstall zotpair`.
Once zotpair is on PyPI, `uv tool install zotpair` will be enough.

Do not run your real syncs from a clone of this repository.
A clone is for development: see `CONTRIBUTING.md`.

## Quick start

```sh
zotpair init panorama                 # choose the personal collection and the group
zotpair sync panorama                 # dry run: print the plan; nothing written to Zotero
zotpair sync panorama --execute       # apply the plan
zotpair status panorama               # open conflicts, last run, matches, key, logs
```

`zotpair init` asks Zotero for a write key (or the first `sync --execute`, if no key is stored).
Zotero shows a dialog: click **Always Allow**.
The key permits writes in every library that you can edit,
so zotpair checks each write against the pair first.
To revoke it: Zotero > Settings > Advanced > Clear Write Authorizations.

Test on a test group and a test collection first.

## What crosses

| Object                        | Personal → group                                    | Group → personal                             |
| ----------------------------- | --------------------------------------------------- | -------------------------------------------- |
| New item in the tree          | Created in the matching folder, no PDF              | Same                                         |
| Metadata fields (default)     | Copied into fields that are empty on the other side | Same                                         |
| Citation key                  | Never                                               | Never                                        |
| Tags                          | Only tags that start with `shared:`                 | Same                                         |
| Notes                         | Only notes with a tag that starts with `shared:`    | Same                                         |
| Folders                       | Created, renamed, moved; deleted only when empty    | Same                                         |
| Item removed from the tree    | Group copy moved to `00_to_remove`                  | Personal copy moved to `00_removed_in_group` |
| Item brought back to the tree | Group copy brought back too                         | A conflict if your copy is outside the tree  |
| PDFs, other attachments       | Never                                               | Never                                        |
| Annotations                   | Never                                               | Never                                        |

zotpair never deletes an item.
It moves removed items to a review folder, where you or the group decide what to do.
A shared note that loses its `shared:` tag, or goes to the trash, sends its copy to the trash.
A shared note moved to another item sends its old copy to the trash,
and gets a new copy under the copy of its new item.
If the old copy changed since the last sync, it is a `delete_vs_change` conflict instead.

Items match by the first identifier that both have, in this order: DOI, URL, ISBN, arXiv ID, PMID.
A different DOI, ISBN, arXiv ID or PMID then means two documents.
A different URL does not: zotpair goes on to the next identifier.
A book chapter (`bookSection`) is compared without its ISBN, which is the ISBN of the whole book:
its DOI, its URL or its title decide.
Two items with the same title, year and first author but no shared identifier are a conflict:
you decide.

## Conflicts

When a run finds a conflict, `sync --execute` writes nothing to either library
and stops with exit code 2.
It writes `conflicts_<time>.yaml` in the folder of the pair.
Set each `choice` in that file, then run `zotpair sync <pair> --execute` again.
If you delete that file, the next run warns, plans again, and writes a new file:
the choices of the deleted file are lost, and nothing else is.
A dry run prints the conflicts and exits with 2, but writes no conflicts file.

| Type               | Cause                                                                              | Options             |
| ------------------ | ---------------------------------------------------------------------------------- | ------------------- |
| `location`         | The item moved to different folders on each side                                   | `personal`, `group` |
| `delete_vs_change` | The item or shared note was removed on one side and changed on the other           | `personal`, `group` |
| `folder`           | A folder changed differently on each side, or a folder to delete is not empty      | `personal`, `group` |
| `content`          | A shared note, or a field with `metadata_update: overwrite`, changed on both sides | `personal`, `group` |
| `identity`         | Two items are possibly the same document                                           | `same`, `different` |

## Files

```text
~/.config/zotpair/            # or $ZOTPAIR_HOME
  local_key                   # only without an OS keyring, or with ZOTPAIR_KEY_STORE=file
  pairs/<pair>/
    config.yaml               # yours: written by `zotpair init`, edited by you
    state.json                # zotpair's: matches and snapshot; do not edit
    state.lock                # only while a run works on the pair
    conflicts_<time>.yaml     # only while a sync is stopped on conflicts
    logs/<session>.jsonl      # one log per session or run, dry runs included
```

`config.yaml` holds the options: whole group library or one group collection, review folder names,
folder mirroring, tag and note prefixes, metadata policy
(`none`, `fill_empty`, `overwrite`), item types, and the number of logs to keep.

## Exit codes

| Code | Meaning                                                                                                  |
| ---- | -------------------------------------------------------------------------------------------------------- |
| 0    | Run finished, with or without warnings (dry run: plan printed, no conflict).                             |
| 1    | Error: config, write guard, unexpected Zotero response, internal error, or Ctrl-C (also at a prompt).    |
| 2    | Conflicts: a choice is open, or the plan has conflicts (dry run: no file).                               |
| 3    | Another run holds the lock.                                                                              |
| 4    | Zotero or the local key stopped the run: see the causes below.                                           |
| 5    | Personal collection or group missing.                                                                    |

Exit code 4 has these causes:

- Zotero is not reachable, its local API is turned off, it answers the first request with an error,
  or it is older than Zotero 10.
- Zotero has another database than the one that `state.json` was made with.
- The answer to a write was lost, so Zotero may have applied it: run the sync again.
- No key is stored, and the run has no terminal to ask Zotero for one.
- The authorization was denied, "Allow" was clicked instead of "Always Allow", or Zotero gave no key.
- Too many authorization requests in a short time: wait, then run again.
- Zotero rejected the stored key, and then the new key of the same run.
- The OS keyring is locked, or it refused to read, store or delete the key.
- `ZOTPAIR_KEY_STORE` has a value other than `keyring` or `file`.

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

The file holds one line per Zotero database. zotpair also uses it when no keyring backend exists.
Each `sync --execute` run that reads the key from the file prints a warning with the file
and the reason, also when you chose the file with `ZOTPAIR_KEY_STORE=file`.

A run whose plan has warnings (a personal duplicate not pushed, a field not copied, ...) exits with 0.
Its last line is `Done: <n> objects written, <m> warnings.`,
and `zotpair status` shows the result `warnings` for the last run.

A job that has no key, or whose key Zotero rejected, stops with exit code 4.
Its message gives the command to run once in a terminal,
with `ZOTPAIR_KEY_STORE=file` when the job keeps the key in the file.

## Development

See `CONTRIBUTING.md`.

## People

Lambert Moyon (GitHub: `lambosaur`).

## Licence

MIT.
See `LICENSE`.

## How to cite

Not needed.
