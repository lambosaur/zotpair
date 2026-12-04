"""A stateful fake of the Zotero 10 local API, served through `httpx.MockTransport`.

It keeps libraries in memory and answers the requests that zotpair sends. Its read answers
follow what the real local API returned on Zotero 10.0.9; its write answers follow the web API
documentation, and tests/integration checks them against a real Zotero
(see docs/zotero-local-api.md).
"""

from __future__ import annotations

import itertools
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx

from zotpair.api import BASE_URL

ALPHABET = "23456789ABCDEFGHIJKLMNPQRSTUVWXYZ"
SERVER_ID = "TESTSERVER01"
GROUP_ID = 111

COMMON_FIELDS = ["title", "abstractNote", "date", "url", "accessDate", "extra", "citationKey"]
TYPE_FIELDS: dict[str, list[str]] = {
    "journalArticle": [
        *COMMON_FIELDS,
        "publicationTitle",
        "volume",
        "issue",
        "pages",
        "journalAbbreviation",
        "DOI",
        "ISSN",
        "PMID",
        "language",
        "libraryCatalog",
    ],
    "preprint": [*COMMON_FIELDS, "repository", "archiveID", "DOI", "libraryCatalog"],
    "book": [*COMMON_FIELDS, "publisher", "place", "ISBN", "edition"],
    "webpage": [*COMMON_FIELDS, "websiteTitle", "websiteType"],
    "computerProgram": [*COMMON_FIELDS, "company", "programmingLanguage", "versionNumber"],
}


@dataclass
class FakeLibrary:
    """One library: items and collections."""

    prefix: str
    version: int = 0
    items: dict[str, dict[str, Any]] = field(default_factory=dict)  # key -> data
    collections: dict[str, dict[str, Any]] = field(default_factory=dict)  # key -> data


class FakeZotero:
    """The local API of one Zotero app."""

    def __init__(self) -> None:
        self.libs: dict[str, FakeLibrary] = {
            "users/0": FakeLibrary("users/0"),
            f"groups/{GROUP_ID}": FakeLibrary(f"groups/{GROUP_ID}"),
        }
        self.group_names = {GROUP_ID: "Test group"}
        self.server_id = SERVER_ID
        self.api_keys: set[str] = set()
        self.authorize_answers: list[tuple[int, dict[str, Any]]] = []
        self.files: dict[tuple[str, str], Path] = {}  # attachment -> local file
        self.uploaded: dict[tuple[str, str], bytes] = {}
        self.uploads: dict[str, tuple[str, str, str]] = {}  # upload key -> (prefix, item, md5)
        self.upload_data: dict[str, bytes] = {}
        self.tokens: set[str] = set()
        self.requests: list[tuple[str, str]] = []
        self.down = False
        self.write_count = 0
        self.lose_response_at: int | None = None  # apply this write, then drop the connection
        self.fail_at: int | None = None  # drop the connection before this write
        self.before_write: Callable[[FakeZotero, int], None] | None = None
        # Fails one object of a write: (prefix, index, object) -> error code, or None.
        self.reject: Callable[[str, int, dict[str, Any]], int | None] | None = None
        self.relative_upload_url = False  # upload phase 1 answers with a path, not a URL
        self.local_api_enabled = True  # False: GET /api/ answers 403
        self.upload_status = 201  # status of the upload of the file bytes
        self.replace_on_update = False  # True: an update replaces the whole object (PUT semantics)
        self._ids = (f"{n:08d}" for n in itertools.count(1))

    # ---- set-up helpers ----

    def new_key(self) -> str:
        """Return a new Zotero-like key."""
        number = int(next(self._ids))
        chars = []
        for _ in range(8):
            number, rest = divmod(number, len(ALPHABET))
            chars.append(ALPHABET[rest])
        return "".join(reversed(chars))

    def lib(self, prefix: str) -> FakeLibrary:
        """Return a library: `users/0` or `groups/<id>`."""
        return self.libs[prefix]

    def _bump(self, lib: FakeLibrary) -> int:
        lib.version += 1
        return lib.version

    def add_collection(self, prefix: str, name: str, parent: str | None = None) -> str:
        """Create a collection and return its key."""
        lib = self.lib(prefix)
        key = self.new_key()
        version = self._bump(lib)
        lib.collections[key] = {
            "key": key,
            "version": version,
            "name": name,
            "parentCollection": parent or False,
            "relations": {},
        }
        return key

    def _complete(self, data: dict[str, Any]) -> dict[str, Any]:
        item_type = data.get("itemType", "journalArticle")
        full: dict[str, Any] = {"itemType": item_type}
        if item_type not in {"note", "attachment"}:
            for name in TYPE_FIELDS.get(item_type, COMMON_FIELDS):
                full[name] = ""
            full["creators"] = []
        full.update({"tags": [], "relations": {}, "collections": []})
        if item_type in {"note", "attachment"} and "parentItem" in data:
            full.pop("collections")
        full.update(data)
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        full.setdefault("dateAdded", now)
        full["dateModified"] = "2026-12-01T10:00:00Z"
        return full

    def add_item(self, prefix: str, collections: list[str] | None = None, **data: Any) -> str:  # noqa: ANN401
        """Create an item and return its key."""
        lib = self.lib(prefix)
        key = self.new_key()
        version = self._bump(lib)
        full = self._complete(data)
        if collections is not None:
            full["collections"] = list(collections)
        full.update({"key": key, "version": version})
        lib.items[key] = full
        return key

    def add_note(self, prefix: str, parent: str, html: str, tags: list[str] | None = None) -> str:
        """Create a child note and return its key."""
        return self.add_item(
            prefix,
            itemType="note",
            parentItem=parent,
            note=html,
            tags=[{"tag": t} for t in tags or []],
        )

    def add_pdf(self, prefix: str, parent: str, path: Path) -> str:
        """Create a stored PDF attachment with a local file and return its key."""
        key = self.add_item(
            prefix,
            itemType="attachment",
            parentItem=parent,
            linkMode="imported_url",
            title="Full Text PDF",
            contentType="application/pdf",
            filename=path.name,
        )
        self.files[(prefix, key)] = path
        return key

    def edit(self, prefix: str, key: str, **changes: Any) -> None:  # noqa: ANN401
        """Change an item as a user would in Zotero."""
        lib = self.lib(prefix)
        lib.items[key].update(changes)
        lib.items[key]["version"] = self._bump(lib)

    def trash(self, prefix: str, key: str) -> None:
        """Move an item to the trash."""
        self.edit(prefix, key, deleted=True)

    def erase(self, prefix: str, key: str) -> None:
        """Delete an item permanently (empty the trash)."""
        lib = self.lib(prefix)
        lib.items.pop(key)
        self._bump(lib)

    def merge(self, prefix: str, keep: str, gone: str) -> None:
        """Merge two items as Zotero does: trash one, and record `dc:replaces` on the kept one."""
        lib = self.lib(prefix)
        base = "http://zotero.org/users/123" if prefix == "users/0" else f"http://zotero.org/{prefix}"
        relations = dict(lib.items[keep].get("relations") or {})
        relations["dc:replaces"] = [*relations.get("dc:replaces", []), f"{base}/items/{gone}"]
        cols = list(dict.fromkeys(lib.items[keep]["collections"] + lib.items[gone]["collections"]))
        self.edit(prefix, keep, relations=relations, collections=cols)
        self.trash(prefix, gone)

    def tags(self, prefix: str, key: str) -> list[str]:
        """Return the tag names of an item."""
        return sorted(t["tag"] for t in self.lib(prefix).items[key].get("tags", []))

    def top_items(self, prefix: str, live: bool = True) -> dict[str, dict[str, Any]]:
        """Return the top-level items of a library (not in the trash, by default)."""
        return {
            k: d
            for k, d in self.lib(prefix).items.items()
            if not d.get("parentItem") and not (live and d.get("deleted"))
        }

    def children(self, prefix: str, parent: str, item_type: str) -> list[dict[str, Any]]:
        """Return the child items of one type."""
        return [
            d
            for d in self.lib(prefix).items.values()
            if d.get("parentItem") == parent and d["itemType"] == item_type and not d.get("deleted")
        ]

    def collection_by_name(self, prefix: str, name: str) -> str:
        """Return the key of the only collection with this name."""
        found = [k for k, c in self.lib(prefix).collections.items() if c["name"] == name]
        assert len(found) == 1, (name, found)
        return found[0]

    # ---- transport ----

    def client(self) -> httpx.Client:
        """Return an httpx client served by this fake."""
        return httpx.Client(base_url=BASE_URL, transport=httpx.MockTransport(self.handle))

    def _obj(self, lib: FakeLibrary, data: dict[str, Any]) -> dict[str, Any]:
        return {"key": data["key"], "version": data["version"], "data": dict(data)}

    def _json(
        self, value: object, status: int = 200, headers: dict[str, str] | None = None
    ) -> httpx.Response:
        return httpx.Response(
            status,
            json=value,
            headers={
                "Zotero-Server-ID": self.server_id,
                "Zotero-API-Version": "3",
                **(headers or {}),
            },
        )

    def handle(self, request: httpx.Request) -> httpx.Response:
        """Answer one request."""
        if self.down:
            raise httpx.ConnectError("Connection refused", request=request)
        path = request.url.path.removeprefix("/api/").strip("/")
        query = {k: v[0] for k, v in parse_qs(request.url.query.decode()).items()}
        self.requests.append((request.method, path))
        if request.method == "GET":
            return self._get(path, query)
        return self._write(request, path)

    def _get(self, path: str, query: dict[str, str]) -> httpx.Response:
        if path == "" and not self.local_api_enabled:
            return httpx.Response(403, text="Local API is not enabled")
        if path == "itemTypes":
            names = [*TYPE_FIELDS, "note", "attachment"]
            return self._json([{"itemType": t, "localized": t} for t in names])
        if path == "":
            return httpx.Response(
                200,
                text="Nothing to see here.",
                headers={
                    "Zotero-Server-ID": self.server_id,
                    "X-Zotero-Version": "10.0.9",
                    "Zotero-Schema-Version": "44",
                },
            )
        if path == "users/0/groups":
            return self._json(
                [
                    {"id": gid, "version": 1, "data": {"id": gid, "name": name}}
                    for gid, name in self.group_names.items()
                ]
            )
        parts = path.split("/")
        prefix = "/".join(parts[:2])
        if prefix not in self.libs:
            return httpx.Response(404, text="Not found")
        lib = self.libs[prefix]
        rest = parts[2:]
        trashed = query.get("includeTrashed") == "1"

        def visible(d: dict[str, Any]) -> bool:
            return trashed or not d.get("deleted")

        if rest == ["collections"]:
            return self._json([self._obj(lib, c) for c in lib.collections.values()])
        if len(rest) == 3 and rest[0] == "collections" and rest[2] == "items":
            key = rest[1]
            if key not in lib.collections:
                return httpx.Response(404, text="Not found")
            tops = [d for d in lib.items.values() if key in d.get("collections", [])]
            keys = {d["key"] for d in tops}
            kids = [d for d in lib.items.values() if d.get("parentItem") in keys]
            return self._json([self._obj(lib, d) for d in tops + kids if visible(d)])
        if rest == ["items"]:
            items = list(lib.items.values())
            if "itemKey" in query:
                # As Zotero 10.0.9: the items and their children, never trashed ones
                # (includeTrashed is ignored with itemKey).
                wanted = set(query["itemKey"].split(","))
                listed = [d for d in items if d["key"] in wanted and not d.get("deleted")]
                keys = {d["key"] for d in listed}
                kids = [d for d in items if d.get("parentItem") in keys and not d.get("deleted")]
                return self._json([self._obj(lib, d) for d in listed + kids])
            return self._json([self._obj(lib, d) for d in items if visible(d)])
        if len(rest) == 2 and rest[0] == "items" and rest[1] != "trash":
            item = lib.items.get(rest[1])  # one item, trashed or not
            if item is None:
                return httpx.Response(404, text="Not found")
            return self._json(self._obj(lib, item))
        if len(rest) == 3 and rest[0] == "items" and rest[2] == "children":
            kids = [d for d in lib.items.values() if d.get("parentItem") == rest[1]]
            return self._json([self._obj(lib, d) for d in kids if visible(d)])
        if len(rest) == 5 and rest[0] == "items" and rest[2:] == ["file", "view", "url"]:
            file = self.files.get((prefix, rest[1]))
            if file is None:
                return httpx.Response(404, text="Not found")
            return httpx.Response(200, text=file.resolve().as_uri())
        return httpx.Response(404, text=f"No endpoint {path}")

    def _check_auth(self, request: httpx.Request) -> httpx.Response | None:
        if request.headers.get("Zotero-Server-ID") != self.server_id:
            return httpx.Response(428, text="Zotero-Server-ID required")
        if request.headers.get("Zotero-API-Key") not in self.api_keys:
            return httpx.Response(
                401, headers={"WWW-Authenticate": 'Zotero-API-Key realm="Zotero Local API"'}
            )
        return None

    def _write(self, request: httpx.Request, path: str) -> httpx.Response:
        if path == "local/authorize":
            status, body = self.authorize_answers.pop(0)
            if status == 200 and body.get("key"):
                self.api_keys.add(str(body["key"]))
            return self._json(body, status)
        if path.startswith("local/uploads/"):
            if self.upload_status < 300:
                self.upload_data[path.rsplit("/", 1)[-1]] = request.content
            return httpx.Response(self.upload_status)
        denied = self._check_auth(request)
        if denied is not None:
            return denied
        self.write_count += 1
        if self.fail_at is not None and self.write_count >= self.fail_at:
            raise httpx.ConnectError("Zotero quit", request=request)
        if self.before_write is not None:
            self.before_write(self, self.write_count)
        parts = path.split("/")
        lib = self.libs["/".join(parts[:2])]
        rest = parts[2:]
        if request.method == "POST" and rest in (["items"], ["collections"]):
            token = request.headers.get("Zotero-Write-Token")
            if token:
                if token in self.tokens:
                    return httpx.Response(412, text="Write token already used")
                self.tokens.add(token)
            response = self._post_objects(lib, rest[0], json.loads(request.content))
        elif request.method == "DELETE" and rest[0] == "collections":
            response = self._delete_collection(lib, rest[1], request)
        elif request.method == "POST" and rest[0] == "items" and rest[2:] == ["file"]:
            response = self._file(lib, rest[1], request)
        else:
            response = httpx.Response(405, text="Method not allowed")
        if self.lose_response_at is not None and self.write_count == self.lose_response_at:
            raise httpx.ReadError("Connection lost", request=request)
        return response

    def _post_objects(
        self, lib: FakeLibrary, kind: str, objects: list[dict[str, Any]]
    ) -> httpx.Response:
        store = lib.items if kind == "items" else lib.collections
        failed: dict[str, Any] = {}
        changes: list[tuple[int, str, dict[str, Any]]] = []
        for index, obj in enumerate(objects):
            key = obj.get("key")
            code = self.reject(lib.prefix, index, obj) if self.reject else None
            if code is not None:
                failed[str(index)] = {"key": key, "code": code, "message": "Rejected by the test"}
                continue
            if key is not None and key in store:
                current = store[key]
                if "version" in obj and obj["version"] != current["version"]:
                    failed[str(index)] = {
                        "key": key,
                        "code": 412,
                        "message": "Item has been modified",
                    }
                    continue
                changes.append((index, key, obj))
            else:
                for col in obj.get("collections") or []:
                    if col not in lib.collections:
                        failed[str(index)] = {"code": 400, "message": f"Collection {col} not found"}
                parent = obj.get("parentItem") or obj.get("parentCollection")
                if parent and parent not in store and parent not in lib.items:
                    failed[str(index)] = {"code": 400, "message": f"Parent {parent} not found"}
                if str(index) not in failed:
                    changes.append((index, self.new_key(), obj))
        if not changes:
            return self._json({"successful": {}, "success": {}, "unchanged": {}, "failed": failed})
        # Web API semantics: the valid objects are written, the others come back in "failed".
        version = self._bump(lib)
        successful: dict[str, Any] = {}
        for index, key, obj in changes:
            body = {k: v for k, v in obj.items() if k != "version"}
            if key in store and self.replace_on_update:
                kept: dict[str, Any] = {"collections": [], "tags": []} if kind == "items" else {}
                store[key] = {**kept, **body} if kind == "collections" else self._complete(body)
            elif key in store:
                store[key].update(body)
                if body.get("deleted") in (0, False):
                    store[key].pop("deleted", None)
            elif kind == "items":
                store[key] = self._complete(body)
            else:
                store[key] = {"parentCollection": False, "relations": {}, **body}
            store[key].update({"key": key, "version": version})
            successful[str(index)] = {"key": key, "version": version, "data": dict(store[key])}
        return self._json(
            {
                "successful": successful,
                "success": {i: v["key"] for i, v in successful.items()},
                "unchanged": {},
                "failed": failed,
            },
            headers={"Last-Modified-Version": str(version)},
        )

    def _delete_collection(
        self, lib: FakeLibrary, key: str, request: httpx.Request
    ) -> httpx.Response:
        if key not in lib.collections:
            return httpx.Response(404)
        if request.headers.get("If-Unmodified-Since-Version") != str(lib.collections[key]["version"]):
            return httpx.Response(412)
        doomed = {key}
        changed = True
        while changed:
            changed = False
            for k, c in lib.collections.items():
                if c["parentCollection"] in doomed and k not in doomed:
                    doomed.add(k)
                    changed = True
        version = self._bump(lib)
        for k in doomed:
            lib.collections.pop(k)
        for item in lib.items.values():
            if set(item.get("collections", [])) & doomed:
                item["collections"] = [c for c in item["collections"] if c not in doomed]
                item["version"] = version
        return httpx.Response(204, headers={"Last-Modified-Version": str(version)})

    def _file(self, lib: FakeLibrary, key: str, request: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        if request.headers.get("If-None-Match") != "*":
            return httpx.Response(428)
        if "upload" in form:
            prefix, item, md5 = self.uploads.pop(form["upload"])
            self.uploaded[(prefix, item)] = self.upload_data.pop(form["upload"])
            self.libs[prefix].items[item]["md5"] = md5  # Zotero records the file of the item
            return httpx.Response(204)
        upload_key = f"UP{len(self.uploads) + len(self.uploaded) + 1:06d}"
        self.uploads[upload_key] = (lib.prefix, key, form["md5"])
        return self._json(
            {
                "url": ("" if self.relative_upload_url else "http://localhost:23119")
                + f"/api/local/uploads/{upload_key}",
                "contentType": "application/pdf",
                "prefix": "",
                "suffix": "",
                "uploadKey": upload_key,
            }
        )
