# Integration tests against a real Zotero

These tests check the write facts
and the open points of `docs/zotero-local-api.md` against the Zotero app on your computer.
`pixi run check` and CI never run them.

## Before you run them

1. Start Zotero 10 or later, with the local API turned on.
2. Create a test group on zotero.org that holds nothing you need, and let Zotero sync it.
3. Store a key once: run `pixi run zotpair init <any pair>` in a terminal and click "Always Allow".
   Or set `ZOTPAIR_IT_KEY` to a key.
4. Optional: set `ZOTPAIR_IT_COLLECTION` to the key or path of a personal collection,
   so that `test_dry_run_reads_real_trees` reads your real trees
   (a dry run: nothing is written to Zotero).

## Run

```sh
ZOTPAIR_IT_GROUP=<test group id> pixi run pytest -m integration
```

The tests write only in the test group.
They move the items they create to the trash, and delete the collections they create.
Empty the trash of the test group afterwards.
