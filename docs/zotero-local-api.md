# The Zotero local API, as zotpair uses it

Base address: `http://localhost:23119/api/`.
Source: the [Zotero local API documentation](https://www.zotero.org/support/dev/web_api/v3/local_api),
and Zotero 10.0.9 (schema 44) on macOS: read-only requests on 2026-12-02,
the write tests of `tests/integration/` on 2026-12-04, and one upload request on 2026-12-07.

## Checked on Zotero 10.0.9

| Fact                                                                                                                                                                                         | How checked                                                                       |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| `GET /api/` answers with headers `Zotero-Server-ID`, `X-Zotero-Version`, `Zotero-Schema-Version` (44), `Zotero-API-Version: 3`.                                                              | Request                                                                           |
| `GET users/0/groups` lists the groups with `id` and `data.name`.                                                                                                                             | Request                                                                           |
| `collections/<key>/items?includeTrashed=1` returns the items of the collection, their child items, and trashed items.                                                                        | Request                                                                           |
| A trashed item has `data.deleted: true` and keeps its `collections`.                                                                                                                         | Request                                                                           |
| There is no `deleted` endpoint (`users/0/deleted` returns 404). zotpair compares key lists instead.                                                                                          | Request                                                                           |
| A merge keeps `dc:replaces: [<URI of the trashed item>]` on the **kept** item. The trashed item has no relation (no `dc:isReplacedBy`).                                                      | Request on a real merge                                                           |
| The native citation key field is `citationKey`. Some items still have a `Citation Key:` line in `Extra`.                                                                                     | Request                                                                           |
| `PMID` and `PMCID` are native fields of journal articles.                                                                                                                                    | Request                                                                           |
| A PDF file attachment has `linkMode: imported_url` or `imported_file`; `items/<key>/file/view/url` returns its `file://` URL.                                                                | Request                                                                           |
| There is no `collections/trash` endpoint (404).                                                                                                                                              | Request                                                                           |
| `items?itemKey=...` ignores `includeTrashed`: trashed items are not returned. It also returns the children of the listed items. `items/<key>` returns a trashed item.                        | Request                                                                           |
| Writes: partial update, 412 per object in `failed`, `deleted: 0`, whole-object update, collection update, collection delete with its subcollections.                                         | `tests/integration/` on 2026-12-04                                                |
| File upload: `POST <prefix>/items/<key>/file` (md5, filename, filesize, mtime) with `If-None-Match: *`; upload to the returned `/api/local/uploads/<key>`; `POST` again with `upload=<key>`. | `tests/integration/` on 2026-12-04 (the test is on the branch `archive/pdf-push`) |
| A second upload to an attachment that already has a file gets 412.                                                                                                                           | Request on 2026-12-07                                                             |

zotpair v1 uploads nothing: PDFs and other attachments never cross.
The upload facts stay here as facts about the local API.

## From the documentation, not yet checked with a write

| Fact                                                                                                                                                                                                            | Used in     |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------- |
| Writes need Zotero 10 or later, the header `Zotero-Server-ID` (else 428) and `Zotero-API-Key` (else 401).                                                                                                       | `api.py`    |
| `POST local/authorize` with `{"appName": ...}` shows Allow / Always Allow / Deny. The answer is `{"key", "remember"}`; `remember` is true only for Always Allow. Deny: 403. More than 5 requests a minute: 429. | `auth.py`   |
| A key without `remember` is used up by its first write.                                                                                                                                                         | `auth.py`   |
| Local versions count transactions of the local database; they differ from zotero.org versions.                                                                                                                  | `engine.py` |
| `Zotero-Write-Token` works, but Zotero forgets the tokens when it restarts.                                                                                                                                     | `apply.py`  |
| Only `imported_file` and `imported_url` attachments take a file upload.                                                                                                                                         | not used    |

## Open points

`tests/integration/test_real_zotero.py` checks each point that a test names below, on a test group:
`ZOTPAIR_IT_GROUP=<id> pixi run pytest -m integration`.
It writes to that group: use a test group that holds nothing you need, never a library in real use.
An agent runs it only when the owner asks (`AGENTS.md`).
Run it before the first real sync, then tick the points that pass.

- [x] Multi-object `POST` with `key` and `version` patches objects
  (partial objects keep the other fields).
  zotpair sends whole item and note objects anyway; whole objects are accepted too.
  A folder update sends only the name and the parent.
- [x] A failed precondition of one object comes back in `failed` with code 412;
      the other objects are written.
- [x] `"deleted": 0` restores an item from the trash.
- [x] An attachment item can be created in a group and its file uploaded through the local API.
- [ ] That file reaches the group storage on zotero.org after Zotero syncs.
      No longer concerns zotpair: v1 uploads nothing.
- [ ] The answer when you have no file-edit right in the group
      (group permissions are not in the local metadata).
      No longer concerns zotpair: v1 uploads nothing.
- [ ] A trashed collection: does it disappear from `collections`, or does it carry `deleted: true`?
- [x] An empty `citationKey` on a new item is accepted, and Zotero fills in a key of its own.
- [ ] `keyring` on a headless Linux session and in a cron job (no session bus).
